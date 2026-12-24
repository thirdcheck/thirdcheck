import contextlib
import io
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from thirdcheck import launcher
from thirdcheck.app.engagement_store import data_directory, user_data_directory
from thirdcheck.cli import main

PROJECT = Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    def test_launcher_settings_match_the_streamlit_config(self):
        config = tomllib.loads((PROJECT / ".streamlit/config.toml").read_text())
        flat = {f"{section}.{key}": value for section, values in config.items() for key, value in values.items()}
        expected = {key: str(value).lower() if isinstance(value, bool) else str(value) for key, value in flat.items()}
        self.assertEqual(launcher.OPTIONS, expected)

    def test_app_only_listens_on_this_computer(self):
        command = launcher.command(8600)
        self.assertEqual(command[command.index("--server.address") + 1], "127.0.0.1")
        self.assertEqual(command[command.index("--server.port") + 1], "8600")
        self.assertTrue(launcher.APP.is_file())

    def test_missing_app_components_are_explained(self):
        error = io.StringIO()
        with patch("importlib.util.find_spec", return_value=None), contextlib.redirect_stderr(error):
            self.assertEqual(main(["app"]), 2)
        self.assertIn('pip install --upgrade thirdcheck', error.getvalue())

    def test_data_connections_are_optional(self):
        project = tomllib.loads((PROJECT / "pyproject.toml").read_text())["project"]
        self.assertFalse([item for item in project["dependencies"] if "snowflake" in item or "databricks" in item])
        self.assertLessEqual({"snowflake", "databricks"}, set(project["optional-dependencies"]))

    def test_busy_port_is_explained(self):
        error = io.StringIO()
        with patch.object(launcher, "port_in_use", return_value=True), contextlib.redirect_stderr(error):
            self.assertEqual(main(["app"]), 2)
        self.assertIn("--port 8502", error.getvalue())

    def test_installed_copy_saves_work_outside_the_package(self):
        with tempfile.TemporaryDirectory() as site_packages:
            self.assertEqual(data_directory(site_packages, {}), user_data_directory({}))
        home = Path("/home/a")
        self.assertEqual(user_data_directory({}, "darwin", home), home / "Library/Application Support/ThirdCheck")
        self.assertEqual(user_data_directory({}, "win32", home), home / "AppData/Local/ThirdCheck")
        self.assertEqual(user_data_directory({}, "linux", home), home / ".local/share/thirdcheck")

    def test_sample_audit_can_be_saved_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "sample.json")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["sample", "--output", target]), 0)
                self.assertEqual(main(["run", "--input", target, "--output", os.path.join(folder, "out")]), 0)
                self.assertEqual(main(["sample", "--output", target]), 2)


if __name__ == "__main__":
    unittest.main()
