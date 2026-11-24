import subprocess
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
        completed = subprocess.run(
            [
                sys.executable,
                "-c",
                "import regaudit, sys; raise SystemExit(1 if 'audit_llm' in sys.modules else 0)",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)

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

    def test_prepare_slm_batch_rows_requires_text_mapping_and_validates(self):
        records = [
            {"msg_id": "M1", "body": "STOP", "chan": "SMS", "dir": "inbound"},
            {"msg_id": "", "body": "Keep alerts", "chan": "", "dir": ""},
        ]
        with self.assertRaises(ValueError):
            slm_demo.prepare_slm_batch_rows(records, {"text": ""})
        with self.assertRaises(ValueError):
            slm_demo.prepare_slm_batch_rows(
                records, {"text": "body", "input_ref": "body"}
            )
        rows = slm_demo.prepare_slm_batch_rows(
            records,
            {"text": "body", "input_ref": "msg_id", "channel": "chan", "direction": "dir"},
            default_channel="email",
            default_direction="inbound",
        )
        self.assertEqual(rows[0]["channel"], "sms")
        self.assertEqual(rows[0]["input_ref"], "M1")
        self.assertEqual(rows[1]["channel"], "email")
        self.assertEqual(rows[1]["input_ref"], "row-2")

    def test_score_slm_batch_handles_empty_rows_and_summary(self):
        rows = [
            {
                "row_number": 1,
                "input_ref": "M1",
                "channel": "sms",
                "direction": "inbound",
                "context": None,
                "text": "STOP",
            },
            {
                "row_number": 2,
                "input_ref": "M2",
                "channel": "sms",
                "direction": "inbound",
                "context": None,
                "text": "   ",
            },
        ]
        seen_progress = []

        def fake_analyzer(task_id, text, metadata):
            return {
                "schema_version": "evidence_v1",
                "task": "revocation_intent",
                "tcpa_test_id": task_id,
                "valid": True,
                "label": "REVOCATION_SIGNAL",
                "evidence_span": "STOP",
                "requested_scope": "unspecified",
                "requested_channels": [],
                "review_required": False,
                "violations": [],
                "raw_output": "{}",
                "model_repo": "repo",
                "model_revision": "rev",
                "model_file": "file.gguf",
                "input_ref": metadata["input_ref"],
            }

        results = slm_demo.score_slm_batch(
            "TCPA-07",
            rows,
            analyzer=fake_analyzer,
            on_progress=lambda d, t: seen_progress.append((d, t)),
        )
        self.assertEqual(seen_progress, [(1, 2), (2, 2)])
        self.assertTrue(results[0]["valid"])
        self.assertFalse(results[1]["valid"])
        self.assertTrue(results[1]["review_required"])
        summary = slm_demo.batch_summary("TCPA-07", results)
        self.assertEqual(
            summary,
            {"total": 2, "key_hits": 1, "review_required": 1, "invalid": 1},
        )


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
            b for b in app.button if b.label == "Review TCPA-07 evidence in Run analytics"
        ).click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["page"], "Run analytics")
        self.assertEqual(app.session_state["slm_task_id"], "TCPA-07")
        self.assertEqual(app.session_state["proc_test_id"], "TCPA-07")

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
            app.radio(key="page").set_value("Run analytics").run()
            app.selectbox(key="proc_runner_select").set_value("TCPA-07").run()
            next(b for b in app.button if b.label == "Analyze evidence").click().run()
            self.assertFalse(app.exception)
            self.assertTrue(
                any("REVOCATION_SIGNAL" in m.value for m in app.markdown)
            )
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
            app.radio(key="page").set_value("Run analytics").run()
            app.selectbox(key="proc_runner_select").set_value("TCPA-07").run()
            next(b for b in app.button if b.label == "Analyze evidence").click().run()
            self.assertFalse(app.exception)
            self.assertTrue(
                any("Invalid · Review required" in m.value for m in app.markdown)
            )
            self.assertTrue(
                any("Invalid output routed to human review" in e.value for e in app.error)
            )


if __name__ == "__main__":
    unittest.main()
