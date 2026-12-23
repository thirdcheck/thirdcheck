"""Tests for the TCPA-09 practice population."""

import csv
import os
import tempfile
import unittest
from collections import Counter
from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest

from thirdcheck.app.procedure_runner import (
    PROCEDURE_SPECS,
    prepare_procedure_rows,
    run_procedure_batch,
    sample_csv_downloads,
)
from thirdcheck.workspace import read_table

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "thirdcheck/app/streamlit_app.py")


class Tcpa09PracticeTests(unittest.TestCase):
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

    def test_practice_population_has_1200_contacts_and_designed_findings(self):
        downloads = sample_csv_downloads("TCPA-09")
        self.assertEqual(
            [item[1] for item in downloads],
            ["tcpa-09-communications.csv", "tcpa-09-suppressions.csv"],
        )
        spec = PROCEDURE_SPECS["TCPA-09"]
        _, communications = read_table(downloads[0][2], downloads[0][1])
        _, suppressions = read_table(downloads[1][2], downloads[1][1])
        self.assertEqual(len(communications), 1200)
        self.assertEqual(len({row["id"] for row in communications}), 1200)
        self.assertEqual(len(suppressions), 360)
        self.assertEqual(len({row["id"] for row in suppressions}), 360)

        comm_rows = prepare_procedure_rows(
            communications,
            {key: key for key, _, _ in spec["primary_fields"] if key in communications[0]},
            spec["primary_fields"],
        )
        supp_rows = prepare_procedure_rows(
            suppressions,
            {key: key for key, _, _ in spec["supporting_fields"] if key in suppressions[0]},
            spec["supporting_fields"],
        )
        output = run_procedure_batch(
            "TCPA-09",
            comm_rows,
            supporting_rows=supp_rows,
            supporting_complete=True,
        )
        self.assertEqual(
            output["report"]["summary"],
            {
                "POTENTIAL_EXCEPTION": 28,
                "NO_EXCEPTION": 1152,
                "INSUFFICIENT_DATA": 10,
                "REVIEW_REQUIRED": 6,
                "NOT_APPLICABLE": 4,
            },
        )
        reasons = Counter(
            row["reason"]
            for row in output["report"]["results"]
            if row["status"] != "NO_EXCEPTION"
        )
        self.assertTrue(any("suppression interval" in reason for reason in reasons))
        self.assertTrue(any("Applicability unresolved" in reason for reason in reasons))
        self.assertTrue(any("Excluded by an evidenced applicability" in reason for reason in reasons))

        by_id = {
            row.get("contact_id") or row.get("subject_id"): row
            for row in output["report"]["results"]
        }
        self.assertEqual(by_id["NCB-09-0001"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["NCB-09-0021"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["NCB-09-0029"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["NCB-09-0097"]["status"], "NO_EXCEPTION")

        with (ROOT / "thirdcheck/examples" / "tcpa-09-communications.csv").open(newline="", encoding="utf-8") as handle:
            self.assertEqual(sum(1 for _ in csv.DictReader(handle)), 1200)
        with (ROOT / "thirdcheck/examples" / "tcpa-09-suppressions.csv").open(newline="", encoding="utf-8") as handle:
            self.assertEqual(sum(1 for _ in csv.DictReader(handle)), 360)

    def test_review_filters_attention_and_inspects_exclusions(self):
        results = [
            {"contact_id": "PASS-1", "status": "NO_EXCEPTION", "reason": "Passed", "evidence_refs": []},
            {"contact_id": "EX-1", "status": "POTENTIAL_EXCEPTION", "reason": "Hit", "evidence_refs": []},
            {"contact_id": "MISS-1", "status": "INSUFFICIENT_DATA", "reason": "Missing", "evidence_refs": []},
            {"contact_id": "REV-1", "status": "REVIEW_REQUIRED", "reason": "Review", "evidence_refs": []},
            {"contact_id": "NA-1", "status": "NOT_APPLICABLE", "reason": "Outside scope", "evidence_refs": []},
        ]
        app = AppTest.from_file(APP, default_timeout=90)
        app.session_state["engagement_started"] = True
        app.session_state["engagement_saved"] = True
        app.session_state["engagement"] = {
            "name": "TCPA audit", "organization": "bank", "reviewer": "me",
            "start": date(2026, 10, 1), "end": date(2026, 10, 31),
        }
        app.session_state["selected_tests"] = ["TCPA-09"]
        app.session_state["active_test"] = "TCPA-09"
        app.session_state["nav"] = "Fieldwork"
        app.session_state["stage"] = "Review"
        app.session_state["runs"] = {
            "TCPA-09": {
                "sample": True,
                "source": "practice",
                "bundle": {},
                "report": {
                    "summary": {
                        "NO_EXCEPTION": 1,
                        "POTENTIAL_EXCEPTION": 1,
                        "INSUFFICIENT_DATA": 1,
                        "REVIEW_REQUIRED": 1,
                        "NOT_APPLICABLE": 1,
                    },
                    "results": results,
                },
            }
        }
        app.run()
        self.assertFalse(app.exception)
        table = next(frame.value for frame in app.dataframe if "Item" in frame.value.columns)
        items = set(table["Item"].tolist())
        self.assertEqual(items, {"EX-1", "MISS-1", "REV-1"})
        app.button(key="filter_TCPA-09_NOT_APPLICABLE").click().run()
        self.assertFalse(app.exception)
        table = next(frame.value for frame in app.dataframe if "Item" in frame.value.columns)
        self.assertEqual(table["Item"].tolist(), ["NA-1"])
        self.assertTrue(any("NA-1" in x.value for x in app.markdown))


if __name__ == "__main__":
    unittest.main()
