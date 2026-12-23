import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from thirdcheck.cli import main

ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def invoke(self, args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(args)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_catalog_and_detail(self):
        code, stdout, _ = self.invoke(["catalog", "--implemented", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(stdout)), 25)
        code, stdout, _ = self.invoke(["show", "TCPA-01"])
        self.assertEqual(json.loads(stdout)["implementation"], "procedure_only")

    def test_end_to_end_writes_reconciled_report_and_unexecuted_tests(self):
        with tempfile.TemporaryDirectory() as temp:
            code, stdout, _ = self.invoke(
                [
                    "run",
                    "--input",
                    str(ROOT / "thirdcheck/examples/tcpa-bank.json"),
                    "--output",
                    temp,
                ]
            )
            self.assertEqual(code, 0)
            self.assertIn("5 have potential exceptions", stdout)
            report = json.loads((Path(temp) / "audit.json").read_text())
            self.assertEqual(len(report["results"]), 43)
            markdown = (Path(temp) / "audit.md").read_text()
            self.assertIn("NOT_EXECUTED", markdown)
            self.assertIn("INSUFFICIENT_DATA", markdown)
            self.assertIn("Subject type", markdown)
            self.assertIn(report["input_sha256"], markdown)

    def test_invalid_json_never_writes_success_report(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.json"
            for value in (
                '{"schema_version":"1.0","schema_version":"1.0"}',
                '{"x":NaN}',
                "{",
            ):
                path.write_text(value)
                code, _, stderr = self.invoke(
                    ["run", "--input", str(path), "--output", temp]
                )
                self.assertEqual(code, 2)
                self.assertIn("thirdcheck:", stderr)
                self.assertFalse((Path(temp) / "audit.json").exists())

    def test_unknown_test_is_clear_error(self):
        code, _, stderr = self.invoke(["show", "TCPA-999"])
        self.assertEqual(code, 2)
        self.assertIn("Unknown test", stderr)

    def test_output_cannot_overwrite_input(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "audit.json"
            original = (ROOT / "thirdcheck/examples/tcpa-bank.json").read_text()
            path.write_text(original)
            code, _, stderr = self.invoke(
                ["run", "--input", str(path), "--output", temp]
            )
            self.assertEqual(code, 2)
            self.assertIn("overwrite", stderr)
            self.assertEqual(path.read_text(), original)

    def test_reproduce_matches_saved_dispositions(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            code, _, _ = self.invoke(
                [
                    "run",
                    "--input",
                    str(ROOT / "thirdcheck/examples/tcpa-bank.json"),
                    "--output",
                    str(output),
                ]
            )
            self.assertEqual(code, 0)
            code, stdout, _ = self.invoke(
                [
                    "reproduce",
                    "--input",
                    str(ROOT / "thirdcheck/examples/tcpa-bank.json"),
                    "--report",
                    str(output / "audit.json"),
                ]
            )
            self.assertEqual(code, 0)
            self.assertIn("matched", stdout)
            report = json.loads((output / "audit.json").read_text())
            report["results"][0]["status"] = "REVIEW_REQUIRED"
            (output / "audit.json").write_text(json.dumps(report))
            code, _, stderr = self.invoke(
                [
                    "reproduce",
                    "--input",
                    str(ROOT / "thirdcheck/examples/tcpa-bank.json"),
                    "--report",
                    str(output / "audit.json"),
                ]
            )
            self.assertEqual(code, 2)
            self.assertIn("do not match", stderr)


if __name__ == "__main__":
    unittest.main()
