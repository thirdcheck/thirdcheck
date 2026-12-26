import unittest
from copy import deepcopy
from datetime import date

from tests.ui_support import attach, click, execute, isolate, start

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None


@unittest.skipIf(AppTest is None, "Install the app extra to run interface tests")
class AppTests(unittest.TestCase):
    def setUp(self):
        isolate(self)

    def run_check(self, key):
        app = start(key)
        execute(app, key)
        attach(app, key)
        click(app, "proc_run_btn_" + key)
        self.assertEqual(app.session_state["stage"], "Review")
        return app

    def record_decision(self, app, key):
        app.button(key="filter_" + key + "_POTENTIAL_EXCEPTION").click().run()
        next(s for s in app.selectbox if s.label == "Your decision").select("Confirmed exception")
        next(t for t in app.text_input if t.label == "Reviewer name").set_value("Demo auditor")
        next(t for t in app.text_area if t.label == "Reason and supporting evidence").set_value("Confirmed against source log WP-4.")
        next(b for b in app.button if b.label == "Save result review").click().run()
        self.assertFalse(app.exception)
        reviews = app.session_state["result_reviews"][key]
        self.assertEqual(len(reviews), 1)
        record = next(iter(reviews.values()))
        self.assertEqual(record["disposition"], "Confirmed exception")
        self.assertEqual(record["reviewer"], "Demo auditor")

    def test_practice_results_and_reporting(self):
        app = self.run_check("TCPA-13")
        run = app.session_state["runs"]["TCPA-13"]
        self.assertTrue(run["sample"])
        self.assertEqual(run["report"]["summary"], {
            "POTENTIAL_EXCEPTION":24, "NO_EXCEPTION":1130, "INSUFFICIENT_DATA":36,
            "REVIEW_REQUIRED":6, "NOT_APPLICABLE":4})
        for group, count in (("REVIEW",66), ("NO_EXCEPTION","1,130"), ("NOT_APPLICABLE",4)):
            self.assertIn(f"**{count}**", app.button(key="filter_TCPA-13_"+group).label)
        app.radio(key="nav").set_value("Reporting").run()
        self.assertFalse(app.exception)
        self.assertEqual(next(m.value for m in app.metric if m.label=="Practice runs"), "1")
        self.assertEqual(app.dataframe[0].value.iloc[0]["Analytics"], "Practice run")

    def test_partition_result_inspection_and_review(self):
        app = self.run_check("TCPA-02")
        self.assertTrue(any("Count comparison" in m.value for m in app.markdown))
        self.assertTrue(any("Count mismatch" in str(f.value) for f in app.dataframe))
        self.record_decision(app, "TCPA-02")
        self.assertTrue(next(iter(app.session_state["result_reviews"]["TCPA-02"])).startswith("partition:"))

    def test_checklist_search_and_detail(self):
        app = start(view="tests")
        app.text_input(key="catalog_search").set_value("financial-institution exempt-message").run()
        self.assertFalse(app.exception)
        self.assertEqual([c.key for c in app.checkbox if c.label=="Include"],
                         ["include_TCPA-17", "include_TCPA-18", "include_TCPA-19"])
        self.assertTrue(any("Financial-institution" in m.value for m in app.markdown))
        self.assertEqual(sum("**Audit test steps**" in m.value for m in app.markdown), 3)

    def test_data_preview_and_selected_execution(self):
        app = start("TCPA-09","TCPA-13")
        execute(app, "TCPA-13")
        attach(app, "TCPA-13")
        self.assertEqual(len(app.dataframe[0].value), 8)
        self.assertFalse(app.session_state["runs"])
        click(app, "proc_run_btn_TCPA-13")
        self.assertEqual(set(app.session_state["runs"]), {"TCPA-13"})
        report = app.session_state["runs"]["TCPA-13"]["report"]
        self.assertEqual(report["selected_test_ids"], ["TCPA-13"])
        self.assertEqual(len(report["results"]), 1200)

    def test_review_is_separate_and_survives_an_unchanged_rerun(self):
        app = self.run_check("TCPA-13")
        original = deepcopy(app.session_state["runs"]["TCPA-13"]["report"]["results"])
        self.record_decision(app, "TCPA-13")
        self.assertEqual(app.session_state["runs"]["TCPA-13"]["report"]["results"], original)
        click(app, "step_Execute Test")
        click(app, "proc_run_btn_TCPA-13")
        self.assertEqual(len(app.session_state["result_reviews"]["TCPA-13"]), 1)

    def test_empty_state_and_invalid_period_block_execution(self):
        app = start()
        app.radio(key="nav").set_value("Fieldwork").run()
        self.assertTrue(any("begin Fieldwork" in m.value for m in app.info))
        self.assertFalse(app.file_uploader)
        app.radio(key="nav").set_value("Audit Planning").run()
        def press(label):
            next(b for b in app.button if b.label == label).click().run()
            self.assertFalse(app.exception)
        press("Edit details")
        next(t for t in app.text_input if "Organization" in t.label).set_value("Bank")
        press("Continue to audit period →")
        app.date_input[0].set_value(date(2025,12,31))
        app.date_input[1].set_value(date(2025,1,1))
        press("Continue to audit owner →")
        self.assertTrue(any("on or after" in e.value for e in app.error))
        self.assertEqual(app.session_state["engagement_step"], 2)
        self.assertFalse(app.session_state["runs"])

    def test_replacing_then_clearing_a_file_invalidates_results(self):
        app = self.run_check("TCPA-13")
        self.record_decision(app, "TCPA-13")
        click(app, "step_Execute Test")
        attach(app, "TCPA-13", limit=3)
        for store in ("runs", "result_reviews", "conclusions"):
            self.assertNotIn("TCPA-13", app.session_state[store])
        kept = app.session_state["archived_work"][-1]
        self.assertEqual((kept["test_id"], len(kept["reviews"])), ("TCPA-13", 1))
        self.assertNotIn("bundle", str(kept))
        self.assertIn("3 row(s)", app.button(key="proc_run_btn_TCPA-13").label)
        app.file_uploader[0].set_value(None).run()
        self.assertFalse(app.exception)
        self.assertNotIn("primary", app.session_state["procedure_uploads"]["TCPA-13"])
        self.assertFalse(any(b.key == "proc_run_btn_TCPA-13" for b in app.button))

    def test_independent_sessions_do_not_share_data(self):
        app = self.run_check("TCPA-13")
        other = start("TCPA-13")
        self.assertNotEqual(app.session_state["engagement_id"], other.session_state["engagement_id"])
        execute(other, "TCPA-13")
        self.assertFalse(other.session_state["runs"])
        self.assertFalse(other.session_state["procedure_uploads"].get("TCPA-13"))
        self.assertIn("TCPA-13", app.session_state["runs"])
