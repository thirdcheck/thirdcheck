"""Local model tests. They use a stand-in server: no model file and no network."""

import contextlib
import io
import json
import os
import tarfile
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from thirdcheck.app.slm_demo import new_messages_after, score_slm_batch
from thirdcheck.cli import main

try:
    from thirdcheck.ai import install, runner
    from thirdcheck.ai.export_schemas import SPECS, rendered
    from thirdcheck.ai.local_model import (
        DEFAULT_GGUF_REVISION,
        LocalEvidenceModel,
        analyze_evidence,
        find_llama_server,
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
            self.assertEqual(main(["setup", "--check"]), 1)
        self.assertIn("thirdcheck setup", output.getvalue())
        self.assertIn("Model runner: missing", output.getvalue())

    def test_status_with_model_and_runner_is_ready(self):
        with tempfile.TemporaryDirectory() as folder:
            model, runner = Path(folder, "m.gguf"), Path(folder, "llama-server")
            model.touch()
            runner.touch()
            with (patch.dict(os.environ, THIRDCHECK_MODEL_PATH=str(model), THIRDCHECK_LLAMA_SERVER=str(runner)),
                  contextlib.redirect_stdout(io.StringIO())):
                os.environ.pop("THIRDCHECK_MODEL_URL", None)
                self.assertEqual(main(["setup", "--check"]), 0)

    def test_setup_stops_before_the_model_download_when_disk_is_full(self):
        with (patch.object(install, "resolve_gguf_path", side_effect=OSError) as fetch,
              patch.object(install.shutil, "disk_usage", return_value=type("Usage", (), {"free": 10**9}))):
            os.environ.pop("THIRDCHECK_MODEL_PATH", None)
            with self.assertRaisesRegex(ValueError, "only 1.0 GB is free"):
                install._install_model()
        fetch.assert_called_once_with(local_files_only=True)

    def test_setup_downloads_nothing_when_memory_is_too_small(self):
        error = io.StringIO()
        with (patch.dict(os.environ), patch.object(runner, "memory_bytes", return_value=8 * 2**30),
              patch.object(runner, "install_runner") as download, patch.object(install, "_install_model") as model,
              patch.object(install, "_trial") as trial, contextlib.redirect_stderr(error),
              contextlib.redirect_stdout(io.StringIO())):
            os.environ.pop("THIRDCHECK_MODEL_URL", None)
            os.environ.pop("THIRDCHECK_LLAMA_SERVER", None)
            self.assertEqual(main(["setup"]), 2)
            self.assertIn("Nothing was downloaded", error.getvalue())
            download.assert_not_called()
            model.assert_not_called()
            self.assertEqual(main(["setup", "--anyway"]), 0)
            trial.assert_called_once()

    def trial(self, label):
        analysis = type("Analysis", (), {"valid": True, "label": label})
        with (patch.object(install, "LocalEvidenceModel"), patch.object(install, "analyze_evidence", return_value=analysis),
              contextlib.redirect_stdout(io.StringIO()) as output):
            install._trial()
        return output.getvalue()

    def test_trial_reports_speed_and_rejects_a_misread_opt_out(self):
        self.assertIn("messages an hour", self.trial("REVOCATION_SIGNAL"))
        with self.assertRaisesRegex(ValueError, "do not use it"):
            self.trial("NO_REVOCATION")


@unittest.skipIf(install is None, "Install the ai extra to run model tests")
class RunnerTests(unittest.TestCase):
    """The program that runs the model. No network: downloads are replaced."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for patcher in (patch.object(runner, "user_data_directory", return_value=self.folder),
                        patch.object(runner, "this_computer", return_value=("linux", "x64")),
                        patch.object(runner.sys, "platform", "linux")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def archive(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            entry = tarfile.TarInfo(f"llama-{runner.BUILD}/llama-server")
            entry.mode, entry.size = 0o755, 4
            archive.addfile(entry, io.BytesIO(b"test"))
        return data.getvalue()

    def leftovers(self):
        return list((self.folder / "runner").iterdir())

    def test_every_download_is_pinned(self):
        self.assertEqual(set(runner.DOWNLOADS), set(runner.NAMES))
        for files in runner.DOWNLOADS.values():
            for url, checksum in files:
                self.assertTrue(url.startswith("https://"))
                self.assertRegex(checksum, r"^[0-9a-f]{64}$")

    def test_installed_runner_is_reused_and_preferred_over_the_path(self):
        with (patch.object(runner, "_download", return_value=self.archive()) as download,
              patch.object(runner, "check_runner"), patch.dict(os.environ),
              patch("thirdcheck.ai.local_model.shutil.which", return_value="/old/llama-server")):
            os.environ.pop("THIRDCHECK_LLAMA_SERVER", None)
            self.assertEqual(find_llama_server(), Path("/old/llama-server"))
            program = runner.install_runner()
            self.assertEqual(runner.install_runner(), program)
            self.assertEqual(find_llama_server(), program)
        download.assert_called_once()
        self.assertEqual(self.leftovers(), [runner.runner_folder()])

    def test_changed_download_is_refused(self):
        response = type("Response", (), {"content": b"changed", "raise_for_status": lambda self: None})()
        with patch("requests.get", return_value=response), self.assertRaisesRegex(ValueError, "not the file"):
            runner.install_runner()
        self.assertEqual(self.leftovers(), [])

    def test_runner_that_does_not_start_is_removed(self):
        with (patch.object(runner, "_download", return_value=self.archive()),
              patch.object(runner, "check_runner", side_effect=ValueError("does not start")),
              self.assertRaisesRegex(ValueError, "does not start")):
            runner.install_runner()
        self.assertEqual(self.leftovers(), [])

    def test_unsupported_computer_gets_the_manual_option(self):
        with (patch.object(runner, "this_computer", return_value=("freebsd", "x64")),
              self.assertRaisesRegex(ValueError, "THIRDCHECK_LLAMA_SERVER")):
            runner.install_runner()


class ComputerTests(unittest.TestCase):
    @unittest.skipIf(install is None, "Install the ai extra to run model tests")
    def test_intel_python_on_an_apple_chip_mac_is_recognized(self):
        for answer, chip in (("1\n", "arm64"), ("", "x64")):
            with (patch.object(runner.sys, "platform", "darwin"),
                  patch.object(runner.platform, "machine", return_value="x86_64"),
                  patch.object(runner.subprocess, "run", return_value=type("R", (), {"stdout": answer}))):
                self.assertEqual(runner.this_computer(), ("darwin", chip))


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
