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
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .catalog import load_catalog


class EvidenceIssue(ValueError):
    """A record cannot support a reliable analytical disposition."""


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def text_field(row: dict, key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise EvidenceIssue(f"Missing or invalid {key}")
    return value


def instant(value: object) -> datetime:
    if not isinstance(value, str):
        raise EvidenceIssue("Timestamp must be an ISO 8601 string with a UTC offset")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise EvidenceIssue("Invalid ISO 8601 timestamp") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise EvidenceIssue("Naive timestamp: UTC offset required")
    return result.astimezone(timezone.utc)


def interval(row: dict) -> tuple[datetime, datetime | None]:
    start = instant(row.get("valid_from"))
    end = instant(row["valid_to"]) if row.get("valid_to") is not None else None
    if end is not None and end <= start:
        raise EvidenceIssue("Invalid interval: valid_to must follow valid_from")
    return start, end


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


def calling_hours(contact: dict, at: datetime, context: dict) -> dict:
    zone = text_field(contact, "recipient_timezone")
    ref = text_field(contact, "timezone_evidence_ref")
    try:
        local = at.astimezone(ZoneInfo(zone))
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise EvidenceIssue("Unknown IANA recipient timezone") from exc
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


def prepare(bundle: dict) -> dict:
    if not isinstance(bundle, dict) or bundle.get("schema_version") != "1.0":
        raise ValueError("Evidence bundle requires schema_version '1.0'")
    if not isinstance(bundle.get("communications"), list):
        raise ValueError("communications must be a list")
    if not isinstance(bundle.get("completeness", {}), dict):
        raise ValueError("completeness must be an object")
    for name, declaration in bundle.get("completeness", {}).items():
        if not isinstance(declaration, dict):
            raise ValueError(f"Invalid completeness declaration for {name}")
        if declaration.get("complete") is True:
            text_field(declaration, "evidence_ref")
            if name not in bundle:
                raise ValueError(f"{name} declared complete but table is absent")
    context = {"bundle": bundle}
    contacts = set()
    for table in ("communications", "consents", "suppressions", "dnc_checks"):
        rows = bundle.get(table, [])
        if not isinstance(rows, list):
            raise ValueError(f"{table} must be a list")
        ids = set()
        index = defaultdict(list)
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"{table}: every row must be an object")
            identifier = text_field(row, "id")
            if identifier in ids:
                raise ValueError(f"Duplicate id in {table}: {identifier}")
            ids.add(identifier)
            if table == "communications":
                contacts.add(identifier)
            elif table == "dnc_checks":
                key = text_field(row, "contact_id")
                if key not in contacts:
                    raise ValueError("dnc_checks contains an orphan contact_id")
                index[key].append(row)
            else:
                key = (text_field(row, "caller_id"), text_field(row, "recipient_id"))
                index[key].append(row)
        context[table] = index
    return context


def assess(contact: dict, test: dict, context: dict, first: date, last: date) -> dict:
    try:
        at = instant(contact.get("occurred_at"))
        if not first <= at.date() <= last:
            raise EvidenceIssue(
                "Event date outside this pack's supported UTC dates; select a reviewed pack"
            )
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
        result = EXECUTORS[test["executor"]](contact, at, context)
        result["evidence_refs"] = [scope_ref] + result["evidence_refs"]
        return result
    except (EvidenceIssue, TypeError, KeyError) as exc:
        # Malformed/missing facts must never silently turn into a clean result.
        return outcome("INSUFFICIENT_DATA", str(exc))


def run_audit(
    bundle: dict, regulation: str = "tcpa", test_ids: list[str] | None = None
) -> dict:
    """Return JSON-serializable evidence results for every supplied contact.

    Structural ambiguity (e.g. duplicate IDs) raises ValueError. Record-level
    missing facts produce INSUFFICIENT_DATA. No network or AI calls are made.
    """
    pack = load_catalog(regulation)
    context = prepare(bundle)
    first = date.fromisoformat(pack["supported_event_dates"]["from"])
    last = date.fromisoformat(pack["supported_event_dates"]["through"])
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
    results = []
    for contact in contacts:
        for test in checks:
            result = assess(contact, test, context, first, last)
            refs = result["evidence_refs"]
            if isinstance(contact.get("evidence_ref"), str) and contact["evidence_ref"]:
                refs.insert(0, contact["evidence_ref"])
            results.append(
                {"test_id": test["id"], "contact_id": contact["id"], **result}
            )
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
    for test in pack["tests"]:
        counts = Counter(r["status"] for r in results if r["test_id"] == test["id"])
        denominator = len(contacts) - counts["NOT_APPLICABLE"]
        assessed = counts["NO_EXCEPTION"] + counts["POTENTIAL_EXCEPTION"]
        coverage.append(
            {
                "test_id": test["id"],
                "title": test["title"],
                "execution": "EXECUTED"
                if test in checks and contacts
                else "NOT_EXECUTED",
                "counts": {key: counts[key] for key in statuses},
                "assessment_coverage": assessed / denominator
                if test in checks and denominator
                else None,
            }
        )
    code_hash = hashlib.sha256()
    for filename in ("__init__.py", "catalog.py", "engine.py", "cli.py"):
        code_hash.update(filename.encode())
        code_hash.update(Path(__file__).with_name(filename).read_bytes())
    return {
        "report_schema_version": "1.0",
        "package_version": "0.1.0",
        "pack_version": pack["version"],
        "regulation": pack["regulation"],
        "selected_test_ids": [test["id"] for test in checks],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pack_sha256": digest(pack),
        "input_sha256": digest(bundle),
        "code_sha256": code_hash.hexdigest(),
        "supported_event_dates": pack["supported_event_dates"],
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
            {r["contact_id"] for r in results if r["status"] == "POTENTIAL_EXCEPTION"}
        ),
        "coverage": coverage,
        "results": results,
        "limitations": [
            "No overall legal-compliance or audit opinion is produced.",
            "Count matching alone does not establish population completeness or data accuracy.",
            "Applicability, source artifacts, completeness declarations and exception approvals are supplied by the engagement team and not authenticated by this software.",
            "Consent metadata and suppression intervals are tested separately; consent findings alone cannot establish permission to contact.",
            f"{len(pack['tests']) - len(checks)} catalog procedures were not selected or have no executor; state and other regulatory overlays are not included.",
            "The prototype is in-memory; large production populations require a validated scalable adapter.",
        ],
    }
