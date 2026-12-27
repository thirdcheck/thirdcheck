"""Workflow checks for the local auditor-first interface."""

import io
import json
import os
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from tests.ui_support import attach, click, confirm, execute
from thirdcheck import load_catalog
from thirdcheck.app.procedure_runner import (
    PROCEDURE_SPECS,
    SINGLE_SAMPLES,
    run_procedure_single,
)
from thirdcheck.app.workflow_state import (
    engagement_zip,
    evidence_roles,
    invalidate_test,
    state_label,
)

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"THIRDCHECK_DATA_DIR": self.data_dir.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.data_dir.cleanup)

    def fresh(self):
        app = AppTest.from_file(str(ROOT / "thirdcheck/app/streamlit_app.py"), default_timeout=15).run()
        self.click(app, "＋ Start a new engagement")
        return app

    def start(self):
        app = AppTest.from_file(str(ROOT / "thirdcheck/app/streamlit_app.py"), default_timeout=15)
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
        for key in ("TCPA-09", "TCPA-13"):
            app.radio(key="nav").set_value("Audit Planning").run()
            execute(app, key)
            attach(app, key)
            click(app, "proc_run_btn_" + key)
            self.assertEqual(app.session_state["stage"], "Review")
            self.assertTrue(app.session_state["runs"][key]["sample"])
        self.assertEqual(set(app.session_state["runs"]), {"TCPA-09", "TCPA-13"})
        app.radio(key="nav").set_value("Reporting").run()
        self.assert_clean(app)
        self.assertEqual(app.title[0].value, "Reporting")
        self.assertEqual(sum(app.dataframe[0].value["Analytics"] == "Practice run"), 2)

    def test_execute_scroll_hint_resets_on_entry_from_overview_and_review(self):
        app = self.start()
        key = "TCPA-13"

        def check_hint(reset):
            hint = next(el.proto.body for el in app.get("html")
                        if 'id="jump-execute"' in el.proto.body)
            self.assertIn('id="end-execute"', hint)
            self.assertIn(f'else if ({str(reset).lower()})', hint)

        execute(app, key)
        check_hint(reset=True)
        attach(app, key, limit=20)
        check_hint(reset=False)
        confirm(app, key)
        click(app, "proc_run_btn_" + key)
        self.assertEqual(app.session_state["stage"], "Review")
        click(app, "step_Execute Test")
        check_hint(reset=True)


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
        execute(app, "TCPA-09")
        attach(app, "TCPA-09", renamed=True)
        self.assertTrue(app.button(key="proc_run_btn_TCPA-09").disabled)
        app.radio(key="completeness_TCPA-09").set_value("Yes, I checked").run()
        self.assertTrue(app.button(key="proc_run_btn_TCPA-09").disabled)
        app.text_input(key="coverage_ref_TCPA-09").set_value("WP-01").run()
        click(app, "proc_run_btn_TCPA-09")
        run = app.session_state["runs"]["TCPA-09"]
        self.assertFalse(run["sample"])
        self.assertEqual(run["bundle"]["completeness"]["suppressions"]["evidence_ref"], "WP-01")
        click(app, "step_Execute Test")
        click(app, "proc_remove_TCPA-09_primary")
        self.assertEqual(set(app.session_state["procedure_uploads"]["TCPA-09"]), {"supporting"})
        self.assertNotIn("TCPA-09", app.session_state["runs"])
        self.assertNotIn("TCPA-09", app.session_state["prepared"])
        self.assertFalse(app.session_state["archived_work"])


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
        execute(app, "TCPA-13")
        self.assertEqual(len(app.file_uploader), 1)
        attach(app, "TCPA-13")
        self.assertFalse(any("Choose a file for" in x.label for x in app.selectbox))
        self.assertEqual(app.session_state["procedure_uploads"]["TCPA-13"]["primary"]["name"], "tcpa-13-communications.csv")
        self.assertFalse(app.button(key="proc_run_btn_TCPA-13").disabled)


    def test_packaged_practice_file_runs_without_bank_population_assertion(self):
        app = self.start()
        execute(app, "TCPA-13")
        attach(app, "TCPA-13")
        self.assertTrue(any("Practice run" in i.value for i in app.info))
        self.assertFalse(any("coverage" in c.label.lower() for c in app.checkbox))
        click(app, "proc_run_btn_TCPA-13")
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

    @patch("thirdcheck.app.audit_period_view.today", return_value=date(2026, 12, 22))
    def test_full_year_planning_preserves_future_dates(self, _today):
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
        self.assertFalse(any("Review activity outside" in item.value for item in app.info))
        self.click(app, "Select & Edit Tests")
        app.checkbox(key="include_TCPA-07").check().run()
        app.checkbox(key="include_TCPA-17").check().run()
        for page in ("Audit Planning", "Fieldwork", "Reporting"):
            app.radio(key="nav").set_value(page).run()
            self.assert_clean(app)
            self.assertEqual(sum("Your audit end date of December 31, 2026 is in the future." in i.value
                                 for i in app.info), 1)
            self.assertFalse(any("2026-12-23 to 2026-12-31" in i.value or "coverage needs verification" in i.value
                                 for i in [*app.caption, *app.warning]))
            self.assertEqual(app.session_state["engagement"]["end"],date(2026,12,31))

    def test_planning_separates_future_dates_and_real_gaps(self):
        from datetime import date

        from thirdcheck.app.audit_period_view import engagement_period
        test = next(t for t in load_catalog()["tests"] if t["id"]=="TCPA-07")
        with patch("thirdcheck.app.audit_period_view.today", return_value=date(2026,12,22)):
            span = {"start":date(2024,12,31), "end":date(2027,1,31)}
            info = engagement_period(test, span)
            self.assertEqual(info["unverified_periods"],["2024-12-31 to 2024-12-31"])
            self.assertEqual(info["future_period"]["from"], "2026-12-23")
            future = engagement_period(test, {**span, "start":date(2027,1,1)})
            self.assertEqual(future["status"], "Future period")
            self.assertEqual(future["unverified_periods"], [])
            self.assertNotIn("future_period", engagement_period(test, {**span,"end":date(2026,12,22)}))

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
        execute(app, "TCPA-09")
        attach(app, "TCPA-09")
        click(app, "proc_run_btn_TCPA-09")
        files = app.session_state["procedure_uploads"]["TCPA-09"]
        engagement_id = app.session_state["engagement_id"]
        fresh = AppTest.from_file(str(ROOT / "thirdcheck/app/streamlit_app.py"), default_timeout=15).run()
        self.assertEqual(fresh.title[0].value, "Pick up where you left off.")
        fresh.button(key=f"resume_{engagement_id}").click().run()
        self.assert_clean(fresh)
        self.assertEqual(fresh.session_state["nav"], "Fieldwork")
        self.assertEqual(fresh.session_state["stage"], "Review")
        self.assertEqual(fresh.session_state["active_test"], "TCPA-09")
        self.assertEqual(fresh.session_state["procedure_uploads"]["TCPA-09"], files)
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
