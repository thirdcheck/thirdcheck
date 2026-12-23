import json
import unittest
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path

from thirdcheck import list_tests, load_catalog, run_audit
from thirdcheck.engine import instant

ROOT = Path(__file__).resolve().parents[1]


class AuditTests(unittest.TestCase):
    def setUp(self):
        example = json.loads((ROOT / "thirdcheck/examples/tcpa-bank.json").read_text())
        self.bundle = deepcopy(example)
        for table in ("communications", "consents", "dnc_checks"):
            self.bundle[table] = self.bundle[table][:1]
        self.bundle["suppressions"] = []
        self.bundle["control_totals"] = [
            {**self.bundle["control_totals"][0], "expected_count": 1}
        ]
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
        self.assertEqual(report["summary"], {"NO_EXCEPTION": 6})
        self.assertEqual(
            report["population"]["full_population_assurance"], "NOT_ESTABLISHED"
        )
        self.assertEqual(
            sum(c["execution"] == "NOT_EXECUTED" for c in report["coverage"]), 23
        )

    def test_sample_expected_findings_and_gaps(self):
        report = run_audit(json.loads((ROOT / "thirdcheck/examples/tcpa-bank.json").read_text()))
        self.assertEqual(report["unique_contacts_with_potential_exceptions"], 5)
        self.assertEqual(
            report["summary"],
            {
                "NO_EXCEPTION": 33,
                "POTENTIAL_EXCEPTION": 7,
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
        comm_checks = ["TCPA-04", "TCPA-09", "TCPA-10", "TCPA-11", "TCPA-13"]
        for value in ("2026-10-15T18:00:00", "not-a-time", None):
            with self.subTest(value=value):
                self.contact["occurred_at"] = value
                self.assertEqual(
                    run_audit(self.bundle, test_ids=comm_checks)["summary"],
                    {"INSUFFICIENT_DATA": 5},
                )
                tcpa02 = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
                self.assertTrue(any(r["status"] == "INSUFFICIENT_DATA" for r in tcpa02))
                self.assertFalse(any(r["status"] == "NO_EXCEPTION" for r in tcpa02))

    def test_event_dates_cannot_silently_cross_pack_boundary(self):
        comm_checks = ["TCPA-04", "TCPA-09", "TCPA-10", "TCPA-11", "TCPA-13"]
        for stamp in ("2024-12-31T23:59:59Z", "2026-12-23T00:00:00Z"):
            with self.subTest(stamp=stamp):
                self.contact["occurred_at"] = stamp
                result = run_audit(self.bundle, test_ids=comm_checks)
                self.assertEqual(result["summary"], {"REVIEW_REQUIRED": 4, "NO_EXCEPTION": 1})
                for item in result["results"]:
                    if item["test_id"] == "TCPA-09":
                        self.assertEqual(item["rule_version"], "TCPA-09-data-v1")
                    else:
                        self.assertEqual(item["rule_version"], "UNVERIFIED")
                tcpa02 = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
                self.assertTrue(any("extract window" in r["reason"] for r in tcpa02))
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
        comm_checks = ["TCPA-04", "TCPA-09", "TCPA-10", "TCPA-11", "TCPA-13"]
        self.assertEqual(
            run_audit(self.bundle, test_ids=comm_checks)["summary"],
            {"INSUFFICIENT_DATA": 5},
        )
        tcpa02 = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
        self.assertTrue(any(r["status"] == "INSUFFICIENT_DATA" for r in tcpa02))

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
        self.bundle["control_totals"] = []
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
        self.assertEqual(len(list_tests(implemented_only=True)), 25)
        self.assertEqual(len({t["id"] for t in catalog["tests"]}), 29)
        for test in catalog["tests"]:
            self.assertTrue(test["steps"])
            self.assertTrue(set(test["source_ids"]).issubset(catalog["sources"]))
        with self.assertRaises(ValueError):
            load_catalog("made-up-regulation")

    def test_partition_reconciliation_match_mismatch_missing_and_orphan(self):
        # Missing control total for observed partition -> INSUFFICIENT_DATA
        self.bundle["control_totals"] = []
        res = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["status"], "INSUFFICIENT_DATA")
        self.assertEqual(res[0]["subject_type"], "partition")

        # Mismatch -> POTENTIAL_EXCEPTION with signed diff
        self.bundle["control_totals"] = [
            {
                "id": "CTRL-1",
                "source_system": "DIALER-1",
                "caller_id": "BANK-A",
                "day": "2026-10-15",
                "channel": "voice",
                "expected_count": 3,
                "evidence_ref": "ctrl://1",
            },
            {
                "id": "CTRL-MISSING",
                "source_system": "DIALER-1",
                "caller_id": "BANK-A",
                "day": "2026-10-16",
                "channel": "voice",
                "expected_count": 2,
                "evidence_ref": "ctrl://2",
            },
            {
                "id": "CTRL-ZERO",
                "source_system": "DIALER-1",
                "caller_id": "BANK-A",
                "day": "2026-10-17",
                "channel": "voice",
                "expected_count": 0,
                "evidence_ref": "ctrl://3",
            },
        ]
        res = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
        by_id = {r["subject_id"]: r for r in res}
        self.assertEqual(
            by_id["DIALER-1|BANK-A|2026-10-15|voice"]["status"], "POTENTIAL_EXCEPTION"
        )
        self.assertIn("-2", by_id["DIALER-1|BANK-A|2026-10-15|voice"]["reason"])
        self.assertEqual(
            by_id["DIALER-1|BANK-A|2026-10-16|voice"]["status"], "POTENTIAL_EXCEPTION"
        )
        self.assertIn("Missing partition", by_id["DIALER-1|BANK-A|2026-10-16|voice"]["reason"])
        self.assertEqual(
            by_id["DIALER-1|BANK-A|2026-10-17|voice"]["status"], "NO_EXCEPTION"
        )

        # Duplicate control total for same partition -> INSUFFICIENT_DATA
        self.bundle["control_totals"].append(
            {
                "id": "CTRL-DUP",
                "source_system": "DIALER-1",
                "caller_id": "BANK-A",
                "day": "2026-10-15",
                "channel": "voice",
                "expected_count": 1,
                "evidence_ref": "ctrl://dup",
            }
        )
        res = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
        by_id = {r["subject_id"]: r for r in res}
        self.assertEqual(
            by_id["DIALER-1|BANK-A|2026-10-15|voice"]["status"], "INSUFFICIENT_DATA"
        )

    def test_partition_reconciliation_duplicate_natural_key(self):
        dup = deepcopy(self.contact)
        dup["id"] = "C001-DUP"
        self.bundle["communications"].append(dup)
        self.bundle["control_totals"][0]["expected_count"] = 2
        res = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
        statuses = {r["subject_id"]: r["status"] for r in res}
        self.assertEqual(statuses["DIALER-1|BANK-A|2026-10-15|voice"], "NO_EXCEPTION")
        dup_keys = [sid for sid in statuses if sid.startswith("duplicate:")]
        self.assertEqual(len(dup_keys), 1)
        self.assertEqual(statuses[dup_keys[0]], "REVIEW_REQUIRED")

    def test_partition_reconciliation_cutoff_and_timezone_dst(self):
        # 2026-11-01T01:00:00Z is 2026-10-31 21:00 in America/New_York (EDT, before DST fall-back)
        self.contact["occurred_at"] = "2026-11-01T01:00:00Z"
        self.bundle["reconciliation"]["extract_window"] = {
            "from": "2026-10-01",
            "through": "2026-10-31",
        }
        # In UTC, it's 2026-11-01 -> outside October extract window (cutoff)
        self.bundle["reconciliation"]["partition_timezone"] = "UTC"
        self.bundle["control_totals"][0]["day"] = "2026-11-01"
        res_utc = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
        self.assertTrue(
            any(
                r["subject_id"] == "cutoff:C001" and r["status"] == "POTENTIAL_EXCEPTION"
                for r in res_utc
            )
        )
        # In America/New_York, it's 2026-10-31 -> inside October extract window (clean)
        self.bundle["reconciliation"]["partition_timezone"] = "America/New_York"
        self.bundle["control_totals"][0]["day"] = "2026-10-31"
        res_ny = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
        self.assertEqual([r["status"] for r in res_ny], ["NO_EXCEPTION"])

    def test_partition_reconciliation_requires_completeness_and_source_system(self):
        del self.bundle["completeness"]["control_totals"]
        res = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
        self.assertEqual([r["status"] for r in res], ["INSUFFICIENT_DATA"])

        self.bundle["completeness"]["control_totals"] = {
            "complete": True,
            "evidence_ref": "synthetic://reconciliation/control_totals",
        }
        del self.contact["source_system"]
        res = run_audit(self.bundle, test_ids=["TCPA-02"])["results"]
        self.assertTrue(
            any(
                r["subject_id"] == "unpartitioned:C001"
                and r["status"] == "INSUFFICIENT_DATA"
                for r in res
            )
        )

    def test_temporal_business_days_and_bisect_helpers(self):
        from thirdcheck.temporal import (
            EvidenceIssue,
            business_days_between,
            index_intervals,
            intervals_starting_before_or_at,
        )

        cal = [
            {"date": "2026-10-16", "is_business_day": True, "evidence_ref": "cal://1"},
            {"date": "2026-10-17", "is_business_day": False, "evidence_ref": "cal://2"},
            {"date": "2026-10-18", "is_business_day": False, "evidence_ref": "cal://3"},
            {"date": "2026-10-19", "is_business_day": True, "evidence_ref": "cal://4"},
        ]
        self.assertEqual(
            business_days_between(
                instant("2026-10-15T18:00:00Z"),
                instant("2026-10-19T12:00:00Z"),
                "UTC",
                cal,
            ),
            2,
        )
        with self.assertRaisesRegex(EvidenceIssue, "Calendar gap"):
            business_days_between(
                instant("2026-10-15T18:00:00Z"),
                instant("2026-10-20T12:00:00Z"),
                "UTC",
                cal,
            )
        starts, parsed = index_intervals(
            [
                {
                    "id": "A",
                    "valid_from": "2026-10-01T00:00:00Z",
                    "valid_to": "2026-10-10T00:00:00Z",
                },
                {
                    "id": "B",
                    "valid_from": "2026-10-10T00:00:00Z",
                    "valid_to": None,
                },
            ]
        )
        matched = intervals_starting_before_or_at(
            starts, parsed, instant("2026-10-10T00:00:00Z")
        )
        self.assertEqual([r["id"] for r in matched], ["B"])


def _calendar(start, end):
    rows = []
    day = start
    index = 0
    while day <= end:
        rows.append(
            {
                "id": f"CAL-{index}",
                "date": day.isoformat(),
                "is_business_day": day.weekday() < 5,
                "evidence_ref": f"cal://{day.isoformat()}",
            }
        )
        day += timedelta(days=1)
        index += 1
    return rows


def _evidence(**tables):
    completeness = tables.pop("completeness")
    communications = tables.pop("communications", [])
    reconciliation = tables.pop(
        "reconciliation",
        {"expected_contacts": len(communications), "evidence_ref": "ref://count"},
    )
    bundle = {
        "schema_version": "1.1",
        "communications": communications,
        "completeness": completeness,
        "reconciliation": reconciliation,
    }
    bundle.update(tables)
    return bundle


class Wave1Tests(unittest.TestCase):
    def test_absent_wave1_tables_add_no_sample_results(self):
        bundle = json.loads((ROOT / "thirdcheck/examples/tcpa-bank.json").read_text())
        report = run_audit(bundle)
        self.assertEqual(len(report["results"]), 43)
        for test_id in (
            "TCPA-07",
            "TCPA-08",
            "TCPA-12",
            "TCPA-14",
            "TCPA-15",
            "TCPA-16",
            "TCPA-17",
            "TCPA-18",
            "TCPA-19",
            "TCPA-20",
            "TCPA-21",
            "TCPA-22",
            "TCPA-03",
            "TCPA-05",
            "TCPA-06",
            "TCPA-23",
            "TCPA-25",
            "TCPA-26",
            "TCPA-27",
        ):
            coverage = next(c for c in report["coverage"] if c["test_id"] == test_id)
            self.assertEqual(coverage["execution"], "NOT_EXECUTED")

    def test_revocation_intake_outcomes(self):
        revocations = [
            {
                "id": "R-OK",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "received_at": "2026-10-01T12:00:00Z",
                "inbound_message_id": "IN-OK",
                "channels": ["voice", "sms"],
                "purposes": ["marketing"],
                "is_fi_exempt": False,
                "evidence_ref": "case://ok",
            },
            {
                "id": "R-NARROW",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-3",
                "received_at": "2026-10-01T12:00:00Z",
                "inbound_message_id": "IN-NARROW",
                "channels": ["voice"],
                "purposes": ["marketing"],
                "is_fi_exempt": False,
                "evidence_ref": "case://narrow",
            },
            {
                "id": "R-WIN",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-7",
                "received_at": "2026-10-02T12:00:00Z",
                "inbound_message_id": "",
                "channels": ["sms"],
                "purposes": ["marketing"],
                "is_fi_exempt": False,
                "evidence_ref": "case://win",
            },
            {
                "id": "R-LATE",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-8",
                "received_at": "2026-10-02T12:00:01Z",
                "inbound_message_id": "",
                "channels": ["sms"],
                "purposes": ["marketing"],
                "is_fi_exempt": False,
                "evidence_ref": "case://late",
            },
        ]
        messages = [
            self._message("IN-OK", "CUST-1", "REVOCATION", "approved", ["voice"], "marketing"),
            self._message("IN-MISS", "CUST-2", "REVOCATION", "approved", ["voice"], "marketing"),
            self._message(
                "IN-NARROW", "CUST-3", "REVOCATION", "approved", ["voice", "sms"], "marketing"
            ),
            self._message("IN-AMB", "CUST-4", "AMBIGUOUS", "approved", [], ""),
            self._message("IN-PEND", "CUST-5", "REVOCATION", "pending", ["voice"], "marketing"),
            self._message("IN-NONE", "CUST-6", "NO_REVOCATION", "approved", [], ""),
            self._message("IN-WIN", "CUST-7", "REVOCATION_SIGNAL", "approved", ["sms"], "marketing", "2026-10-01T12:00:00Z"),
            self._message("IN-OUT", "CUST-8", "REVOCATION", "approved", ["sms"], "marketing", "2026-10-01T12:00:00Z"),
        ]
        report = run_audit(
            _evidence(
                inbound_messages=messages,
                revocations=revocations,
                completeness={
                    "inbound_messages": {"complete": True, "evidence_ref": "ref://inbound"}
                },
            ),
            test_ids=["TCPA-07"],
        )
        by_id = {row["subject_id"]: row["status"] for row in report["results"]}
        self.assertEqual(
            by_id,
            {
                "IN-OK": "NO_EXCEPTION",
                "IN-MISS": "POTENTIAL_EXCEPTION",
                "IN-NARROW": "REVIEW_REQUIRED",
                "IN-AMB": "REVIEW_REQUIRED",
                "IN-PEND": "REVIEW_REQUIRED",
                "IN-NONE": "NO_EXCEPTION",
                "IN-WIN": "NO_EXCEPTION",
                "IN-OUT": "POTENTIAL_EXCEPTION",
            },
        )

    def _message(self, message_id, recipient, label, review, channels, scope, received="2026-10-01T12:00:00Z"):
        return {
            "id": message_id,
            "caller_id": "BANK-A",
            "recipient_id": recipient,
            "channel": "sms",
            "received_at": received,
            "evidence_ref": f"msg://{message_id}",
            "revocation_label": label,
            "revocation_review_status": review,
            "revocation_evidence_ref": f"review://{message_id}",
            "revocation_scope": scope,
            "requested_channels": channels,
        }

    def test_revocation_timeliness_outcomes(self):
        def revocation(rev_id, received, exempt=False):
            return {
                "id": rev_id,
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "received_at": received,
                "inbound_message_id": "",
                "channels": ["voice"],
                "purposes": ["marketing"],
                "is_fi_exempt": exempt,
                "evidence_ref": f"case://{rev_id}",
            }

        def update(update_id, rev_id, system, applied):
            return {
                "id": update_id,
                "revocation_id": rev_id,
                "system": system,
                "applied_at": applied,
                "evidence_ref": f"upd://{update_id}",
            }

        systems = [
            {
                "id": "SYS-DIALER",
                "caller_id": "BANK-A",
                "system": "DIALER",
                "required": True,
                "evidence_ref": "sys://dialer",
            },
            {
                "id": "SYS-CRM",
                "caller_id": "BANK-A",
                "system": "CRM",
                "required": True,
                "evidence_ref": "sys://crm",
            },
        ]
        bundle = _evidence(
            revocations=[
                revocation("R-ONTIME", "2026-10-05T15:00:00Z"),
                revocation("R-LATE", "2026-10-01T15:00:00Z"),
                revocation("R-PEND", "2026-10-20T15:00:00Z"),
                revocation("R-OVER", "2026-10-01T15:00:00Z"),
                revocation("R-FI", "2026-10-01T15:00:00Z", True),
            ],
            suppression_updates=[
                update("U1", "R-ONTIME", "DIALER", "2026-10-06T15:00:00Z"),
                update("U2", "R-ONTIME", "CRM", "2026-10-06T15:00:00Z"),
                update("U3", "R-LATE", "DIALER", "2026-10-16T15:00:00Z"),
                update("U4", "R-LATE", "CRM", "2026-10-16T15:00:00Z"),
            ],
            destination_systems=systems,
            calendar=_calendar(date(2026, 10, 1), date(2026, 10, 31)),
            completeness={"revocations": {"complete": True, "evidence_ref": "ref://rev"}},
            reconciliation={
                "expected_contacts": 0,
                "evidence_ref": "ref://count",
                "period_end": "2026-10-31",
            },
        )
        by_id = {
            row["subject_id"]: row["status"]
            for row in run_audit(bundle, test_ids=["TCPA-08"])["results"]
        }
        self.assertEqual(by_id["R-ONTIME"], "NO_EXCEPTION")
        self.assertEqual(by_id["R-LATE"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["R-PEND"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["R-OVER"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["R-FI"], "NOT_APPLICABLE")

        gap = _evidence(
            revocations=[revocation("R-GAP", "2026-10-05T15:00:00Z")],
            suppression_updates=[
                update("U5", "R-GAP", "DIALER", "2026-10-08T15:00:00Z"),
                update("U6", "R-GAP", "CRM", "2026-10-08T15:00:00Z"),
            ],
            destination_systems=systems,
            calendar=[
                row
                for row in _calendar(date(2026, 10, 5), date(2026, 10, 8))
                if row["date"] != "2026-10-07"
            ],
            completeness={"revocations": {"complete": True, "evidence_ref": "ref://rev"}},
        )
        gap_row = run_audit(gap, test_ids=["TCPA-08"])["results"][0]
        self.assertEqual(gap_row["status"], "INSUFFICIENT_DATA")
        self.assertIn("Calendar gap", gap_row["reason"])

    def test_internal_dnc_history_outcomes(self):
        def entry(record_id, recipient, caller="BANK-A", valid_to=None, reason="", ref=""):
            return {
                "id": record_id,
                "caller_id": caller,
                "recipient_id": recipient,
                "requested_at": "2026-10-01T00:00:00Z",
                "valid_from": "2026-10-01T00:00:00Z",
                "valid_to": valid_to,
                "end_reason": reason,
                "end_approval_ref": ref,
                "evidence_ref": f"dnc://{record_id}",
            }

        bundle = _evidence(
            internal_dnc_history=[
                entry("D-OPEN", "CUST-1"),
                entry("D-BAD", "CUST-1", valid_to="2026-10-15T00:00:00Z"),
                entry(
                    "D-CUST",
                    "CUST-1",
                    valid_to="2026-10-15T00:00:00Z",
                    reason="existing_customer",
                    ref="ref://cust",
                ),
                entry("D-NOMAP", "CUST-1", caller="BANK-B"),
                entry("D-NOSUP", "CUST-9"),
                entry(
                    "D-END",
                    "CUST-1",
                    valid_to="2026-10-15T00:00:00Z",
                    reason="consumer_request",
                    ref="ref://end",
                ),
            ],
            affiliate_mapping=[
                {
                    "id": "A1",
                    "caller_id": "BANK-A",
                    "covered_caller_ids": ["BANK-A", "AFF-1"],
                    "evidence_ref": "aff://a",
                }
            ],
            suppressions=[
                {
                    "id": "S1",
                    "caller_id": "AFF-1",
                    "recipient_id": "CUST-1",
                    "channels": ["voice"],
                    "purposes": ["marketing"],
                    "valid_from": "2026-09-01T00:00:00Z",
                    "valid_to": None,
                    "evidence_ref": "sup://1",
                }
            ],
            migration_logs=[
                {
                    "id": "M-OK",
                    "system_from": "OLD",
                    "system_to": "NEW",
                    "migrated_at": "2026-10-02T00:00:00Z",
                    "count_out": 10,
                    "count_in": 10,
                    "evidence_ref": "mig://ok",
                },
                {
                    "id": "M-LOSS",
                    "system_from": "OLD",
                    "system_to": "NEW",
                    "migrated_at": "2026-10-03T00:00:00Z",
                    "count_out": 10,
                    "count_in": 7,
                    "evidence_ref": "mig://loss",
                },
            ],
            completeness={
                "internal_dnc_history": {"complete": True, "evidence_ref": "ref://dnc"}
            },
        )
        by_id = {
            row["subject_id"]: row["status"]
            for row in run_audit(bundle, test_ids=["TCPA-12"])["results"]
        }
        self.assertEqual(by_id["D-OPEN"], "NO_EXCEPTION")
        self.assertEqual(by_id["D-BAD"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["D-CUST"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["D-NOMAP"], "INSUFFICIENT_DATA")
        self.assertEqual(by_id["D-NOSUP"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["D-END"], "NO_EXCEPTION")
        self.assertEqual(by_id["M-OK"], "NO_EXCEPTION")
        self.assertEqual(by_id["M-LOSS"], "POTENTIAL_EXCEPTION")

    def test_fi_opt_out_outcomes(self):
        def opt_out(opt_id, recipient, vendors):
            return {
                "id": opt_id,
                "caller_id": "BANK-A",
                "recipient_id": recipient,
                "channel": "sms",
                "received_at": "2026-10-15T12:00:00Z",
                "exemption": "fraud_alert",
                "vendor_ids": vendors,
                "evidence_ref": f"opt://{opt_id}",
            }

        def message(message_id, recipient, occurred, basis):
            return {
                "id": message_id,
                "caller_id": "BANK-A",
                "recipient_id": recipient,
                "channel": "sms",
                "purpose": "servicing",
                "occurred_at": occurred,
                "source_system": "NOTIFY",
                "exemption_basis": basis,
                "evidence_ref": f"msg://{message_id}",
            }

        bundle = _evidence(
            communications=[
                message("C-SAME", "CUST-1", "2026-10-15T12:00:00Z", "fraud_alert"),
                message("C-LATER", "CUST-2", "2026-10-15T12:00:01Z", "fraud_alert"),
                message("C-PLAIN", "CUST-1", "2026-10-15T13:00:00Z", ""),
            ],
            opt_out_events=[
                opt_out("OO-OK", "CUST-1", ["VEND-1"]),
                opt_out("OO-LATE", "CUST-2", ["VEND-1"]),
                opt_out("OO-QUEUE", "CUST-3", ["VEND-1"]),
                opt_out("OO-ACK", "CUST-4", ["VEND-9"]),
            ],
            notification_queue=[
                {
                    "id": "Q-BEFORE",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "scheduled_at": "2026-10-15T11:00:00Z",
                    "cancelled_at": "",
                    "evidence_ref": "q://before",
                },
                {
                    "id": "Q-CANCELLED",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "scheduled_at": "2026-10-15T13:00:00Z",
                    "cancelled_at": "2026-10-15T12:30:00Z",
                    "evidence_ref": "q://cancel",
                },
                {
                    "id": "Q-OPEN",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-3",
                    "scheduled_at": "2026-10-15T13:00:00Z",
                    "cancelled_at": "",
                    "evidence_ref": "q://open",
                },
            ],
            vendor_acknowledgments=[
                {
                    "id": "ACK-1",
                    "opt_out_id": "OO-OK",
                    "vendor_id": "VEND-1",
                    "acknowledged_at": "2026-10-15T12:05:00Z",
                    "evidence_ref": "ack://1",
                },
                {
                    "id": "ACK-2",
                    "opt_out_id": "OO-LATE",
                    "vendor_id": "VEND-1",
                    "acknowledged_at": "2026-10-15T12:05:00Z",
                    "evidence_ref": "ack://2",
                },
                {
                    "id": "ACK-3",
                    "opt_out_id": "OO-QUEUE",
                    "vendor_id": "VEND-1",
                    "acknowledged_at": "2026-10-15T12:05:00Z",
                    "evidence_ref": "ack://3",
                },
            ],
            completeness={
                "opt_out_events": {"complete": True, "evidence_ref": "ref://opt"},
                "communications_lookahead": {"complete": True, "evidence_ref": "ref://look"},
            },
        )
        results = {
            row["subject_id"]: row
            for row in run_audit(bundle, test_ids=["TCPA-19"])["results"]
        }
        self.assertEqual(results["OO-OK"]["status"], "NO_EXCEPTION")
        self.assertEqual(results["OO-LATE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(results["OO-QUEUE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(results["OO-ACK"]["status"], "INSUFFICIENT_DATA")
        self.assertEqual(
            results["OO-ACK"]["reason"],
            "No vendor acknowledgement for opt-out OO-ACK. Vendor VEND-9 has no acknowledgement row.",
        )

        missing_look = _evidence(
            opt_out_events=[opt_out("OO-LOOK", "CUST-1", [])],
            completeness={"opt_out_events": {"complete": True, "evidence_ref": "ref://opt"}},
        )
        look = run_audit(missing_look, test_ids=["TCPA-19"])["results"][0]
        self.assertEqual(look["status"], "INSUFFICIENT_DATA")
        self.assertIn("lookahead", look["reason"])


def _campaign(campaign_id, *, predictive=True, prerecorded=False, review="approved"):
    return {
        "id": campaign_id,
        "caller_id": "BANK-A",
        "is_telemarketing": True,
        "predictive_dialer": predictive,
        "prerecorded": prerecorded,
        "opt_out_review_status": review,
        "evidence_ref": f"camp://{campaign_id}",
    }


def _answer(event_id, campaign_id, greet, agent, fallback=True, kind="live"):
    return {
        "id": event_id,
        "communication_id": event_id,
        "campaign_id": campaign_id,
        "answer_type": kind,
        "greeting_end_at": greet,
        "agent_connect_at": agent,
        "fallback_message_played": fallback,
        "evidence_ref": f"ans://{event_id}",
    }


def _connected(event_id, campaign_id):
    return _answer(
        event_id,
        campaign_id,
        "2026-10-15T12:00:00Z",
        "2026-10-15T12:00:01Z",
        True,
    )


def _abandoned(event_id, campaign_id, fallback=True):
    return _answer(
        event_id,
        campaign_id,
        "2026-10-15T12:00:00Z",
        "2026-10-15T12:00:05Z",
        fallback,
    )


class Wave3Tests(unittest.TestCase):
    def _one(self, results, prefix):
        matches = [row for row in results if str(row["subject_id"]).startswith(prefix)]
        self.assertEqual(len(matches), 1, matches)
        return matches[0]

    def test_abandonment_rates_latency_and_missing_timestamps(self):
        events = [
            _answer("EXACT2", "CAMP-EXACT2", "2026-10-15T12:00:00Z", "2026-10-15T12:00:02Z", False),
            _answer("MISS", "CAMP-MISS", None, "2026-10-15T12:00:01Z", False),
            _connected("MISS-OK", "CAMP-MISS"),
            _connected("NA-1", "CAMP-NA"),
            _answer("MACHINE", "CAMP-MACHINE", "2026-10-15T12:00:00Z", None, False, "machine"),
        ]
        events.extend(_abandoned(f"AT-{i}", "CAMP-AT") for i in range(3))
        events.extend(_connected(f"AT-C-{i}", "CAMP-AT") for i in range(97))
        events.extend(_abandoned(f"LO-{i}", "CAMP-29", True) for i in range(29))
        events.extend(_connected(f"LO-C-{i}", "CAMP-29") for i in range(971))
        events.extend(_abandoned(f"HI-{i}", "CAMP-31", True) for i in range(31))
        events.extend(_connected(f"HI-C-{i}", "CAMP-31") for i in range(969))
        events.append(_abandoned("FALL", "CAMP-FALL", False))
        events.extend(_connected(f"FALL-C-{i}", "CAMP-FALL") for i in range(99))
        campaigns = [
            _campaign("CAMP-EXACT2"),
            _campaign("CAMP-MISS"),
            _campaign("CAMP-NA", predictive=False),
            _campaign("CAMP-MACHINE"),
            _campaign("CAMP-AT"),
            _campaign("CAMP-29"),
            _campaign("CAMP-31"),
            _campaign("CAMP-FALL"),
        ]
        bundle = _evidence(
            answer_events=events,
            campaigns=campaigns,
            completeness={
                "answer_events": {"complete": True, "evidence_ref": "ref://answers"},
                "campaigns": {"complete": True, "evidence_ref": "ref://campaigns"},
            },
        )
        results = run_audit(bundle, test_ids=["TCPA-21"])["results"]
        exact = self._one(results, "CAMP-EXACT2")
        self.assertEqual(exact["status"], "NO_EXCEPTION")
        self.assertIn("0 of 1", exact["reason"])
        at_limit = self._one(results, "CAMP-AT")
        self.assertEqual(at_limit["status"], "NO_EXCEPTION")
        self.assertIn("3.00%", at_limit["reason"])
        self.assertIn("within 0.5", at_limit["reason"])
        under = self._one(results, "CAMP-29")
        self.assertEqual(under["status"], "NO_EXCEPTION")
        self.assertIn("2.90%", under["reason"])
        self.assertIn("within 0.5", under["reason"])
        over = self._one(results, "CAMP-31")
        self.assertEqual(over["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("3.10%", over["reason"])
        self.assertIn("within 0.5", over["reason"])
        fallback = self._one(results, "CAMP-FALL")
        self.assertEqual(fallback["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("fallback", fallback["reason"])
        self.assertTrue(fallback["reason"].startswith("1 abandoned call(s)"))
        self.assertNotIn("within 0.5", fallback["reason"])
        self.assertEqual(exact["subject_id"], "CAMP-EXACT2|2026-10-15")
        self.assertIn("Period 2026-10-15 to 2026-11-13", exact["reason"])
        missing = self._one(results, "CAMP-MISS")
        self.assertEqual(missing["status"], "INSUFFICIENT_DATA")
        self.assertEqual(self._one(results, "CAMP-NA")["status"], "NOT_APPLICABLE")
        self.assertEqual(self._one(results, "CAMP-MACHINE")["status"], "NO_EXCEPTION")

    def test_abandonment_uses_successive_campaign_periods(self):
        events = [
            _answer("EARLY", "CAMP-SPAN", "2026-10-01T12:00:00Z", "2026-10-01T12:00:01Z", True),
            _answer("LATE", "CAMP-SPAN", "2026-10-31T12:00:00Z", "2026-10-31T12:00:05Z", True),
        ]
        bundle = _evidence(
            answer_events=events,
            campaigns=[_campaign("CAMP-SPAN")],
            completeness={
                "answer_events": {"complete": True, "evidence_ref": "ref://answers"},
                "campaigns": {"complete": True, "evidence_ref": "ref://campaigns"},
            },
        )
        results = run_audit(bundle, test_ids=["TCPA-21"])["results"]
        subjects = sorted(row["subject_id"] for row in results)
        self.assertEqual(subjects, ["CAMP-SPAN|2026-10-01", "CAMP-SPAN|2026-10-31"])
        early = self._one(results, "CAMP-SPAN|2026-10-01")
        late = self._one(results, "CAMP-SPAN|2026-10-31")
        self.assertEqual(early["status"], "NO_EXCEPTION")
        self.assertEqual(late["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("1 of 1", late["reason"])

    def test_dial_timing_duration_and_overlap(self):
        events = [
            {
                "id": "D-SHORT",
                "line_token": "LINE-SHORT",
                "ring_started_at": "2026-10-15T10:00:00.000Z",
                "disconnected_at": "2026-10-15T10:00:14.999Z",
                "answered": False,
                "evidence_ref": "dial://short",
            },
            {
                "id": "D-EXACT",
                "line_token": "LINE-EXACT",
                "ring_started_at": "2026-10-15T11:00:00.000Z",
                "disconnected_at": "2026-10-15T11:00:15.000Z",
                "answered": False,
                "evidence_ref": "dial://exact",
            },
            {
                "id": "D-OVER-A",
                "line_token": "LINE-A",
                "ring_started_at": "2026-10-15T12:00:00Z",
                "disconnected_at": "2026-10-15T12:00:20Z",
                "answered": False,
                "evidence_ref": "dial://a",
            },
            {
                "id": "D-OVER-B",
                "line_token": "LINE-B",
                "ring_started_at": "2026-10-15T12:00:10Z",
                "disconnected_at": "2026-10-15T12:00:30Z",
                "answered": False,
                "evidence_ref": "dial://b",
            },
            {
                "id": "D-ADJ-A",
                "line_token": "LINE-C",
                "ring_started_at": "2026-10-15T13:00:00Z",
                "disconnected_at": "2026-10-15T13:00:20Z",
                "answered": False,
                "evidence_ref": "dial://c",
            },
            {
                "id": "D-ADJ-B",
                "line_token": "LINE-D",
                "ring_started_at": "2026-10-15T13:00:20Z",
                "disconnected_at": "2026-10-15T13:00:40Z",
                "answered": False,
                "evidence_ref": "dial://d",
            },
            {
                "id": "D-MISS",
                "line_token": "LINE-MISS",
                "ring_started_at": "2026-10-15T14:00:00Z",
                "disconnected_at": None,
                "answered": False,
                "evidence_ref": "dial://miss",
            },
            {
                "id": "D-ANS",
                "line_token": "LINE-ANS",
                "ring_started_at": "2026-10-15T15:00:00Z",
                "disconnected_at": "2026-10-15T15:00:01Z",
                "answered": True,
                "evidence_ref": "dial://ans",
            },
        ]
        groups = [
            {"id": "G1", "group_id": "BIZ-OVER", "line_token": "LINE-A", "evidence_ref": "grp://a"},
            {"id": "G2", "group_id": "BIZ-OVER", "line_token": "LINE-B", "evidence_ref": "grp://b"},
            {"id": "G3", "group_id": "BIZ-ADJ", "line_token": "LINE-C", "evidence_ref": "grp://c"},
            {"id": "G4", "group_id": "BIZ-ADJ", "line_token": "LINE-D", "evidence_ref": "grp://d"},
        ]
        bundle = _evidence(
            dial_events=events,
            business_line_groups=groups,
            completeness={
                "dial_events": {"complete": True, "evidence_ref": "ref://dials"},
                "business_line_groups": {"complete": True, "evidence_ref": "ref://groups"},
            },
        )
        by_id = {
            row["subject_id"]: row
            for row in run_audit(bundle, test_ids=["TCPA-22"])["results"]
        }
        self.assertEqual(by_id["D-SHORT"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("15-second", by_id["D-SHORT"]["reason"])
        self.assertEqual(by_id["D-EXACT"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["D-OVER-A"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("BIZ-OVER", by_id["D-OVER-A"]["reason"])
        self.assertEqual(by_id["D-OVER-B"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["D-ADJ-A"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["D-ADJ-B"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["D-MISS"]["status"], "INSUFFICIENT_DATA")
        self.assertEqual(by_id["D-ANS"]["status"], "NO_EXCEPTION")

    def test_ivr_opt_out_timing_and_review(self):
        def event(event_id, campaign_id, recipient, ended, at="2026-10-15T15:00:00Z"):
            return {
                "id": event_id,
                "communication_id": event_id,
                "campaign_id": campaign_id,
                "event_type": "opt_out",
                "at": at,
                "call_ended_at": ended,
                "caller_id": "BANK-A",
                "recipient_id": recipient,
                "evidence_ref": f"ivr://{event_id}",
            }

        def suppression(sup_id, recipient, start):
            return {
                "id": sup_id,
                "caller_id": "BANK-A",
                "recipient_id": recipient,
                "channels": ["voice"],
                "purposes": ["marketing"],
                "valid_from": start,
                "valid_to": None,
                "evidence_ref": f"sup://{sup_id}",
            }

        events = [
            event("IVR-OK", "CAMP-OK", "CUST-OK", "2026-10-15T15:00:05Z"),
            event("IVR-LATE", "CAMP-OK", "CUST-LATE", "2026-10-15T15:00:03Z"),
            event("IVR-NONE", "CAMP-OK", "CUST-NONE", "2026-10-15T15:00:03Z"),
            event("IVR-SLOW", "CAMP-OK", "CUST-SLOW", "2026-10-15T15:00:06Z"),
            event("IVR-REVIEW", "CAMP-PEND", "CUST-REVIEW", "2026-10-15T15:00:03Z"),
            event("IVR-OLD", "CAMP-OK", "CUST-OLD", "2026-10-15T15:00:03Z"),
        ]
        suppressions = [
            suppression("S-OK", "CUST-OK", "2026-10-15T15:01:00Z"),
            suppression("S-LATE", "CUST-LATE", "2026-10-15T15:01:01Z"),
            suppression("S-SLOW", "CUST-SLOW", "2026-10-15T15:00:10Z"),
            suppression("S-REVIEW", "CUST-REVIEW", "2026-10-15T15:00:10Z"),
            suppression("S-OLD", "CUST-OLD", "2026-10-14T15:00:00Z"),
        ]
        bundle = _evidence(
            ivr_events=events,
            campaigns=[
                _campaign("CAMP-OK", predictive=False, prerecorded=True),
                _campaign("CAMP-PEND", predictive=False, prerecorded=True, review="pending"),
            ],
            suppressions=suppressions,
            completeness={
                "ivr_events": {"complete": True, "evidence_ref": "ref://ivr"},
                "campaigns": {"complete": True, "evidence_ref": "ref://campaigns"},
            },
        )
        by_id = {
            row["subject_id"]: row
            for row in run_audit(bundle, test_ids=["TCPA-15"])["results"]
        }
        self.assertEqual(by_id["IVR-OK"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["IVR-LATE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("later than the 60-second limit", by_id["IVR-LATE"]["reason"])
        self.assertIn("sup://S-LATE", by_id["IVR-LATE"]["evidence_refs"])
        self.assertEqual(by_id["IVR-NONE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("No suppression for this caller and recipient", by_id["IVR-NONE"]["reason"])
        self.assertEqual(by_id["IVR-SLOW"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["IVR-REVIEW"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["IVR-OLD"]["status"], "POTENTIAL_EXCEPTION")

    def test_caller_identity_registration_window(self):
        contacts = [
            {
                "id": "C-OK",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "displayed_number_token": "8005550100",
                "callback_number_token": "8005550199",
                "message_variant_id": "VAR-OK",
                "evidence_ref": "call://ok",
            },
            {
                "id": "C-ENDED",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-2",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-01T00:00:00Z",
                "displayed_number_token": "8005550100",
                "callback_number_token": "8005550177",
                "message_variant_id": "VAR-OK",
                "evidence_ref": "call://ended",
            },
            {
                "id": "C-REVIEW",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-3",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "displayed_number_token": "8005550100",
                "callback_number_token": "8005550199",
                "message_variant_id": "VAR-PEND",
                "evidence_ref": "call://review",
            },
            {
                "id": "C-GAP",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-4",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "displayed_number_token": "8005550100",
                "callback_number_token": "",
                "message_variant_id": "VAR-OK",
                "evidence_ref": "call://gap",
            },
        ]
        numbers = [
            {
                "id": "N-DISPLAY",
                "number_token": "8005550100",
                "caller_id": "BANK-A",
                "valid_from": "2026-01-01T00:00:00Z",
                "valid_to": None,
                "evidence_ref": "num://display",
            },
            {
                "id": "N-CALLBACK",
                "number_token": "8005550199",
                "caller_id": "BANK-A",
                "valid_from": "2026-01-01T00:00:00Z",
                "valid_to": None,
                "evidence_ref": "num://callback",
            },
            {
                "id": "N-OLD",
                "number_token": "8005550177",
                "caller_id": "BANK-A",
                "valid_from": "2026-01-01T00:00:00Z",
                "valid_to": "2026-10-01T00:00:00Z",
                "evidence_ref": "num://old",
            },
        ]
        variants = [
            {"id": "VAR-OK", "disclosure_review_status": "approved", "evidence_ref": "var://ok"},
            {"id": "VAR-PEND", "disclosure_review_status": "pending", "evidence_ref": "var://pend"},
        ]
        bundle = _evidence(
            communications=contacts,
            callback_numbers=numbers,
            message_variants=variants,
            completeness={
                "callback_numbers": {"complete": True, "evidence_ref": "ref://numbers"}
            },
        )
        by_id = {
            row["subject_id"]: row["status"]
            for row in run_audit(bundle, test_ids=["TCPA-14"])["results"]
        }
        self.assertEqual(by_id["C-OK"], "NO_EXCEPTION")
        self.assertEqual(by_id["C-ENDED"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["C-REVIEW"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["C-GAP"], "INSUFFICIENT_DATA")


def _fi_message(message_id, when, event_id="EVT-1", account="ACCT-1", started="2026-10-01T00:00:00Z"):
    return {
        "id": message_id,
        "caller_id": "BANK-A",
        "recipient_id": "CUST-1",
        "channel": "sms",
        "purpose": "servicing",
        "occurred_at": when,
        "exemption_basis": "financial_institution",
        "account_token": account,
        "event_id": event_id,
        "event_started_at": started,
        "event_type": "fraud_alert",
        "evidence_ref": f"msg://{message_id}",
    }


class Wave2Tests(unittest.TestCase):
    def _statuses(self, bundle, test_id):
        return {
            row["subject_id"]: row
            for row in run_audit(bundle, test_ids=[test_id])["results"]
        }

    def test_fi_frequency_window_edges_and_identifiers(self):
        start = "2026-10-01T00:00:00Z"
        messages = [
            _fi_message("EXACT-1", "2026-10-01T00:00:00Z", "EVT-EXACT", "ACCT-EXACT", start),
            _fi_message("EXACT-2", "2026-10-02T00:00:00Z", "EVT-EXACT", "ACCT-EXACT", start),
            _fi_message("EXACT-3", "2026-10-03T00:00:00Z", "EVT-EXACT", "ACCT-EXACT", start),
            _fi_message("OVER-1", "2026-10-01T00:00:00Z", "EVT-OVER", "ACCT-OVER", start),
            _fi_message("OVER-2", "2026-10-01T06:00:00Z", "EVT-OVER", "ACCT-OVER", start),
            _fi_message("OVER-3", "2026-10-02T00:00:00Z", "EVT-OVER", "ACCT-OVER", start),
            _fi_message("OVER-4", "2026-10-02T12:00:00Z", "EVT-OVER", "ACCT-OVER", start),
            _fi_message("OUT-1", "2026-10-01T00:00:00Z", "EVT-OUT", "ACCT-OUT", start),
            _fi_message("OUT-2", "2026-10-02T00:00:00Z", "EVT-OUT", "ACCT-OUT", start),
            _fi_message("OUT-3", "2026-10-03T00:00:00Z", "EVT-OUT", "ACCT-OUT", start),
            _fi_message("OUT-4", "2026-10-04T00:00:00Z", "EVT-OUT", "ACCT-OUT", start),
            _fi_message("RE-1", "2026-10-01T00:00:00Z", "EVT-RE", started="2026-10-01T00:00:00Z"),
            _fi_message("RE-2", "2026-10-02T00:00:00Z", "EVT-RE", started="2026-10-02T00:00:00Z"),
            _fi_message("SP-1", "2026-10-01T12:00:00Z", "EVT-SP1", "ACCT-SP", "2026-10-01T00:00:00Z"),
            _fi_message("SP-2", "2026-10-02T12:00:00Z", "EVT-SP2", "ACCT-SP", "2026-10-02T00:00:00Z"),
            _fi_message("EDGE-1", "2026-10-03T12:00:00Z", "EVT-EDGE", "ACCT-EDGE", "2026-10-03T00:00:00Z"),
        ]
        bundle = _evidence(
            communications=messages,
            reconciliation={
                "expected_contacts": len(messages),
                "evidence_ref": "ref://count",
                "extract_window": {"from": "2026-10-01", "through": "2026-10-04"},
            },
            completeness={"communications": {"complete": True, "evidence_ref": "ref://comms"}},
        )
        by_id = self._statuses(bundle, "TCPA-18")
        self.assertEqual(by_id["ACCT-EXACT|EVT-EXACT"]["status"], "NO_EXCEPTION")
        self.assertIn("3 exempt", by_id["ACCT-EXACT|EVT-EXACT"]["reason"])
        self.assertEqual(by_id["ACCT-OVER|EVT-OVER"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("OVER-4", by_id["ACCT-OVER|EVT-OVER"]["reason"])
        self.assertEqual(by_id["ACCT-OUT|EVT-OUT"]["status"], "NO_EXCEPTION")
        self.assertIn("outside", by_id["ACCT-OUT|EVT-OUT"]["reason"])
        self.assertEqual(by_id["EVT-RE"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["ACCT-SP|split"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["ACCT-EDGE|EVT-EDGE"]["status"], "REVIEW_REQUIRED")
        self.assertIn("lookahead", by_id["ACCT-EDGE|EVT-EDGE"]["reason"])

        from thirdcheck.engine import digest
        from thirdcheck.wave2 import fi_frequency

        basis_messages = [
            _fi_message("B-1", "2026-10-02T00:00:00Z", "EVT-BASIS", started="2026-10-01T00:00:00Z"),
            _fi_message("B-2", "2026-10-03T00:00:00Z", "EVT-BASIS", started="2026-10-01T00:00:00Z"),
            _fi_message("B-3", "2026-10-03T12:00:00Z", "EVT-BASIS", started="2026-10-01T00:00:00Z"),
            _fi_message("B-4", "2026-10-04T00:00:00Z", "EVT-BASIS", started="2026-10-01T00:00:00Z"),
        ]
        basis_bundle = _evidence(communications=basis_messages, completeness={})
        context = {"bundle": basis_bundle}
        params = {
            "max_messages": 3,
            "window_days": 3,
            "window_basis": "first_message",
            "exemption_code": "financial_institution",
        }
        shifted = fi_frequency({}, context, date(2026, 1, 6), date(2026, 11, 24), params)
        self.assertEqual(shifted[0]["status"], "POTENTIAL_EXCEPTION")
        self.assertNotEqual(
            digest({"window_basis": "event_start"}),
            digest({"window_basis": "first_message"}),
        )

    def test_residential_exemption_limits_are_per_register_row(self):
        messages = [
            {
                "id": "H-1",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "voice",
                "purpose": "servicing",
                "occurred_at": "2026-10-01T00:00:00Z",
                "exemption_basis": "healthcare",
                "evidence_ref": "msg://h1",
            },
            {
                "id": "H-2",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "voice",
                "purpose": "servicing",
                "occurred_at": "2026-10-02T00:00:00Z",
                "exemption_basis": "healthcare",
                "evidence_ref": "msg://h2",
            },
            {
                "id": "H-3",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "voice",
                "purpose": "servicing",
                "occurred_at": "2026-10-03T00:00:00Z",
                "exemption_basis": "healthcare",
                "evidence_ref": "msg://h3",
            },
            {
                "id": "A-1",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-9",
                "channel": "sms",
                "purpose": "servicing",
                "occurred_at": "2026-10-10T00:00:00Z",
                "exemption_basis": "school",
                "account_token": "ACCT-9",
                "campaign_id": "CAMP-PEND",
                "evidence_ref": "msg://a1",
            },
            {
                "id": "U-1",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-2",
                "channel": "voice",
                "purpose": "servicing",
                "occurred_at": "2026-10-04T00:00:00Z",
                "exemption_basis": "unknown_code",
                "evidence_ref": "msg://u1",
            },
            {
                "id": "N-1",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-3",
                "channel": "voice",
                "purpose": "servicing",
                "occurred_at": "2026-10-04T00:00:00Z",
                "exemption_basis": "draft",
                "evidence_ref": "msg://n1",
            },
        ]
        register = [
            {
                "id": "EX-HEALTH",
                "exemption_code": "healthcare",
                "caller_id": "BANK-A",
                "count_unit": "recipient_id",
                "max_count": 2,
                "period_days": 7,
                "requires_opt_out_mechanism": False,
                "approval_ref": "approve://health",
                "evidence_ref": "reg://health",
            },
            {
                "id": "EX-SCHOOL",
                "exemption_code": "school",
                "caller_id": "BANK-A",
                "count_unit": "account_token",
                "max_count": 5,
                "period_days": 30,
                "requires_opt_out_mechanism": True,
                "approval_ref": "approve://school",
                "evidence_ref": "reg://school",
            },
            {
                "id": "EX-DRAFT",
                "exemption_code": "draft",
                "caller_id": "BANK-A",
                "count_unit": "recipient_id",
                "max_count": 5,
                "period_days": 30,
                "requires_opt_out_mechanism": False,
                "approval_ref": "",
                "evidence_ref": "reg://draft",
            },
        ]
        bundle = _evidence(
            communications=messages,
            exemption_register=register,
            campaigns=[_campaign("CAMP-PEND", predictive=False, prerecorded=True, review="pending")],
            completeness={"exemption_register": {"complete": True, "evidence_ref": "ref://reg"}},
        )
        by_id = self._statuses(bundle, "TCPA-16")
        self.assertEqual(by_id["EX-HEALTH|CUST-1"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["EX-SCHOOL|ACCT-9"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["U-1"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["N-1"]["status"], "POTENTIAL_EXCEPTION")

    def test_fi_eligibility_gates(self):
        def message(message_id, **changes):
            row = {
                "id": message_id,
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "sms",
                "purpose": "servicing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "exemption_basis": "financial_institution",
                "account_token": "ACCT-1",
                "event_id": "EVT-OK",
                "number_source": "customer_provided",
                "charged_to_recipient": False,
                "purpose_label": "INFORMATIONAL",
                "purpose_review_status": "approved",
                "evidence_ref": f"msg://{message_id}",
            }
            row.update(changes)
            return row

        messages = [
            message("OK"),
            message("NOEVT", event_id="EVT-MISSING"),
            message("AFTER", event_id="EVT-AFTER"),
            message("TYPE", event_id="EVT-TYPE"),
            message("SRC", number_source="purchased_list"),
            message("CHARGE", charged_to_recipient=True),
            message("MKT", purpose_label="MARKETING"),
            message("PEND", purpose_review_status="pending"),
            message("GAP", number_source=""),
        ]
        events = [
            {
                "id": "EVT-OK",
                "account_token": "ACCT-1",
                "event_type": "fraud_alert",
                "occurred_at": "2026-10-15T14:00:00Z",
                "evidence_ref": "evt://ok",
            },
            {
                "id": "EVT-AFTER",
                "account_token": "ACCT-1",
                "event_type": "fraud_alert",
                "occurred_at": "2026-10-15T16:00:00Z",
                "evidence_ref": "evt://after",
            },
            {
                "id": "EVT-TYPE",
                "account_token": "ACCT-1",
                "event_type": "collections",
                "occurred_at": "2026-10-15T14:00:00Z",
                "evidence_ref": "evt://type",
            },
        ]
        bundle = _evidence(
            communications=messages,
            event_records=events,
            completeness={"event_records": {"complete": True, "evidence_ref": "ref://events"}},
        )
        by_id = self._statuses(bundle, "TCPA-17")
        self.assertEqual(by_id["OK"]["status"], "NO_EXCEPTION")
        self.assertIn("Mechanical gates only", by_id["OK"]["reason"])
        for failed in ("NOEVT", "AFTER", "TYPE", "SRC", "CHARGE", "MKT"):
            self.assertEqual(by_id[failed]["status"], "POTENTIAL_EXCEPTION", failed)
        self.assertEqual(by_id["PEND"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["GAP"]["status"], "INSUFFICIENT_DATA")

    def test_rnd_responses_and_wrong_party_complaint(self):
        def contact(contact_id, recipient, required="express"):
            return {
                "id": contact_id,
                "caller_id": "BANK-A",
                "recipient_id": recipient,
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "required_consent": required,
                "evidence_ref": f"call://{contact_id}",
            }

        def consent(recipient):
            return {
                "id": f"CON-{recipient}",
                "caller_id": "BANK-A",
                "recipient_id": recipient,
                "channels": ["voice"],
                "purposes": ["marketing"],
                "valid_from": "2026-01-01T00:00:00Z",
                "valid_to": None,
                "level": "express",
                "review_status": "approved",
                "evidence_ref": f"con://{recipient}",
            }

        def query(query_id, recipient, response, queried="2026-10-15T12:00:00Z", input_date="2026-01-01"):
            return {
                "id": query_id,
                "recipient_id": recipient,
                "queried_at": queried,
                "input_date": input_date,
                "response": response,
                "evidence_ref": f"rnd://{query_id}",
            }

        contacts = [
            contact("C-NO", "CUST-NO"),
            contact("C-YES", "CUST-YES"),
            contact("C-DATA", "CUST-DATA"),
            contact("C-LATE", "CUST-LATE"),
            contact("C-NONE", "CUST-NONE"),
            contact("C-AFTER", "CUST-AFTER"),
            contact("C-PARTY", "CUST-PARTY"),
            contact("C-FREE", "CUST-FREE", required=""),
        ]
        bundle = _evidence(
            communications=contacts,
            consents=[consent(name) for name in ("CUST-NO", "CUST-YES", "CUST-DATA", "CUST-LATE", "CUST-AFTER", "CUST-PARTY")],
            rnd_queries=[
                query("Q-NO", "CUST-NO", "no"),
                query("Q-YES", "CUST-YES", "yes"),
                query("Q-DATA", "CUST-DATA", "no_data"),
                query("Q-LATE", "CUST-LATE", "no", input_date="2026-02-01"),
                query("Q-AFTER", "CUST-AFTER", "no", queried="2026-10-16T00:00:00Z"),
                query("Q-PARTY", "CUST-PARTY", "no"),
            ],
            complaints=[
                {
                    "id": "CMP-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-PARTY",
                    "received_at": "2026-10-20T00:00:00Z",
                    "category": "wrong_party",
                    "communication_id": "C-PARTY",
                    "evidence_ref": "cmp://1",
                }
            ],
            completeness={"rnd_queries": {"complete": True, "evidence_ref": "ref://rnd"}},
        )
        by_id = self._statuses(bundle, "TCPA-20")
        self.assertEqual(by_id["C-NO"]["status"], "NO_EXCEPTION")
        self.assertIn("safe-harbor element only", by_id["C-NO"]["reason"])
        self.assertEqual(by_id["C-YES"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["C-DATA"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["C-LATE"]["status"], "REVIEW_REQUIRED")
        self.assertIn("wrong period", by_id["C-LATE"]["reason"])
        self.assertEqual(by_id["C-NONE"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["C-AFTER"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["C-PARTY"]["status"], "REVIEW_REQUIRED")
        self.assertIn("wrong-party", by_id["C-PARTY"]["reason"])
        self.assertEqual(by_id["C-FREE"]["status"], "NOT_APPLICABLE")


def _message(message_id, **changes):
    row = {
        "id": message_id,
        "caller_id": "BANK-A",
        "recipient_id": "CUST-1",
        "channel": "voice",
        "purpose": "servicing",
        "occurred_at": "2026-10-15T15:00:00Z",
        "technology": "live",
        "campaign_id": "CAMP-1",
        "purpose_label": "INFORMATIONAL",
        "purpose_review_status": "approved",
        "evidence_ref": f"msg://{message_id}",
    }
    row.update(changes)
    return row


def _campaign_row():
    return {
        "id": "CAMP-1",
        "caller_id": "BANK-A",
        "is_telemarketing": False,
        "predictive_dialer": False,
        "prerecorded": False,
        "registered_purpose": "servicing",
        "registered_technology": "live",
        "evidence_ref": "camp://1",
    }


class Wave4Tests(unittest.TestCase):
    def _statuses(self, bundle, test_id, context_update=None):
        if context_update:
            from thirdcheck.engine import (
                UNIT_EXECUTORS,
                load_catalog,
                prepare,
                test_parameters,
            )

            context = prepare(bundle)
            context.update(context_update)
            test = next(item for item in load_catalog()["tests"] if item["id"] == test_id)
            rows = UNIT_EXECUTORS[test["executor"]](
                test, context, date(2026, 1, 6), date(2026, 11, 24), test_parameters(test)
            )
            return {row["subject_id"]: row for row in rows}
        report = run_audit(bundle, test_ids=[test_id])
        return {row["subject_id"]: row for row in report["results"]}

    def test_classification_matches_and_disagreements(self):
        bundle = _evidence(
            communications=[
                _message("OK"),
                _message("MIS", purpose="marketing"),
                _message("LABEL", purpose_label="MARKETING"),
                _message("PEND", purpose_review_status="pending"),
                _message("GAP", technology=""),
            ],
            campaigns=[_campaign_row()],
            completeness={"campaigns": {"complete": True, "evidence_ref": "ref://campaigns"}},
        )
        by_id = self._statuses(bundle, "TCPA-03")
        self.assertEqual(by_id["OK"]["status"], "NO_EXCEPTION")
        self.assertIn("does not decide ATDS", by_id["OK"]["reason"])
        self.assertEqual(by_id["MIS"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["LABEL"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["PEND"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["GAP"]["status"], "INSUFFICIENT_DATA")

    def test_consent_artifact_linkage_edges(self):
        def consent(consent_id, **changes):
            row = {
                "id": consent_id,
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channels": ["voice"],
                "purposes": ["marketing"],
                "valid_from": "2026-02-01T00:00:00Z",
                "valid_to": None,
                "level": "written",
                "review_status": "approved",
                "form_version_id": "FORM-1",
                "evidence_ref": f"con://{consent_id}",
            }
            row.update(changes)
            return row

        form = {
            "id": "FORM-1",
            "effective_from": "2026-01-01",
            "effective_to": "2026-03-01",
            "disclosure_review_status": "approved",
            "evidence_ref": "form://1",
        }
        late_form = {
            "id": "FORM-LATE",
            "effective_from": "2026-02-01",
            "effective_to": "2026-02-01",
            "disclosure_review_status": "approved",
            "evidence_ref": "form://late",
        }
        pending_form = {**form, "id": "FORM-PEND", "disclosure_review_status": "pending"}
        bundle = _evidence(
            communications=[],
            consents=[
                consent("ONTIME"),
                consent("AFTER"),
                consent("NOSIG", form_version_id="FORM-1"),
                consent("EDGE", form_version_id="FORM-LATE"),
                consent("REVIEW", form_version_id="FORM-PEND", level="express"),
            ],
            form_versions=[form, late_form, pending_form],
            signature_logs=[
                {
                    "id": "SIG-ONTIME",
                    "consent_id": "ONTIME",
                    "signed_at": "2026-02-01T00:00:00Z",
                    "evidence_ref": "sig://on",
                },
                {
                    "id": "SIG-AFTER",
                    "consent_id": "AFTER",
                    "signed_at": "2026-02-01T00:00:01Z",
                    "evidence_ref": "sig://after",
                },
            ],
            completeness={"form_versions": {"complete": True, "evidence_ref": "ref://forms"}},
        )
        by_id = self._statuses(bundle, "TCPA-05")
        self.assertEqual(by_id["ONTIME"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["AFTER"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("after valid_from", by_id["AFTER"]["reason"])
        self.assertEqual(by_id["NOSIG"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["EDGE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("not effective", by_id["EDGE"]["reason"])
        self.assertEqual(by_id["REVIEW"]["status"], "REVIEW_REQUIRED")

    def test_lead_provenance_chain_and_counts(self):
        def consent(consent_id, batch="BATCH-1"):
            return {
                "id": consent_id,
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channels": ["voice"],
                "purposes": ["marketing"],
                "valid_from": "2026-02-01T00:00:00Z",
                "valid_to": None,
                "level": "express",
                "review_status": "approved",
                "source_type": "lead",
                "lead_batch_id": batch,
                "evidence_ref": f"con://{consent_id}",
            }

        bundle = _evidence(
            communications=[],
            consents=[
                consent("OK", "BATCH-OK"),
                consent("LATE", "BATCH-LATE"),
                consent("NONE", "BATCH-NONE"),
                consent("SELLER", "BATCH-SELLER"),
            ],
            lead_batches=[
                {
                    "id": "BATCH-OK",
                    "vendor_id": "VENDOR-1",
                    "received_at": "2026-02-02T00:00:00Z",
                    "claimed_count": 1,
                    "evidence_ref": "batch://ok",
                },
                {
                    "id": "BATCH-LATE",
                    "vendor_id": "VENDOR-1",
                    "received_at": "2026-02-01T00:00:00Z",
                    "claimed_count": 1,
                    "evidence_ref": "batch://late",
                },
                {
                    "id": "BATCH-NONE",
                    "vendor_id": "VENDOR-1",
                    "received_at": "2026-02-02T00:00:00Z",
                    "claimed_count": 2,
                    "evidence_ref": "batch://none",
                },
                {
                    "id": "BATCH-SELLER",
                    "vendor_id": "VENDOR-1",
                    "received_at": "2026-02-02T00:00:00Z",
                    "claimed_count": 1,
                    "evidence_ref": "batch://seller",
                },
            ],
            consent_chain=[
                {
                    "id": "CH-OK",
                    "consent_id": "OK",
                    "seller_id": "BANK-A",
                    "captured_at": "2026-02-02T00:00:00Z",
                    "artifact_ref": "artifact://ok",
                },
                {
                    "id": "CH-LATE",
                    "consent_id": "LATE",
                    "seller_id": "BANK-A",
                    "captured_at": "2026-02-01T00:00:01Z",
                    "artifact_ref": "artifact://late",
                },
                {
                    "id": "CH-SELLER",
                    "consent_id": "SELLER",
                    "seller_id": "SELLER-X",
                    "captured_at": "2026-02-01T00:00:00Z",
                    "artifact_ref": "artifact://seller",
                },
            ],
            affiliate_mapping=[],
            completeness={"lead_batches": {"complete": True, "evidence_ref": "ref://leads"}},
        )
        by_id = self._statuses(bundle, "TCPA-06")
        self.assertEqual(by_id["OK"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["LATE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("after batch receipt", by_id["LATE"]["reason"])
        self.assertEqual(by_id["NONE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["SELLER"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["BATCH-NONE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("claimed 2", by_id["BATCH-NONE"]["reason"])
        self.assertEqual(by_id["BATCH-OK"]["status"], "NO_EXCEPTION")

    def test_fax_permission_opt_out_and_scope(self):
        def fax(fax_id, **changes):
            row = {
                "id": fax_id,
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "fax",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "is_advertisement": True,
                "notice_review_status": "approved",
                "evidence_ref": f"fax://{fax_id}",
            }
            row.update(changes)
            return row

        permission = {
            "id": "CON-FAX",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-1",
            "channels": ["fax"],
            "purposes": ["marketing"],
            "valid_from": "2026-01-01T00:00:00Z",
            "valid_to": None,
            "level": "written",
            "review_status": "approved",
            "evidence_ref": "con://fax",
        }
        bundle = _evidence(
            communications=[
                fax("OK"),
                fax("OPT"),
                fax("NONE", recipient_id="CUST-2"),
                fax("NOTICE", notice_review_status="pending"),
                fax("PLAIN", is_advertisement=False),
                fax("OUT", fax_scope="no"),
                fax("BLANK", is_advertisement=None),
            ],
            consents=[permission],
            suppressions=[
                {
                    "id": "SUP-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channels": ["fax"],
                    "purposes": ["marketing"],
                    "valid_from": "2026-10-01T00:00:00Z",
                    "valid_to": None,
                    "evidence_ref": "sup://1",
                }
            ],
            completeness={},
        )
        by_id = self._statuses(bundle, "TCPA-23")
        self.assertEqual(by_id["OK"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("opt-out", by_id["OK"]["reason"])
        self.assertEqual(by_id["OPT"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["NONE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("no approved permission", by_id["NONE"]["reason"])
        self.assertEqual(by_id["NOTICE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["PLAIN"]["status"], "NOT_APPLICABLE")
        self.assertEqual(by_id["OUT"]["status"], "NOT_APPLICABLE")
        self.assertEqual(by_id["BLANK"]["status"], "INSUFFICIENT_DATA")

    def test_vendor_inventory_and_late_propagation(self):
        bundle = _evidence(
            communications=[
                {
                    "id": "C-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channel": "voice",
                    "purpose": "marketing",
                    "occurred_at": "2026-10-15T15:00:00Z",
                    "vendor_id": "VENDOR-OK",
                    "evidence_ref": "call://1",
                },
                {
                    "id": "C-2",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channel": "voice",
                    "purpose": "marketing",
                    "occurred_at": "2026-10-15T16:00:00Z",
                    "vendor_id": "VENDOR-NEW",
                    "evidence_ref": "call://2",
                },
            ],
            vendor_inventory=[
                {
                    "id": "INV-OK",
                    "vendor_id": "VENDOR-OK",
                    "in_scope": True,
                    "contract_ref": "contract://ok",
                    "evidence_ref": "vendor://ok",
                },
                {
                    "id": "INV-LATE",
                    "vendor_id": "VENDOR-LATE",
                    "in_scope": True,
                    "contract_ref": "contract://late",
                    "evidence_ref": "vendor://late",
                },
                {
                    "id": "INV-QUIET",
                    "vendor_id": "VENDOR-QUIET",
                    "in_scope": True,
                    "contract_ref": "contract://quiet",
                    "evidence_ref": "vendor://quiet",
                },
            ],
            suppressions=[
                {
                    "id": "SUP-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channels": ["voice"],
                    "purposes": ["marketing"],
                    "valid_from": "2026-10-01T00:00:00Z",
                    "valid_to": None,
                    "evidence_ref": "sup://1",
                }
            ],
            suppression_propagation=[
                {
                    "id": "PROP-OK",
                    "suppression_id": "SUP-1",
                    "vendor_id": "VENDOR-OK",
                    "acknowledged_at": "2026-10-01T00:00:00Z",
                    "evidence_ref": "prop://ok",
                },
                {
                    "id": "PROP-LATE",
                    "suppression_id": "SUP-1",
                    "vendor_id": "VENDOR-LATE",
                    "acknowledged_at": "2026-10-01T00:00:01Z",
                    "evidence_ref": "prop://late",
                },
            ],
            completeness={"vendor_inventory": {"complete": True, "evidence_ref": "ref://vendors"}},
        )
        by_id = self._statuses(bundle, "TCPA-25")
        self.assertEqual(by_id["VENDOR-OK"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["VENDOR-LATE"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("SUP-1", by_id["VENDOR-LATE"]["reason"])
        self.assertEqual(by_id["VENDOR-NEW"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["VENDOR-QUIET"]["status"], "REVIEW_REQUIRED")

    def test_complaint_feedback_uses_prior_results(self):
        communications = [
            {
                "id": "C-CLEAR",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "evidence_ref": "call://clear",
            },
            {
                "id": "C-FLAG",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-2",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T15:00:00Z",
                "evidence_ref": "call://flag",
            },
        ]
        complaints = [
            {
                "id": "CMP-CLEAR",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "received_at": "2026-10-20T00:00:00Z",
                "category": "consent",
                "communication_id": "C-CLEAR",
                "evidence_ref": "cmp://clear",
            },
            {
                "id": "CMP-FLAG",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-2",
                "received_at": "2026-10-20T00:00:00Z",
                "category": "consent",
                "communication_id": "C-FLAG",
                "evidence_ref": "cmp://flag",
            },
            {
                "id": "CMP-NONE",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-3",
                "received_at": "2026-10-20T00:00:00Z",
                "category": "consent",
                "communication_id": "",
                "evidence_ref": "cmp://none",
            },
        ]
        bundle = _evidence(
            communications=communications,
            complaints=complaints,
            completeness={"complaints": {"complete": True, "evidence_ref": "ref://complaints"}},
        )
        by_id = self._statuses(
            bundle,
            "TCPA-26",
            {
                "prior_results": {
                    "TCPA-04": [
                        {
                            "subject_id": "C-CLEAR",
                            "contact_id": "C-CLEAR",
                            "status": "NO_EXCEPTION",
                            "evidence_refs": ["call://clear"],
                        },
                        {
                            "subject_id": "C-FLAG",
                            "contact_id": "C-FLAG",
                            "status": "POTENTIAL_EXCEPTION",
                            "evidence_refs": ["call://flag"],
                        },
                    ]
                }
            },
        )
        self.assertEqual(by_id["CMP-CLEAR"]["status"], "REVIEW_REQUIRED")
        self.assertIn("false negative", by_id["CMP-CLEAR"]["reason"])
        self.assertEqual(by_id["CMP-FLAG"]["status"], "NO_EXCEPTION")
        self.assertIn("Corroborated", by_id["CMP-FLAG"]["reason"])
        self.assertEqual(by_id["CMP-NONE"]["status"], "INSUFFICIENT_DATA")

    def test_evidence_hash_retention_and_orphan(self):
        bundle = _evidence(
            communications=[],
            artifact_index=[
                {
                    "id": "ART-OK",
                    "evidence_ref": "artifact://ok",
                    "record_type": "consent",
                    "recorded_sha256": "ABC",
                    "observed_sha256": "abc",
                    "created_at": "2026-01-01",
                    "deleted_at": "2026-01-11",
                },
                {
                    "id": "ART-HASH",
                    "evidence_ref": "artifact://hash",
                    "record_type": "consent",
                    "recorded_sha256": "aaa",
                    "observed_sha256": "bbb",
                    "created_at": "2026-01-01",
                    "deleted_at": "",
                },
                {
                    "id": "ART-EARLY",
                    "evidence_ref": "artifact://early",
                    "record_type": "consent",
                    "recorded_sha256": "ccc",
                    "observed_sha256": "ccc",
                    "created_at": "2026-01-01",
                    "deleted_at": "2026-01-10",
                },
                {
                    "id": "ART-TYPE",
                    "evidence_ref": "artifact://type",
                    "record_type": "recording",
                    "recorded_sha256": "ddd",
                    "observed_sha256": "ddd",
                    "created_at": "2026-01-01",
                    "deleted_at": "",
                },
            ],
            retention_schedule=[
                {"record_type": "consent", "min_retention_days": 10, "source_ref": "schedule://consent"}
            ],
            completeness={"artifact_index": {"complete": True, "evidence_ref": "ref://artifacts"}},
        )
        by_id = self._statuses(
            bundle,
            "TCPA-27",
            {
                "prior_results": {
                    "TCPA-04": [
                        {
                            "subject_id": "C-1",
                            "status": "NO_EXCEPTION",
                            "evidence_refs": ["artifact://missing"],
                        }
                    ]
                }
            },
        )
        self.assertEqual(by_id["ART-OK"]["status"], "NO_EXCEPTION")
        self.assertEqual(by_id["ART-HASH"]["status"], "POTENTIAL_EXCEPTION")
        self.assertEqual(by_id["ART-EARLY"]["status"], "POTENTIAL_EXCEPTION")
        self.assertIn("deleted before", by_id["ART-EARLY"]["reason"])
        self.assertEqual(by_id["ART-TYPE"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(by_id["artifact://missing"]["status"], "INSUFFICIENT_DATA")


if __name__ == "__main__":
    unittest.main()
