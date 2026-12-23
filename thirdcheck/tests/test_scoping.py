"""Tests for TCPA-01 guided scoping, scope inheritance safeguards, and planning lifecycle."""

import os
import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from thirdcheck.app.procedure_runner import run_procedure_batch
from thirdcheck.app.scoping import (
    default_scope_assessment,
    demo_scope_answers,
    recommend_tests,
    scope_decision_for,
    validate_scope_answers,
)

APP = str(Path(__file__).resolve().parents[1] / "thirdcheck/app/streamlit_app.py")


class ScopingTests(unittest.TestCase):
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

    def test_filtered_bulk_selection_and_scope_reset(self):
        app = AppTest.from_file(APP, default_timeout=60)
        app.session_state["engagement_saved"] = True
        app.session_state["planning_view"] = "scope"
        app.run()
        app.button(key="tcpa01_load_demo").click().run()
        self.assertEqual(app.session_state["planning_view"], "scope")
        next(b for b in app.button if b.label == "Review existing recommendations →").click().run()
        before = set(app.session_state["selected_tests"])
        app.selectbox(key="scope_status_filter").set_value("Exclude").run()
        self.assertEqual([c.key for c in app.checkbox if c.label == "Include"], ["include_TCPA-23"])
        app.button(key="bulk_True").click().run()
        self.assertEqual(set(app.session_state["selected_tests"]), before | {"TCPA-23"})
        app.selectbox(key="scope_status_filter").set_value("All").run()
        app.text_input(key="catalog_search").set_value("TCPA-23").run()
        app.button(key="bulk_False").click().run()
        self.assertFalse(app.checkbox(key="include_TCPA-23").value)
        self.assertEqual(set(app.session_state["selected_tests"]), before)
        app.button(key="tcpa01_confirm_btn").click().run()
        app.button(key="plan_open_tcpa01").click().run()
        self.assertTrue(app.multiselect[0].value)
        app.button(key="clear_scope").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(all(not field.value for field in app.multiselect))
        self.assertTrue(all(not field.value for field in app.main.text_input))
        scope = app.session_state["scope_assessment"]
        self.assertFalse(scope["approved"])
        self.assertFalse(scope["recommendations"])
        self.assertEqual(len(scope["history"]), 1)
        self.assertEqual(set(app.session_state["selected_tests"]), before)
        app.multiselect[0].set_value(["Credit Cards"])
        app.button(key="clear_scope").click().run()
        self.assertFalse(app.multiselect[0].value)

    def test_default_questionnaire_starts_blank_and_blocks_empty_submission(self):
        blank = default_scope_assessment()["answers"]
        self.assertEqual(blank["business_units"], [])
        self.assertEqual(blank["channels"], [])
        self.assertEqual(blank["purposes"], [])
        self.assertEqual(blank["technologies"], [])
        missing = validate_scope_answers(blank)
        self.assertEqual(len(missing), 4)

    def test_demo_answers_produce_expected_counts_and_recommendations(self):
        answers = demo_scope_answers()
        self.assertEqual(validate_scope_answers(answers), [])
        recs = recommend_tests(answers)
        self.assertEqual(recs["TCPA-02"]["status"], "Include")
        self.assertEqual(recs["TCPA-04"]["status"], "Include")
        self.assertEqual(recs["TCPA-10"]["status"], "Include")
        self.assertEqual(recs["TCPA-17"]["status"], "Include")
        self.assertEqual(recs["TCPA-23"]["status"], "Exclude")
        self.assertEqual(recs["TCPA-25"]["status"], "Include")
        inc = sum(1 for r in recs.values() if r["status"] == "Include")
        rev = sum(1 for r in recs.values() if r["status"] == "Review needed")
        exc = sum(1 for r in recs.values() if r["status"] == "Exclude")
        self.assertEqual((inc, rev, exc), (28, 0, 1))

    def test_scope_inheritance_preserves_explicit_row_level_no_and_unknown(self):
        rows = [
            {
                "id": "C001", "caller_id": "BANK-A", "recipient_id": "R1",
                "channel": "voice", "purpose": "marketing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "recipient_timezone": "America/New_York",
                "timezone_evidence_ref": "tz://1", "evidence_ref": "call://1",
                "TCPA-13_decision": "yes", "TCPA-13_evidence_ref": "scope://row-1",
            },
            {
                "id": "C002", "caller_id": "BANK-A", "recipient_id": "R2",
                "channel": "voice", "purpose": "marketing",
                "occurred_at": "2026-10-15T06:00:00Z",  # 2am NY -> would be potential exception if overwritten
                "recipient_timezone": "America/New_York",
                "timezone_evidence_ref": "tz://2", "evidence_ref": "call://2",
                "TCPA-13_decision": "no", "TCPA-13_evidence_ref": "scope://row-2",
            },
            {
                "id": "C003", "caller_id": "BANK-A", "recipient_id": "R3",
                "channel": "voice", "purpose": "marketing",
                "occurred_at": "2026-10-15T06:00:00Z",
                "recipient_timezone": "America/New_York",
                "timezone_evidence_ref": "tz://3", "evidence_ref": "call://3",
                "TCPA-13_decision": "unknown", "TCPA-13_evidence_ref": "",
            },
            {
                "id": "C004", "caller_id": "BANK-A", "recipient_id": "R4",
                "channel": "voice", "purpose": "marketing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "recipient_timezone": "America/New_York",
                "timezone_evidence_ref": "tz://4", "evidence_ref": "call://4",
                "TCPA-13_decision": "", "TCPA-13_evidence_ref": "",
            },
        ]
        output = run_procedure_batch(
            "TCPA-13", rows, apply_scope_to_all=True, scope_ref="scope://tcpa-01/v1"
        )
        by_id = {r["contact_id"]: r["status"] for r in output["report"]["results"]}
        self.assertEqual(by_id["C001"], "NO_EXCEPTION")
        self.assertEqual(by_id["C002"], "NOT_APPLICABLE")
        self.assertEqual(by_id["C003"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["C004"], "NO_EXCEPTION")

    def test_confirm_without_legal_memo_records_scope_approved_and_reverts_cleanly(self):
        app = AppTest.from_file(APP, default_timeout=90)
        app.session_state["engagement_started"] = True
        app.session_state["engagement_saved"] = True
        app.session_state["engagement"] = {
            "name": "Bank TCPA Review", "organization": "Bank A", "reviewer": "Auditor 1",
            "start": __import__("datetime").date(2026, 10, 1),
            "end": __import__("datetime").date(2026, 10, 31),
        }
        app.session_state["nav"] = "Audit Planning"
        app.session_state["planning_view"] = "scope"
        app.run()
        self.assertFalse(app.exception)

        # Load demo, clear supporting doc to prove it is optional, and confirm scope
        app.button(key="tcpa01_load_demo").click().run()
        self.assertEqual(app.session_state["planning_view"], "scope")
        next(b for b in app.button if b.label == "Review existing recommendations →").click().run()
        app.session_state["scope_assessment"]["answers"]["supporting_doc"] = ""
        app.button(key="tcpa01_confirm_btn").click().run()
        self.assertFalse(app.exception)
        scope = app.session_state["scope_assessment"]
        self.assertTrue(scope["approved"])
        self.assertEqual(scope["scope_ref"], "scope://tcpa-01/v1")
        self.assertEqual(app.session_state["conclusions"]["TCPA-01"]["disposition"], "Scope approved")
        self.assertTrue(scope_decision_for(scope, "TCPA-13")["can_inherit"])

        # Navigation alone must not create another scope approval.
        app.session_state["planning_view"] = "tests"
        app.run()
        self.assertFalse(any(b.key == "tcpa01_draft_btn" for b in app.button))
        self.assertEqual(app.button(key="tcpa01_confirm_btn").label, "Update Audit Plan →")
        app.button(key="tcpa01_confirm_btn").click().run()
        self.assertEqual(app.session_state["scope_assessment"]["version"], 1)
        self.assertEqual(app.session_state["planning_view"], "plan")

    def test_changing_organization_invalidates_prior_scope_approval(self):
        app = AppTest.from_file(APP, default_timeout=90)
        app.session_state["engagement_started"] = True
        app.session_state["engagement_saved"] = True
        app.session_state["engagement"] = {
            "name": "Bank TCPA Review", "organization": "Bank A", "reviewer": "Auditor 1",
            "start": __import__("datetime").date(2026, 10, 1),
            "end": __import__("datetime").date(2026, 10, 31),
        }
        app.session_state["scope_assessment"] = {
            **default_scope_assessment(),
            "answers": demo_scope_answers(),
            "recommendations": recommend_tests(demo_scope_answers()),
            "approved": True,
            "version": 1,
            "scope_ref": "scope://tcpa-01/v1",
            "confirmed_by": "Auditor 1",
        }
        app.session_state["conclusions"] = {"TCPA-01": {"disposition": "Scope approved"}}
        app.session_state["nav"] = "Audit Planning"
        app.session_state["planning_view"] = "engagement"
        app.session_state["engagement_step"] = 3
        app.session_state["engagement_draft"] = {
            **app.session_state["engagement"],
            "organization": "Bank B",
        }
        app.run()
        next(b for b in app.button if b.label == "Save engagement & determine scope →").click().run()
        self.assertFalse(app.session_state["scope_assessment"]["approved"])
        self.assertNotIn("TCPA-01", app.session_state["conclusions"])
        self.assertEqual(len(app.session_state["scope_assessment"]["history"]), 1)

    def test_manual_test_override_survives_confirm_scope_with_reason(self):
        app = AppTest.from_file(APP, default_timeout=90)
        app.session_state["engagement_started"] = True
        app.session_state["engagement_saved"] = True
        app.session_state["engagement"] = {
            "name": "Bank TCPA Review", "organization": "Bank A", "reviewer": "Auditor 1",
            "start": __import__("datetime").date(2026, 10, 1),
            "end": __import__("datetime").date(2026, 10, 31),
        }
        app.session_state["nav"] = "Audit Planning"
        app.session_state["planning_view"] = "scope"
        app.run()
        self.assertFalse(app.exception)

        # Load demo (Voice + SMS -> TCPA-23 Fax recommended Exclude)
        app.button(key="tcpa01_load_demo").click().run()
        self.assertEqual(app.session_state["planning_view"], "scope")
        next(b for b in app.button if b.label == "Review existing recommendations →").click().run()
        self.assertEqual(app.session_state["scope_assessment"]["recommendations"]["TCPA-23"]["status"], "Exclude")

        # Manually include TCPA-23 from the procedure library and record an optional override reason
        app.checkbox(key="include_TCPA-23").check().run()
        self.assertIn("TCPA-23", app.session_state["selected_tests"])
        app.text_input(key="override_reason_TCPA-23").set_value("Verify legacy fax vendor offboarding").run()

        # Confirm scope & create audit plan -> TCPA-23 must remain in the final audit plan
        app.button(key="tcpa01_confirm_btn").click().run()
        self.assertFalse(app.exception)
        self.assertIn("TCPA-23", app.session_state["selected_tests"])
        self.assertEqual(app.session_state["scope_assessment"]["recommendations"]["TCPA-23"]["status"], "Include")
        self.assertIn(
            "Verify legacy fax vendor offboarding",
            app.session_state["scope_assessment"]["recommendations"]["TCPA-23"]["reason"],
        )

    def test_modifying_test_selection_after_confirm_requires_reconfirmation_and_bumps_version(self):
        app = AppTest.from_file(APP, default_timeout=90)
        app.session_state["engagement_started"] = True
        app.session_state["engagement_saved"] = True
        app.session_state["engagement"] = {
            "name": "Bank TCPA Review", "organization": "Bank A", "reviewer": "Auditor 1",
            "start": __import__("datetime").date(2026, 10, 1),
            "end": __import__("datetime").date(2026, 10, 31),
        }
        app.session_state["nav"] = "Audit Planning"
        app.session_state["planning_view"] = "scope"
        app.run()

        app.button(key="tcpa01_load_demo").click().run()
        self.assertEqual(app.session_state["planning_view"], "scope")
        next(b for b in app.button if b.label == "Review existing recommendations →").click().run()
        app.button(key="tcpa01_confirm_btn").click().run()
        self.assertTrue(app.session_state["scope_assessment"]["approved"])
        self.assertEqual(app.session_state["scope_assessment"]["version"], 1)
        self.assertEqual(app.session_state["scope_assessment"]["scope_ref"], "scope://tcpa-01/v1")

        # Include previously excluded TCPA-23
        app.session_state["planning_view"] = "tests"
        app.run()
        app.checkbox(key="include_TCPA-23").check().run()
        scope = app.session_state["scope_assessment"]
        self.assertFalse(scope["approved"])
        self.assertFalse(scope_decision_for(scope, "TCPA-23")["can_inherit"])
        self.assertNotIn("TCPA-01", app.session_state["conclusions"])
        self.assertEqual(len(scope["history"]), 1)

        # Reconfirm -> generates v2 with TCPA-23 preserved
        app.button(key="tcpa01_confirm_btn").click().run()
        scope = app.session_state["scope_assessment"]
        self.assertTrue(scope["approved"])
        self.assertEqual(scope["version"], 2)
        self.assertEqual(scope["scope_ref"], "scope://tcpa-01/v2")
        self.assertIn("TCPA-23", app.session_state["selected_tests"])
        self.assertTrue(scope_decision_for(scope, "TCPA-23")["can_inherit"])


if __name__ == "__main__":
    unittest.main()
