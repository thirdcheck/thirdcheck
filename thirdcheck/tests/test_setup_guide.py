"""The questions "thirdcheck setup" asks. Nothing is installed or downloaded here."""
import contextlib
import io
import os
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from thirdcheck import setup_guide
from thirdcheck.ai import install, runner
from thirdcheck.app import connector_addons
from thirdcheck.cli import main

PROJECT = Path(__file__).resolve().parents[1]


class SetupTests(unittest.TestCase):
    def setup_with(self, *args, answers=None, memory=16 * 2**30, ai_error=None):
        """Run setup with typed answers, or without a keyboard when answers is None."""
        output = io.StringIO()
        with (patch.dict(os.environ), patch.object(setup_guide, "install_connectors") as connect,
              patch.object(install, "setup", side_effect=ai_error) as ai,
              patch.object(runner, "memory_bytes", return_value=memory),
              patch.object(setup_guide.sys, "stdin") as stdin,
              patch("builtins.input", side_effect=answers or []) as asked,
              contextlib.redirect_stdout(output), contextlib.redirect_stderr(output)):
            os.environ.pop("THIRDCHECK_MODEL_URL", None)
            stdin.isatty.return_value = answers is not None
            code = main(["setup", *args])
        connected = connect.call_args.args[0] if connect.called else ()
        return code, connected, ai.called, asked.call_count, output.getvalue()

    def test_pressing_enter_adds_ai_and_no_connection(self):
        self.assertEqual(self.setup_with(answers=["", ""])[:4], (0, (), True, 2))

    def test_each_choice_adds_only_that_connection(self):
        for answer, expected in (("1", ()), ("2", ("snowflake",)), ("3", ("databricks",)),
                                 ("4", ("snowflake", "databricks"))):
            with self.subTest(answer):
                self.assertEqual(self.setup_with(answers=[answer, "n"])[:3], (0, expected, False))

    def test_unclear_answers_are_asked_again(self):
        self.assertEqual(self.setup_with(answers=["snow", "2", "maybe", "no"])[:4], (0, ("snowflake",), False, 4))

    def test_options_replace_the_questions(self):
        self.assertEqual(self.setup_with("--connect", "both", "--no-ai", answers=[])[:4],
                         (0, ("snowflake", "databricks"), False, 0))

    def test_without_a_keyboard_the_defaults_are_used(self):
        self.assertEqual(self.setup_with()[:4], (0, (), True, 0))

    def test_small_memory_skips_ai_and_keeps_the_rest(self):
        code, connected, ai, _, text = self.setup_with(answers=["2"], memory=8 * 2**30)
        self.assertEqual((code, connected, ai), (0, ("snowflake",), False))
        self.assertIn("8 GB", text)
        self.assertTrue(self.setup_with("--anyway", answers=["1"], memory=8 * 2**30)[2])

    def test_failed_ai_setup_says_the_rest_still_works(self):
        code, _, _, _, text = self.setup_with(answers=["", ""], ai_error=ValueError("Blocked."))
        self.assertEqual(code, 1)
        self.assertIn("Blocked.", text)
        self.assertIn("The rest of ThirdCheck works", text)


class ConnectorInstallTests(unittest.TestCase):
    def test_requirements_match_the_package(self):
        project = tomllib.loads((PROJECT / "pyproject.toml").read_text())["project"]
        for name, (_, _, requirement) in connector_addons.CONNECTORS.items():
            self.assertEqual(project["optional-dependencies"][name], [requirement])

    def install(self, installed_before, installed_after, returncode=0):
        states = iter([installed_before, installed_after])
        result = type("Result", (), {"returncode": returncode})
        with (patch.object(connector_addons, "connector_installed", side_effect=lambda _: next(states)),
              patch.object(connector_addons.subprocess, "run", return_value=result) as run,
              contextlib.redirect_stdout(io.StringIO())):
            connector_addons.install_connectors(["snowflake"])
        return run

    def test_installs_into_the_same_python_only_when_missing(self):
        self.install(True, True).assert_not_called()
        command = self.install(False, True).call_args.args[0]
        self.assertIn(connector_addons.sys.executable, command)
        self.assertIn("snowflake-connector-python>=3.15,<5", command)

    def test_failed_install_is_reported(self):
        with self.assertRaisesRegex(ValueError, "CSV and Excel uploads still work"):
            self.install(False, False, returncode=1)

    def test_environment_without_pip_uses_uv_or_explains(self):
        with (patch.object(connector_addons, "find_spec", return_value=None),
              patch.object(connector_addons.shutil, "which", side_effect=["/bin/uv", None])):
            self.assertEqual(connector_addons.install_command(["snowflake"])[:3], ["/bin/uv", "pip", "install"])
            with self.assertRaisesRegex(ValueError, "databricks-sql-connector"):
                connector_addons.install_command(["databricks"])


if __name__ == "__main__":
    unittest.main()
