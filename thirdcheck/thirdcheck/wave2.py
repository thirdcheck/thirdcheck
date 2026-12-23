"""Wave 2 exemption and reassigned-number checks.

The reviewer supplies the approved exemption conditions, purpose label, and
RND response. These executors only apply those facts.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from .periods import rule_for
from .temporal import EvidenceIssue, instant, interval, iso_date


def _result(subject_type, subject_id, status, reason, refs=None, contact_id=None):
    cleaned = []
    for ref in refs or []:
        if ref and ref not in cleaned:
            cleaned.append(ref)
    row = {
        "subject_type": subject_type,
        "subject_id": subject_id,
        "status": status,
        "reason": reason,
        "evidence_refs": cleaned,
    }
    if contact_id:
        row["contact_id"] = contact_id
    return row


def _complete(bundle, table):
    declaration = bundle.get("completeness", {}).get(table, {})
    if declaration.get("complete") is not True:
        return False
    text = declaration.get("evidence_ref")
    return isinstance(text, str) and bool(text.strip())


def _gate(bundle, table):
    rows = bundle.get(table, [])
    if not isinstance(rows, list) or not rows:
        if bundle.get("completeness", {}).get(table, {}).get("complete") is True:
            return [], []
        return None, []
    if _complete(bundle, table):
        return rows, []
    return [], [
        _result(
            table,
            table,
            "INSUFFICIENT_DATA",
            f"{table} is present but has no approved completeness declaration.",
        )
    ]


def _text(row, key):
    value = row.get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return ""


def _flag(row, key):
    value = row.get(key)
    return value if isinstance(value, bool) else None


def _parse_instant(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return instant(value)
    except EvidenceIssue:
        return None


def _in_pack(at, first, last):
    return first <= at.date() <= last


def _refs(*rows):
    found = []
    for row in rows:
        if not row:
            continue
        if isinstance(row, (list, tuple)):
            found.extend(_refs(*row))
            continue
        ref = row.get("evidence_ref") if isinstance(row, dict) else None
        if ref and ref not in found:
            found.append(ref)
    return found


def _whole(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise EvidenceIssue(f"{label} must be a positive integer")
    return value


def _messages(bundle):
    rows = bundle.get("communications") or []
    return rows if isinstance(rows, list) else []


def _claiming(rows, code):
    return [row for row in rows if _text(row, "exemption_basis") == code]


def _supplied_claim(rows, field):
    return any(_text(row, field) for row in rows)


def fi_frequency(test, context, first, last, params):
    bundle = context["bundle"]
    rows = _messages(bundle)
    if not _supplied_claim(rows, "account_token") and not _supplied_claim(rows, "event_id"):
        return []
    try:
        maximum = _whole(params["max_messages"], "max_messages")
        days = _whole(params["window_days"], "window_days")
        basis = params["window_basis"]
        code = params["exemption_code"]
        if basis not in {"event_start", "first_message"} or not isinstance(code, str) or not code.strip():
            raise EvidenceIssue("window_basis or exemption_code is not configured")
    except EvidenceIssue as exc:
        return [_result("event_account", "parameters", "INSUFFICIENT_DATA", str(exc))]
    except KeyError as exc:
        return [
            _result("event_account", "parameters", "INSUFFICIENT_DATA", f"Missing pack parameter {exc.args[0]}")
        ]

    code = code.strip()
    claimed = []
    results = []
    for row in rows:
        if _text(row, "exemption_basis") != code:
            if _text(row, "account_token") or _text(row, "event_id"):
                results.append(
                    _result(
                        "event_account",
                        _text(row, "id") or "message",
                        "NOT_APPLICABLE",
                        "Message does not claim the financial-institution exemption.",
                        _refs(row),
                    )
                )
            continue
        claimed.append(row)
    if not claimed and results:
        return results
    if not claimed:
        return []

    by_event = defaultdict(list)
    for row in claimed:
        by_event[_text(row, "event_id")].append(row)

    reused = set()
    for event_id, group in by_event.items():
        if not event_id:
            continue
        starts = set()
        for row in group:
            started = _parse_instant(row.get("event_started_at"))
            if started is not None:
                starts.add(started)
        if len(starts) > 1:
            reused.add(event_id)
            results.append(
                _result(
                    "event_account",
                    event_id,
                    "REVIEW_REQUIRED",
                    "The same event ID has different start times.",
                    _refs(*group),
                )
            )

    split_accounts = set()
    by_account_type = defaultdict(list)
    for row in claimed:
        event_id = _text(row, "event_id")
        if not event_id or event_id in reused:
            continue
        account = _text(row, "account_token")
        if not account:
            continue
        kind = _text(row, "event_type") or code
        started = _parse_instant(row.get("event_started_at"))
        if started is None:
            continue
        by_account_type[(account, kind)].append((event_id, started, row))
    for (account, _kind), items in by_account_type.items():
        ids = {}
        for event_id, started, row in items:
            ids.setdefault(event_id, started)
        id_list = list(ids.items())
        conflict = False
        for index, (left_id, left_start) in enumerate(id_list):
            for right_id, right_start in id_list[index + 1 :]:
                if left_id != right_id and abs(left_start - right_start) < timedelta(days=days):
                    conflict = True
        if conflict:
            split_accounts.add(account)
            results.append(
                _result(
                    "event_account",
                    f"{account}|split",
                    "REVIEW_REQUIRED",
                    "The same account has same-type events starting inside one window under different IDs.",
                    _refs(*[row for _event, _start, row in items]),
                )
            )

    period = _period(bundle)
    lookback = _complete(bundle, "communications_lookback")
    lookahead = _complete(bundle, "communications_lookahead")
    for event_id, group in sorted(by_event.items()):
        if not event_id:
            results.append(
                _result(
                    "event_account",
                    _text(group[0], "id") or "missing-event",
                    "INSUFFICIENT_DATA",
                    "Exempt message is missing an event ID.",
                    _refs(*group),
                )
            )
            continue
        if event_id in reused:
            continue
        account = _text(group[0], "account_token")
        if not account or any(_text(row, "account_token") != account for row in group):
            results.append(
                _result(
                    "event_account",
                    event_id,
                    "INSUFFICIENT_DATA",
                    "Exempt message is missing an account, or one event ID covers more than one account.",
                    _refs(*group),
                )
            )
            continue
        if account in split_accounts:
            continue
        parsed = []
        missing = []
        for row in group:
            at = _parse_instant(row.get("occurred_at"))
            if at is None or not _in_pack(at, first, last):
                missing.append(row)
            else:
                parsed.append((row, at))
        if missing:
            results.append(
                _result(
                    "event_account",
                    f"{account}|{event_id}",
                    "INSUFFICIENT_DATA",
                    "An exempt message is missing a usable contact time inside this pack's dates.",
                    _refs(*missing),
                )
            )
            continue
        if basis == "event_start":
            start = _parse_instant(group[0].get("event_started_at"))
            if start is None or any(
                _parse_instant(row.get("event_started_at")) != start for row in group
            ):
                results.append(
                    _result(
                        "event_account",
                        f"{account}|{event_id}",
                        "INSUFFICIENT_DATA",
                        "Event start time is missing.",
                        _refs(*group),
                    )
                )
                continue
        else:
            start = min(at for _row, at in parsed)
        end = start + timedelta(days=days)
        inside = [(row, at) for row, at in parsed if start <= at < end]
        outside = [row for row, at in parsed if not (start <= at < end)]
        boundary = _boundary_gap(start, end, period, lookback, lookahead)
        subject = f"{account}|{event_id}"
        if boundary:
            results.append(
                _result(
                    "event_account",
                    subject,
                    "REVIEW_REQUIRED",
                    boundary,
                    _refs(*group),
                )
            )
            continue
        reason = (
            f"{len(inside)} exempt message(s) fall in the {days}-day window "
            f"starting at the {'event' if basis == 'event_start' else 'first message'}. "
            f"The maximum is {maximum}."
        )
        if outside:
            reason += f" {len(outside)} supplied message(s) fall outside that window."
        if len(inside) > maximum:
            names = ", ".join(_text(row, "id") or "message" for row, _at in inside)
            results.append(
                _result(
                    "event_account",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    f"{reason} Excess messages: {names}.",
                    _refs(*[row for row, _at in inside]),
                )
            )
        else:
            results.append(
                _result(
                    "event_account",
                    subject,
                    "NO_EXCEPTION",
                    reason,
                    _refs(*group),
                )
            )
    return results


def _period(bundle):
    window = bundle.get("reconciliation", {})
    if not isinstance(window, dict):
        return None
    raw = window.get("extract_window")
    if not isinstance(raw, dict):
        return None
    try:
        start = iso_date(raw.get("from"), "extract_window.from")
        end = iso_date(raw.get("through"), "extract_window.through")
    except EvidenceIssue:
        return None
    return start, end


def _boundary_gap(start, end, period, lookback, lookahead):
    if period is None:
        return ""
    period_start, period_end = period
    if start.date() < period_start and not lookback:
        return "The counting window starts before the extract period and lookback completeness is missing."
    if end.date() > period_end and not lookahead:
        return "The counting window ends after the extract period and lookahead completeness is missing."
    return ""


def residential_exemption(test, context, first, last, params):
    bundle = context["bundle"]
    register, blocked = _gate(bundle, "exemption_register")
    if blocked or register is None:
        return blocked
    campaigns = {row.get("id"): row for row in (bundle.get("campaigns") or []) if isinstance(row, dict)}
    rows = _messages(bundle)
    claimed = [row for row in rows if _text(row, "exemption_basis")]
    if not claimed:
        return [
            _result(
                "event_account",
                "communications",
                "INSUFFICIENT_DATA",
                "An exemption register was supplied, but no communication claims an exemption.",
            )
        ]
    by_key = {}
    for row in register:
        if _text(row, "id"):
            by_key[("id", _text(row, "id"))] = row
        if _text(row, "caller_id") and _text(row, "exemption_code"):
            by_key[("code", _text(row, "caller_id"), _text(row, "exemption_code"))] = row

    pending = defaultdict(list)
    results = []
    for row in claimed:
        basis = _text(row, "exemption_basis")
        matched = by_key.get(("id", basis)) or by_key.get(("code", _text(row, "caller_id"), basis))
        subject = _text(row, "id") or basis
        at = _parse_instant(row.get("occurred_at"))
        if matched is None:
            results.append(
                _result(
                    "event_account",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    "The communication claims an exemption that is not on the approved register.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        if not _text(matched, "approval_ref"):
            results.append(
                _result(
                    "event_account",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    "The exemption register row has no approval reference.",
                    _refs(row, matched),
                    contact_id=subject,
                )
            )
            continue
        if at is None or not _in_pack(at, first, last):
            results.append(
                _result(
                    "event_account",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Exempt message is missing a usable contact time inside this pack's dates.",
                    _refs(row, matched),
                    contact_id=subject,
                )
            )
            continue
        unit_name = _text(matched, "count_unit")
        unit_value = _text(row, unit_name)
        if unit_name not in {"recipient_id", "account_token", "event_id"} or not unit_value:
            results.append(
                _result(
                    "event_account",
                    subject,
                    "INSUFFICIENT_DATA",
                    "The exemption counting unit is missing on the register or the message.",
                    _refs(row, matched),
                    contact_id=subject,
                )
            )
            continue
        try:
            maximum = _whole(matched.get("max_count"), "max_count")
            days = _whole(matched.get("period_days"), "period_days")
        except EvidenceIssue as exc:
            results.append(
                _result(
                    "event_account",
                    subject,
                    "INSUFFICIENT_DATA",
                    str(exc),
                    _refs(row, matched),
                    contact_id=subject,
                )
            )
            continue
        pending[(_text(matched, "id"), unit_value)].append((row, at, matched, maximum, days))

    for (register_id, unit_value), items in sorted(pending.items()):
        _row0, _at0, matched, maximum, days = items[0]
        times = [at for _row, at, _matched, _maximum, _days in items]
        peak = []
        for at in times:
            window = [item for item in times if at - timedelta(days=days) <= item <= at]
            if len(window) > len(peak):
                peak = window
        members = [row for row, _at, _matched, _maximum, _days in items]
        opt_out_gap = ""
        if _flag(matched, "requires_opt_out_mechanism") is True:
            for row in members:
                campaign = campaigns.get(_text(row, "campaign_id"))
                if campaign is None or campaign.get("opt_out_review_status") != "approved":
                    opt_out_gap = "The exemption requires a reviewed opt-out mechanism, and the campaign review is not approved."
                    break
        subject = f"{register_id}|{unit_value}"
        if len(peak) > maximum:
            reason = (
                f"{len(peak)} messages for this {matched.get('count_unit')} fall in a "
                f"{days}-day period. The approved maximum is {maximum}."
            )
            if opt_out_gap:
                reason += " " + opt_out_gap
            results.append(
                _result(
                    "event_account",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    reason,
                    _refs(matched, *members),
                )
            )
        elif opt_out_gap:
            results.append(
                _result(
                    "event_account",
                    subject,
                    "REVIEW_REQUIRED",
                    opt_out_gap,
                    _refs(matched, *members),
                )
            )
        else:
            results.append(
                _result(
                    "event_account",
                    subject,
                    "NO_EXCEPTION",
                    (
                        f"{len(members)} message(s) are within the approved maximum of {maximum} "
                        f"per {days}-day period. Later opt-out contacts stay with TCPA-09."
                    ),
                    _refs(matched, *members),
                )
            )
    return results


def _purpose_problem(row):
    label = _text(row, "purpose_label")
    review = _text(row, "purpose_review_status")
    if not label or not review:
        return "missing", "Reviewed purpose label is missing."
    if review == "pending":
        return "review", "Purpose label is pending review."
    if review != "approved":
        return "missing", "Purpose review status is not approved or pending."
    if label in {"MARKETING", "MIXED"}:
        return "fail", f"Approved purpose is {label}."
    return "", ""


def fi_eligibility(test, context, first, last, params):
    bundle = context["bundle"]
    rows = _messages(bundle)
    events, blocked = _gate(bundle, "event_records")
    if blocked:
        return blocked
    if events is None and not _supplied_claim(rows, "number_source"):
        return []
    try:
        code = params["exemption_code"]
        event_types = params["qualifying_event_types"]
        if not isinstance(code, str) or not code.strip():
            raise EvidenceIssue("exemption_code is not configured")
        if not isinstance(event_types, list) or not event_types:
            raise EvidenceIssue("qualifying_event_types must be a nonempty list")
    except EvidenceIssue as exc:
        return [_result("fi_eligibility", "parameters", "INSUFFICIENT_DATA", str(exc))]
    except KeyError as exc:
        return [
            _result("fi_eligibility", "parameters", "INSUFFICIENT_DATA", f"Missing pack parameter {exc.args[0]}")
        ]

    claimed = _claiming(rows, code.strip())
    if not claimed:
        return []
    by_event = {row.get("id"): row for row in events or []}
    results = []
    for row in claimed:
        subject = _text(row, "id") or "message"
        at = _parse_instant(row.get("occurred_at"))
        number_source = _text(row, "number_source")
        charged = _flag(row, "charged_to_recipient")
        event_id = _text(row, "event_id")
        purpose_kind, purpose_note = _purpose_problem(row)
        if at is None or not _in_pack(at, first, last) or not number_source or charged is None or not event_id or purpose_kind == "missing":
            results.append(
                _result(
                    "communication",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Number source, charging flag, event, purpose label, or contact time is missing.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        failures = []
        event = by_event.get(event_id)
        if event is None:
            failures.append("No linked qualifying event.")
        else:
            event_at = _parse_instant(event.get("occurred_at"))
            if event_at is None:
                failures.append("The linked event has no usable time.")
            elif event_at > at:
                failures.append("The linked event is after the message.")
            if _text(event, "event_type") not in event_types:
                failures.append("The event type is not on the approved list.")
            if _text(event, "account_token") and _text(row, "account_token") and _text(event, "account_token") != _text(row, "account_token"):
                failures.append("The linked event belongs to a different account.")
        sources = rule_for(test, at.date())["number_sources"]
        source_ref = _text(row, "number_source_ref")
        if number_source not in sources:
            failures.append("The number source is not on the approved list for this pack.")
        if charged:
            failures.append("The recipient was charged for the message.")
        if purpose_kind == "fail":
            failures.append(purpose_note)
        if failures:
            if purpose_kind == "review":
                failures.append(purpose_note)
            results.append(
                _result(
                    "communication",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    " ".join(failures),
                    _refs(row, event),
                    contact_id=subject,
                )
            )
        elif number_source != "customer_provided" and not source_ref:
            results.append(_result("communication", subject, "INSUFFICIENT_DATA",
                "Provide the number source reference and verify authorization.", _refs(row, event), contact_id=subject))
        elif purpose_kind == "review":
            results.append(
                _result(
                    "communication",
                    subject,
                    "REVIEW_REQUIRED",
                    purpose_note,
                    _refs(row, event),
                    contact_id=subject,
                )
            )
        else:
            results.append(
                _result(
                    "communication",
                    subject,
                    "NO_EXCEPTION",
                    "Mechanical gates only. This does not decide that the exemption applies.",
                    _refs(row, event),
                    contact_id=subject,
                )
            )
        if source_ref:
            results[-1]["evidence_refs"].append(source_ref)
    return results


def _covers_scope(record, contact):
    for field, value in (("channels", contact.get("channel")), ("purposes", contact.get("purpose"))):
        values = record.get(field)
        if isinstance(values, str):
            values = [part.strip() for part in values.split(";") if part.strip()]
        if not isinstance(values, list) or value not in values:
            return False
    return True


def _relied_consent(consents, contact, at, required):
    best = None
    best_start = None
    for record in consents:
        if record.get("caller_id") != contact.get("caller_id"):
            continue
        if record.get("recipient_id") != contact.get("recipient_id"):
            continue
        if record.get("review_status") != "approved":
            continue
        level = record.get("level")
        if required == "written" and level != "written":
            continue
        if required == "express" and level not in {"express", "written"}:
            continue
        if not _covers_scope(record, contact):
            continue
        try:
            start, end = interval(record)
        except EvidenceIssue:
            continue
        if start >= at or (end is not None and at >= end):
            continue
        if best_start is None or start > best_start:
            best = record
            best_start = start
    return best


def rnd_evidence(test, context, first, last, params):
    bundle = context["bundle"]
    queries, blocked = _gate(bundle, "rnd_queries")
    if blocked or queries is None:
        return blocked
    rows = _messages(bundle)
    if not rows:
        return [
            _result(
                "rnd_query",
                "communications",
                "INSUFFICIENT_DATA",
                "RND queries were supplied, but there are no communications to score.",
            )
        ]
    consents = bundle.get("consents") or []
    if not isinstance(consents, list):
        consents = []
    complaints = bundle.get("complaints") or []
    if not isinstance(complaints, list):
        complaints = []
    by_recipient = defaultdict(list)
    for query in queries:
        by_recipient[_text(query, "recipient_id")].append(query)
    results = []
    for row in rows:
        subject = _text(row, "id") or "message"
        required = _text(row, "required_consent")
        at = _parse_instant(row.get("occurred_at"))
        if required not in {"express", "written"}:
            results.append(
                _result(
                    "communication",
                    subject,
                    "NOT_APPLICABLE",
                    "The contact is not consent-dependent, so the RND safe-harbor screen does not apply.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        if at is None or not _in_pack(at, first, last):
            results.append(
                _result(
                    "communication",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Contact time is missing or outside this pack's dates.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        prior = []
        for query in by_recipient.get(_text(row, "recipient_id"), []):
            queried = _parse_instant(query.get("queried_at"))
            if queried is not None and queried <= at:
                prior.append((queried, query))
        complaint = next(
            (
                item
                for item in complaints
                if item.get("communication_id") == row.get("id") and _text(item, "category") == "wrong_party"
            ),
            None,
        )
        if not prior:
            status = "REVIEW_REQUIRED"
            reason = "No RND query was made before the contact. A query is not a universal pre-call mandate."
            chosen = None
            consent = None
        else:
            _queried, chosen = max(prior, key=lambda item: item[0])
            response = _text(chosen, "response")
            consent = _relied_consent(consents, row, at, required)
            if response == "yes":
                status = "POTENTIAL_EXCEPTION"
                reason = "The latest RND query before the contact returned yes."
            elif response == "no_data":
                status = "REVIEW_REQUIRED"
                reason = "The latest RND query before the contact returned no_data."
            elif response != "no":
                status = "INSUFFICIENT_DATA"
                reason = "The RND response is missing or not yes, no, or no_data."
            else:
                try:
                    input_day = iso_date(chosen.get("input_date"), "input_date")
                except EvidenceIssue:
                    status = "INSUFFICIENT_DATA"
                    reason = "The RND input date is missing or invalid."
                    input_day = None
                if input_day is not None:
                    if consent is None:
                        status = "REVIEW_REQUIRED"
                        reason = "No relied-upon consent date is available to compare with the RND input date."
                    elif input_day > interval(consent)[0].date():
                        status = "REVIEW_REQUIRED"
                        reason = "The RND input date is later than the relied-upon consent date, so the wrong period was tested."
                    else:
                        status = "NO_EXCEPTION"
                        reason = "One safe-harbor element only. A no response is not a compliance opinion."
        if complaint is not None and status == "NO_EXCEPTION":
            status = "REVIEW_REQUIRED"
            reason = "A wrong-party complaint is linked to this contact. " + reason
        elif complaint is not None:
            reason += " A wrong-party complaint is also linked to this contact."
        results.append(
            _result(
                "communication",
                subject,
                status,
                reason,
                _refs(row, chosen, consent, complaint),
                contact_id=subject,
            )
        )
    return results


WAVE2_EXECUTORS = {
    "residential_exemption": residential_exemption,
    "fi_eligibility": fi_eligibility,
    "fi_frequency": fi_frequency,
    "rnd_evidence": rnd_evidence,
}
