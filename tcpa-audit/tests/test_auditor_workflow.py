"""Workflow checks for the local auditor-first interface."""

import io
import json
import unittest
import zipfile
import tempfile
import os
from unittest.mock import patch
from pathlib import Path

from streamlit.testing.v1 import AppTest

from procedure_runner import PROCEDURE_SPECS, SINGLE_SAMPLES, run_procedure_single
from regaudit import load_catalog
from workflow_state import evidence_roles, invalidate_test, engagement_zip, state_label

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"REGAUDIT_DATA_DIR": self.data_dir.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.data_dir.cleanup)

    def fresh(self):
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=15).run()
        self.click(app, "＋ Start a new engagement")
        return app

    def start(self):
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=15)
        app.session_state["engagement_saved"] = True
        app.session_state["planning_view"] = "plan"
        app.session_state["selected_tests"] = ["TCPA-24", "TCPA-05", "TCPA-07", "TCPA-09", "TCPA-13"]
        return app.run()

    def assert_clean(self, app):
        self.assertEqual([e.message for e in app.exception], [])

    def click(self, app, label):
        next(button for button in app.button if button.label == label).click().run()
        self.assert_clean(app)

    def test_uploaded_examples_to_review_keep_prior_tests(self):
        app = self.start()
        for test_id in ("TCPA-09", "TCPA-13"):
            app.radio(key="nav").set_value("Audit Planning").run()
            app.button(key=f"open_{test_id}").click().run()
            self.click(app, "Continue to Execute Test →")
            number = test_id.split("-")[1]
            for role in evidence_roles(PROCEDURE_SPECS[test_id]):
                name = ("tcpa-13-upload-practice-1000.csv" if test_id == "TCPA-13"
                        else f"tcpa-{number}-large-{role['table'].replace('_', '-')}.csv")
                key = f"{test_id}-{role['table']}"
                app.session_state["library"][key] = {"name": name, "bytes": (ROOT / "examples" / "archive" / name).read_bytes(), "source": "uploaded"}
            app.run()
            for i, role in enumerate(evidence_roles(PROCEDURE_SPECS[test_id])):
                app.selectbox(key=f"role_{test_id}_{i}").set_value(f"{test_id}-{role['table']}").run()
            app.checkbox(key=f"complete_{test_id}").check()
            app.text_input(key=f"recon_{test_id}").set_value("Fictional upload trial")
            app.run()
            self.click(app, "Save evidence for this test")
            self.assertEqual(app.session_state["stage"], "Execute Test")
            self.click(app, "Run analytical check")
            self.assertEqual(app.session_state["stage"], "Review")
            self.assertFalse(app.session_state["runs"][test_id]["sample"])
            self.assert_clean(app)
        self.assertEqual(set(app.session_state["runs"]), {"TCPA-09", "TCPA-13"})
        app.radio(key="nav").set_value("Reporting").run()
        self.assert_clean(app)
        self.assertEqual(app.title[0].value, "Reporting")

    def test_manual_test_cannot_claim_automated_assessment(self):
        app = self.start()
        app.button(key="open_TCPA-24").click().run()
        self.click(app, "Continue to Execute Test →")
        self.assertTrue(any("not implemented" in x.value for x in app.info))
        app.text_area[0].set_value("Policy v1 section 2; training roster missing.")
        self.click(app, "Save evidence references")
        self.assertEqual(app.session_state["stage"], "Execute Test")
        self.click(app, "Record your review →")
        self.click(app, "Save procedure review")
        self.assertNotIn("TCPA-24", app.session_state["conclusions"])
        app.text_input[0].set_value("Auditor A")
        app.text_area[0].set_value("Policy reviewed. Obtain training roster before concluding.")
        self.click(app, "Save procedure review")
        self.assertIn("TCPA-24", app.session_state["conclusions"])
        self.assertNotIn("TCPA-24", app.session_state["runs"])

    def test_saved_evidence_is_reusable_but_not_automatically_complete(self):
        app = self.start()
        app.session_state["library"] = {
            "primary": {"name": "contacts.csv", "bytes": (ROOT / "examples/tcpa-09-communications.csv").read_bytes()},
            "support": {"name": "suppression.csv", "bytes": (ROOT / "examples/tcpa-09-suppressions.csv").read_bytes()},
        }
        app.button(key="open_TCPA-09").click().run()
        self.click(app, "Continue to Execute Test →")
        app.selectbox(key="role_TCPA-09_0").set_value("primary").run()
        app.selectbox(key="role_TCPA-09_1").set_value("support").run()
        self.assert_clean(app)
        save = next(b for b in app.button if b.label == "Save evidence for this test")
        self.assertTrue(save.disabled)
        app.checkbox(key="complete_TCPA-09").check()
        app.text_input(key="recon_TCPA-09").set_value("WP-01")
        app.run()
        self.click(app, "Save evidence for this test")
        self.click(app, "Run analytical check")
        self.assertFalse(app.session_state["runs"]["TCPA-09"]["sample"])
        self.assertEqual(len(app.session_state["library"]), 2)
        app.button(key="step_Execute Test").click().run()
        app.button(key="remove_primary").click().run()
        self.assert_clean(app)
        self.assertNotIn("primary", app.session_state["library"])
        self.assertNotIn("TCPA-09", app.session_state["runs"])
        self.assertNotIn("TCPA-09", app.session_state["prepared"])
        self.assertEqual(len(app.session_state["archived_work"]), 0)

    def test_invalidation_is_scoped_and_does_not_delete_files(self):
        state = {"runs": {"A": 1, "B": 2}, "conclusions": {"A": 1},
                 "result_reviews": {"A": 1}, "library": {"file": 1}}
        invalidate_test("A", state)
        self.assertEqual(state["runs"], {"B": 2})
        self.assertEqual(state["library"], {"file": 1})
        self.assertEqual(state_label("A", state["runs"], {}, state["conclusions"]), "Not started")

    def test_export_includes_all_runs_and_manual_evidence(self):
        tests = {t["id"]: t for t in load_catalog()["tests"]}
        run = run_procedure_single("TCPA-09", SINGLE_SAMPLES["TCPA-09"][0])
        run.update(sample=True, source="Fictional example")
        conclusion = {"TCPA-24": {"evidence": "Policy section 2", "note": "Training unverified"}}
        payload = engagement_zip({"name": "Example audit", "reviewer": "A"},
                                 ["TCPA-09", "TCPA-24"], tests,
                                 {"TCPA-09": run}, conclusion, {}, {})
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            self.assertIn("tests/TCPA-09-workpapers.zip", archive.namelist())
            self.assertEqual(json.loads(archive.read("review-notes.json"))["TCPA-24"]["evidence"], "Policy section 2")
            self.assertTrue(json.loads(archive.read("tests/TCPA-09-run-context.json"))["sample"])

    def test_every_automated_procedure_has_evidence_roles(self):
        for key, spec in PROCEDURE_SPECS.items():
            if spec.get("runner") != "manual":
                roles = evidence_roles(spec)
                self.assertTrue(roles[0]["primary"], key)
                self.assertTrue(roles[0]["fields"], key)

    def test_one_file_test_assigns_recent_upload_without_second_box(self):
        app = self.start()
        data = (ROOT / "examples/tcpa-13-upload-practice-1000.csv").read_bytes()
        app.session_state["library"] = {"uploaded": {"name": "tcpa-13-upload-practice-1000.csv", "bytes": data}}
        app.session_state["_recent_upload_TCPA-13"] = "uploaded"
        app.button(key="open_TCPA-13").click().run()
        self.click(app, "Continue to Execute Test →")
        self.assert_clean(app)
        self.assertFalse(any("Choose a file for" in x.label for x in app.selectbox))
        self.assertTrue(any("Using tcpa-13-upload-practice-1000.csv" in x.value for x in app.success))

    def test_packaged_practice_file_runs_without_bank_population_assertion(self):
        app = self.start()
        name = "tcpa-13-upload-practice-1000.csv"
        app.session_state["library"] = {"practice": {"name": name,
            "bytes": (ROOT / "examples" / "archive" / name).read_bytes(), "source": "uploaded", "fictional": True}}
        app.session_state["_recent_upload_TCPA-13"] = "practice"
        app.button(key="open_TCPA-13").click().run()
        self.click(app, "Continue to Execute Test →")
        self.assert_clean(app)
        self.assertFalse(any(c.key == "complete_TCPA-13" for c in app.checkbox))
        self.click(app, "Save evidence for this test")
        self.click(app, "Run analytical check")
        self.assertTrue(app.session_state["runs"]["TCPA-13"]["sample"])
        self.assertTrue(any(x.value == "What this check did" for x in app.subheader))
        self.assertTrue(any("8:00 a.m." in x.value for x in app.warning))
        self.assertTrue(any(x.value == "Results by outcome" for x in app.subheader))
        self.assertFalse(any("Evidence gaps / judgment" in x.label for x in app.metric))

    def test_delete_engagement_requires_confirmation(self):
        app = self.start()
        engagement_id = app.session_state["engagement_id"]
        self.click(app, "Saved engagements")
        self.click(app, "Delete…")
        self.assertTrue(any(b.label == "Delete engagement" for b in app.button))
        self.assertTrue(any(b.key == f"resume_{engagement_id}" for b in app.button))
        self.click(app, "Delete engagement")
        self.assertFalse(any(b.key == f"resume_{engagement_id}" for b in app.button))

    def test_custom_test_can_be_added_and_opened_without_an_executor(self):
        app = self.start()
        self.click(app, "Select & Edit Tests")
        self.click(app, "＋ Add a custom test")
        next(x for x in app.text_input if x.label == "New test title").set_value("Review vendor escalation")
        next(x for x in app.text_area if x.label == "New test objective").set_value("Check documented escalation responsibility.")
        next(x for x in app.text_area if x.label == "New test steps · one per line").set_value("Read the procedure.\nIdentify the escalation owner.")
        self.click(app, "Add test to audit plan")
        self.assertIn("AUDIT-001", app.session_state["selected_tests"])
        self.click(app, "Confirm & Create Audit Plan →")
        app.button(key="open_AUDIT-001").click().run()
        self.assert_clean(app)
        self.assertEqual(app.title[0].value, "Review vendor escalation")
        self.click(app, "Continue to Execute Test →")
        self.assertTrue(any("not implemented" in x.value for x in app.info))

    def test_edit_versions_the_procedure_and_archives_old_results(self):
        app = self.start()
        output = run_procedure_single("TCPA-09", SINGLE_SAMPLES["TCPA-09"][0])
        app.session_state["runs"] = {"TCPA-09": {**output, "sample": True}}
        app.button(key="plan_edit_TCPA-09").click().run()
        next(x for x in app.text_area if x.label == "Test steps · one per line").set_value("Review suppression intervals.\nInterview the process owner.")
        next(x for x in app.text_input if x.label == "Reason for the change").set_value("Include an interview in the engagement scope.")
        self.click(app, "Save procedure changes")
        self.assertEqual(app.session_state["test_versions"]["TCPA-09"], 2)
        self.assertNotIn("TCPA-09", app.session_state["runs"])
        self.assertEqual(len(app.session_state["archived_work"]), 1)
        self.click(app, "Confirm & Create Audit Plan →")
        app.button(key="open_TCPA-09").click().run()
        self.assert_clean(app)
        self.assertTrue(any("Interview the process owner." in x.value for x in app.markdown))
        self.assertTrue(any("original pack rules" in x.value for x in app.info))

    def test_guided_setup_validates_and_then_shows_all_suggested_tests(self):
        app = self.fresh()
        self.assertTrue(any(b.label == "Continue to audit period →" for b in app.button))
        self.click(app, "Continue to audit period →")
        self.assertTrue(app.error)
        next(t for t in app.text_input if t.label == "Audit name").set_value("Retail Banking TCPA Review")
        next(t for t in app.text_input if t.label == "Organization / business unit").set_value("Fictional Bank")
        self.click(app, "Continue to audit period →")
        self.assertEqual(app.session_state["engagement_step"], 2)
        self.click(app, "Continue to audit owner →")
        self.click(app, "Save engagement & determine scope →")
        self.assertTrue(app.error)
        next(t for t in app.text_input if t.label == "Lead auditor / reviewer").set_value("Reviewer A")
        self.click(app, "Save engagement & determine scope →")
        self.assertTrue(app.session_state["engagement_saved"])
        self.assertEqual(app.session_state["planning_view"], "scope")
        self.assertFalse(any(c.label == "Include" for c in app.checkbox))
        self.click(app, "Select & Edit Tests")
        self.assertEqual(len([c for c in app.checkbox if c.label == "Include"]), 28)
        self.assertEqual(app.session_state["selected_tests"], [])
        app.checkbox(key="include_TCPA-09").check().run()
        self.assertEqual(app.session_state["selected_tests"], ["TCPA-09"])
        self.click(app, "Confirm & Create Audit Plan →")
        self.assertTrue(any(b.key == "open_TCPA-09" for b in app.button))

    def test_full_year_planning_preserves_dates_outside_rule_coverage(self):
        from datetime import date
        app = self.fresh()
        next(t for t in app.text_input if t.label == "Organization / business unit").set_value("Example Bank")
        self.click(app, "Continue to audit period →")
        app.date_input[0].set_value(date(2026, 1, 1))
        app.date_input[1].set_value(date(2026, 12, 31))
        self.click(app, "Continue to audit owner →")
        self.assertEqual(app.session_state["engagement_step"], 3)
        next(t for t in app.text_input if t.label == "Lead auditor / reviewer").set_value("Reviewer")
        self.click(app, "Save engagement & determine scope →")
        self.assertEqual(app.session_state["engagement"]["start"], date(2026, 1, 1))
        self.assertEqual(app.session_state["engagement"]["end"], date(2026, 12, 31))
        self.assertTrue(any("Review activity outside" in item.value for item in app.info))

    def test_back_navigation_preserves_engagement_draft_and_bad_dates_block(self):
        from datetime import date
        app = self.fresh()
        next(t for t in app.text_input if t.label == "Organization / business unit").set_value("Fictional Unit")
        self.click(app, "Continue to audit period →")
        app.date_input[1].set_value(date(2026, 9, 30))
        self.click(app, "Continue to audit owner →")
        self.assertEqual(app.session_state["engagement_step"], 2)
        self.assertTrue(app.error)
        self.click(app, "← Back to audit details")
        self.assertEqual(next(t for t in app.text_input if t.label == "Organization / business unit").value, "Fictional Unit")

    def test_catalog_filters_and_progress_survive_editing_engagement(self):
        app = self.start()
        app.session_state["conclusions"] = {"TCPA-24": {"note": "Evidence review recorded"}}
        self.click(app, "Select & Edit Tests")
        app.text_input(key="catalog_search").set_value("revocation intake").run()
        self.assertEqual(len([c for c in app.checkbox if c.label == "Include"]), 1)
        self.click(app, "Confirm & Create Audit Plan →")
        self.assertEqual(app.metric[2].value, "1")
        self.click(app, "Edit details")
        self.assertEqual(app.session_state["planning_view"], "engagement")
        self.assertIn("TCPA-24", app.session_state["conclusions"])
        self.click(app, "Continue to Determine Audit Scope →")
        self.assertIn("TCPA-24", app.session_state["conclusions"])

    def test_fresh_browser_can_resume_uploaded_evidence_and_last_test(self):
        app = self.start()
        app.session_state["library"] = {"evidence": {"name": "example.csv", "bytes": b"id\n1\n"}}
        app.button(key="open_TCPA-09").click().run()
        self.click(app, "Continue to Execute Test →")
        for role in evidence_roles(PROCEDURE_SPECS["TCPA-09"]):
            name = f"tcpa-09-large-{role['table'].replace('_', '-')}.csv"
            app.session_state["library"][role["table"]] = {"name": name, "bytes": (ROOT / "examples" / "archive" / name).read_bytes(), "source": "uploaded"}
        app.run()
        for i, role in enumerate(evidence_roles(PROCEDURE_SPECS["TCPA-09"])):
            app.selectbox(key=f"role_TCPA-09_{i}").set_value(role["table"]).run()
        app.checkbox(key="complete_TCPA-09").check()
        app.text_input(key="recon_TCPA-09").set_value("Fictional upload trial")
        app.run()
        self.click(app, "Save evidence for this test")
        self.click(app, "Run analytical check")
        engagement_id = app.session_state["engagement_id"]
        fresh = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=15).run()
        self.assertEqual(fresh.title[0].value, "Pick up where you left off.")
        fresh.button(key=f"resume_{engagement_id}").click().run()
        self.assert_clean(fresh)
        self.assertEqual(fresh.session_state["nav"], "Fieldwork")
        self.assertEqual(fresh.session_state["stage"], "Review")
        self.assertEqual(fresh.session_state["active_test"], "TCPA-09")
        self.assertEqual(fresh.session_state["library"]["evidence"]["bytes"], b"id\n1\n")
        self.assertIn("TCPA-09", fresh.session_state["runs"])
        self.assertEqual(fresh.session_state["engagement"]["start"].isoformat(), "2026-10-01")

    def test_custom_test_button_only_appears_during_test_selection(self):
        app = self.start()
        self.assertFalse(any(b.label == "＋ Add a custom test" for b in app.button))
        self.click(app, "Select & Edit Tests")
        self.assertTrue(any(b.label == "＋ Add a custom test" for b in app.button))
        self.click(app, "Confirm & Create Audit Plan →")
        self.assertFalse(any(b.label == "＋ Add a custom test" for b in app.button))


if __name__ == "__main__":
    unittest.main()
