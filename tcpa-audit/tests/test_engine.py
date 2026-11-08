import json
import unittest
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

from regaudit import list_tests, load_catalog, run_audit
from regaudit.engine import instant

ROOT = Path(__file__).resolve().parents[1]


class AuditTests(unittest.TestCase):
    def setUp(self):
        example = json.loads((ROOT / "examples/tcpa-bank.json").read_text())
        self.bundle = deepcopy(example)
        for table in ("communications", "consents", "dnc_checks"):
            self.bundle[table] = self.bundle[table][:1]
        self.bundle["suppressions"] = []
        self.bundle["reconciliation"]["expected_contacts"] = 1
        self.contact = self.bundle["communications"][0]

    def result(self, test):
        return next(
            r for r in run_audit(self.bundle)["results"] if r["test_id"] == test
        )

    def assert_status(self, test, status):
        self.assertEqual(self.result(test)["status"], status)

    def test_clean_metadata_is_not_a_compliance_opinion(self):
        report = run_audit(self.bundle)
        self.assertEqual(report["summary"], {"NO_EXCEPTION": 5})
        self.assertEqual(
            report["population"]["full_population_assurance"], "NOT_ESTABLISHED"
        )
        self.assertEqual(
            sum(c["execution"] == "NOT_EXECUTED" for c in report["coverage"]), 24
        )

    def test_sample_expected_findings_and_gaps(self):
        report = run_audit(json.loads((ROOT / "examples/tcpa-bank.json").read_text()))
        self.assertEqual(report["unique_contacts_with_potential_exceptions"], 5)
        self.assertEqual(
            report["summary"],
            {
                "NO_EXCEPTION": 32,
                "POTENTIAL_EXCEPTION": 5,
                "INSUFFICIENT_DATA": 2,
                "REVIEW_REQUIRED": 1,
            },
        )

    def test_hours_boundaries(self):
        for value, expected in [
            ("11:59:59", "POTENTIAL_EXCEPTION"),
            ("12:00:00", "NO_EXCEPTION"),
            ("01:00:00", "NO_EXCEPTION"),
            ("01:00:00.000001", "POTENTIAL_EXCEPTION"),
        ]:
            with self.subTest(value=value):
                self.contact["occurred_at"] = f"2026-10-15T{value}Z"
                self.assert_status("TCPA-13", expected)

    def test_daylight_saving_switch(self):
        for stamp, expected in [
            ("2026-03-07T12:30:00Z", "POTENTIAL_EXCEPTION"),
            ("2026-03-08T12:30:00Z", "NO_EXCEPTION"),
            ("2026-11-01T12:30:00Z", "POTENTIAL_EXCEPTION"),
        ]:
            with self.subTest(stamp=stamp):
                self.contact["occurred_at"] = stamp
                self.assert_status("TCPA-13", expected)

    def test_missing_or_invalid_timezone_is_not_clean(self):
        for value in (None, "not/a-zone", "../UTC"):
            with self.subTest(value=value):
                self.contact["recipient_timezone"] = value
                self.assert_status("TCPA-13", "INSUFFICIENT_DATA")

    def test_timezone_requires_location_evidence(self):
        del self.contact["timezone_evidence_ref"]
        self.assert_status("TCPA-13", "INSUFFICIENT_DATA")

    def test_naive_and_invalid_timestamps_block_all_checks(self):
        for value in ("2026-10-15T18:00:00", "not-a-time", None):
            with self.subTest(value=value):
                self.contact["occurred_at"] = value
                self.assertEqual(
                    run_audit(self.bundle)["summary"], {"INSUFFICIENT_DATA": 5}
                )

    def test_event_dates_cannot_silently_cross_pack_boundary(self):
        for stamp in ("2026-01-05T23:59:59Z", "2026-11-25T00:00:00Z"):
            with self.subTest(stamp=stamp):
                self.contact["occurred_at"] = stamp
                self.assertEqual(
                    run_audit(self.bundle)["summary"], {"INSUFFICIENT_DATA": 5}
                )
        self.contact["occurred_at"] = "2026-11-24T18:00:00Z"
        self.assert_status("TCPA-13", "NO_EXCEPTION")

    def test_unknown_scope_not_assumed_applicable(self):
        self.contact["applicability"].pop("TCPA-13")
        self.assert_status("TCPA-13", "REVIEW_REQUIRED")

    def test_exclusion_requires_evidence(self):
        self.contact["applicability"]["TCPA-13"] = {"decision": "no"}
        self.assert_status("TCPA-13", "INSUFFICIENT_DATA")
        self.contact["applicability"]["TCPA-13"]["evidence_ref"] = "review://exclusion"
        self.assert_status("TCPA-13", "NOT_APPLICABLE")

    def test_missing_contact_evidence_blocks_results(self):
        del self.contact["evidence_ref"]
        self.assertEqual(run_audit(self.bundle)["summary"], {"INSUFFICIENT_DATA": 5})

    def test_missing_consent_in_complete_history_flags(self):
        self.bundle["consents"] = []
        self.assert_status("TCPA-04", "POTENTIAL_EXCEPTION")

    def test_incomplete_consent_history_blocks_inference(self):
        self.bundle["consents"] = []
        self.bundle["completeness"]["consents"]["complete"] = False
        self.assert_status("TCPA-04", "INSUFFICIENT_DATA")

    def test_consent_must_precede_contact(self):
        row = self.bundle["consents"][0]
        row["valid_from"] = "2026-10-15T18:00:00Z"
        self.assert_status("TCPA-04", "REVIEW_REQUIRED")
        row["valid_from"] = "2026-10-15T18:00:01Z"
        self.assert_status("TCPA-04", "POTENTIAL_EXCEPTION")

    def test_consent_end_is_exclusive(self):
        self.bundle["consents"][0]["valid_to"] = self.contact["occurred_at"]
        self.assert_status("TCPA-04", "POTENTIAL_EXCEPTION")

    def test_consent_matches_entity_recipient_channel_and_purpose(self):
        original = deepcopy(self.bundle["consents"][0])
        for field, value in [
            ("caller_id", "OTHER-BANK"),
            ("recipient_id", "OTHER-RECIPIENT"),
            ("channels", ["sms"]),
            ("purposes", ["servicing"]),
        ]:
            with self.subTest(field=field):
                self.bundle["consents"][0] = {**original, field: value}
                self.assert_status("TCPA-04", "POTENTIAL_EXCEPTION")

    def test_express_does_not_satisfy_written(self):
        self.bundle["consents"][0]["level"] = "express"
        self.assert_status("TCPA-04", "POTENTIAL_EXCEPTION")
        self.contact["required_consent"] = "express"
        self.assert_status("TCPA-04", "NO_EXCEPTION")

    def test_pending_consent_requires_review(self):
        self.bundle["consents"][0]["review_status"] = "pending"
        self.assert_status("TCPA-04", "REVIEW_REQUIRED")

    def test_malformed_consent_is_not_clean(self):
        self.bundle["consents"][0]["valid_to"] = "2026-01-01T00:00:00Z"
        self.assert_status("TCPA-04", "INSUFFICIENT_DATA")

    def add_suppression(self):
        self.bundle["suppressions"] = [
            {
                "id": "S1",
                "caller_id": "BANK-A",
                "recipient_id": "CUSTOMER-1",
                "channels": ["voice"],
                "purposes": ["marketing"],
                "valid_from": self.contact["occurred_at"],
                "valid_to": None,
                "evidence_ref": "request://1",
            }
        ]

    def test_suppression_start_inclusive_despite_consent(self):
        self.add_suppression()
        self.assert_status("TCPA-04", "NO_EXCEPTION")
        self.assert_status("TCPA-09", "POTENTIAL_EXCEPTION")

    def test_suppression_end_exclusive(self):
        self.add_suppression()
        row = self.bundle["suppressions"][0]
        row["valid_from"] = "2026-10-01T00:00:00Z"
        row["valid_to"] = self.contact["occurred_at"]
        self.assert_status("TCPA-09", "NO_EXCEPTION")

    def test_suppression_does_not_cross_purpose_or_entity(self):
        self.add_suppression()
        self.bundle["suppressions"][0]["purposes"] = ["servicing"]
        self.assert_status("TCPA-09", "NO_EXCEPTION")
        self.bundle["suppressions"][0]["purposes"] = ["marketing"]
        self.bundle["suppressions"][0]["caller_id"] = "OTHER-BANK"
        self.assert_status("TCPA-09", "NO_EXCEPTION")

    def test_suppression_completeness_required(self):
        del self.bundle["completeness"]["suppressions"]
        self.assert_status("TCPA-09", "INSUFFICIENT_DATA")

    def test_dnc_listed_and_approved_exceptions(self):
        row = self.bundle["dnc_checks"][0]
        row["is_listed"] = True
        self.assert_status("TCPA-10", "POTENTIAL_EXCEPTION")
        row["exception_status"] = "pending"
        self.assert_status("TCPA-10", "REVIEW_REQUIRED")
        row["exception_status"] = "approved"
        self.assert_status("TCPA-10", "INSUFFICIENT_DATA")
        row["exception_evidence_ref"] = "review://exception/1"
        self.assert_status("TCPA-10", "NO_EXCEPTION")

    def test_stale_dnc_cannot_support_clear_screen(self):
        row = self.bundle["dnc_checks"][0]
        row["snapshot_at"] = "2026-09-01T00:00:00Z"
        self.assert_status("TCPA-10", "INSUFFICIENT_DATA")
        self.assert_status("TCPA-11", "POTENTIAL_EXCEPTION")

    def test_dnc_freshness_boundary(self):
        row = self.bundle["dnc_checks"][0]
        at = instant(self.contact["occurred_at"])
        row["snapshot_at"] = (at - timedelta(days=31)).isoformat()
        self.assert_status("TCPA-11", "NO_EXCEPTION")
        row["snapshot_at"] = (at - timedelta(days=31, microseconds=1)).isoformat()
        self.assert_status("TCPA-11", "POTENTIAL_EXCEPTION")

    def test_dnc_future_evidence_rejected(self):
        row = self.bundle["dnc_checks"][0]
        row["checked_at"] = "2026-10-16T00:00:00Z"
        self.assert_status("TCPA-10", "INSUFFICIENT_DATA")
        self.assert_status("TCPA-11", "INSUFFICIENT_DATA")

    def test_string_false_is_not_boolean(self):
        self.bundle["dnc_checks"][0]["is_listed"] = "false"
        self.assert_status("TCPA-10", "INSUFFICIENT_DATA")

    def test_duplicate_dnc_results_are_not_arbitrarily_selected(self):
        duplicate = deepcopy(self.bundle["dnc_checks"][0])
        duplicate["id"] = "DNC-DUPLICATE"
        self.bundle["dnc_checks"].append(duplicate)
        self.assert_status("TCPA-10", "INSUFFICIENT_DATA")

    def test_duplicate_ids_and_orphan_keys_reject_run(self):
        self.bundle["communications"].append(deepcopy(self.contact))
        with self.assertRaisesRegex(ValueError, "Duplicate id"):
            run_audit(self.bundle)
        self.bundle["communications"].pop()
        self.bundle["dnc_checks"][0]["contact_id"] = "MISSING"
        with self.assertRaisesRegex(ValueError, "orphan"):
            run_audit(self.bundle)

    def test_absent_table_cannot_be_declared_complete(self):
        del self.bundle["consents"]
        with self.assertRaisesRegex(ValueError, "table is absent"):
            run_audit(self.bundle)

    def test_empty_population_never_reports_execution(self):
        self.bundle["communications"] = []
        self.bundle["dnc_checks"] = []
        report = run_audit(self.bundle)
        self.assertEqual(
            report["population"]["count_reconciliation"], "EMPTY_POPULATION"
        )
        self.assertTrue(
            all(c["execution"] == "NOT_EXECUTED" for c in report["coverage"])
        )

    def test_count_mismatch_does_not_prevent_exception_detection(self):
        self.bundle["reconciliation"]["expected_contacts"] = 100
        self.bundle["consents"] = []
        report = run_audit(self.bundle)
        self.assertEqual(report["population"]["count_reconciliation"], "COUNT_MISMATCH")
        self.assertEqual(report["unique_contacts_with_potential_exceptions"], 1)

    def test_reconciliation_needs_reference(self):
        del self.bundle["reconciliation"]["evidence_ref"]
        self.assertEqual(
            run_audit(self.bundle)["population"]["count_reconciliation"], "UNRECONCILED"
        )

    def test_coverage_does_not_hide_unknowns(self):
        self.contact["applicability"].pop("TCPA-13")
        report = run_audit(self.bundle)
        coverage = next(c for c in report["coverage"] if c["test_id"] == "TCPA-13")
        self.assertEqual(coverage["assessment_coverage"], 0.0)

    def test_input_not_mutated_and_hashes_reproducible(self):
        before = deepcopy(self.bundle)
        one, two = run_audit(self.bundle), run_audit(self.bundle)
        self.assertEqual(self.bundle, before)
        for key in ("input_sha256", "pack_sha256", "code_sha256", "results"):
            self.assertEqual(one[key], two[key])
        self.contact["purpose"] = "servicing"
        self.assertNotEqual(one["input_sha256"], run_audit(self.bundle)["input_sha256"])

    def test_catalog_sources_and_implementation_are_explicit(self):
        catalog = load_catalog()
        self.assertEqual(len(list_tests()), 29)
        self.assertEqual(len(list_tests(implemented_only=True)), 5)
        self.assertEqual(len({t["id"] for t in catalog["tests"]}), 29)
        for test in catalog["tests"]:
            self.assertTrue(test["steps"])
            self.assertTrue(set(test["source_ids"]).issubset(catalog["sources"]))
        with self.assertRaises(ValueError):
            load_catalog("made-up-regulation")


if __name__ == "__main__":
    unittest.main()
