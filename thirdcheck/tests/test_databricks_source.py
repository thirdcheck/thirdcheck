import unittest

from thirdcheck.app.databricks_source import (
    clean_host,
    clean_http_path,
    fetch_csv,
    quote,
    table_names,
)
from thirdcheck.app.upload_state import AttachedFile, remember_upload


class FakeCursor:
    def __init__(self, columns, rows):
        self.description = [(name,) for name in columns]
        self.rows = rows
        self.query_id = "q-1"
        self.statement = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, statement):
        self.statement = statement

    def tables(self, catalog_name, schema_name):
        self.args = (catalog_name, schema_name)

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, columns, rows):
        self.cursor_ = FakeCursor(columns, rows)

    def cursor(self):
        return self.cursor_


class DatabricksSourceTests(unittest.TestCase):
    def test_quotes_identifiers(self):
        self.assertEqual(quote("main", "a`b", "t"), "`main`.`a``b`.`t`")

    def test_accepts_pasted_workspace_url_and_rejects_bad_values(self):
        self.assertEqual(clean_host("https://dbc-1.cloud.databricks.com/"), "dbc-1.cloud.databricks.com")
        self.assertEqual(clean_host("evil host"), "")
        self.assertEqual(clean_http_path("/sql/1.0/warehouses/abc"), "/sql/1.0/warehouses/abc")
        self.assertEqual(clean_http_path("sql/1.0"), "")

    def test_lists_distinct_sorted_table_names(self):
        connection = FakeConnection(["TABLE_CAT", "TABLE_NAME"], [("m", "b"), ("m", "a"), ("m", "b")])
        self.assertEqual(table_names(connection, "m", "s"), ["a", "b"])

    def test_ignores_tables_from_schemas_matched_by_wildcard(self):
        connection = FakeConnection(["TABLE_SCHEM", "TABLE_NAME"],
                                    [("audit_1", "calls"), ("auditx1", "other")])
        self.assertEqual(table_names(connection, "m", "audit_1"), ["calls"])

    def test_fetch_csv_lowercases_headers_and_returns_query_id(self):
        connection = FakeConnection(["ID", "NOTE"], [(1, None), (2, "x")])
        data, query_id = fetch_csv(connection, quote("m", "s", "t"))
        self.assertEqual(data.decode().splitlines(), ["id,note", "1,", "2,x"])
        self.assertEqual(query_id, "q-1")
        self.assertIn("FROM `m`.`s`.`t` LIMIT", connection.cursor_.statement)

    def test_saved_table_keeps_its_connector_reference(self):
        metadata = {"source": "databricks", "source_table": "`m`.`s`.`t`",
                    "source_account": "host", "query_id": "q-1"}
        state = {}
        remember_upload(state, "TCPA-03", "primary", AttachedFile("m.s.t.csv", b"id\n1\n", metadata))
        restored = remember_upload(state, "TCPA-03", "primary", None)
        self.assertTrue(restored.from_connector)
        self.assertEqual(f"{restored.reference_scheme}://{restored.name}", "databricks://m.s.t")
        uploaded = AttachedFile("calls.csv", b"")
        self.assertEqual(f"{uploaded.reference_scheme}://{uploaded.name}", "upload://calls.csv")


if __name__ == "__main__":
    unittest.main()
