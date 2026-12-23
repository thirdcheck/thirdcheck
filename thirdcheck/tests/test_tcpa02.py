"""Tests for TCPA-02 population completeness and accuracy fixes."""

import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest

from thirdcheck.app.procedure_runner import (
    run_procedure_batch,
    summarize_tcpa02_reconciliation,
)

APP = str(Path(__file__).resolve().parents[1] / "thirdcheck/app/streamlit_app.py")


class Tcpa02Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_dir = os.environ.get("THIRDCHECK_DATA_DIR")
        os.environ["THIRDCHECK_DATA_DIR"] = self._tmp.name

    def tearDown(self):
        if self._old_dir is None:
            os.environ.pop("THIRDCHECK_DATA_DIR", None)
        else:
            os.environ["THIRDCHECK_DATA_DIR"] = self._old_dir
        self._tmp.cleanup()

    def _sample_tables(self):
        comms = [
            {"id": "C1", "source_system": "dialer", "caller_id": "B1", "recipient_id": "R1", "channel": "voice", "purpose": "marketing", "occurred_at": "2026-10-15T15:00:00Z", "evidence_ref": "c://1"},
            {"id": "C2", "source_system": "dialer", "caller_id": "B1", "recipient_id": "R2", "channel": "voice", "purpose": "marketing", "occurred_at": "2026-10-15T16:00:00Z", "evidence_ref": "c://2"},
            {"id": "C3", "source_system": "dialer", "caller_id": "B1", "recipient_id": "R3", "channel": "voice", "purpose": "marketing", "occurred_at": "2026-10-15T17:00:00Z", "evidence_ref": "c://3"},
            {"id": "C4", "source_system": "dialer", "caller_id": "B1", "recipient_id": "R4", "channel": "voice", "purpose": "marketing", "occurred_at": "2026-10-16T15:00:00Z", "evidence_ref": "c://4"},
            {"id": "C5", "source_system": "dialer", "caller_id": "B1", "recipient_id": "R5", "channel": "voice", "purpose": "marketing", "occurred_at": "2026-10-17T15:00:00Z", "evidence_ref": "c://5"},
            {"id": "C6", "source_system": "dialer", "caller_id": "B1", "recipient_id": "R5", "channel": "voice", "purpose": "marketing", "occurred_at": "2026-10-17T15:00:00Z", "evidence_ref": "c://6"},
            {"id": "C7", "source_system": "sms-vendor", "caller_id": "B1", "recipient_id": "R7", "channel": "sms", "purpose": "marketing", "occurred_at": "2026-10-18T15:00:00Z", "evidence_ref": "c://7"},
        ]
        ctrls = [
            {"id": "T1", "source_system": "dialer", "caller_id": "B1", "day": "2026-10-15", "channel": "voice", "expected_count": 3, "evidence_ref": "ctrl://1"},
            {"id": "T2", "source_system": "dialer", "caller_id": "B1", "day": "2026-10-16", "channel": "voice", "expected_count": 2, "evidence_ref": "ctrl://2"},
            {"id": "T3", "source_system": "dialer", "caller_id": "B1", "day": "2026-10-17", "channel": "voice", "expected_count": 2, "evidence_ref": "ctrl://3"},
            {"id": "T4", "source_system": "sms-vendor", "caller_id": "B1", "day": "2026-10-15", "channel": "sms", "expected_count": 4, "evidence_ref": "ctrl://4"},
        ]
        return comms, ctrls

    def test_expected_count_uses_independent_controls_and_produces_8_metrics(self):
        comms, ctrls = self._sample_tables()
        out = run_procedure_batch(
            "TCPA-02", comms, supporting_rows=ctrls,
            supporting_complete=True, supporting_ref="ctrl://oct-2026",
            window_from=date(2026, 10, 1), window_through=date(2026, 10, 31),
        )
        # Must NOT report COUNT_MATCH_ONLY when uploaded=7 and expected=11
        self.assertEqual(out["report"]["population"]["count_reconciliation"], "COUNT_MISMATCH")
        m = summarize_tcpa02_reconciliation(out["bundle"], out["report"])
        self.assertEqual(m["uploaded_records"], 7)
        self.assertEqual(m["expected_records"], 11)
        self.assertEqual(m["observed_against_controls"], 6)
        self.assertEqual(m["record_shortfall"], 5)
        self.assertEqual(m["records_without_controls"], 1)
        self.assertEqual(m["duplicate_groups"], 1)
        self.assertEqual(m["control_groups_matching_pct"], 50)
        self.assertEqual(m["readiness"], "Further evidence needed")

    def test_missing_control_totals_reports_unreconciled(self):
        comms, _ = self._sample_tables()
        out = run_procedure_batch(
            "TCPA-02", comms, supporting_rows=[],
            supporting_complete=False, supporting_ref="",
            window_from=date(2026, 10, 1), window_through=date(2026, 10, 31),
        )
        self.assertEqual(out["report"]["population"]["count_reconciliation"], "UNRECONCILED")

    def test_missing_evidence_ref_is_data_quality_not_missing_record(self):
        comms = [
            {"id": "C1", "source_system": "dialer", "caller_id": "B1", "recipient_id": "R1", "channel": "voice", "purpose": "marketing", "occurred_at": "2026-10-15T15:00:00Z", "evidence_ref": ""},
        ]
        ctrls = [
            {"id": "T1", "source_system": "dialer", "caller_id": "B1", "day": "2026-10-15", "channel": "voice", "expected_count": 1, "evidence_ref": "ctrl://1"},
        ]
        out = run_procedure_batch(
            "TCPA-02", comms, supporting_rows=ctrls,
            supporting_complete=True, supporting_ref="ctrl://oct-2026",
            window_from=date(2026, 10, 1), window_through=date(2026, 10, 31),
        )
        results = out["report"]["results"]
        self.assertTrue(any(r["subject_id"] == "data_quality:C1" and r["status"] == "INSUFFICIENT_DATA" for r in results))
        self.assertTrue(any(r["subject_id"] == "dialer|B1|2026-10-15|voice" and r["status"] == "NO_EXCEPTION" for r in results))

    def test_expected_source_inventory_flags_absent_source(self):
        comms, ctrls = self._sample_tables()
        out = run_procedure_batch(
            "TCPA-02", comms, supporting_rows=ctrls,
            supporting_complete=True, supporting_ref="ctrl://oct-2026",
            window_from=date(2026, 10, 1), window_through=date(2026, 10, 31),
            expected_sources=["dialer", "sms-vendor", "vendor-missing"],
        )
        results = out["report"]["results"]
        self.assertTrue(any(r["subject_id"] == "missing_source:vendor-missing" and r["status"] == "POTENTIAL_EXCEPTION" for r in results))

    def test_ui_inherits_engagement_dates_and_requires_control_totals_confirmation(self):
        app = AppTest.from_file(APP, default_timeout=90)
        app.session_state["engagement_started"] = True
        app.session_state["engagement_saved"] = True
        app.session_state["engagement"] = {
            "name": "Oct Review", "organization": "Bank A", "reviewer": "Auditor 1",
            "start": date(2026, 10, 1), "end": date(2026, 10, 31),
        }
        app.session_state["selected_tests"] = ["TCPA-02"]
        app.session_state["active_test"] = "TCPA-02"
        app.session_state["nav"] = "Fieldwork"
        app.session_state["stage"] = "Execute Test"
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.date_input(key="proc_batch_wfrom").value, date(2026, 10, 1))
        self.assertEqual(app.date_input(key="proc_batch_wthrough").value, date(2026, 10, 31))
        self.assertFalse(any(c.key == "proc_supp_complete_TCPA-02" for c in app.checkbox))
        self.assertFalse(any(t.key == "proc_supp_ref_TCPA-02" for t in app.text_input))
        self.assertTrue(any("independent totals" in x.value for x in app.caption))

    def test_attached_csv_survives_understand_and_execute_navigation(self):
        root = Path(__file__).resolve().parents[1] / "thirdcheck/examples"
        population = (root / "tcpa-02-communications.csv").read_bytes()
        controls = (root / "tcpa-02-control-totals.csv").read_bytes()
        app = AppTest.from_file(APP, default_timeout=90)
        app.session_state["engagement_started"] = True
        app.session_state["engagement_saved"] = True
        app.session_state["engagement"] = {
            "name": "Oct Review", "organization": "Bank A", "reviewer": "Auditor 1",
            "start": date(2026, 10, 1), "end": date(2026, 10, 31),
        }
        app.session_state["selected_tests"] = ["TCPA-02"]
        app.session_state["active_test"] = "TCPA-02"
        app.session_state["nav"] = "Fieldwork"
        app.session_state["stage"] = "Execute Test"
        app.session_state["procedure_uploads"] = {
            "TCPA-02": {
                "primary": {"name": "tcpa-02-communications.csv", "bytes": population},
                "supporting": {"name": "tcpa-02-control-totals.csv", "bytes": controls},
            }
        }
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any("tcpa-02-communications.csv" in x.value for x in app.caption))
        self.assertTrue(any("1,000 records" in x.value for x in app.caption))

        app.button(key="step_Understand").click().run()
        self.assertEqual(app.session_state["stage"], "Understand")
        app.button(key="step_Execute Test").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["stage"], "Execute Test")
        self.assertIn("TCPA-02", app.session_state["procedure_uploads"])
        self.assertEqual(
            app.session_state["procedure_uploads"]["TCPA-02"]["primary"]["name"],
            "tcpa-02-communications.csv",
        )
        self.assertTrue(any("tcpa-02-communications.csv" in x.value for x in app.caption))
        self.assertTrue(any("1,000 records" in x.value for x in app.caption))
        self.assertTrue(any("tcpa-02-control-totals.csv" in x.value for x in app.caption))


if __name__ == "__main__":
    unittest.main()
