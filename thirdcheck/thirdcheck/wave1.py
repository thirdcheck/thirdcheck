"""Wave 1 deterministic executors: population completeness and revocation lifecycle."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time

from .periods import rule_for
from .temporal import (
    EvidenceIssue,
    business_days_between,
    instant,
    interval,
    iso_date,
    text_field,
    zone,
)


def _partition_outcome(
    subject_id: str,
    contact_id: str,
    status: str,
    reason: str,
    refs: list[str] | None = None,
) -> dict:
    return {
        "subject_type": "partition",
        "subject_id": subject_id,
        "contact_id": contact_id,
        "status": status,
        "reason": reason,
        "evidence_refs": refs or [],
    }


def _dedupe_refs(refs: list[str]) -> list[str]:
    seen = set()
    ordered = []
    for ref in refs:
        if ref and ref not in seen:
            seen.add(ref)
            ordered.append(ref)
    return ordered


def partition_reconciliation(
    test: dict,
    context: dict,
    first: date,
    last: date,
    params: dict,
) -> list[dict]:
    """TCPA-02: reconcile communications against partition control totals, duplicates, and cutoff."""
    bundle = context["bundle"]
    contacts = bundle["communications"]
    raw_controls = bundle.get("control_totals", [])

    if not contacts and not raw_controls:
        return []

    declaration = bundle.get("completeness", {}).get("control_totals", {})
    decl_ref = declaration.get("evidence_ref")
    if declaration.get("complete") is not True or not isinstance(decl_ref, str) or not decl_ref.strip():
        return [
            _partition_outcome(
                "control_totals",
                "control_totals",
                "INSUFFICIENT_DATA",
                "control_totals: evidenced completeness declaration required",
            )
        ]

    recon = bundle.get("reconciliation", {})
    tz_value = recon.get("partition_timezone")
    if tz_value is None:
        tz_value = params.get("partition_timezone", "UTC")
    try:
        tz = zone(tz_value)
    except EvidenceIssue as exc:
        return [
            _partition_outcome(
                "partition_timezone",
                "partition_timezone",
                "INSUFFICIENT_DATA",
                str(exc),
                [decl_ref],
            )
        ]
    tz_name = str(tz_value).strip()

    win_value = recon.get("extract_window")
    if win_value is None:
        win_value = params.get("extract_window")
    try:
        if not isinstance(win_value, dict):
            raise EvidenceIssue("extract_window must be an object with from and through dates")
        win_from = iso_date(win_value.get("from"), "extract_window.from")
        win_through = iso_date(win_value.get("through"), "extract_window.through")
        if win_from > win_through:
            raise EvidenceIssue("extract_window.from must be on or before extract_window.through")
        if win_from < first or win_through > last:
            raise EvidenceIssue(
                "extract_window falls outside this pack's supported UTC dates; select a reviewed pack"
            )
    except EvidenceIssue as exc:
        return [
            _partition_outcome(
                "extract_window",
                "extract_window",
                "INSUFFICIENT_DATA",
                str(exc),
                [decl_ref],
            )
        ]

    results: list[dict] = []
    control_by_key: dict[tuple[str, str, str, str], dict] = {}
    bad_control_keys: dict[tuple[str, str, str, str], tuple[str, list[str]]] = {}

    for row in raw_controls:
        row_id = row.get("id", "?")
        row_ref = row.get("evidence_ref") if isinstance(row.get("evidence_ref"), str) else ""
        try:
            source_system = text_field(row, "source_system").strip()
            caller_id = text_field(row, "caller_id").strip()
            day_str = iso_date(row.get("day"), "control_totals.day").isoformat()
            channel = text_field(row, "channel").strip()
            text_field(row, "evidence_ref")
            expected_count = row.get("expected_count")
            if type(expected_count) is not int or expected_count < 0:
                raise EvidenceIssue("control_totals.expected_count must be a nonnegative integer")
        except EvidenceIssue as exc:
            results.append(
                _partition_outcome(
                    f"control_total:{row_id}",
                    str(row_id),
                    "INSUFFICIENT_DATA",
                    str(exc),
                    _dedupe_refs([decl_ref, row_ref]),
                )
            )
            continue

        pkey = (source_system, caller_id, day_str, channel)
        if pkey in bad_control_keys:
            _, prev_refs = bad_control_keys[pkey]
            bad_control_keys[pkey] = (
                f"Duplicate control total for partition {'|'.join(pkey)}",
                _dedupe_refs(prev_refs + [row["evidence_ref"]]),
            )
        elif pkey in control_by_key:
            prev = control_by_key.pop(pkey)
            bad_control_keys[pkey] = (
                f"Duplicate control total for partition {'|'.join(pkey)}",
                _dedupe_refs([decl_ref, prev["evidence_ref"], row["evidence_ref"]]),
            )
        else:
            control_by_key[pkey] = row

    observed_counts: Counter[tuple[str, str, str, str]] = Counter()
    observed_refs: dict[tuple[str, str, str, str], list[str]] = defaultdict(list)
    nat_keys: dict[tuple[str, str, str, str], list[tuple[str, str]]] = defaultdict(list)

    for contact in contacts:
        cid = str(contact.get("id", "?"))
        c_ref = contact.get("evidence_ref") if isinstance(contact.get("evidence_ref"), str) else ""
        try:
            at = instant(contact.get("occurred_at"))
            if not first <= at.date() <= last:
                raise EvidenceIssue(
                    "Event date outside this pack's supported UTC dates; select a reviewed pack"
                )
            source_system = text_field(contact, "source_system").strip()
            caller_id = text_field(contact, "caller_id").strip()
            recipient_id = text_field(contact, "recipient_id").strip()
            channel = text_field(contact, "channel").strip()
        except EvidenceIssue as exc:
            results.append(
                _partition_outcome(
                    f"unpartitioned:{cid}",
                    cid,
                    "INSUFFICIENT_DATA",
                    str(exc),
                    _dedupe_refs([decl_ref, c_ref]),
                )
            )
            continue

        local_day = at.astimezone(tz).date()
        day_str = local_day.isoformat()
        ref = c_ref.strip()
        pkey = (source_system, caller_id, day_str, channel)
        if not ref:
            results.append(
                _partition_outcome(
                    f"data_quality:{cid}",
                    cid,
                    "INSUFFICIENT_DATA",
                    f"Missing evidence_ref on contact {cid} (data quality issue; record still counted in partition {'|'.join(pkey)})",
                    _dedupe_refs([decl_ref]),
                )
            )
        if not (win_from <= local_day <= win_through):
            results.append(
                _partition_outcome(
                    f"cutoff:{cid}",
                    cid,
                    "POTENTIAL_EXCEPTION",
                    (
                        f"Contact {cid} local date {day_str} ({tz_name}) falls outside "
                        f"extract window {win_from.isoformat()}..{win_through.isoformat()}"
                    ),
                    _dedupe_refs([decl_ref, ref]),
                )
            )

        nat_keys[(caller_id, recipient_id, channel, at.isoformat())].append((cid, ref))
        observed_counts[pkey] += 1
        if ref:
            observed_refs[pkey].append(ref)

    for (caller_id, recipient_id, channel, ts_iso), members in sorted(nat_keys.items()):
        if len(members) > 1:
            ids = ", ".join(cid for cid, _ in members)
            refs = [decl_ref] + [ref for _, ref in members]
            results.append(
                _partition_outcome(
                    f"duplicate:{caller_id}|{recipient_id}|{channel}|{ts_iso}",
                    ids,
                    "REVIEW_REQUIRED",
                    f"Duplicate natural key ({len(members)} records): {ids}",
                    _dedupe_refs(refs),
                )
            )

    all_pkeys = sorted(set(observed_counts) | set(control_by_key) | set(bad_control_keys))
    for pkey in all_pkeys:
        subject_id = "|".join(pkey)
        if pkey in bad_control_keys:
            reason, refs = bad_control_keys[pkey]
            results.append(
                _partition_outcome(subject_id, subject_id, "INSUFFICIENT_DATA", reason, refs)
            )
            continue
        ctrl = control_by_key.get(pkey)
        obs = observed_counts.get(pkey, 0)
        if ctrl is None:
            results.append(
                _partition_outcome(
                    subject_id,
                    subject_id,
                    "INSUFFICIENT_DATA",
                    f"Observed {obs} communication(s) with no control total for partition {subject_id}",
                    _dedupe_refs([decl_ref] + observed_refs[pkey]),
                )
            )
            continue
        exp = ctrl["expected_count"]
        refs = _dedupe_refs([decl_ref, ctrl["evidence_ref"]])
        if obs == 0 and exp > 0:
            results.append(
                _partition_outcome(
                    subject_id,
                    subject_id,
                    "POTENTIAL_EXCEPTION",
                    f"Missing partition: expected {exp}, observed 0",
                    refs,
                )
            )
        elif obs == exp:
            results.append(
                _partition_outcome(
                    subject_id,
                    subject_id,
                    "NO_EXCEPTION",
                    f"Count match only: expected {exp}, observed {obs}",
                    refs,
                )
            )
        else:
            diff = obs - exp
            results.append(
                _partition_outcome(
                    subject_id,
                    subject_id,
                    "POTENTIAL_EXCEPTION",
                    f"Partition count mismatch: expected {exp}, observed {obs} (diff {diff:+d})",
                    refs,
                )
            )

    expected_sources = recon.get("expected_sources") or []
    if isinstance(expected_sources, list) and expected_sources:
        seen_sources = {pkey[0].lower() for pkey in all_pkeys}
        for src in expected_sources:
            src_clean = str(src).strip()
            if src_clean and src_clean.lower() not in seen_sources:
                results.append(
                    _partition_outcome(
                        f"missing_source:{src_clean}",
                        src_clean,
                        "POTENTIAL_EXCEPTION",
                        f"Expected source system '{src_clean}' is absent from both uploaded communications and control totals",
                        [decl_ref],
                    )
                )

    return results


def _result(subject_type, subject_id, status, reason, refs=None):
    cleaned = []
    for ref in refs or []:
        if ref and ref not in cleaned:
            cleaned.append(ref)
    return {
        "subject_type": subject_type,
        "subject_id": subject_id,
        "status": status,
        "reason": reason,
        "evidence_refs": cleaned,
    }


def _complete(bundle, table):
    declaration = bundle.get("completeness", {}).get(table, {})
    if declaration.get("complete") is not True:
        return False, ""
    try:
        return True, text_field(declaration, "evidence_ref")
    except EvidenceIssue:
        return False, ""


def _as_list(value):
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in str(value).split(";") if part.strip()]


def _narrower(recorded, requested):
    if not requested:
        return False
    if not recorded:
        return True
    return "all" not in recorded and not set(requested).issubset(set(recorded))


def _gate(bundle, table):
    """Return (rows, blocked). rows is None when the procedure was not supplied."""
    rows = bundle.get(table, [])
    if not isinstance(rows, list) or not rows:
        if bundle.get("completeness", {}).get(table, {}).get("complete") is True:
            return [], []
        return None, []
    if _complete(bundle, table)[0]:
        return rows, []
    return [], [
        _result(
            table,
            table,
            "INSUFFICIENT_DATA",
            f"{table} is present but has no approved completeness declaration.",
        )
    ]


def _in_pack(at, first, last):
    return first <= at.astimezone(zone("UTC")).date() <= last


def revocation_intake(test, context, first, last, params):
    """TCPA-07: join approved inbound revocation labels to recorded cases."""
    bundle = context["bundle"]
    rows, blocked = _gate(bundle, "inbound_messages")
    if blocked or rows is None:
        return blocked
    window = params["case_match_window_hours"] * 3600
    cases = bundle.get("revocations", [])
    by_message = {}
    for case in cases:
        message_id = (case.get("inbound_message_id") or "").strip()
        if message_id:
            by_message.setdefault(message_id, []).append(case)
    results = []
    for row in rows:
        message_id = str(row.get("id") or "")
        try:
            message_id = text_field(row, "id")
            caller_id = text_field(row, "caller_id")
            recipient_id = text_field(row, "recipient_id")
            received_at = instant(row.get("received_at"))
            if not _in_pack(received_at, first, last):
                raise EvidenceIssue(
                    "Event date outside this pack's supported UTC dates; select a reviewed pack"
                )
            label = (row.get("revocation_label") or "").strip()
            review = (row.get("revocation_review_status") or "").strip()
            evidence_ref = (row.get("revocation_evidence_ref") or "").strip()
            requested_channels = _as_list(row.get("requested_channels"))
            scope = (row.get("revocation_scope") or "").strip()
            if scope in {"", "unspecified"}:
                requested_purposes = []
            elif scope == "all":
                requested_purposes = ["all"]
            else:
                requested_purposes = [scope]
        except EvidenceIssue as exc:
            results.append(
                _result(
                    "inbound_message",
                    message_id,
                    "INSUFFICIENT_DATA",
                    str(exc),
                    [str(row.get("evidence_ref") or "")],
                )
            )
            continue
        refs = [evidence_ref, str(row.get("evidence_ref") or "")]
        if review != "approved" or not label or not evidence_ref:
            status, reason = (
                "REVIEW_REQUIRED",
                "Inbound request has no approved revocation label, so recognition is not a fact.",
            )
        elif label == "NO_REVOCATION":
            status, reason = (
                "NO_EXCEPTION",
                "Approved review found no revocation request in this inbound message.",
            )
        elif label == "AMBIGUOUS":
            status, reason = (
                "REVIEW_REQUIRED",
                "Approved review marked the inbound request ambiguous.",
            )
        elif label not in {"REVOCATION", "REVOCATION_SIGNAL"}:
            status, reason = (
                "REVIEW_REQUIRED",
                f"Revocation label {label} is outside the approved vocabulary.",
            )
        else:
            policy = rule_for(test, received_at.date())
            method_ref = str(row.get("method_evidence_ref") or "").strip()
            method = row.get("method_review")
            if method_ref:
                refs.append(method_ref)
            if policy["mode"] == "designated":
                purpose = row.get("original_purpose")
                category = str(row.get("information_category") or "").strip()
                if not method_ref or method not in ("reasonable", "designated_valid"):
                    results.append(_result("inbound_message", message_id, "REVIEW_REQUIRED",
                        "Verify the request method, any exclusive designation and its disclosure. Cite the source.", refs))
                    continue
                if purpose not in ("marketing", "informational") or (purpose == "informational" and not category):
                    results.append(_result("inbound_message", message_id, "REVIEW_REQUIRED",
                        "Confirm the original marketing or informational purpose and the affected category.", refs))
                    continue
                if purpose == "marketing":
                    requested_channels = ["voice", "sms"]
                    requested_purposes = ["marketing"] if scope != "all" else ["all"]
                elif scope != "all":
                    requested_purposes = [category]
            elif policy["mode"] == "prior" and (method != "prior_confirmed" or not method_ref):
                results.append(_result("inbound_message", message_id, "REVIEW_REQUIRED",
                    "Confirm the earlier revocation basis and scope before relying on this signal.", refs))
                continue
            matched = [case for case in by_message.get(message_id, [])
                       if case.get("caller_id") == caller_id and case.get("recipient_id") == recipient_id]
            if not matched:
                for case in cases:
                    try:
                        if text_field(case, "caller_id") != caller_id:
                            continue
                        if text_field(case, "recipient_id") != recipient_id:
                            continue
                        delta = abs(
                            (instant(case.get("received_at")) - received_at).total_seconds()
                        )
                        if delta <= window:
                            matched.append(case)
                    except EvidenceIssue:
                        continue
            if not matched:
                status, reason = (
                    "POTENTIAL_EXCEPTION",
                    "Approved revocation request has no matching recorded case.",
                )
            else:
                covering = []
                for case in matched:
                    channels = _as_list(case.get("channels"))
                    purposes = _as_list(case.get("purposes"))
                    if _narrower(channels, requested_channels) or _narrower(
                        purposes, requested_purposes
                    ):
                        continue
                    covering.append(case)
                if covering:
                    status, reason = (
                        "NO_EXCEPTION",
                        "Approved revocation request matches a recorded case at the requested scope.",
                    )
                else:
                    status, reason = (
                        "REVIEW_REQUIRED",
                        "Recorded case scope is narrower than the approved request.",
                    )
        results.append(_result("inbound_message", message_id, status, reason, refs))
    return results


def deadline_days(start, end, tz_name, calendar_rows, policy):
    if end < start:
        raise EvidenceIssue("Application precedes receipt. Check timestamps.")
    if policy["unit"] == "calendar":
        tz = zone(tz_name)
        return (end.astimezone(tz).date() - start.astimezone(tz).date()).days
    return business_days_between(start, end, tz_name, calendar_rows)


def revocation_timeliness(test, context, first, last, params):
    """TCPA-08: business days from receipt to each required destination."""
    bundle = context["bundle"]
    rows, blocked = _gate(bundle, "revocations")
    if blocked or rows is None:
        return blocked
    reconciliation = bundle.get("reconciliation", {})
    tz_name = reconciliation.get("receipt_timezone") or params["receipt_timezone"]
    period_end = None
    if reconciliation.get("period_end"):
        period_end = iso_date(reconciliation["period_end"])
    updates_by_revocation = {}
    for update in bundle.get("suppression_updates", []):
        updates_by_revocation.setdefault(update.get("revocation_id"), []).append(update)
    calendar_rows = bundle.get("calendar", [])
    results = []
    for row in rows:
        revocation_id = str(row.get("id") or "")
        evidence = [str(row.get("evidence_ref") or "")]
        try:
            revocation_id = text_field(row, "id")
            if row.get("is_fi_exempt") is True:
                results.append(
                    _result(
                        "revocation",
                        revocation_id,
                        "NOT_APPLICABLE",
                        "Financial-institution exempt request is scored by TCPA-19, not the ordinary propagation deadline.",
                        evidence,
                    )
                )
                continue
            received_at = instant(row.get("received_at"))
            if not _in_pack(received_at, first, last):
                raise EvidenceIssue(
                    "Event date outside this pack's supported UTC dates; select a reviewed pack"
                )
            caller_id = text_field(row, "caller_id")
            zone(tz_name)
        except EvidenceIssue as exc:
            results.append(
                _result("revocation", revocation_id, "INSUFFICIENT_DATA", str(exc), evidence)
            )
            continue
        policy = rule_for(test, received_at.date())
        legacy = policy["unit"] == "calendar"
        if legacy and row.get("request_type") != "internal_dnc":
            results.append(_result("revocation", revocation_id, "REVIEW_REQUIRED",
                "The earlier 30-day limit applies only to internal do-not-call requests. Confirm the request type and basis.", evidence))
            continue
        limit = policy["days"]
        units = "calendar" if legacy else "business"
        required = [
            item["system"]
            for item in bundle.get("destination_systems", [])
            if item.get("required") is True and item.get("caller_id") == caller_id
        ]
        if not required:
            results.append(
                _result(
                    "revocation",
                    revocation_id,
                    "INSUFFICIENT_DATA",
                    "No required destination systems are declared for this caller.",
                    evidence,
                )
            )
            continue
        applied = {}
        malformed = None
        for update in updates_by_revocation.get(revocation_id, []):
            try:
                system_id = text_field(update, "system")
                applied_at = instant(update.get("applied_at"))
            except EvidenceIssue as exc:
                malformed = str(exc)
                break
            if system_id not in applied or applied_at < applied[system_id]:
                applied[system_id] = applied_at
        if malformed:
            results.append(
                _result("revocation", revocation_id, "INSUFFICIENT_DATA", malformed, evidence)
            )
            continue
        missing = [system_id for system_id in required if system_id not in applied]
        late = []
        gap = None
        elapsed = None
        try:
            for system_id in required:
                if system_id in applied:
                    days = deadline_days(received_at, applied[system_id], tz_name, calendar_rows, policy)
                    if days > limit:
                        late.append(f"{system_id} ({days} {units} days)")
            if missing:
                if period_end is None:
                    raise EvidenceIssue("Supply the audit cutoff date to evaluate pending updates.")
                cutoff = datetime.combine(period_end, time.max, tzinfo=zone(tz_name))
                elapsed = deadline_days(received_at, cutoff, tz_name, calendar_rows, policy)
        except EvidenceIssue as exc:
            gap = str(exc)
        if late:
            status = "POTENTIAL_EXCEPTION"
            reason = f"Propagation exceeded the {limit} {units}-day outer bound: " + ", ".join(late) + "."
            if missing:
                reason += " Missing updates: " + ", ".join(missing) + "."
        elif gap:
            status, reason = "INSUFFICIENT_DATA", gap
        elif missing and elapsed > limit:
            status = "POTENTIAL_EXCEPTION"
            reason = f"Required destinations still unapplied after {elapsed} {units} days: " + ", ".join(missing)
        elif missing:
            status = "REVIEW_REQUIRED"
            reason = f"Updates pending within the {limit}-{units}-day outer bound: " + ", ".join(missing)
        else:
            status = "NO_EXCEPTION"
            reason = f"Every required destination was updated within {limit} {units} days. Assess reasonable timing separately."
        results.append(_result("revocation", revocation_id, status, reason, evidence))
    return results


def _covers(context, caller_ids, recipient_id, at):
    for caller_id in caller_ids:
        for suppression in context["suppressions"].get((caller_id, recipient_id), []):
            try:
                start, end = interval(suppression)
            except EvidenceIssue:
                continue
            if start <= at and (end is None or at < end):
                return True
    return False


def internal_dnc_history(test, context, first, last, params):
    """TCPA-12: internal do-not-call durability, affiliate scope, and migrations."""
    bundle = context["bundle"]
    rows, blocked = _gate(bundle, "internal_dnc_history")
    migrations = bundle.get("migration_logs", [])
    if not isinstance(migrations, list):
        migrations = []
    if rows is None and not migrations:
        return []
    history = [] if rows is None else rows
    results = [] if rows is None else list(blocked)
    approved = set(params["approved_end_reasons"])
    if history and blocked:
        return blocked
    for row in history:
        record_id = str(row.get("id") or "")
        evidence = [str(row.get("evidence_ref") or "")]
        try:
            record_id = text_field(row, "id")
            caller_id = text_field(row, "caller_id")
            recipient_id = text_field(row, "recipient_id")
            start, end = interval(row)
            requested = instant(row.get("requested_at"))
            policy = rule_for(test, requested.date())
            if not policy:
                raise EvidenceIssue(
                    "Event date outside this pack's supported UTC dates; select a reviewed pack"
                )
            end_reason = (row.get("end_reason") or "").strip()
            end_ref = (row.get("end_approval_ref") or "").strip()
        except EvidenceIssue as exc:
            results.append(
                _result("internal_dnc", record_id, "INSUFFICIENT_DATA", str(exc), evidence)
            )
            continue
        if end is not None and end_reason == "existing_customer":
            status, reason = (
                "REVIEW_REQUIRED",
                "Ending an internal do-not-call entry because the person is an existing customer is not an approved reason.",
            )
        elif end is not None and (end_reason not in approved or not end_ref):
            status, reason = (
                "POTENTIAL_EXCEPTION",
                "Internal do-not-call entry ended without an approved reason and approval reference.",
            )
        else:
            affiliates = [
                item
                for item in bundle.get("affiliate_mapping", [])
                if item.get("caller_id") == caller_id
            ]
            if not affiliates:
                status, reason = (
                    "INSUFFICIENT_DATA",
                    "No affiliate mapping declares which callers this internal do-not-call entry covers.",
                )
            else:
                covered = {caller_id}
                for item in affiliates:
                    covered.update(_as_list(item.get("covered_caller_ids")))
                if _covers(context, covered, recipient_id, start):
                    if end is None:
                        status, reason = (
                            "NO_EXCEPTION",
                            "Internal do-not-call entry is open and a suppression covers the caller or a mapped affiliate.",
                        )
                    else:
                        status, reason = (
                            "NO_EXCEPTION",
                            "Internal do-not-call entry ended with an approved reason and remains covered by suppression.",
                        )
                else:
                    status, reason = (
                        "POTENTIAL_EXCEPTION",
                        "No suppression covers this caller or a mapped affiliate for the internal do-not-call request.",
                    )
        try:
            days = deadline_days(requested, start, "UTC", bundle.get("calendar", []), policy)
            if days > policy["days"]:
                status = "POTENTIAL_EXCEPTION"
                reason = f"Entry effective after {days} {policy['unit']} days, exceeding {policy['days']}. " + reason
        except EvidenceIssue as exc:
            if status == "NO_EXCEPTION":
                status = "INSUFFICIENT_DATA"
            reason += f" Timing unresolved: {exc}"
        results.append(_result("internal_dnc", record_id, status, reason, evidence))
    for row in migrations:
        migration_id = str(row.get("id") or "")
        evidence = [str(row.get("evidence_ref") or "")]
        try:
            migration_id = text_field(row, "id")
            count_out = row.get("count_out")
            count_in = row.get("count_in")
            if type(count_out) is not int or type(count_in) is not int:
                raise EvidenceIssue("Migration counts must be integers.")
        except EvidenceIssue as exc:
            results.append(
                _result("migration", migration_id, "INSUFFICIENT_DATA", str(exc), evidence)
            )
            continue
        if count_in < count_out:
            status = "POTENTIAL_EXCEPTION"
            reason = f"Migration retained {count_in} of {count_out} internal do-not-call entries."
        else:
            status = "NO_EXCEPTION"
            reason = f"Migration retained {count_in} of {count_out} internal do-not-call entries."
        results.append(_result("migration", migration_id, status, reason, evidence))
    return results


def fi_opt_out(test, context, first, last, params):
    """TCPA-19: exempt messages and queued items after an opt-out."""
    bundle = context["bundle"]
    rows, blocked = _gate(bundle, "opt_out_events")
    if blocked or rows is None:
        return blocked
    tolerance = params["tolerance_seconds"]
    lookahead_ok, lookahead_ref = _complete(bundle, "communications_lookahead")
    acks_by_opt = {}
    for ack in bundle.get("vendor_acknowledgments", []):
        acks_by_opt.setdefault(ack.get("opt_out_id"), []).append(ack)
    results = []
    for row in rows:
        opt_out_id = str(row.get("id") or "")
        evidence = [str(row.get("evidence_ref") or "")]
        if lookahead_ref:
            evidence.append(lookahead_ref)
        try:
            opt_out_id = text_field(row, "id")
            received_at = instant(row.get("received_at"))
            if not _in_pack(received_at, first, last):
                raise EvidenceIssue(
                    "Event date outside this pack's supported UTC dates; select a reviewed pack"
                )
            caller_id = text_field(row, "caller_id")
            recipient_id = text_field(row, "recipient_id")
        except EvidenceIssue as exc:
            results.append(
                _result("opt_out", opt_out_id, "INSUFFICIENT_DATA", str(exc), evidence)
            )
            continue
        if not lookahead_ok:
            results.append(
                _result(
                    "opt_out",
                    opt_out_id,
                    "INSUFFICIENT_DATA",
                    "Later exempt communications are not covered by an approved communications_lookahead declaration.",
                    evidence,
                )
            )
            continue
        violations = []
        pending_queue = []
        malformed = None
        for message in bundle.get("communications", []):
            try:
                if text_field(message, "caller_id") != caller_id:
                    continue
                if text_field(message, "recipient_id") != recipient_id:
                    continue
                if not (message.get("exemption_basis") or "").strip():
                    continue
                occurred_at = instant(message.get("occurred_at"))
                if (occurred_at - received_at).total_seconds() > tolerance:
                    violations.append(text_field(message, "id"))
            except EvidenceIssue as exc:
                malformed = str(exc)
                break
        if malformed:
            results.append(
                _result("opt_out", opt_out_id, "INSUFFICIENT_DATA", malformed, evidence)
            )
            continue
        for item in bundle.get("notification_queue", []):
            try:
                if text_field(item, "caller_id") != caller_id:
                    continue
                if text_field(item, "recipient_id") != recipient_id:
                    continue
                scheduled_at = instant(item.get("scheduled_at"))
                if (scheduled_at - received_at).total_seconds() <= tolerance:
                    continue
                cancelled_raw = item.get("cancelled_at") or ""
                if not str(cancelled_raw).strip():
                    pending_queue.append(text_field(item, "id"))
                    continue
                cancelled_at = instant(cancelled_raw)
                if cancelled_at > scheduled_at:
                    pending_queue.append(text_field(item, "id"))
            except EvidenceIssue as exc:
                malformed = str(exc)
                break
        if malformed:
            results.append(
                _result("opt_out", opt_out_id, "INSUFFICIENT_DATA", malformed, evidence)
            )
            continue
        vendor_ids = _as_list(row.get("vendor_ids"))
        acked = {ack.get("vendor_id") for ack in acks_by_opt.get(opt_out_id, [])}
        missing_ack = [vendor_id for vendor_id in vendor_ids if vendor_id not in acked]
        if violations or pending_queue:
            reason = "Exempt communication or uncancelled queue item occurs after the opt-out."
            if violations:
                reason += " Contacts: " + ", ".join(violations) + "."
            if pending_queue:
                reason += " Queue: " + ", ".join(pending_queue) + "."
            status = "POTENTIAL_EXCEPTION"
        elif missing_ack:
            status = "INSUFFICIENT_DATA"
            listed = ", ".join(missing_ack)
            if len(missing_ack) == 1:
                reason = (
                    f"No vendor acknowledgement for opt-out {opt_out_id}. "
                    f"Vendor {listed} has no acknowledgement row."
                )
            else:
                reason = (
                    f"No vendor acknowledgement for opt-out {opt_out_id}. "
                    f"Vendors with no acknowledgement row: {listed}."
                )
        else:
            status = "NO_EXCEPTION"
            reason = (
                "No later exempt communication or uncancelled queue item, and every listed vendor acknowledged the opt-out."
            )
        results.append(_result("opt_out", opt_out_id, status, reason, evidence))
    return results


WAVE1_EXECUTORS = {
    "partition_reconciliation": partition_reconciliation,
    "revocation_intake": revocation_intake,
    "revocation_timeliness": revocation_timeliness,
    "internal_dnc_history": internal_dnc_history,
    "fi_opt_out": fi_opt_out,
}
