"""Deterministic checks over an explicitly scoped, normalized evidence bundle.

The runner never infers legal applicability, verifies external artifacts, or
issues a compliance opinion. See docs/data-contract.md for the trust boundary.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from . import __version__
from .catalog import load_catalog
from .periods import OUTSIDE_PERIOD, bounds, result_version, rule_for, split_population
from .tables import TABLES, VIRTUAL_COMPLETENESS
from .temporal import EvidenceIssue, instant, interval, local_day, text_field, zone
from .wave1 import WAVE1_EXECUTORS
from .wave2 import WAVE2_EXECUTORS
from .wave3 import WAVE3_EXECUTORS
from .wave4 import WAVE4_EXECUTORS


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def scope_matches(row: dict, contact: dict) -> bool:
    for field, value in (
        ("channels", contact["channel"]),
        ("purposes", contact["purpose"]),
    ):
        values = row.get(field)
        if (
            not isinstance(values, list)
            or not values
            or any(not isinstance(v, str) or not v.strip() for v in values)
        ):
            raise EvidenceIssue(f"{field} must be a nonempty list of strings")
        if value not in values:
            return False
    return True


def outcome(status: str, reason: str, refs: list[str] | None = None) -> dict:
    return {"status": status, "reason": reason, "evidence_refs": refs or []}


def test_parameters(test: dict) -> dict:
    return {
        key: spec["value"]
        for key, spec in test.get("parameters", {}).items()
        if isinstance(spec, dict) and "value" in spec
    }


def resolve_executor(test: dict, at_date: date) -> str | None:
    variants = test.get("executor_variants")
    if not variants:
        return test.get("executor")
    for variant in variants:
        v_from = date.fromisoformat(variant["from"])
        v_through = date.fromisoformat(variant["through"])
        if v_from <= at_date <= v_through:
            return variant.get("executor")
    return None


def calling_hours(contact: dict, at: datetime, context: dict) -> dict:
    tz_name = text_field(contact, "recipient_timezone")
    ref = text_field(contact, "timezone_evidence_ref")
    local = at.astimezone(zone(tz_name))
    outside = local.time() < time(8) or local.time() > time(21)
    return outcome(
        "POTENTIAL_EXCEPTION" if outside else "NO_EXCEPTION",
        f"Recipient-local initiation time: {local.isoformat()}; federal screen 08:00–21:00 inclusive",
        [ref],
    )


def complete(context: dict, table: str) -> None:
    declaration = context["bundle"].get("completeness", {}).get(table, {})
    if declaration.get("complete") is not True or not declaration.get("evidence_ref"):
        raise EvidenceIssue(f"{table}: evidenced completeness declaration required")


def consent(contact: dict, at: datetime, context: dict) -> dict:
    complete(context, "consents")
    required = contact.get("required_consent")
    if required not in {"express", "written"}:
        raise EvidenceIssue("required_consent must be express or written")
    candidates = context["consents"].get(
        (contact["caller_id"], contact["recipient_id"]), []
    )
    reviewed, uncertain = [], []
    for record in candidates:
        if not scope_matches(record, contact):
            continue
        start, end = interval(record)
        if start > at or (end is not None and at >= end):
            continue
        ref = text_field(record, "evidence_ref")
        if record.get("level") not in {"express", "written"}:
            raise EvidenceIssue("Consent level must be express or written")
        if record.get("review_status") not in {"approved", "pending", "rejected"}:
            raise EvidenceIssue("Invalid consent review_status")
        if start == at:
            uncertain.append(ref)
        elif record["review_status"] == "pending":
            uncertain.append(ref)
        elif record["review_status"] == "approved" and (
            required == "express" or record["level"] == "written"
        ):
            reviewed.append(ref)
    if reviewed:
        return outcome(
            "NO_EXCEPTION",
            "Matching prior consent metadata approved by reviewer; artifact validity not re-tested",
            reviewed,
        )
    if uncertain:
        return outcome(
            "REVIEW_REQUIRED",
            "Consent review unresolved or timestamp indistinguishable from contact time",
            uncertain,
        )
    return outcome(
        "POTENTIAL_EXCEPTION",
        "No matching approved prior consent at the required level in the declared-complete evidence",
    )


def suppression(contact: dict, at: datetime, context: dict) -> dict:
    complete(context, "suppressions")
    matches = []
    for record in context["suppressions"].get(
        (contact["caller_id"], contact["recipient_id"]), []
    ):
        if not scope_matches(record, contact):
            continue
        start, end = interval(record)
        if start <= at and (end is None or at < end):
            matches.append(text_field(record, "evidence_ref"))
    return outcome(
        "POTENTIAL_EXCEPTION" if matches else "NO_EXCEPTION",
        "Contact intersects an approved suppression interval"
        if matches
        else "No active matching suppression in declared-complete history; intake and deadline controls tested separately",
        matches,
    )


def dnc_record(contact: dict, at: datetime, context: dict) -> tuple[dict, datetime]:
    complete(context, "dnc_checks")
    matches = context["dnc_checks"].get(contact["id"], [])
    if len(matches) != 1:
        raise EvidenceIssue("Exactly one historical DNC check per contact is required")
    record = matches[0]
    text_field(record, "evidence_ref")
    snapshot = instant(record.get("snapshot_at"))
    checked = instant(record.get("checked_at"))
    if snapshot > checked or checked > at:
        raise EvidenceIssue("DNC snapshot/check occurred after its dependent event")
    return record, snapshot


def national_dnc(contact: dict, at: datetime, context: dict) -> dict:
    record, snapshot = dnc_record(contact, at, context)
    if type(record.get("is_listed")) is not bool:
        raise EvidenceIssue("DNC is_listed must be a JSON boolean")
    refs = [record["evidence_ref"]]
    if at - snapshot > timedelta(days=31):
        raise EvidenceIssue(
            "Stale DNC snapshot cannot establish event-time screening; see TCPA-11"
        )
    if not record["is_listed"]:
        return outcome(
            "NO_EXCEPTION",
            "Historical screening metadata reports no registry match",
            refs,
        )
    decision = record.get("exception_status")
    if decision == "approved":
        refs.append(text_field(record, "exception_evidence_ref"))
        return outcome(
            "NO_EXCEPTION",
            "Registry match has an event-specific approved exception; legal basis not re-tested",
            refs,
        )
    if decision == "none":
        return outcome(
            "POTENTIAL_EXCEPTION",
            "Registry match with no approved exception recorded",
            refs,
        )
    return outcome(
        "REVIEW_REQUIRED",
        "Registry match requires resolution of the exception basis",
        refs,
    )


def dnc_freshness(contact: dict, at: datetime, context: dict) -> dict:
    record, snapshot = dnc_record(contact, at, context)
    age = (at - snapshot).total_seconds() / 86400
    return outcome(
        "POTENTIAL_EXCEPTION" if age > 31 else "NO_EXCEPTION",
        f"Registry snapshot age is {age:.6f} elapsed days; this checks freshness only",
        [record["evidence_ref"]],
    )


EXECUTORS = {
    "calling_hours": calling_hours,
    "consent": consent,
    "suppression": suppression,
    "national_dnc": national_dnc,
    "dnc_freshness": dnc_freshness,
}

UNIT_EXECUTORS = {
    **WAVE1_EXECUTORS,
    **WAVE2_EXECUTORS,
    **WAVE3_EXECUTORS,
    **WAVE4_EXECUTORS,
}


def prepare(bundle: dict) -> dict:
    if not isinstance(bundle, dict) or bundle.get("schema_version") not in {"1.0", "1.1"}:
        raise ValueError("Evidence bundle requires schema_version '1.0' or '1.1'")
    if not isinstance(bundle.get("communications"), list):
        raise ValueError("communications must be a list")
    if not isinstance(bundle.get("completeness", {}), dict):
        raise ValueError("completeness must be an object")
    for name, declaration in bundle.get("completeness", {}).items():
        if not isinstance(declaration, dict):
            raise ValueError(f"Invalid completeness declaration for {name}")
        if declaration.get("complete") is True:
            text_field(declaration, "evidence_ref")
            required_table = VIRTUAL_COMPLETENESS.get(name, name)
            if required_table not in bundle:
                raise ValueError(f"{name} declared complete but table is absent")
    context: dict = {"bundle": bundle}
    primary_keys: dict[str, set[str]] = {}
    for table, spec in TABLES.items():
        rows = bundle.get(table, [])
        if not isinstance(rows, list):
            raise ValueError(f"{table} must be a list")
        ids: set[str] = set()
        index: dict = defaultdict(list)
        pk_field = spec["primary_key"]
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"{table}: every row must be an object")
            identifier = text_field(row, pk_field)
            if identifier in ids:
                raise ValueError(f"Duplicate {pk_field} in {table}: {identifier}")
            ids.add(identifier)
            for fk_field, parent_table in spec["foreign_keys"]:
                fk_value = text_field(row, fk_field)
                if fk_value not in primary_keys.get(parent_table, set()):
                    raise ValueError(f"{table} contains an orphan {fk_field}")
            index_by = spec["index_by"]
            if index_by is not None:
                if len(index_by) == 1:
                    key = text_field(row, index_by[0])
                else:
                    key = tuple(text_field(row, k) for k in index_by)
                index[key].append(row)
        primary_keys[table] = ids
        context[table] = index
    return context


def _sort_tests(checks: list[dict]) -> list[dict]:
    """Order tests topologically by depends_on while preserving catalog order."""
    by_id = {t["id"]: t for t in checks}
    ordered: list[dict] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(test_id: str) -> None:
        if test_id in visited:
            return
        if test_id in visiting:
            raise ValueError(f"Cyclic test dependency involving {test_id}")
        visiting.add(test_id)
        for dep in by_id[test_id].get("depends_on", []):
            if dep in by_id:
                visit(dep)
        visiting.remove(test_id)
        visited.add(test_id)
        ordered.append(by_id[test_id])

    for test in checks:
        visit(test["id"])
    return ordered


def assess(contact: dict, test: dict, context: dict) -> dict:
    try:
        at = instant(contact.get("occurred_at"))
        window = context["bundle"].get("reconciliation", {})
        window = window.get("audit_period") if isinstance(window, dict) else None
        day = local_day(contact["occurred_at"], contact.get("recipient_timezone"))
        if window and not (date.fromisoformat(window["from"]) <= day <= date.fromisoformat(window["through"])):
            return {**outcome("NOT_APPLICABLE", OUTSIDE_PERIOD),
                    "event_date": str(day), "rule_version": "OUTSIDE_PERIOD"}
        text_field(contact, "evidence_ref")
        for field in ("caller_id", "recipient_id", "purpose", "channel"):
            text_field(contact, field)
        if contact["channel"] not in {"voice", "sms"}:
            raise EvidenceIssue("Executable checks support voice and sms only")
        applicability = contact.get("applicability", {})
        if not isinstance(applicability, dict):
            raise EvidenceIssue("applicability must be an object")
        decision = applicability.get(test["id"], {})
        if not isinstance(decision, dict):
            raise EvidenceIssue("Applicability decision must be an object")
        if decision.get("decision") not in {"yes", "no"}:
            return outcome(
                "REVIEW_REQUIRED", "Applicability unresolved; no legal scope inferred"
            )
        scope_ref = text_field(decision, "evidence_ref")
        if decision["decision"] == "no":
            return outcome(
                "NOT_APPLICABLE",
                "Excluded by an evidenced applicability decision",
                [scope_ref],
            )
        rule = rule_for(test, at.date())
        if not rule:
            return {**outcome("REVIEW_REQUIRED",
                f"No validated {test['id']} rule for {at.date()}. Verify the historical requirement before concluding.",
                [scope_ref]), "rule_version": "UNVERIFIED", "event_date": str(at.date())}
        executor_name = resolve_executor(test, at.date())
        if not executor_name:
            raise EvidenceIssue(
                f"{test['id']}: no effective-dated executor variant for {at.date().isoformat()}"
            )
        result = EXECUTORS[executor_name](contact, at, context)
        result.update(rule_version=rule["version"], event_date=str(at.date()))
        result["evidence_refs"] = [scope_ref] + result["evidence_refs"]
        return result
    except (EvidenceIssue, TypeError, KeyError) as exc:
        # Malformed/missing facts must never silently turn into a clean result.
        return outcome("INSUFFICIENT_DATA", str(exc))


def run_audit(
    bundle: dict, regulation: str = "tcpa", test_ids: list[str] | None = None
) -> dict:
    """Return JSON-serializable evidence results for every supplied subject.

    Structural ambiguity (e.g. duplicate IDs) raises ValueError. Record-level
    missing facts produce INSUFFICIENT_DATA. No network or AI calls are made.
    """
    pack = load_catalog(regulation)
    context = prepare(bundle)
    context["pack"] = pack
    recon = bundle.get("reconciliation", {})
    if isinstance(recon, dict) and "audit_period" in recon:
        try:
            start, end = bounds(recon["audit_period"])
            if start > end:
                raise ValueError
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("audit_period requires ordered ISO dates from and through") from exc
    contacts = bundle["communications"]
    checks = [test for test in pack["tests"] if test["implementation"] == "implemented"]
    if test_ids is not None:
        available = {test["id"] for test in checks}
        if (
            not isinstance(test_ids, list)
            or not test_ids
            or any(
                not isinstance(test_id, str) or test_id not in available
                for test_id in test_ids
            )
        ):
            raise ValueError("Select at least one implemented test ID")
        if len(set(test_ids)) != len(test_ids):
            raise ValueError("Duplicate selected test ID")
        checks = [test for test in checks if test["id"] in test_ids]

    ordered_checks = _sort_tests(checks)
    results_by_test: dict[str, list[dict]] = {}
    context["prior_results"] = results_by_test

    for test in ordered_checks:
        first = bounds(test["rule_periods"][0])[0]
        last = bounds(test["rule_periods"][-1])[1]
        unit = test.get("unit", "communication")
        test_results: list[dict] = []
        if unit == "communication":
            for contact in contacts:
                result = assess(contact, test, context)
                refs = result["evidence_refs"]
                if isinstance(contact.get("evidence_ref"), str) and contact["evidence_ref"]:
                    refs.insert(0, contact["evidence_ref"])
                test_results.append(
                    {
                        "test_id": test["id"],
                        "subject_type": "communication",
                        "subject_id": contact["id"],
                        "contact_id": contact["id"],
                        **result,
                    }
                )
        else:
            executor_name = test.get("executor")
            eligible, held, table = split_population(test, bundle)
            test_results.extend({"test_id": test["id"], **item} for item in held)
            local = context
            if held:
                local = {**context, "bundle": {**bundle, table: eligible}}
            if eligible or not held:
                by_id = {r["id"]: r for r in eligible} if len(test["rule_periods"]) > 1 else {}
                for item in UNIT_EXECUTORS[executor_name](
                    test, local, first, last, test_parameters(test)
                ):
                    test_results.append({"test_id": test["id"],
                                         **result_version(test, item, by_id), **item})
        results_by_test[test["id"]] = test_results

    results = []
    for test in checks:
        results.extend(results_by_test.get(test["id"], []))

    reconciliation = bundle.get("reconciliation", {})
    if not isinstance(reconciliation, dict):
        raise ValueError("reconciliation must be an object")
    expected = reconciliation.get("expected_contacts")
    if expected is not None and (type(expected) is not int or expected < 0):
        raise ValueError("expected_contacts must be a nonnegative integer")
    recon_ref = reconciliation.get("evidence_ref")
    if not contacts:
        recon_status = "EMPTY_POPULATION"
    elif expected is None or not isinstance(recon_ref, str) or not recon_ref.strip():
        recon_status = "UNRECONCILED"
    else:
        recon_status = (
            "COUNT_MATCH_ONLY" if expected == len(contacts) else "COUNT_MISMATCH"
        )
    coverage = []
    statuses = (
        "NO_EXCEPTION",
        "POTENTIAL_EXCEPTION",
        "INSUFFICIENT_DATA",
        "REVIEW_REQUIRED",
        "NOT_APPLICABLE",
    )
    selected_ids = {t["id"] for t in checks}
    for test in pack["tests"]:
        unit = test.get("unit", "communication")
        t_results = [r for r in results if r["test_id"] == test["id"]]
        counts = Counter(r["status"] for r in t_results)
        if unit == "communication":
            executed = test["id"] in selected_ids and bool(contacts)
            denominator = len(contacts) - counts["NOT_APPLICABLE"]
        else:
            executed = test["id"] in selected_ids and bool(t_results)
            denominator = len(t_results) - counts["NOT_APPLICABLE"]
        assessed = counts["NO_EXCEPTION"] + counts["POTENTIAL_EXCEPTION"]
        coverage.append(
            {
                "test_id": test["id"],
                "title": test["title"],
                "unit": unit,
                "execution": "EXECUTED" if executed else "NOT_EXECUTED",
                "counts": {key: counts[key] for key in statuses},
                "assessment_coverage": assessed / denominator
                if executed and denominator
                else None,
            }
        )
    code_hash = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py"), key=lambda p: p.name):
        code_hash.update(path.name.encode())
        code_hash.update(path.read_bytes())
    return {
        "report_schema_version": "1.1",
        "package_version": __version__,
        "pack_version": pack["version"],
        "regulation": pack["regulation"],
        "selected_test_ids": [test["id"] for test in checks],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pack_sha256": digest(pack),
        "input_sha256": digest(bundle),
        "code_sha256": code_hash.hexdigest(),
        "rule_periods": {t["id"]: t["rule_periods"] for t in checks},
        "rules_used": {t["id"]: dict(Counter(r.get("rule_version", "NOT_EVALUATED")
            for r in results_by_test[t["id"]])) for t in checks},
        "sources": pack["sources"],
        "known_changes": pack["known_changes"],
        "population": {
            "supplied_contacts": len(contacts),
            "expected_contacts": expected,
            "count_reconciliation": recon_status,
            "evidence_ref": recon_ref,
            "all_supplied_contacts_processed": True,
            "full_population_assurance": "NOT_ESTABLISHED",
        },
        "summary": dict(Counter(r["status"] for r in results)),
        "unique_contacts_with_potential_exceptions": len(
            {
                r["contact_id"]
                for r in results
                if r.get("subject_type", "communication") == "communication"
                and r["status"] == "POTENTIAL_EXCEPTION"
            }
        ),
        "coverage": coverage,
        "results": results,
        "limitations": [
            *[f"{t['id']}: {count} event(s) outside the audit period excluded."
              for t in checks if (count := sum(r.get("rule_version") == "OUTSIDE_PERIOD" for r in results_by_test[t["id"]]))],
            *[f"{t['id']}: {count} result(s) held for historical rule review. No regulatory conclusion was drawn."
              for t in checks if (count := sum(r.get("rule_version") == "UNVERIFIED" for r in results_by_test[t["id"]]))],
            *[f"{t['id']} · {v['version']}: {v['basis']} {' '.join(v.get('sources', []))}"
              for t in checks for v in t["rule_periods"] if "basis" in v and
              any(r.get("rule_version") == v["version"] for r in results_by_test[t["id"]])],
            "No overall legal-compliance or audit opinion is produced.",
            "Count matching alone does not establish population completeness or data accuracy.",
            "Applicability, source artifacts, completeness declarations and exception approvals are supplied by the engagement team and not authenticated by this software.",
            "Consent metadata and suppression intervals are tested separately; consent findings alone cannot establish permission to contact.",
            f"{len(pack['tests']) - len(checks)} catalog procedures were not selected or have no executor; state and other regulatory overlays are not included.",
            "The prototype is in-memory; large production populations require a validated scalable adapter.",
        ],
    }
