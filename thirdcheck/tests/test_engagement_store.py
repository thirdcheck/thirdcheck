import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from thirdcheck.app.engagement_store import (
    EngagementStore,
    SaveConflict,
    data_directory,
)


class EngagementStoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = EngagementStore(self.directory.name)
        self.state = {
            "engagement": {"name": "Fictional audit", "organization": "Example Bank", "start": date(2026, 10, 1)},
            "engagement_saved": True, "selected_tests": ["TCPA-24"], "nav": "Fieldwork", "stage": "Review",
            "custom_tests": {"AUDIT-001": {"title": "Custom procedure"}},
            "library": {"file-key": {"name": "../unsafe-name.csv", "bytes": b"a,b\n1,2\n"}},
            "conclusions": {"TCPA-24": {"note": "Training evidence missing"}},
            "widget_that_must_not_be_saved": "temporary", "planning_view": "plan",
        }

    def test_reopen_store_preserves_dates_bytes_reviews_and_navigation(self):
        result = self.store.save(self.state, {"pack": "v1"})
        loaded = EngagementStore(self.directory.name).load(result["id"])
        self.assertEqual(loaded["state"]["engagement"]["start"], date(2026, 10, 1))
        self.assertEqual(loaded["state"]["library"]["file-key"]["bytes"], b"a,b\n1,2\n")
        self.assertEqual(loaded["state"]["stage"], "Review")
        self.assertEqual(loaded["state"]["conclusions"], self.state["conclusions"])
        self.assertNotIn("widget_that_must_not_be_saved", loaded["state"])
        self.assertEqual(len(list((Path(self.directory.name) / "evidence" / result["id"]).iterdir())), 1)

    def test_stale_browser_cannot_overwrite_newer_work(self):
        saved = self.store.save(self.state, {})
        self.store.save({**self.state, "test_notes": {"TCPA-24": "new note"}}, {}, saved["id"], saved["revision"])
        with self.assertRaises(SaveConflict):
            self.store.save(self.state, {}, saved["id"], saved["revision"])
        self.assertEqual(self.store.load(saved["id"])["state"]["test_notes"]["TCPA-24"], "new note")

    def test_evidence_tampering_is_detected(self):
        saved = self.store.save(self.state, {})
        artifact = next((Path(self.directory.name) / "evidence" / saved["id"]).iterdir())
        artifact.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.store.load(saved["id"])

    def test_engagements_with_same_name_are_isolated(self):
        a = self.store.save(self.state, {})
        b = self.store.save({**self.state, "selected_tests": ["TCPA-05"]}, {})
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(len(self.store.list()), 2)
        self.assertEqual(self.store.load(a["id"])["state"]["selected_tests"], ["TCPA-24"])

    def test_removed_upload_is_deleted_from_saved_engagement(self):
        saved = self.store.save(self.state, {})
        folder = Path(self.directory.name) / "evidence" / saved["id"]
        self.assertEqual(len(list(folder.iterdir())), 1)
        updated = {**self.state, "library": {}}
        self.store.save(updated, {}, saved["id"], saved["revision"])
        self.assertEqual(self.store.load(saved["id"])["state"]["library"], {})
        self.assertEqual(list(folder.iterdir()), [])

    def test_delete_engagement_removes_record_and_files(self):
        saved = self.store.save(self.state, {})
        folder = Path(self.directory.name) / "evidence" / saved["id"]
        self.store.delete(saved["id"], saved["revision"])
        self.assertEqual(self.store.list(), [])
        self.assertFalse(folder.exists())

    def test_engagement_saved_before_the_rename_still_opens(self):
        state = {**self.state, "engagement": {"name": "Older audit", "start": date(2026, 10, 1)}}
        saved = self.store.save(state, {})
        with sqlite3.connect(self.store.db) as connection:
            payload = connection.execute("SELECT payload FROM engagements").fetchone()[0]
            self.assertIn("__thirdcheck_type__", payload)
            connection.execute("UPDATE engagements SET payload=?",
                               (payload.replace("__thirdcheck_type__", "__regaudit_type__"),))
        connection.close()
        opened = self.store.load(saved["id"])["state"]
        self.assertEqual(opened["engagement"]["start"], date(2026, 10, 1))

    def test_data_directory_finds_work_saved_before_the_rename(self):
        root = Path(self.directory.name) / "repo" / "thirdcheck"
        root.mkdir(parents=True)
        (root / "pyproject.toml").touch()
        old = root.parent / "tcpa-audit" / "audit-data"
        self.assertEqual(data_directory(root, {}), root / "audit-data")
        EngagementStore(old)
        self.assertEqual(data_directory(root, {}), old)
        EngagementStore(root / "audit-data")
        self.assertEqual(data_directory(root, {}), root / "audit-data")
        self.assertEqual(data_directory(root, {"REGAUDIT_DATA_DIR": "/old"}), Path("/old"))
        self.assertEqual(data_directory(root, {"REGAUDIT_DATA_DIR": "/old", "THIRDCHECK_DATA_DIR": "/new"}), Path("/new"))



if __name__ == "__main__":
    unittest.main()
