"""Local model tests. They use a stand-in server: no model file and no network."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from thirdcheck.app.slm_demo import new_messages_after, score_slm_batch
from thirdcheck.cli import main

try:
    from thirdcheck.ai import install
    from thirdcheck.ai.export_schemas import SPECS, rendered
    from thirdcheck.ai.local_model import (
        DEFAULT_GGUF_REVISION,
        LocalEvidenceModel,
        analyze_evidence,
        gbnf_grammar_for_task,
        resolve_gguf_path,
        resolve_task,
    )
except ImportError:
    install = None


@contextlib.contextmanager
def stand_in(reply):
    captured = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            captured.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps({"choices": [{"message": {"content": json.dumps(reply)}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield LocalEvidenceModel(base_url=f"http://127.0.0.1:{server.server_port}"), captured
    finally:
        server.shutdown()
        server.server_close()


@unittest.skipIf(install is None, "Install the ai extra to run model tests")
class LocalModelTests(unittest.TestCase):
    def test_valid_answer_is_checked_and_traceable(self):
        reply = {"label": "REVOCATION_SIGNAL", "evidence_span": "STOP", "requested_scope": "unspecified",
                 "requested_channels": [], "review_required": False}
        with stand_in(reply) as (model, captured):
            result = analyze_evidence("TCPA-07", "STOP", {"channel": "sms", "input_ref": "m-1"}, model=model)
        self.assertTrue(result.valid)
        self.assertEqual((result.label, result.input_ref), ("REVOCATION_SIGNAL", "m-1"))
        self.assertEqual(result.model_revision, DEFAULT_GGUF_REVISION)
        self.assertEqual((captured[0]["temperature"], captured[0]["seed"]), (0, 0))
        self.assertEqual(captured[0]["grammar"], gbnf_grammar_for_task("revocation_intent"))

    def test_invented_quote_goes_to_review(self):
        reply = {"label": "MARKETING", "evidence_span": "not in the message", "review_required": False}
        with stand_in(reply) as (model, _):
            result = analyze_evidence("TCPA-03", "Your balance is $50.", model=model)
        self.assertFalse(result.valid)
        self.assertEqual(result.label, "INVALID")
        self.assertTrue(result.review_required)

    def test_published_schemas_are_current(self):
        for name, text in rendered().items():
            self.assertEqual((SPECS / name).read_text(encoding="utf-8"), text, name)

    def test_unknown_test_and_missing_file_are_rejected(self):
        with self.assertRaises(ValueError):
            resolve_task("TCPA-99")
        with self.assertRaises(FileNotFoundError):
            resolve_gguf_path(model_path=Path("/missing.gguf"))

    def test_status_explains_what_is_missing(self):
        output = io.StringIO()
        with (patch.dict(os.environ), patch.object(install, "resolve_gguf_path", side_effect=OSError),
              patch.object(install, "find_llama_server", side_effect=FileNotFoundError("Not found.")),
              contextlib.redirect_stdout(output)):
            os.environ.pop("THIRDCHECK_MODEL_URL", None)
            self.assertEqual(main(["model", "status"]), 1)
        self.assertIn("thirdcheck model install", output.getvalue())
        self.assertIn("Model runner: missing", output.getvalue())

    def test_status_with_model_and_runner_is_ready(self):
        with tempfile.TemporaryDirectory() as folder:
            model, runner = Path(folder, "m.gguf"), Path(folder, "llama-server")
            model.touch()
            runner.touch()
            with (patch.dict(os.environ, THIRDCHECK_MODEL_PATH=str(model), THIRDCHECK_LLAMA_SERVER=str(runner)),
                  contextlib.redirect_stdout(io.StringIO())):
                os.environ.pop("THIRDCHECK_MODEL_URL", None)
                self.assertEqual(main(["model", "status"]), 0)

    def test_install_stops_before_download_when_disk_is_full(self):
        error = io.StringIO()
        with (patch.object(install, "resolve_gguf_path", side_effect=OSError) as fetch,
              patch.object(install.shutil, "disk_usage", return_value=type("Usage", (), {"free": 10**9})),
              contextlib.redirect_stderr(error)):
            self.assertEqual(main(["model", "install"]), 2)
        self.assertIn("only 1.0 GB is free", error.getvalue())
        fetch.assert_called_once_with(local_files_only=True)


class RepeatedMessageTests(unittest.TestCase):
    def rows(self, *texts, channel="sms", start=1):
        return [{"row_number": n, "input_ref": f"m-{n}", "channel": channel, "direction": "inbound",
                 "context": None, "text": text} for n, text in enumerate(texts, start)]

    def analyzer(self, calls):
        def analyze(task, text, metadata):
            calls.append((text, metadata["channel"]))
            return {"valid": True, "label": "X", "input_ref": metadata["input_ref"], "review_required": False}
        return analyze

    def test_each_different_message_is_analyzed_once(self):
        calls = []
        first = score_slm_batch("TCPA-07", self.rows("STOP", "Thanks", "STOP"), analyzer=self.analyzer(calls))
        second = score_slm_batch("TCPA-07", self.rows("STOP", "stop", start=4), analyzer=self.analyzer(calls), known=first)
        self.assertEqual([text for text, _ in calls], ["STOP", "Thanks", "stop"])
        self.assertEqual([r["input_ref"] for r in first + second], ["m-1", "m-2", "m-3", "m-4", "m-5"])
        self.assertEqual([r.get("reused_from_row") for r in first + second], [None, None, 1, 1, None])

    def test_same_words_on_another_channel_are_analyzed_again(self):
        calls = []
        rows = self.rows("STOP") + self.rows("STOP", channel="email", start=2)
        score_slm_batch("TCPA-07", rows, analyzer=self.analyzer(calls))
        self.assertEqual(calls, [("STOP", "sms"), ("STOP", "email")])

    def test_time_estimate_ignores_repeats_and_blanks(self):
        self.assertEqual(new_messages_after(self.rows("A", "A", " ", "B", "A")), [2, 1, 1, 1, 0, 0])


if __name__ == "__main__":
    unittest.main()
