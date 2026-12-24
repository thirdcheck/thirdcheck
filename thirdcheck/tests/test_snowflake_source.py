import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

SOURCE = """
from thirdcheck.app.snowflake_source import connect_sidebar
connect_sidebar()
"""


class SnowflakeAddOnTests(unittest.TestCase):
    def sidebar(self, installed):
        with patch("thirdcheck.app.snowflake_source.connector_installed", return_value=installed):
            app = AppTest.from_string(SOURCE).run()
        self.assertFalse(app.exception)
        return app

    def test_missing_add_on_shows_the_install_command_and_asks_for_no_password(self):
        app = self.sidebar(installed=False)
        self.assertIn('thirdcheck[app,snowflake]', app.info[0].value)
        self.assertEqual(len(app.text_input), 0)

    def test_installed_add_on_offers_sign_in(self):
        app = self.sidebar(installed=True)
        self.assertEqual(len(app.info), 0)
        self.assertIn("Account identifier", [field.label for field in app.text_input])


if __name__ == "__main__":
    unittest.main()
