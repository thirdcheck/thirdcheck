import sys
import unittest
from types import ModuleType
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

from thirdcheck.app.connector_addons import connector_installed

CONNECTORS = {
    "snowflake": "Account identifier",
    "databricks": "Workspace host",
}


class ConnectorAddOnTests(unittest.TestCase):
    def sidebar(self, name, installed):
        with patch(f"thirdcheck.app.{name}_source.connector_installed", return_value=installed):
            app = AppTest.from_string(
                f"from thirdcheck.app.{name}_source import connect_sidebar\nconnect_sidebar()").run()
        self.assertFalse(app.exception)
        return app

    def test_missing_add_on_shows_the_install_command_and_asks_for_no_password(self):
        for name in CONNECTORS:
            with self.subTest(name):
                app = self.sidebar(name, installed=False)
                self.assertIn(f"thirdcheck setup --connect {name}", app.info[0].value)
                self.assertEqual(len(app.text_input), 0)

    def test_installed_add_on_offers_sign_in(self):
        for name, first_field in CONNECTORS.items():
            with self.subTest(name):
                app = self.sidebar(name, installed=True)
                self.assertEqual(len(app.info), 0)
                self.assertIn(first_field, [field.label for field in app.text_input])

    def test_missing_parent_package_counts_as_not_installed(self):
        self.assertFalse(connector_installed("no_such_package.connector"))

    def test_databricks_connection_limits_retries_and_sends_no_telemetry(self):
        package = ModuleType("databricks")
        package.sql = MagicMock()
        package.sql.connect.side_effect = RuntimeError("secret-token rejected")
        with (patch.dict(sys.modules, {"databricks": package, "databricks.sql": package.sql}),
              patch("thirdcheck.app.databricks_source.connector_installed", return_value=True)):
            app = AppTest.from_string(
                "from thirdcheck.app.databricks_source import connect_sidebar\nconnect_sidebar()").run()
            for field, value in zip(app.text_input, ("https://dbc-1.cloud.databricks.com/",
                                                     "/sql/1.0/warehouses/a", "secret-token")):
                field.input(value)
            app.button[0].click().run()
        options = package.sql.connect.call_args.kwargs
        self.assertEqual(options["server_hostname"], "dbc-1.cloud.databricks.com")
        self.assertLessEqual(options["_retry_stop_after_attempts_duration"], 120)
        self.assertIs(options["enable_telemetry"], False)
        self.assertIn("may still be starting", app.error[0].value)
        self.assertNotIn("secret-token", app.error[0].value)


if __name__ == "__main__":
    unittest.main()
