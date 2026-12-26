"""Coverage is about a specific procedure, never a legal opinion about the period."""
from __future__ import annotations

from datetime import date, timedelta

from .temporal import EvidenceIssue, instant, local_day

# Date of the assertion, not the date on which a supporting file was uploaded.
POPULATIONS = {
    "TCPA-05": ("consents", "valid_from"),
    "TCPA-06": ("consents", "valid_from"),
    "TCPA-07": ("inbound_messages", "received_at"),
    "TCPA-08": ("revocations", "received_at"),
    "TCPA-12": ("internal_dnc_history", "requested_at"),
    "TCPA-15": ("ivr_events", "at"),
    "TCPA-19": ("opt_out_events", "received_at"),
    "TCPA-21": ("answer_events", "greeting_end_at"),
    "TCPA-22": ("dial_events", "ring_started_at"),
    "TCPA-26": ("complaints", "received_at"),
    "TCPA-27": ("artifact_index", "created_at"),
}
OUTSIDE_PERIOD = "Event falls outside the selected audit period, using the local date in the record."
GROUPED = {"TCPA-16", "TCPA-18", "TCPA-21", "TCPA-25"}


def bounds(rule):
    return date.fromisoformat(rule["from"]), date.fromisoformat(rule["through"])


def rule_for(test, day):
    for rule in test["rule_periods"]:
        start, end = bounds(rule)
        if start <= day <= end:
            return rule
    return None


def period_info(test, start, end):
    gaps, versions = [], []
    cursor = start
    for rule in sorted(test["rule_periods"], key=lambda r: r["from"]):
        lo, hi = bounds(rule)
        if hi < start or lo > end:
            continue
        if lo > cursor:
            gaps.append(f"{cursor} to {lo - timedelta(days=1)}")
        versions.append({**rule, "applied_from": str(max(lo, start)), "applied_through": str(min(hi, end))})
        if hi >= end:
            cursor = None
            break
        cursor = hi + timedelta(days=1)
    if cursor is not None:
        gaps.append(f"{cursor} to {end}")
    label = ("Partial coverage" if versions else "Rule review needed") if gaps else (
        "Data comparison only" if versions[0]["kind"] == "technical" else
        "Audit procedure" if versions[0]["kind"] == "method" else "Federal screen")
    return {"status": label, "versions": versions, "unverified_periods": gaps}


def event_day(row, field):
    value = row.get(field)
    if field == "created_at" and isinstance(value, str) and len(value) == 10:
        return date.fromisoformat(value)
    return instant(value).date()


def period_day(row, field):
    """Local date used for the audit period. Rule versions still use the UTC date."""
    value = row.get(field)
    if field == "created_at" and isinstance(value, str) and len(value) == 10:
        return date.fromisoformat(value)
    return local_day(value, row.get("recipient_timezone"))


def split_population(test, bundle):
    """Keep unsupported rows out of executors, including ones without internal date checks."""
    key = test["id"]
    table, field = POPULATIONS.get(key, ("communications", "occurred_at"))
    rows = bundle.get(table, [])
    # Supporting artifacts can legitimately predate the engagement.
    if key in {"TCPA-02", "TCPA-05", "TCPA-06", "TCPA-27"}:
        return rows, [], table
    window = bundle.get("reconciliation", {})
    window = window.get("audit_period") if isinstance(window, dict) else None
    eligible, pending, held = [], [], []
    for row in rows:
        try:
            day = event_day(row, field)
        except (EvidenceIssue, ValueError):
            # Preserve the executor's specific invalid-evidence checks.
            eligible.append(row)
            continue
        local = period_day(row, field)
        if window and not (window["from"] <= str(local) <= window["through"]):
            held.append({"subject_type": table, "subject_id": row["id"], "status": "NOT_APPLICABLE",
                         "reason": OUTSIDE_PERIOD,
                         "rule_version": "OUTSIDE_PERIOD", "event_date": str(local),
                         "evidence_refs": [row["evidence_ref"]] if row.get("evidence_ref") else []})
        elif rule_for(test, day):
            eligible.append(row)
        else:
            pending.append((row, day))
    # Never form a clean frequency or campaign denominator by dropping unknown dates.
    grouped = key in GROUPED and bool(pending or held)
    if grouped:
        pending.extend((r, None) for r in eligible)
        eligible = []
    for row, day in pending:
        reason = (f"No validated {key} rule for {day}. Verify the historical requirement before concluding."
                  if day else "Aggregate withheld because the population crosses a rule or audit boundary. Review the complete group.")
        held.append({"subject_type": table, "subject_id": row["id"],
                     "status": "REVIEW_REQUIRED", "reason": reason,
                     "event_date": str(day) if day else None, "rule_version": "UNVERIFIED",
                     "evidence_refs": [row["evidence_ref"]] if row.get("evidence_ref") else []})
    return eligible, held, table

def engagement_period(test, engagement):
    if not test.get("rule_periods"):
        return {"status": "Auditor-defined", "versions": [], "unverified_periods": []}
    return period_info(test, engagement["start"], engagement["end"])


def result_version(test, item, by_id):
    """Tag each outcome with its own event rule, including in mixed-period uploads."""
    if item["subject_type"] == "migration":
        return {"rule_version": "TCPA-12-migration-counts"}
    if len(test["rule_periods"]) == 1:
        return {"rule_version": test["rule_periods"][0]["version"]}
    field = POPULATIONS.get(test["id"], ("communications", "occurred_at"))[1]
    row = by_id.get(item["subject_id"], {})
    try:
        day = event_day(row, field)
    except ValueError:
        return {"rule_version": "NOT_EVALUATED"}
    rule = rule_for(test, day)
    return {"event_date": str(day), "rule_version": rule["version"] if rule else "UNVERIFIED"}
