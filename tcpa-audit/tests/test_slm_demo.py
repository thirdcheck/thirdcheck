import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import slm_demo

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None

ROOT = Path(__file__).resolve().parents[1]


class SlmHelperTests(unittest.TestCase):
    def test_regaudit_has_no_audit_llm_dependency(self):
        import regaudit  # noqa: F401

        self.assertNotIn("audit_llm", sys.modules)

    def test_highlight_span_escapes_html(self):
        rendered = slm_demo.highlighted_html(
            "Reply <STOP> to opt out", "<STOP>"
        )
        self.assertIn("<mark", rendered)
        self.assertIn("&lt;STOP&gt;", rendered)
        self.assertNotIn("<STOP>", rendered)

    def test_build_slm_review_record_requires_reviewer_and_note(self):
        analysis = {
            "tcpa_test_id": "TCPA-07",
            "input_ref": "synthetic://1",
            "label": "REVOCATION_SIGNAL",
            "valid": True,
            "review_required": False,
            "model_repo": "sv314/workpaper-slm-v0.1-GGUF",
            "model_revision": "89868c141853f4007f07092409150fd64f02e33b",
        }
        with self.assertRaises(ValueError):
            slm_demo.build_slm_review_record(
                analysis, "Accepted suggestion", "", "valid"
            )
        rec = slm_demo.build_slm_review_record(
            analysis, "Accepted suggestion", "Santosh", "Confirmed STOP keyword."
        )
        self.assertEqual(rec["disposition"], "Accepted suggestion")
        self.assertEqual(rec["analysis"], analysis)


@unittest.skipIf(AppTest is None, "Install the app extra to run interface tests")
class SlmPageTests(unittest.TestCase):
    def test_checklist_shortcut_opens_slm_page(self):
        app = AppTest.from_file(
            str(ROOT / "streamlit_app.py"), default_timeout=20
        ).run()
        app.radio(key="page").set_value("Audit checklist").run()
        next(
            s for s in app.selectbox if s.label == "Open a procedure"
        ).set_value("TCPA-07").run()
        next(
            b for b in app.button if "TCPA-07" in b.label
        ).click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["page"], "Evidence review (SLM)")
        self.assertEqual(app.session_state["slm_task_id"], "TCPA-07")

    def test_valid_and_invalid_suggestions_render_and_save_review(self):
        valid_result = {
            "schema_version": "evidence_v1",
            "task": "revocation_intent",
            "tcpa_test_id": "TCPA-07",
            "valid": True,
            "label": "REVOCATION_SIGNAL",
            "evidence_span": "STOP",
            "requested_scope": "unspecified",
            "requested_channels": [],
            "review_required": False,
            "violations": [],
            "raw_output": '{"label":"REVOCATION_SIGNAL"}',
            "model_repo": "sv314/workpaper-slm-v0.1-GGUF",
            "model_revision": "89868c141853f4007f07092409150fd64f02e33b",
            "model_file": "workpaper-slm-v0.1-q4_k_m.gguf",
            "input_ref": "synthetic://tcpa-07/stop-1",
        }
        invalid_result = {
            **valid_result,
            "valid": False,
            "label": "INVALID",
            "evidence_span": None,
            "review_required": True,
            "violations": ["evidence_span does not appear verbatim in the text"],
        }

        with (
            patch("slm_demo.slm_available", return_value=True),
            patch("slm_demo.run_evidence_analysis", return_value=valid_result),
        ):
            app = AppTest.from_file(
                str(ROOT / "streamlit_app.py"), default_timeout=20
            ).run()
            app.radio(key="page").set_value("Evidence review (SLM)").run()
            next(b for b in app.button if b.label == "Analyze evidence").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[0].value, "REVOCATION_SIGNAL")
            next(
                t for t in app.text_input if t.label == "Reviewer name"
            ).set_value("Santosh")
            next(
                t for t in app.text_area if t.label == "Auditor rationale"
            ).set_value("Accepted direct STOP signal.")
            next(
                b for b in app.button if b.label == "Save SLM review decision"
            ).click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.session_state["slm_reviews"]), 1)

        with (
            patch("slm_demo.slm_available", return_value=True),
            patch("slm_demo.run_evidence_analysis", return_value=invalid_result),
        ):
            app = AppTest.from_file(
                str(ROOT / "streamlit_app.py"), default_timeout=20
            ).run()
            app.radio(key="page").set_value("Evidence review (SLM)").run()
            next(b for b in app.button if b.label == "Analyze evidence").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[0].value, "INVALID")
            self.assertEqual(app.metric[1].value, "Review required")
            self.assertTrue(
                any("Invalid output routed to human review" in e.value for e in app.error)
            )


if __name__ == "__main__":
    unittest.main()
