import json
import unittest
from copy import deepcopy
from datetime import date
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from thirdcheck import run_audit
from thirdcheck.workspace import (
    TABLE_FIELDS,
    bundle_from_tables,
    export_workpapers,
    flatten_bundle,
    map_rows,
    period_issues,
    read_table,
    readiness,
    review_record,
    templates_zip,
    validate_bundle,
)

ROOT = Path(__file__).resolve().parents[1]


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.bundle = json.loads((ROOT / "thirdcheck/examples/tcpa-bank.json").read_text())

    def test_sample_csv_roundtrip_preserves_all_five_results(self):
        with ZipFile(BytesIO(templates_zip(self.bundle))) as archive:
            tables = {
                name: read_table(archive.read(f"{name}.csv"), f"{name}.csv")[1]
                for name in TABLE_FIELDS
            }
        reconstructed = bundle_from_tables(
            tables, self.bundle["completeness"], self.bundle["reconciliation"]
        )
        self.assertEqual(
            run_audit(reconstructed)["results"], run_audit(self.bundle)["results"]
        )

    def test_blank_templates_have_headers_but_no_assertions(self):
        with ZipFile(BytesIO(templates_zip())) as archive:
            headers, rows = read_table(
                archive.read("communications.csv"), "communications.csv"
            )
        self.assertEqual(headers, TABLE_FIELDS["communications"])
        self.assertEqual(rows, [])

    def test_column_mapping_preserves_identifier_text(self):
        headers, rows = read_table(
            b"Call Number,Customer\n000123,000045\n", "contacts.csv"
        )
        self.assertEqual(
            map_rows(rows, {"id": "Call Number", "recipient_id": "Customer"}),
            [{"id": "000123", "recipient_id": "000045"}],
        )

    def test_ambiguous_or_ragged_csv_is_rejected(self):
        for payload in (b"id,id\n1,2\n", b"id,\n1,2\n", b"id,name\n1\n", b""):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                read_table(payload, "input.csv")
        with self.assertRaises(ValueError):
            map_rows([{"x": "1"}], {"id": "x", "caller_id": "x"})

    def test_missing_applicability_and_completeness_never_become_clean(self):
        tables = flatten_bundle(self.bundle)
        for row in tables["communications"]:
            row.pop("TCPA-13_decision")
        reconstructed = bundle_from_tables(tables, {}, {})
        results = run_audit(reconstructed)["results"]
        self.assertTrue(
            all(
                r["status"] == "REVIEW_REQUIRED"
                for r in results
                if r["test_id"] == "TCPA-13"
            )
        )
        self.assertFalse(any(r["status"] == "NO_EXCEPTION" for r in results))

    def test_boolean_text_is_explicit(self):
        tables = flatten_bundle(self.bundle)
        tables["dnc_checks"][0]["is_listed"] = "not sure"
        with self.assertRaisesRegex(ValueError, "true or false"):
            bundle_from_tables(tables, {}, {})

    def test_control_total_integer_is_explicit(self):
        tables = flatten_bundle(self.bundle)
        tables["control_totals"][0]["expected_count"] = "seven"
        with self.assertRaisesRegex(ValueError, "nonnegative integer"):
            bundle_from_tables(tables, {}, {})

    def test_period_check_never_silently_drops_contacts(self):
        before = deepcopy(self.bundle)
        self.assertEqual(
            period_issues(self.bundle, date(2026, 10, 1), date(2026, 10, 31)), []
        )
        self.assertTrue(
            period_issues(self.bundle, date(2026, 10, 1), date(2026, 10, 14))
        )
        self.assertEqual(self.bundle, before)

    def test_validation_handles_bad_reconciliation_before_preview(self):
        for value in (None, [], {"expected_contacts": True}, {"expected_contacts": -1}):
            self.bundle["reconciliation"] = value
            with self.assertRaises(ValueError):
                validate_bundle(self.bundle)

    def test_preview_tolerates_bad_record_facts(self):
        self.bundle["communications"][0]["applicability"] = None
        self.bundle["consents"][0]["channels"] = [123]
        flatten_bundle(self.bundle)
        self.assertTrue(readiness(self.bundle))
        self.assertGreater(run_audit(self.bundle)["summary"]["INSUFFICIENT_DATA"], 0)

    def test_subset_selection_executes_only_requested_checks(self):
        report = run_audit(self.bundle, test_ids=["TCPA-13"])
        self.assertEqual(len(report["results"]), 8)
        self.assertEqual(report["unique_contacts_with_potential_exceptions"], 1)
        self.assertEqual(
            sum(c["execution"] == "EXECUTED" for c in report["coverage"]), 1
        )
        for value in ([], ["TCPA-01"], ["TCPA-13", "TCPA-13"]):
            with self.assertRaises(ValueError):
                run_audit(self.bundle, test_ids=value)

    def test_review_requires_identity_and_rationale(self):
        for reviewer, note in (("", "reason"), ("A", "")):
            with self.assertRaises(ValueError):
                review_record("TCPA-04", "C003", "Confirmed exception", reviewer, note)

    def test_export_preserves_original_result_and_review_history(self):
        report = run_audit(self.bundle)
        original = deepcopy(report)
        review = review_record(
            "TCPA-04",
            "C003",
            "Explained / no finding",
            "Demo reviewer",
            "=Untrusted spreadsheet formula",
        )
        data = export_workpapers(
            report, self.bundle, {"name": "Test"}, [review], [review]
        )
        with ZipFile(BytesIO(data)) as archive:
            self.assertEqual(json.loads(archive.read("audit.json")), original)
            self.assertEqual(json.loads(archive.read("review-history.json")), [review])
            self.assertIn(
                "'=Untrusted", archive.read("review-notes.csv").decode("utf-8-sig")
            )
        self.assertEqual(report, original)

    def test_excel_preserves_values_and_rejects_formulas(self):
        try:
            from openpyxl import Workbook
        except ImportError:
            self.skipTest("Install app dependencies to test Excel uploads")
        book = Workbook()
        book.active.append(["id", "occurred_at"])
        book.active.append(["0001", "2026-10-15T18:00:00Z"])
        data = BytesIO()
        book.save(data)
        self.assertEqual(read_table(data.getvalue(), "test.xlsx")[1][0]["id"], "0001")
        book.active["A2"] = "=1+1"
        data = BytesIO()
        book.save(data)
        with self.assertRaisesRegex(ValueError, "formulas"):
            read_table(data.getvalue(), "test.xlsx")


if __name__ == "__main__":
    unittest.main()
