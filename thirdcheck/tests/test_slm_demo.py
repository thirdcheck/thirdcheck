import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.ui_support import click, confirm, execute, isolate, start
from thirdcheck.app import slm_demo
from thirdcheck.app.procedure_runner import sample_csv_downloads

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None

ROOT = Path(__file__).resolve().parents[1]


class SlmHelperTests(unittest.TestCase):
    def test_engine_does_not_load_the_model_code(self):
        completed = subprocess.run(
            [
                sys.executable,
                "-c",
                "import thirdcheck, sys; raise SystemExit(1 if 'thirdcheck.ai' in sys.modules else 0)",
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
            "model_repo": "sv314/workpaper-slm-v0.5-nf4merge-GGUF",
            "model_revision": "be89ee0f9e74ad9c9897d93d9ee1015f7b75be8f",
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

    def test_apply_review_decisions_stamps_approved_labels(self):
        population = [
            {"id": "IN-1", "caller_id": "BANK-A", "recipient_id": "CUST-1"},
            {"id": "IN-2", "caller_id": "BANK-A", "recipient_id": "CUST-2"},
            {"id": "C-1", "purpose": "servicing", "technology": "live"},
        ]
        suggestions = [
            {
                "row_number": 1,
                "label": "REVOCATION_SIGNAL",
                "valid": True,
                "review_required": False,
                "requested_scope": "marketing_only",
                "requested_channels": ["sms"],
                "input_ref": "msg://1",
            },
            {
                "row_number": 2,
                "label": "NO_REVOCATION",
                "valid": True,
                "review_required": False,
                "requested_scope": "unspecified",
                "requested_channels": [],
                "input_ref": "msg://2",
            },
        ]
        purpose_suggestion = {
            "row_number": 1,
            "label": "MARKETING",
            "valid": True,
            "review_required": False,
            "input_ref": "msg://3",
        }
        labeled_07 = slm_demo.apply_review_decisions(
            "TCPA-07",
            population[:2],
            suggestions,
            [
                {"row_number": 1, "decision": "Accepted suggestion"},
                {"row_number": 2, "decision": "Needs further evidence"},
            ],
        )
        self.assertEqual(labeled_07[0]["revocation_label"], "REVOCATION")
        self.assertEqual(labeled_07[0]["revocation_review_status"], "approved")
        self.assertEqual(labeled_07[0]["revocation_scope"], "marketing_only")
        self.assertEqual(labeled_07[1]["revocation_review_status"], "pending")

        self.assertEqual(slm_demo.default_review_disposition(purpose_suggestion), "Awaiting review")
        unreviewed = slm_demo.apply_review_decisions("TCPA-03", population[2:], [purpose_suggestion], [])
        self.assertEqual(unreviewed[0]["purpose_review_status"], "pending")
        labeled_03 = slm_demo.apply_review_decisions(
            "TCPA-03",
            population[2:],
            [purpose_suggestion],
            [{"row_number": 1, "decision": "Accepted suggestion"}],
        )
        self.assertEqual(labeled_03[0]["purpose_label"], "MARKETING")
        self.assertEqual(labeled_03[0]["purpose_review_status"], "approved")


@unittest.skipIf(AppTest is None, "Install the app extra to run interface tests")
class SlmPageTests(unittest.TestCase):
    def setUp(self):
        isolate(self)
        for target in ("thirdcheck.app.model_review_view.slm_available", "thirdcheck.app.model_review_view.verified_model"):
            mock = patch(target, return_value=True)
            mock.start()
            self.addCleanup(mock.stop)

    def test_plan_shortcut_opens_model_assisted_fieldwork(self):
        app = start("TCPA-13","TCPA-07")
        execute(app, "TCPA-07")
        self.assertEqual(app.session_state["nav"], "Fieldwork")
        self.assertEqual(app.session_state["slm_task_id"], "TCPA-07")
        self.assertEqual(app.session_state["active_test"], "TCPA-07")
        self.assertEqual([w.key for w in app.file_uploader], ["combined_primary_TCPA-07","combined_supp_TCPA-07"])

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
            "model_repo": "sv314/workpaper-slm-v0.5-nf4merge-GGUF",
            "model_revision": "be89ee0f9e74ad9c9897d93d9ee1015f7b75be8f",
            "model_file": "workpaper-slm-v0.5-nf4merge-q8_0.gguf",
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

        app = start("TCPA-07")
        execute(app, "TCPA-07")
        primary, supporting = sample_csv_downloads("TCPA-07")
        messages = primary[2].splitlines()[:3]
        messages[1] = messages[1].replace(b"Thanks, the payment posted.", b"STOP")
        app.file_uploader[0].set_value((primary[1], b"\n".join(messages), "text/csv"))
        app.file_uploader[1].set_value((supporting[1], supporting[2], "text/csv"))
        app.run()
        def analyze(task, text, metadata):
            item = valid_result if text == "STOP" else invalid_result
            return {**item, "input_ref": metadata["input_ref"]}
        with patch("thirdcheck.app.slm_demo.run_evidence_analysis", side_effect=analyze) as infer:
            click(app, "combined_suggest_TCPA-07")
            self.assertEqual(infer.call_count, 2)
        self.assertEqual(next(m.value for m in app.metric if m.label=="Unable to interpret"), "1")
        self.assertTrue(app.button(key="combined_run_TCPA-07").disabled)
        pipeline = app.session_state["combined_pipeline"]["TCPA-07"]
        self.assertEqual([d["decision"] for d in pipeline["decisions"]],
                         ["Awaiting review", "Needs further evidence"])
        next(c for c in app.checkbox if c.key.startswith("ack_")).check().run()
        next(b for b in app.button if b.label.startswith("Approve 1 unflagged")).click().run()
        self.assertTrue(app.button(key="combined_run_TCPA-07").disabled)
        confirm(app, "TCPA-07")
        click(app, "combined_run_TCPA-07")
        self.assertEqual(app.session_state["stage"], "Review")
        reviews = app.session_state["slm_reviews"]
        self.assertEqual([r["disposition"] for r in reviews], ["Accepted suggestion","Needs further evidence"])
        rows = app.session_state["runs"]["TCPA-07"]["bundle"]["inbound_messages"]
        self.assertEqual([r["revocation_review_status"] for r in rows], ["approved","pending"])
        self.assertEqual(rows[0]["revocation_label"], "REVOCATION")
        self.assertFalse(rows[1]["revocation_label"])
        click(app, "step_Execute Test")
        click(app, "combined_remove_primary_TCPA-07")
        self.assertNotIn("TCPA-07", app.session_state["runs"])
        self.assertFalse(app.session_state["slm_reviews"])
        self.assertEqual(app.session_state["archived_work"][-1]["slm_reviews"], reviews)


if __name__ == "__main__":
    unittest.main()
