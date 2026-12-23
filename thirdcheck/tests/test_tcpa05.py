"""Tests for the TCPA-05 practice population."""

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


class Tcpa05PracticeTests(unittest.TestCase):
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

    def test_practice_population_has_1200_rows_and_designed_findings(self):
        downloads = sample_csv_downloads("TCPA-05")
        self.assertEqual(
            [item[1] for item in downloads],
            [
                "tcpa-05-consents.csv",
                "tcpa-05-form-versions.csv",
                "tcpa-05-signature-logs.csv",
            ],
        )
        spec = PROCEDURE_SPECS["TCPA-05"]
        _, consents = read_table(downloads[0][2], downloads[0][1])
        _, forms = read_table(downloads[1][2], downloads[1][1])
        _, logs = read_table(downloads[2][2], downloads[2][1])
        for rows in (consents, forms, logs):
            self.assertGreaterEqual(len(rows), 1000)
            self.assertLessEqual(len(rows), 1500)
            self.assertEqual(len({row["id"] for row in rows}), len(rows))
        self.assertEqual(len(consents), 1200)
        self.assertEqual(len(forms), 1200)
        self.assertEqual(len(logs), 1200)

        consent_rows = prepare_procedure_rows(
            consents,
            {key: key for key, _, _ in spec["primary_fields"] if key in consents[0]},
            spec["primary_fields"],
        )
        form_rows = prepare_procedure_rows(
            forms,
            {key: key for key, _, _ in spec["supporting_fields"] if key in forms[0]},
            spec["supporting_fields"],
        )
        log_fields = spec["extra_files"][0]["fields"]
        log_rows = prepare_procedure_rows(
            logs,
            {key: key for key, _, _ in log_fields if key in logs[0]},
            log_fields,
        )
        output = run_procedure_batch(
            "TCPA-05",
            consent_rows,
            supporting_rows=form_rows,
            supporting_complete=True,
            extra_tables={"signature_logs": log_rows},
        )
        self.assertEqual(
            output["report"]["summary"],
            {
                "POTENTIAL_EXCEPTION": 36,
                "NO_EXCEPTION": 1147,
                "INSUFFICIENT_DATA": 9,
                "REVIEW_REQUIRED": 8,
            },
        )
        reasons = Counter(
            row["reason"]
            for row in output["report"]["results"]
            if row["status"] != "NO_EXCEPTION"
        )
        self.assertTrue(any("after valid_from" in reason for reason in reasons))
        self.assertTrue(any("no signature log" in reason for reason in reasons))
        self.assertTrue(any("not effective" in reason for reason in reasons))
        self.assertTrue(any("disclosure review is not approved" in reason for reason in reasons))
        self.assertTrue(any("no form version" in reason for reason in reasons))

        by_id = {row["subject_id"]: row for row in output["report"]["results"]}
        self.assertEqual(by_id["NCB-05-0054"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["NCB-05-0001"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["NCB-05-0037"]["status"], "REVIEW_REQUIRED")

        for name, expected in (
            ("tcpa-05-consents.csv", 1200),
            ("tcpa-05-form-versions.csv", 1200),
            ("tcpa-05-signature-logs.csv", 1200),
        ):
            with (ROOT / "thirdcheck/examples" / name).open(newline="", encoding="utf-8") as handle:
                self.assertEqual(sum(1 for _ in csv.DictReader(handle)), expected)

    def test_execute_page_records_form_completeness_from_the_upload(self):
        app = AppTest.from_file(APP, default_timeout=90)
        app.session_state["engagement_started"] = True
        app.session_state["engagement_saved"] = True
        app.session_state["engagement"] = {
            "name": "Oct Review", "organization": "Northbridge Consumer Bank", "reviewer": "Auditor 1",
            "start": date(2026, 10, 1), "end": date(2026, 10, 31),
        }
        app.session_state["selected_tests"] = ["TCPA-05"]
        app.session_state["active_test"] = "TCPA-05"
        app.session_state["nav"] = "Fieldwork"
        app.session_state["stage"] = "Execute Test"
        app.session_state["procedure_uploads"] = {
            "TCPA-05": {
                "primary": {
                    "name": "tcpa-05-consents.csv",
                    "bytes": (ROOT / "thirdcheck/examples" / "tcpa-05-consents.csv").read_bytes(),
                },
                "supporting": {
                    "name": "tcpa-05-form-versions.csv",
                    "bytes": (ROOT / "thirdcheck/examples" / "tcpa-05-form-versions.csv").read_bytes(),
                },
                "extra_signature_logs": {
                    "name": "tcpa-05-signature-logs.csv",
                    "bytes": (ROOT / "thirdcheck/examples" / "tcpa-05-signature-logs.csv").read_bytes(),
                },
            }
        }
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(any(c.key == "proc_supp_complete_TCPA-05" for c in app.checkbox))
        self.assertFalse(any(t.key == "proc_supp_ref_TCPA-05" for t in app.text_input))
        self.assertFalse(any("Mark the supporting file complete" in x.value for x in app.info))
        run_buttons = [b for b in app.button if b.label.startswith("Run TCPA-05")]
        self.assertEqual(len(run_buttons), 1)
        self.assertFalse(run_buttons[0].disabled)


if __name__ == "__main__":
    unittest.main()
