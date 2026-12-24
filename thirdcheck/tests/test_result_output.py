import csv
import io
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

from thirdcheck.app.result_output import (
    ADDED_COLUMNS,
    FIELDS,
    INPUT_VALUES,
    result_csv_bytes,
    result_rows,
    write_snowflake,
)


class ResultOutputTests(unittest.TestCase):
    def test_plain_flags_preserve_distinct_outcomes(self):
        statuses = ["POTENTIAL_EXCEPTION", "NO_EXCEPTION", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"]
        run = {"report": {"results": [{"status": value} for value in statuses]}}
        rows = result_rows("TCPA-13", run)
        self.assertEqual([row["potential_exception"] for row in rows], ["Y", "N", "N", "N"])
        self.assertEqual([row["outcome"] for row in rows], statuses)

    def test_practice_designation_is_not_a_result_column(self):
        run = {"sample": True, "report": {"results": [{"status": "NO_EXCEPTION"}]}}
        self.assertNotIn("practice_run", FIELDS)
        self.assertEqual(FIELDS[-1], "potential_exception")
        self.assertNotIn("practice_run", result_rows("TCPA-13", run)[0])
        self.assertTrue(run["sample"])

    def test_csv_uses_shared_columns_and_omits_extra_inputs(self):
        run = {"report": {"results": [{"status": "POTENTIAL_EXCEPTION", "subject_id": "C-42", "source_extra": "excluded"}]}}
        content = result_csv_bytes("TCPA-13", run).decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(content))
        self.assertEqual(tuple(reader.fieldnames), FIELDS)
        self.assertEqual(next(reader)["subject_id"], "C-42")
        self.assertNotIn("source_extra", content)

    def test_column_descriptions_cover_the_export(self):
        self.assertEqual(set(INPUT_VALUES) | set(ADDED_COLUMNS), set(FIELDS))
        self.assertFalse(set(INPUT_VALUES) & set(ADDED_COLUMNS))

    def test_export_timestamp_uses_auditor_timezone(self):
        run = {"run_at": "2026-12-23T00:30:00+00:00", "report": {"results": [{"status": "NO_EXCEPTION"}]}}
        row = result_rows("TCPA-13", run, "America/Chicago")[0]
        self.assertEqual(row["run_at_local"], "2026-12-22T18:30:00-06:00")

    def test_snowflake_keeps_the_displayed_target_until_asked_for_a_new_name(self):
        app_source = """
import streamlit as st
from thirdcheck.app.result_output import _destination_name, _write_to_snowflake

test_id = st.session_state.test_id
base = _destination_name(test_id)
_write_to_snowflake(test_id, st.session_state.run, [{}], base, base + "_20261223_0830", "America/Chicago")
"""
        for test_id in ("TCPA-03", "TCPA-13"):
            with self.subTest(test_id=test_id):
                prefix = test_id.replace("-", "_") + "_RESULTS_20261223_"
                original = prefix + "0830"
                existing = [original, prefix + "0831"]

                def record_write(connection, database, schema, name, rows, *, overwrite):
                    self.assertFalse(overwrite)
                    self.assertNotIn(name, existing)
                    existing.append(name)
                    return "query-id"

                with (patch("thirdcheck.app.result_output.table_names", return_value=existing),
                      patch("thirdcheck.app.result_output._local_time") as local_time,
                      patch("thirdcheck.app.result_output.write_snowflake", side_effect=record_write) as write):
                    local_time.return_value = datetime.fromisoformat("2026-12-23T08:30:22-06:00")
                    app = AppTest.from_string(app_source)
                    app.session_state["test_id"] = test_id
                    app.session_state["run"] = {"run_at": "2026-12-23T14:30:00+00:00"}
                    app.session_state["_snowflake"] = {
                        "connection": object(), "database": "BANK",
                        "schema": "AUDIT", "warehouse": "COMPUTE",
                    }
                    app.run()
                    self.assertEqual(app.text_input[0].value, prefix + "0832")

                    app.selectbox[0].set_value(original).run()
                    self.assertEqual(app.text_input[0].value, original)
                    self.assertTrue(next(button for button in app.button if button.label == "Write results to Snowflake").disabled)

                    app.selectbox[0].set_value(None).run()
                    target = prefix + "0832"
                    self.assertEqual(app.text_input[0].value, target)

                    local_time.return_value = datetime.fromisoformat("2026-12-23T08:33:01-06:00")
                    next(button for button in app.button if button.label == "Write results to Snowflake").click().run()
                    self.assertFalse(app.exception)
                    self.assertEqual(write.call_args.args[3], target)
                    self.assertIn(target, app.success[0].value)
                    self.assertEqual(app.text_input[0].value, target)
                    app.run()
                    self.assertIn(target, app.success[0].value)
                    self.assertEqual(app.text_input[0].value, target)
                    self.assertTrue(next(button for button in app.button if button.label == "Write results to Snowflake").disabled)

                    next(button for button in app.button if button.label == "Suggest new table").click().run()
                    self.assertEqual(app.text_input[0].value, prefix + "0833")
                    self.assertEqual(write.call_count, 1)

                    # A name taken by someone else after it was shown must not
                    # be replaced or silently redirected on the next rerun.
                    existing.append(prefix + "0833")
                    app.run()
                    self.assertEqual(app.text_input[0].value, prefix + "0833")
                    self.assertTrue(next(button for button in app.button if button.label == "Write results to Snowflake").disabled)
                    self.assertEqual(write.call_count, 1)

    def test_staged_rows_are_bound_before_replacing_destination(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        rows = result_rows("TCPA-13", {"report": {"results": [
            {"status": "POTENTIAL_EXCEPTION", "subject_id": "C-42", "reason": "Outside hours"}
        ]}})
        write_snowflake(connection, "BANK", "AUDIT", "THIRDCHECK_TCPA_13_RESULTS", rows, overwrite=True)
        commands = cursor.execute.call_args_list
        self.assertTrue(commands[0].args[0].startswith("CREATE TEMPORARY TABLE"))
        self.assertIn("C-42", commands[1].args[1])
        self.assertNotIn("C-42", commands[1].args[0])
        self.assertIn("CREATE OR REPLACE TABLE", commands[2].args[0])
        self.assertEqual(commands[2].args[1][0], '"BANK"."AUDIT"."THIRDCHECK_TCPA_13_RESULTS"')
        self.assertTrue(commands[3].args[0].startswith("DROP TABLE"))

    def test_failed_staging_does_not_publish(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.execute.side_effect = [None, RuntimeError("staging error"), None]
        rows = result_rows("TCPA-13", {"report": {"results": [{"status": "NO_EXCEPTION"}]}})
        with self.assertRaises(RuntimeError):
            write_snowflake(connection, "BANK", "AUDIT", "THIRDCHECK_TCPA_13_RESULTS", rows)
        commands = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertFalse(any(command.startswith("CREATE TABLE") for command in commands))
        self.assertTrue(commands[-1].startswith("DROP TABLE"))


if __name__ == "__main__":
    unittest.main()
