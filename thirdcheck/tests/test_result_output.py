import csv
import io
import json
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
    write_databricks,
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

    def test_warehouse_shows_only_the_receipt_until_the_auditor_exports_again(self):
        app_source = """
import streamlit as st
from thirdcheck.app.result_output import render_result_output

render_result_output(st.session_state.test_id, st.session_state.run)
"""

        def button(app, label):
            return next(item for item in app.button if item.label == label)

        def check_receipt(app, target):
            self.assertFalse(app.exception)
            self.assertFalse(app.text_input)
            self.assertFalse(app.selectbox)
            self.assertEqual([item.label for item in app.button], ["Export again"])
            self.assertEqual(app.success[0].value, f"Results saved to {destination}")
            self.assertEqual([item.proto.code_text for item in app.get("code")],
                             [f"{mark}{namespace}{mark}.{mark}{schema}{mark}.{mark}{target}{mark}"])
            self.assertTrue(any(item.value == "1 row written" for item in app.caption))

        for test_id, destination in (("TCPA-03", "Snowflake"), ("TCPA-13", "Databricks")):
            with self.subTest(test_id=test_id, destination=destination):
                provider = destination.lower()
                snowflake = provider == "snowflake"
                mark, namespace, schema = ('"', "BANK", "AUDIT") if snowflake else ("`", "bank", "audit")
                write_label = f"Write results to {destination}"
                listing = "table_names" if snowflake else "databricks_table_names"
                prefix = test_id.replace("-", "_") + "_RESULTS_20261223_"
                if not snowflake:
                    prefix = prefix.lower()
                original = prefix + "0830"
                existing = [original, prefix + "0831"]

                def record_write(connection, parent, schema, name, rows, *, overwrite):
                    self.assertEqual(overwrite, name in existing)
                    if not overwrite:
                        existing.append(name)
                    return "query-id"

                with (patch(f"thirdcheck.app.result_output.{listing}", return_value=existing),
                      patch("thirdcheck.app.result_output._local_time") as local_time,
                      patch(f"thirdcheck.app.result_output.write_{provider}", side_effect=record_write) as write):
                    local_time.return_value = datetime.fromisoformat("2026-12-23T08:30:22-06:00")
                    app = AppTest.from_string(app_source)
                    app.session_state["test_id"] = test_id
                    app.session_state["run"] = {
                        "run_at": "2026-12-23T14:30:00+00:00",
                        "report": {"results": [{"status": "NO_EXCEPTION"}]},
                    }
                    connection = {
                        "connection": object(), "database" if snowflake else "catalog": namespace,
                        "schema": schema,
                    }
                    if snowflake:
                        connection["warehouse"] = "COMPUTE"
                    app.session_state[f"_{provider}"] = connection
                    app.run()
                    app.radio(key=f"result_output_{test_id}").set_value(destination).run()
                    self.assertEqual(app.text_input[0].value, prefix + "0832")

                    app.selectbox[0].set_value(original).run()
                    self.assertEqual(app.text_input[0].value, original)
                    self.assertTrue(button(app, write_label).disabled)

                    app.selectbox[0].set_value(None).run()
                    target = prefix + "0832"
                    self.assertEqual(app.text_input[0].value, target)

                    local_time.return_value = datetime.fromisoformat("2026-12-23T08:33:01-06:00")
                    button(app, write_label).click().run()
                    self.assertEqual(write.call_args.args[3], target)
                    check_receipt(app, target)
                    app.run()
                    check_receipt(app, target)

                    button(app, "Export again").click().run()
                    self.assertEqual(app.text_input[0].value, prefix + "0833")
                    self.assertEqual(write.call_count, 1)

                    # A name taken by someone else after it was shown must not
                    # be replaced or silently redirected on the next rerun.
                    existing.append(prefix + "0833")
                    app.run()
                    self.assertEqual(app.text_input[0].value, prefix + "0833")
                    self.assertTrue(button(app, write_label).disabled)
                    self.assertEqual(write.call_count, 1)

                    reopened = AppTest.from_string(app_source)
                    for state_key in ("test_id", "run"):
                        reopened.session_state[state_key] = app.session_state[state_key]
                    local_time.return_value = datetime.fromisoformat("2026-12-23T09:12:00-06:00")
                    reopened.run()
                    self.assertEqual(reopened.radio(key=f"result_output_{test_id}").value, destination)
                    check_receipt(reopened, target)
                    button(reopened, "Export again").click().run()
                    self.assertTrue(any(f"Connect to {destination} first" in item.value for item in reopened.info))
                    reopened.session_state[f"_{provider}"] = connection
                    reopened.run()
                    self.assertEqual(reopened.text_input[0].value, prefix + "0912")
                    button(reopened, write_label).click().run()
                    self.assertEqual(write.call_count, 2)
                    check_receipt(reopened, prefix + "0912")

                    button(reopened, "Export again").click().run()
                    reopened.selectbox[0].set_value(original).run()
                    self.assertTrue(button(reopened, write_label).disabled)
                    reopened.checkbox[0].check().run()
                    button(reopened, write_label).click().run()
                    self.assertEqual(write.call_count, 3)
                    self.assertTrue(write.call_args.kwargs["overwrite"])
                    check_receipt(reopened, original)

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

    def test_databricks_stages_bound_batches_and_publishes_once(self):
        for overwrite in (False, True):
            with self.subTest(overwrite=overwrite):
                connection = MagicMock()
                cursor = connection.cursor.return_value.__enter__.return_value
                cursor.query_id = "publish-query-id"
                rows = result_rows("TCPA-13", {"report": {"results": [
                    {"status": "POTENTIAL_EXCEPTION", "subject_id": "C-'42",
                     "reason": "Outside hours", "evidence_refs": ["Call 42"]}
                ] * 501}})
                result = write_databricks(connection, "main", "audit", "tcpa_13_results",
                                          rows, overwrite=overwrite)
                self.assertEqual(result, "publish-query-id")
                create, first, second, publish, drop = cursor.execute.call_args_list
                self.assertTrue(create.args[0].startswith("CREATE TEMPORARY TABLE"))
                self.assertIn("potential_exception STRING", create.args[0])
                for call, count in ((first, 500), (second, 1)):
                    statement, params = call.args
                    self.assertNotIn("C-'42", statement)
                    values = json.loads(params[0])
                    self.assertEqual(len(values), count)
                    self.assertEqual(values[0]["subject_id"], "C-'42")
                    self.assertEqual(json.loads(values[0]["evidence_refs"]), ["Call 42"])
                    self.assertEqual(values[0]["potential_exception"], "Y")
                    self.assertIsNone(values[0]["event_date"])
                command = "CREATE OR REPLACE TABLE" if overwrite else "CREATE TABLE"
                self.assertTrue(publish.args[0].startswith(
                    f"{command} `main`.`audit`.`tcpa_13_results` USING DELTA AS SELECT"))
                self.assertTrue(drop.args[0].startswith("DROP TABLE IF EXISTS `thirdcheck_stage_"))

    def test_databricks_does_not_publish_after_a_failed_insert(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.execute.side_effect = [None, RuntimeError("staging error"), None]
        rows = result_rows("TCPA-13", {"report": {"results": [{"status": "NO_EXCEPTION"}]}})
        with self.assertRaisesRegex(RuntimeError, "staging error"):
            write_databricks(connection, "main", "audit", "tcpa_13_results", rows, overwrite=True)
        commands = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(commands[-1].startswith("DROP TABLE"))
        self.assertFalse(any("USING DELTA" in command for command in commands))


if __name__ == "__main__":
    unittest.main()
