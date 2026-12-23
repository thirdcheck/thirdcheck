import csv
import io
import json
import os
import tempfile
import unittest
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from streamlit.testing.v1 import AppTest

from thirdcheck import load_catalog
from thirdcheck.app.guided_evidence import historical_hours_sample
from thirdcheck.app.procedure_runner import SINGLE_SAMPLES, run_procedure_batch
from thirdcheck.periods import period_info
from thirdcheck.workspace import export_workpapers

ROOT = Path(__file__).resolve().parents[1]
START, END = date(2025, 1, 1), date(2025, 12, 31)


class HistoricalPeriods(unittest.TestCase):
    def test_catalog_windows(self):
        tests = {t["id"]: t for t in load_catalog()["tests"]}
        for test in tests.values():
            self.assertTrue(test["rule_periods"])
            self.assertEqual(period_info(test, START, date(2026,12,22))["unverified_periods"], [], test["id"])
        self.assertEqual(len(tests), 29)
        for n in (1,26,28,29):
            self.assertEqual(period_info(tests[f"TCPA-{n:02}"], START, END)["status"], "Audit procedure")
        self.assertEqual(period_info(tests["TCPA-07"],START,END)["status"],"Federal screen")
        self.assertEqual(period_info(tests["TCPA-13"],date(2024,12,30),date(2026,12,31))["unverified_periods"],
                         ["2024-12-30 to 2024-12-31","2026-12-23 to 2026-12-31"])

    def test_mixed_versions(self):
        row = next(csv.DictReader(io.StringIO(historical_hours_sample().decode())))
        dates = ["2024-12-31", "2025-01-01", "2025-12-31", "2026-01-03", "2026-11-27", "2026-12-23"]
        rows = [dict(row, id=str(i), occurred_at=day+"T18:00:00Z") for i,day in enumerate(dates)]
        output = run_procedure_batch("TCPA-13", rows)
        report = output["report"]
        self.assertEqual(report["rules_used"]["TCPA-13"], {"TCPA-13-2025-01-01":4, "UNVERIFIED":2})
        self.assertEqual(report["summary"]["REVIEW_REQUIRED"],2)
        with ZipFile(io.BytesIO(export_workpapers(report,output["bundle"],{},[],[]))) as z:
            self.assertIn(b"TCPA-13-2025-01-01",z.read("audit.md"))
            self.assertIn(b"UNVERIFIED",z.read("results.csv"))
        scoped = run_procedure_batch("TCPA-13", rows, window_from=START, window_through=END)
        self.assertEqual(scoped["report"]["summary"]["NOT_APPLICABLE"],4)

    def test_early_approved_non_revocation(self):
        path = ROOT / "thirdcheck/examples/tcpa-07-inbound-messages.csv"
        with path.open() as f:
            row = next(csv.DictReader(f))
        row["received_at"] = "2025-02-10T13:00:00Z"
        output = run_procedure_batch("TCPA-07",[row],window_from=START,window_through=END)
        self.assertEqual(output["report"]["summary"], {"NO_EXCEPTION":1})
        self.assertEqual(output["bundle"]["reconciliation"]["period_end"], "2025-12-31")

    def test_2025_reconciliation(self):
        row = {"id":"R1","source_system":"dialer","caller_id":"B","recipient_id":"R","channel":"voice",
               "occurred_at":"2025-01-01T15:00:00Z","evidence_ref":"call"}
        control = {"id":"T1","source_system":"dialer","caller_id":"B","channel":"voice","day":"2025-01-01",
                   "expected_count":1,"evidence_ref":"total"}
        output = run_procedure_batch("TCPA-02",[row],supporting_rows=[control],window_from=START,window_through=END)
        self.assertEqual(output["report"]["summary"],{"NO_EXCEPTION":1})

    def test_full_year_ui(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,THIRDCHECK_DATA_DIR=tmp):
            app = AppTest.from_file(str(ROOT/"thirdcheck/app/streamlit_app.py"),default_timeout=30)
            for k,v in dict(engagement_started=True,engagement_saved=True,
                            engagement=dict(name="2025",organization="Bank",reviewer="Reviewer",start=START,end=END),
                            nav="Fieldwork",active_test="TCPA-13",selected_tests=["TCPA-13"],stage="Execute Test",
                            procedure_uploads={"TCPA-13":{"primary":{"name":"tcpa-13-2025-practice.csv","bytes":historical_hours_sample()}}}).items():
                app.session_state[k]=v
            app.run()
            self.assertFalse(app.exception)
            app.button(key="proc_run_btn_TCPA-13").click().run()
            self.assertFalse(app.exception)
            run = app.session_state["runs"]["TCPA-13"]
            self.assertTrue(run["sample"])
            self.assertEqual(len(run["report"]["results"]),1200)
            self.assertGreater(run["report"]["summary"]["NO_EXCEPTION"],0)
            self.assertGreater(run["report"]["summary"]["POTENTIAL_EXCEPTION"],0)
            self.assertNotIn("UNVERIFIED",run["report"]["rules_used"]["TCPA-13"])
            app.radio(key="nav").set_value("Reporting").run()
            self.assertFalse(app.exception)

    def run_sample(self, key, sample):
        return run_procedure_batch(key, sample["primary_rows"], supporting_rows=sample["supporting_rows"],
                                   extra_tables=sample.get("extra_tables"))["report"]["results"]

    def test_changed_number_sources_in_one_upload(self):
        sample = deepcopy(SINGLE_SAMPLES["TCPA-17"][0])
        row = sample["primary_rows"][0]
        rows = [dict(row, id=str(i), occurred_at=day+"T12:00:00Z", number_source=source, number_source_ref=ref)
                for i,(day,source,ref) in enumerate([
                    ("2026-11-24","authorized_family","wp1"), ("2026-11-25","authorized_family","wp2"),
                    ("2026-11-25","customer_inbound_call","wp3"),
                    ("2026-11-25","other_financial_institution_records","wp4"),
                    ("2026-11-25","authorized_family",""), ("2026-11-25","purchased_list","wp6")])]
        sample["primary_rows"] = rows
        results = self.run_sample("TCPA-17", sample)
        self.assertEqual([r["status"] for r in results], ["POTENTIAL_EXCEPTION", "NO_EXCEPTION", "NO_EXCEPTION",
                         "NO_EXCEPTION", "INSUFFICIENT_DATA", "POTENTIAL_EXCEPTION"])
        self.assertNotEqual(results[0]["rule_version"], results[1]["rule_version"])
        self.assertIn("wp2", results[1]["evidence_refs"])

    def test_revocation_method_and_scope(self):
        sample = deepcopy(SINGLE_SAMPLES["TCPA-07"][0])
        row, case = sample["primary_rows"][0], sample["supporting_rows"][0]
        def check(day, outcome):
            row["received_at"] = day + "T12:00:00Z"
            case["received_at"] = day + "T12:01:00Z"
            result = self.run_sample("TCPA-07",sample)[0]
            self.assertEqual(result["status"], outcome, result)
            return result["rule_version"]
        check("2025-04-10","REVIEW_REQUIRED")
        row.update(method_review="prior_confirmed",method_evidence_ref="ref1")
        check("2025-04-10","NO_EXCEPTION")
        self.assertNotEqual(check("2025-04-11","NO_EXCEPTION"),check("2026-01-06","NO_EXCEPTION"))
        check("2026-11-24","NO_EXCEPTION")
        check("2026-11-25","REVIEW_REQUIRED")
        row.update(method_review="designated_valid", original_purpose="marketing",requested_channels="sms")
        case["channels"]="sms"
        check("2026-11-25","REVIEW_REQUIRED")
        case["channels"]="sms;voice"
        check("2026-11-25","NO_EXCEPTION")
        row.update(original_purpose="informational",information_category="alerts",method_review="reasonable")
        check("2026-11-25","REVIEW_REQUIRED")
        case["purposes"]="alerts"
        check("2026-11-25","NO_EXCEPTION")

    def test_deadline_changes_for_both_procedures(self):
        for key in ("TCPA-08","TCPA-12"):
            sample = deepcopy(SINGLE_SAMPLES[key][0])
            item = sample["primary_rows"][0]
            def check(day, delay, expected):
                start = date.fromisoformat(day)
                applied = str(start+timedelta(days=delay)) + "T12:00:00Z"
                if key=="TCPA-08":
                    item["received_at"]=day+"T12:00:00Z"
                    for update in sample["supporting_rows"]:
                        update["applied_at"]=applied
                else:
                    item.update(requested_at=day+"T12:00:00Z", valid_from=applied)
                    sample["extra_tables"]["suppressions"][0]["valid_from"]="2025-01-01T00:00:00Z"
                sample["extra_tables"]["calendar"]=[dict(id=str(i),date=str(start+timedelta(days=i)),
                    is_business_day=str((start+timedelta(days=i)).weekday()<5),evidence_ref="calendar") for i in range(1,delay+1)]
                result=self.run_sample(key,sample)[0]
                self.assertEqual(result["status"],expected,result)
                self.assertEqual(result["event_date"],day)
            if key=="TCPA-08":
                check("2025-02-01", 3, "REVIEW_REQUIRED")
                item["request_type"]="internal_dnc"
            check("2025-02-01",30,"NO_EXCEPTION")
            check("2025-02-01",31,"POTENTIAL_EXCEPTION")
            check("2025-04-10",17,"NO_EXCEPTION")
            check("2025-04-11",14,"NO_EXCEPTION")
            check("2025-04-11",17,"POTENTIAL_EXCEPTION")

    def test_practice_roll_back_to_2025(self):
        from thirdcheck.app.procedure_runner import run_procedure_single
        self.assertEqual(len(SINGLE_SAMPLES),25)
        for key, examples in SINGLE_SAMPLES.items():
            with self.subTest(key=key):
                sample = json.loads(json.dumps(examples[0]).replace("2026-","2025-"))
                if key=="TCPA-02":
                    for field in ("window_from","window_through"):
                        sample[field]=date.fromisoformat(sample[field])
                report=run_procedure_single(key,sample)["report"]
                self.assertTrue(report["results"])
                self.assertNotIn("UNVERIFIED", report["rules_used"][key])
                self.assertFalse(any("outside this pack" in r["reason"] for r in report["results"]))

    def test_all_selected_no_2025_warnings(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,THIRDCHECK_DATA_DIR=tmp):
            app=AppTest.from_file(str(ROOT/"thirdcheck/app/streamlit_app.py"),default_timeout=30)
            for k,v in dict(engagement_saved=True,planning_view="tests",
                            engagement=dict(name="2025",organization="Bank",reviewer="Reviewer",start=START,end=END),
                            selected_tests=[t["id"] for t in load_catalog()["tests"] if t["id"]!="TCPA-01"]).items():
                app.session_state[k]=v
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(len([c for c in app.checkbox if c.label=="Include" and c.value]),28)
            self.assertFalse(any("uncovered dates" in c.value or "Check historical" in c.value or "catalog’s coverage" in c.value for c in app.caption))
            app.radio(key="nav").set_value("Fieldwork").run()
            app.selectbox(key="active_test").set_value("TCPA-08").run()
            self.assertFalse(app.exception)
            self.assertTrue(any("30-calendar-day" in item.value for item in app.markdown))
            self.assertTrue(any("ten-business-day" in item.value for item in app.markdown))
