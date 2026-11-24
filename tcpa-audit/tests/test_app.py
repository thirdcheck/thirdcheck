import unittest
from pathlib import Path

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(AppTest is None, "Install the app extra to run interface tests")
class AppTests(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(
            str(ROOT / "streamlit_app.py"), default_timeout=20
        ).run()

    def click(self, label):
        next(b for b in self.app.button if b.label == label).click().run()
        self.assertFalse(self.app.exception)

    def navigate(self, page):
        self.app.radio(key="page").set_value(page).run()
        self.assertFalse(self.app.exception)

    def test_demo_displays_all_implemented_results(self):
        self.click("Try sample bank data")
        self.assertEqual(self.app.session_state["page"], "Results & review")
        report = self.app.session_state["report"]
        self.assertEqual(len(report["selected_test_ids"]), 25)
        self.assertEqual(len(report["results"]), 43)
        self.assertEqual(report["unique_contacts_with_potential_exceptions"], 5)
        self.assertEqual(
            [(m.label, m.value) for m in self.app.metric][:3],
            [
                ("Contacts processed", "8"),
                ("Contacts with potential exceptions", "5"),
                ("Results needing evidence or review", "3"),
            ],
        )

    def test_partition_result_inspection_and_review(self):
        self.click("Try sample bank data")
        next(
            s for s in self.app.selectbox if s.label == "Filter by check"
        ).set_value("TCPA-02").run()
        self.assertFalse(self.app.exception)
        next(
            t for t in self.app.text_input if t.label == "Reviewer name"
        ).set_value("Demo auditor")
        next(
            t
            for t in self.app.text_area
            if t.label == "Rationale and supporting evidence"
        ).set_value("Confirmed partition mismatch with dialer team.")
        self.click("Save review note")
        self.assertEqual(len(self.app.session_state["reviews"]), 1)
        saved_key = next(iter(self.app.session_state["reviews"]))
        self.assertEqual(saved_key[0], "TCPA-02")

    def test_checklist_search_and_detail(self):
        self.navigate("Audit checklist")
        next(
            t for t in self.app.text_input if t.label == "Search procedures"
        ).set_value("financial-institution exempt-message").run()
        table = self.app.dataframe[0].value
        self.assertEqual(len(table), 3)
        self.assertTrue(
            any("Financial-institution" in h.value for h in self.app.subheader)
        )

    def test_data_preview_and_selected_execution(self):
        self.click("Try sample bank data")
        self.navigate("Data workspace")
        self.assertEqual(len(self.app.dataframe[0].value), 8)
        self.navigate("Run analytics")
        next(m for m in self.app.multiselect if m.label == "Checks to run").set_value(
            ["TCPA-13"]
        ).run()
        self.click("Run selected checks")
        report = self.app.session_state["report"]
        self.assertEqual(report["selected_test_ids"], ["TCPA-13"])
        self.assertEqual(len(report["results"]), 8)

    def test_review_is_separate_and_demo_reset_clears_it(self):
        self.click("Try sample bank data")
        original = self.app.session_state["report"]["results"].copy()
        next(t for t in self.app.text_input if t.label == "Reviewer name").set_value(
            "Demo auditor"
        )
        next(
            t
            for t in self.app.text_area
            if t.label == "Rationale and supporting evidence"
        ).set_value("Synthetic review note for test.")
        self.click("Save review note")
        self.assertEqual(len(self.app.session_state["reviews"]), 1)
        self.assertEqual(len(self.app.session_state["review_history"]), 1)
        self.assertEqual(self.app.session_state["report"]["results"], original)
        self.assertEqual(self.app.metric[3].value, "1")
        self.navigate("Data workspace")
        self.click("Load / reset sample data")
        self.assertEqual(len(self.app.session_state["reviews"]), 0)
        self.assertNotIn("report", self.app.session_state)

    def test_empty_state_and_invalid_period_block_execution(self):
        self.navigate("Run analytics")
        self.assertTrue(any("Start with" in message.value for message in self.app.info))
        self.navigate("Overview")
        self.click("Try sample bank data")
        self.app.session_state["engagement"]["end"] = __import__("datetime").date(
            2026, 10, 1
        )
        self.navigate("Run analytics")
        self.assertTrue(
            next(
                b for b in self.app.button if b.label == "Run selected checks"
            ).disabled
        )
        self.assertTrue(self.app.error)

    def test_independent_sessions_do_not_share_data(self):
        self.click("Try sample bank data")
        other = AppTest.from_file(
            str(ROOT / "streamlit_app.py"), default_timeout=20
        ).run()
        self.assertNotIn("bundle", other.session_state)
        self.assertNotIn("report", other.session_state)


if __name__ == "__main__":
    unittest.main()
