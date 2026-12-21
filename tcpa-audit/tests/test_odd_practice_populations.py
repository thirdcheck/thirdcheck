"""Practice populations and execute-page runs for the odd-numbered TCPA tests."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest

from procedure_runner import (
    PROCEDURE_SPECS,
    prepare_procedure_rows,
    run_procedure_batch,
    sample_csv_downloads,
)
from regaudit.workspace import read_table

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "streamlit_app.py")
EXAMPLES = ROOT / "examples"

ODD_ANALYTICAL = (
    "TCPA-03",
    "TCPA-05",
    "TCPA-07",
    "TCPA-09",
    "TCPA-11",
    "TCPA-13",
    "TCPA-15",
    "TCPA-17",
    "TCPA-19",
    "TCPA-21",
    "TCPA-23",
    "TCPA-25",
    "TCPA-27",
)

EXPECTED = {
    "TCPA-03": {"POTENTIAL_EXCEPTION": 38, "NO_EXCEPTION": 944, "INSUFFICIENT_DATA": 11, "REVIEW_REQUIRED": 7},
    "TCPA-05": {"POTENTIAL_EXCEPTION": 36, "NO_EXCEPTION": 1147, "INSUFFICIENT_DATA": 9, "REVIEW_REQUIRED": 8},
    "TCPA-07": {"POTENTIAL_EXCEPTION": 20, "NO_EXCEPTION": 1140, "INSUFFICIENT_DATA": 10, "REVIEW_REQUIRED": 30},
    "TCPA-09": {
        "POTENTIAL_EXCEPTION": 28,
        "NO_EXCEPTION": 1152,
        "INSUFFICIENT_DATA": 10,
        "REVIEW_REQUIRED": 6,
        "NOT_APPLICABLE": 4,
    },
    "TCPA-11": {
        "POTENTIAL_EXCEPTION": 28,
        "NO_EXCEPTION": 1136,
        "INSUFFICIENT_DATA": 26,
        "REVIEW_REQUIRED": 6,
        "NOT_APPLICABLE": 4,
    },
    "TCPA-13": {
        "POTENTIAL_EXCEPTION": 24,
        "NO_EXCEPTION": 1130,
        "INSUFFICIENT_DATA": 36,
        "REVIEW_REQUIRED": 6,
        "NOT_APPLICABLE": 4,
    },
    "TCPA-15": {"POTENTIAL_EXCEPTION": 55, "NO_EXCEPTION": 1125, "INSUFFICIENT_DATA": 10, "REVIEW_REQUIRED": 10},
    "TCPA-17": {"POTENTIAL_EXCEPTION": 65, "NO_EXCEPTION": 1120, "INSUFFICIENT_DATA": 7, "REVIEW_REQUIRED": 8},
    "TCPA-19": {"POTENTIAL_EXCEPTION": 35, "NO_EXCEPTION": 1140, "INSUFFICIENT_DATA": 25},
    "TCPA-21": {"POTENTIAL_EXCEPTION": 2, "NO_EXCEPTION": 3, "INSUFFICIENT_DATA": 1, "NOT_APPLICABLE": 1},
    "TCPA-23": {
        "POTENTIAL_EXCEPTION": 40,
        "NO_EXCEPTION": 1110,
        "INSUFFICIENT_DATA": 14,
        "REVIEW_REQUIRED": 20,
        "NOT_APPLICABLE": 16,
    },
    "TCPA-25": {
        "POTENTIAL_EXCEPTION": 2,
        "NO_EXCEPTION": 4,
        "INSUFFICIENT_DATA": 1,
        "REVIEW_REQUIRED": 2,
        "NOT_APPLICABLE": 1,
    },
    "TCPA-27": {"POTENTIAL_EXCEPTION": 40, "NO_EXCEPTION": 1140, "INSUFFICIENT_DATA": 10, "REVIEW_REQUIRED": 10},
}

PRIMARY_COUNTS = {
    "TCPA-03": 1000,
    "TCPA-05": 1200,
    "TCPA-07": 1200,
    "TCPA-09": 1200,
    "TCPA-11": 1200,
    "TCPA-13": 1200,
    "TCPA-15": 1240,
    "TCPA-17": 1200,
    "TCPA-19": 1200,
    "TCPA-21": 1200,
    "TCPA-23": 1200,
    "TCPA-25": 1200,
    "TCPA-27": 1200,
}

CSV_EXECUTE = tuple(test_id for test_id in ODD_ANALYTICAL if test_id not in {"TCPA-03", "TCPA-07"})


def load_downloads(test_id: str) -> list[tuple[str, list[dict]]]:
    loaded = []
    for _, filename, payload in sample_csv_downloads(test_id):
        _, rows = read_table(payload, filename)
        loaded.append((filename, rows))
    return loaded


def mapped(rows: list[dict], fields: list[tuple]) -> list[dict]:
    return prepare_procedure_rows(
        rows,
        {key: key for key, _, _ in fields if key in rows[0]},
        fields,
    )


def run_practice(test_id: str) -> dict:
    spec = PROCEDURE_SPECS[test_id]
    downloads = load_downloads(test_id)
    primary = mapped(downloads[0][1], spec["primary_fields"])
    supporting = None
    if spec.get("supporting_table"):
        supporting = mapped(downloads[1][1], spec["supporting_fields"])
    extra = {}
    extra_files = spec.get("extra_files") or []
    extra_downloads = downloads[2:] if spec.get("supporting_table") else downloads[1:]
    for file_spec, (_, rows) in zip(extra_files, extra_downloads):
        extra[file_spec["table"]] = mapped(rows, file_spec["fields"])
    return run_procedure_batch(
        test_id,
        primary,
        supporting_rows=supporting,
        supporting_complete=True,
        extra_tables=extra or None,
    )


def upload_slots(test_id: str) -> dict:
    spec = PROCEDURE_SPECS[test_id]
    downloads = sample_csv_downloads(test_id)
    slots = {
        "primary": {"name": downloads[0][1], "bytes": downloads[0][2]},
    }
    index = 1
    if spec.get("supporting_table"):
        slots["supporting"] = {"name": downloads[index][1], "bytes": downloads[index][2]}
        index += 1
    for file_spec in spec.get("extra_files") or []:
        slots[f"extra_{file_spec['table']}"] = {
            "name": downloads[index][1],
            "bytes": downloads[index][2],
        }
        index += 1
    return slots


class OddPracticePopulationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_dir = os.environ.get("REGAUDIT_DATA_DIR")
        os.environ["REGAUDIT_DATA_DIR"] = self._tmp.name

    def tearDown(self):
        if self._old_dir is None:
            os.environ.pop("REGAUDIT_DATA_DIR", None)
        else:
            os.environ["REGAUDIT_DATA_DIR"] = self._old_dir
        self._tmp.cleanup()

    def test_odd_practice_files_are_current_and_at_least_1000_rows(self):
        for test_id in ODD_ANALYTICAL:
            downloads = sample_csv_downloads(test_id)
            self.assertTrue(downloads, test_id)
            for _, filename, _ in downloads:
                self.assertTrue((EXAMPLES / filename).is_file(), filename)
                self.assertFalse(filename.startswith("archive/"))
            primary_name, primary_rows = load_downloads(test_id)[0]
            self.assertGreaterEqual(len(primary_rows), 1000, primary_name)
            self.assertEqual(len(primary_rows), PRIMARY_COUNTS[test_id], primary_name)
            self.assertEqual(len({row["id"] for row in primary_rows}), len(primary_rows), primary_name)

    def test_odd_practice_populations_produce_designed_findings(self):
        for test_id in ODD_ANALYTICAL:
            output = run_practice(test_id)
            self.assertEqual(output["report"]["summary"], EXPECTED[test_id], test_id)

    def test_execute_page_runs_each_odd_csv_practice_population(self):
        for test_id in CSV_EXECUTE:
            app = AppTest.from_file(APP, default_timeout=120)
            app.session_state["engagement_started"] = True
            app.session_state["engagement_saved"] = True
            app.session_state["engagement"] = {
                "name": "Odd practice",
                "organization": "Northbridge Consumer Bank",
                "reviewer": "Auditor 1",
                "start": date(2026, 10, 1),
                "end": date(2026, 10, 31),
            }
            app.session_state["selected_tests"] = [test_id]
            app.session_state["active_test"] = test_id
            app.session_state["nav"] = "Fieldwork"
            app.session_state["stage"] = "Execute Test"
            app.session_state["procedure_uploads"] = {test_id: upload_slots(test_id)}
            app.run()
            self.assertFalse(app.exception, test_id)
            run_buttons = [button for button in app.button if button.label.startswith(f"Run {test_id}")]
            self.assertEqual(len(run_buttons), 1, test_id)
            self.assertFalse(run_buttons[0].disabled, test_id)
            run_buttons[0].click().run()
            self.assertFalse(app.exception, test_id)
            run = app.session_state["runs"][test_id]
            self.assertEqual(run["report"]["summary"], EXPECTED[test_id], test_id)
            self.assertEqual(run["source"], upload_slots(test_id)["primary"]["name"], test_id)

    def test_purpose_review_groups_and_progress(self):
        key = "TCPA-03"
        app = AppTest.from_file(APP, default_timeout=60)
        state = app.session_state
        state["engagement_saved"] = True
        state["selected_tests"] = [key]
        state["active_test"] = key
        state["nav"] = "Fieldwork"
        state["stage"] = "Review"
        state["runs"] = {key: {**run_practice(key), "sample": True, "source": "practice"}}
        app.run()
        self.assertFalse(app.exception)
        def shown():
            return next(frame.value for frame in app.dataframe if "Item" in frame.value.columns)
        self.assertEqual(len(shown()), 56)
        self.assertIn("944", app.button(key="filter_TCPA-03_NO_EXCEPTION").label)
        for status, count in (("POTENTIAL_EXCEPTION", 38), ("INSUFFICIENT_DATA", 11), ("REVIEW_REQUIRED", 7)):
            app.button(key=f"filter_TCPA-03_{status}").click().run()
            self.assertEqual(len(shown()), count)
            self.assertEqual(shown()["Outcome"].nunique(), 1)
        for decision, expected in (("More evidence needed", 0), ("Explained / no finding", 1)):
            next(x for x in app.selectbox if x.label == "Your decision").set_value(decision)
            next(x for x in app.text_input if x.label == "Reviewer name").set_value("Demo reviewer")
            next(x for x in app.text_area if x.label == "Reason and supporting evidence").set_value("Reviewed practice record")
            next(b for b in app.button if b.label == "Save result review").click().run()
            self.assertFalse(app.exception)
            self.assertIn(f"{expected} of 56 items reviewed", app.get("progress")[0].proto.text)

    def test_slm_execute_pages_load_odd_practice_uploads(self):
        for test_id, expected_rows in (("TCPA-03", 1000), ("TCPA-07", 1200)):
            app = AppTest.from_file(APP, default_timeout=90)
            app.session_state["engagement_started"] = True
            app.session_state["engagement_saved"] = True
            app.session_state["engagement"] = {
                "name": "Odd practice",
                "organization": "Northbridge Consumer Bank",
                "reviewer": "Auditor 1",
                "start": date(2026, 10, 1),
                "end": date(2026, 10, 31),
            }
            app.session_state["selected_tests"] = [test_id]
            app.session_state["active_test"] = test_id
            app.session_state["nav"] = "Fieldwork"
            app.session_state["stage"] = "Execute Test"
            app.session_state["procedure_uploads"] = {test_id: upload_slots(test_id)}
            app.run()
            self.assertFalse(app.exception, test_id)
            captions = " ".join(item.value for item in app.caption)
            self.assertIn(f"{expected_rows:,} records", captions, test_id)


if __name__ == "__main__":
    unittest.main()
