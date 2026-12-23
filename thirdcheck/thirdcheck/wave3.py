"""Wave 3 dialer-telemetry checks.

These recompute rates and timings from supplied events. They do not validate
classifications, place test calls, or decide what a recipient heard.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from .temporal import EvidenceIssue, instant, interval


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
        return False
    text = declaration.get("evidence_ref")
    return isinstance(text, str) and bool(text.strip())


def _gate(bundle, table):
    """Return (rows, blocked). rows is None when the procedure was not supplied."""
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


def _flag(row, key):
    value = row.get(key)
    return value if isinstance(value, bool) else None


def _fraction(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise EvidenceIssue(f"{label} must be numeric")
    try:
        parsed = Fraction(Decimal(str(value)))
    except (ValueError, ArithmeticError) as exc:
        raise EvidenceIssue(f"{label} must be numeric") from exc
    if parsed < 0:
        raise EvidenceIssue(f"{label} must be nonnegative")
    return parsed


def _whole(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise EvidenceIssue(f"{label} must be a nonnegative integer")
    return value


def _percent_text(rate):
    points = (Decimal(rate.numerator) * 100 / Decimal(rate.denominator)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return f"{points}%"


def _in_pack(at, first, last):
    return first <= at.date() <= last


def _parse_instant(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return instant(value)
    except EvidenceIssue:
        return None


def _refs(*rows):
    found = []
    for row in rows:
        if not row:
            continue
        ref = row.get("evidence_ref")
        if ref and ref not in found:
            found.append(ref)
    return found


def abandonment(test, context, first, last, params):
    bundle = context["bundle"]
    events, blocked = _gate(bundle, "answer_events")
    if blocked or events is None:
        return blocked
    campaigns, camp_blocked = _gate(bundle, "campaigns")
    if camp_blocked:
        return camp_blocked
    try:
        max_rate = _fraction(params["max_rate_percent"], "max_rate_percent") / 100
        near = _fraction(params["near_threshold_points"], "near_threshold_points") / 100
        max_missing = _fraction(params["max_missing_share"], "max_missing_share")
        max_connect = _whole(params["max_connect_seconds"], "max_connect_seconds")
        period_days = _whole(params["period_days"], "period_days")
        if period_days < 1:
            raise EvidenceIssue("period_days must be at least 1")
    except EvidenceIssue as exc:
        return [_result("campaign_period", "parameters", "INSUFFICIENT_DATA", str(exc))]
    except KeyError as exc:
        return [
            _result(
                "campaign_period",
                "parameters",
                "INSUFFICIENT_DATA",
                f"Missing pack parameter {exc.args[0]}",
            )
        ]

    by_id = {row.get("id"): row for row in campaigns or []}
    grouped = defaultdict(list)
    for event in events:
        grouped[str(event.get("campaign_id") or "")].append(event)

    results = []
    connect_limit = timedelta(seconds=max_connect)
    for campaign_id, group in sorted(grouped.items()):
        campaign = by_id.get(campaign_id)
        if campaign is None:
            results.append(
                _result(
                    "campaign_period",
                    campaign_id or "missing-campaign",
                    "INSUFFICIENT_DATA",
                    "Answer events have no matching campaign record.",
                    _refs(*group),
                )
            )
            continue
        tele = _flag(campaign, "is_telemarketing")
        predictive = _flag(campaign, "predictive_dialer")
        if tele is None or predictive is None:
            results.append(
                _result(
                    "campaign_period",
                    campaign_id,
                    "INSUFFICIENT_DATA",
                    "Campaign dialer classification is missing.",
                    _refs(campaign, *group),
                )
            )
            continue
        if not tele or not predictive:
            results.append(
                _result(
                    "campaign_period",
                    campaign_id,
                    "NOT_APPLICABLE",
                    "Campaign is not predictive telemarketing, so the abandonment rate does not apply.",
                    _refs(campaign),
                )
            )
            continue

        live = []
        missing = []
        for event in group:
            kind = event.get("answer_type")
            if kind == "machine":
                continue
            if kind != "live":
                missing.append(event)
                continue
            greet = _parse_instant(event.get("greeting_end_at"))
            if greet is None or not _in_pack(greet, first, last):
                missing.append(event)
                continue
            agent = _parse_instant(event.get("agent_connect_at"))
            if agent is not None and not _in_pack(agent, first, last):
                missing.append(event)
                continue
            abandoned = agent is None or (agent - greet) > connect_limit
            live.append((event, abandoned, greet))

        relevant = len(live) + len(missing)
        if relevant and Fraction(len(missing), relevant) > max_missing:
            results.append(
                _result(
                    "campaign_period",
                    campaign_id,
                    "INSUFFICIENT_DATA",
                    (
                        f"{len(missing)} of {relevant} live-answer records are missing a usable "
                        "greeting or classification timestamp, above the missing-data share."
                    ),
                    _refs(campaign, *missing),
                )
            )
            continue
        if not live:
            results.append(
                _result(
                    "campaign_period",
                    campaign_id,
                    "NO_EXCEPTION",
                    "No live answers in this campaign, so there is no abandonment rate. Machine answers are excluded.",
                    _refs(campaign),
                )
            )
            continue

        buckets = defaultdict(list)
        period_start = min(greet.date() for _event, _abandoned, greet in live)
        for event, abandoned, greet in live:
            index = (greet.date() - period_start).days // period_days
            start = period_start + timedelta(days=index * period_days)
            buckets[start].append((event, abandoned))

        for start, items in sorted(buckets.items()):
            abandoned_rows = [event for event, flag in items if flag]
            no_fallback = [
                event
                for event in abandoned_rows
                if _flag(event, "fallback_message_played") is not True
            ]
            rate = Fraction(len(abandoned_rows), len(items))
            rate_text = (
                f"{len(abandoned_rows)} of {len(items)} live answers were abandoned "
                f"({_percent_text(rate)}). The maximum is {_percent_text(max_rate)}. "
                "The denominator is live answers only."
            )
            if abs(rate - max_rate) <= near:
                rate_text += " This rate is within 0.5 points of the maximum."
            end = start + timedelta(days=period_days - 1)
            subject = f"{campaign_id}|{start.isoformat()}"
            if no_fallback:
                results.append(
                    _result(
                        "campaign_period",
                        subject,
                        "POTENTIAL_EXCEPTION",
                        (
                            f"{len(no_fallback)} abandoned call(s) in "
                            f"{start.isoformat()} to {end.isoformat()} have no fallback message. "
                            f"{rate_text}"
                        ),
                        _refs(campaign, *no_fallback),
                    )
                )
            elif rate > max_rate:
                results.append(
                    _result(
                        "campaign_period",
                        subject,
                        "POTENTIAL_EXCEPTION",
                        f"{rate_text} Period {start.isoformat()} to {end.isoformat()}.",
                        _refs(campaign, *abandoned_rows),
                    )
                )
            else:
                fallback_note = (
                    "No live answer was abandoned."
                    if not abandoned_rows
                    else "Abandoned calls in this period have a fallback message."
                )
                results.append(
                    _result(
                        "campaign_period",
                        subject,
                        "NO_EXCEPTION",
                        f"{rate_text} Period {start.isoformat()} to {end.isoformat()}. {fallback_note}",
                        _refs(campaign),
                    )
                )
    return results


def dial_timing(test, context, first, last, params):
    bundle = context["bundle"]
    events, blocked = _gate(bundle, "dial_events")
    if blocked or events is None:
        return blocked
    groups, group_blocked = _gate(bundle, "business_line_groups")
    if group_blocked:
        return group_blocked
    try:
        minimum = _whole(params["min_ring_seconds"], "min_ring_seconds")
    except EvidenceIssue as exc:
        return [_result("dial_attempt", "parameters", "INSUFFICIENT_DATA", str(exc))]
    except KeyError as exc:
        return [
            _result(
                "dial_attempt",
                "parameters",
                "INSUFFICIENT_DATA",
                f"Missing pack parameter {exc.args[0]}",
            )
        ]

    membership = defaultdict(set)
    for row in groups or []:
        token = str(row.get("line_token") or "").strip()
        group_id = str(row.get("group_id") or "").strip()
        if token and group_id:
            membership[token].add(group_id)

    spans = {}
    results = []
    pending = []
    for event in events:
        subject = str(event.get("id") or "")
        answered = _flag(event, "answered")
        start = _parse_instant(event.get("ring_started_at"))
        end = _parse_instant(event.get("disconnected_at"))
        if (
            answered is None
            or start is None
            or end is None
            or end < start
            or not _in_pack(start, first, last)
        ):
            results.append(
                _result(
                    "dial_attempt",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Ring start, disconnect, or answered flag is missing or unusable.",
                    _refs(event),
                )
            )
            continue
        spans[subject] = (start, end, event)
        pending.append(event)

    flagged = {}
    by_group = defaultdict(list)
    for event in pending:
        subject = str(event.get("id") or "")
        start, end, _event = spans[subject]
        for group_id in membership.get(str(event.get("line_token") or "").strip(), ()):
            by_group[group_id].append((start, end, subject))
    for group_id, items in by_group.items():
        items.sort(key=lambda item: (item[0], item[1], item[2]))
        for index, (start, end, subject) in enumerate(items):
            for start2, end2, other in items[index + 1 :]:
                if start2 >= end:
                    break
                if start < end2 and start2 < end and subject != other:
                    flagged.setdefault(subject, set()).add((group_id, other))
                    flagged.setdefault(other, set()).add((group_id, subject))

    limit = timedelta(seconds=minimum)
    for event in pending:
        subject = str(event.get("id") or "")
        start, end, _event = spans[subject]
        early = _flag(event, "answered") is False and (end - start) < limit
        overlaps = flagged.get(subject, set())
        seconds = (end - start).total_seconds()
        if early or overlaps:
            parts = []
            if early:
                parts.append(
                    f"Unanswered call disconnected after {seconds:.3f} seconds, "
                    f"before the {minimum}-second minimum."
                )
            if overlaps:
                names = ", ".join(sorted({group for group, _other in overlaps}))
                parts.append(f"Overlaps another attempt in business line group {names}.")
            peers = [spans[other][2] for _group, other in overlaps if other in spans]
            results.append(
                _result(
                    "dial_attempt",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    " ".join(parts),
                    _refs(event, *peers),
                )
            )
        else:
            results.append(
                _result(
                    "dial_attempt",
                    subject,
                    "NO_EXCEPTION",
                    (
                        f"Ring duration is {seconds:.3f} seconds, which meets the {minimum}-second "
                        "minimum for an unanswered call, and no overlapping attempt shares a business line group."
                        if _flag(event, "answered") is False
                        else "Answered call has usable timing and no overlapping attempt in a business line group."
                    ),
                    _refs(event),
                )
            )
    return results


def _party_suppressions(suppressions, caller_id, recipient_id):
    matched = []
    for row in suppressions:
        if row.get("caller_id") != caller_id or row.get("recipient_id") != recipient_id:
            continue
        try:
            start, _end = interval(row)
        except EvidenceIssue:
            continue
        matched.append((start, row))
    return matched


def _suppression_starts_within(suppressions, caller_id, recipient_id, at, deadline):
    return [
        row
        for start, row in _party_suppressions(suppressions, caller_id, recipient_id)
        if at <= start <= deadline
    ]


def _later_suppressions(suppressions, caller_id, recipient_id, deadline):
    later = [
        (start, row)
        for start, row in _party_suppressions(suppressions, caller_id, recipient_id)
        if start > deadline
    ]
    later.sort(key=lambda item: item[0])
    return later


def _seconds_text(seconds):
    return str(int(seconds)) if seconds == int(seconds) else f"{seconds:.3f}"


def ivr_opt_out(test, context, first, last, params):
    bundle = context["bundle"]
    events, blocked = _gate(bundle, "ivr_events")
    if blocked or events is None:
        return blocked
    campaigns, camp_blocked = _gate(bundle, "campaigns")
    if camp_blocked:
        return camp_blocked
    try:
        termination = _whole(params["max_termination_seconds"], "max_termination_seconds")
        delay = _whole(params["max_suppression_delay_seconds"], "max_suppression_delay_seconds")
    except EvidenceIssue as exc:
        return [_result("revocation_request", "parameters", "INSUFFICIENT_DATA", str(exc))]
    except KeyError as exc:
        return [
            _result(
                "revocation_request",
                "parameters",
                "INSUFFICIENT_DATA",
                f"Missing pack parameter {exc.args[0]}",
            )
        ]

    by_campaign = {row.get("id"): row for row in campaigns or []}
    suppressions = bundle.get("suppressions") or []
    if not isinstance(suppressions, list):
        suppressions = []
    results = []
    for event in events:
        if event.get("event_type") != "opt_out":
            continue
        subject = str(event.get("id") or "")
        at = _parse_instant(event.get("at"))
        caller_id = event.get("caller_id")
        recipient_id = event.get("recipient_id")
        if (
            at is None
            or not _in_pack(at, first, last)
            or not isinstance(caller_id, str)
            or not caller_id.strip()
            or not isinstance(recipient_id, str)
            or not recipient_id.strip()
        ):
            results.append(
                _result(
                    "revocation_request",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Opt-out event is missing a caller, recipient, or usable timestamp.",
                    _refs(event),
                )
            )
            continue
        campaign = by_campaign.get(event.get("campaign_id"))
        deadline = at + timedelta(seconds=delay)
        matched = _suppression_starts_within(
            suppressions,
            caller_id,
            recipient_id,
            at,
            deadline,
        )
        later = [] if matched else _later_suppressions(
            suppressions, caller_id, recipient_id, deadline
        )
        ended = _parse_instant(event.get("call_ended_at"))
        slow = ended is None or (ended - at) > timedelta(seconds=termination)
        problems = []
        if not matched and later:
            start, _row = later[0]
            elapsed = (start - at).total_seconds()
            problems.append(
                f"Suppression started {_seconds_text(elapsed)} seconds after the keypress, "
                f"later than the {delay}-second limit."
            )
        elif not matched:
            problems.append(
                f"No suppression for this caller and recipient starts within {delay} seconds of the keypress."
            )
        if slow:
            problems.append(
                f"The call was not ended within {termination} seconds of the keypress."
            )
        review_gap = False
        review_note = ""
        if campaign is None:
            review_gap = True
            review_note = "Campaign record is missing, so the prerecorded opt-out review cannot be checked."
        else:
            prerecorded = _flag(campaign, "prerecorded")
            if prerecorded is None:
                review_gap = True
                review_note = "Campaign prerecorded flag is missing."
            elif prerecorded and campaign.get("opt_out_review_status") != "approved":
                review_gap = True
                review_note = "Prerecorded campaign has no approved opt-out disclosure review."
        if problems:
            if review_note:
                problems.append(review_note)
            results.append(
                _result(
                    "revocation_request",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    " ".join(problems)
                    + " These second limits are engagement parameters, not a statutory grace period.",
                    _refs(event, campaign, *(matched or [row for _start, row in later])),
                )
            )
        elif review_gap:
            results.append(
                _result(
                    "revocation_request",
                    subject,
                    "REVIEW_REQUIRED",
                    review_note,
                    _refs(event, campaign, *matched),
                )
            )
        else:
            results.append(
                _result(
                    "revocation_request",
                    subject,
                    "NO_EXCEPTION",
                    (
                        f"A suppression starts within {delay} seconds and the call ended within "
                        f"{termination} seconds. These limits are engagement parameters, not a statutory grace period."
                    ),
                    _refs(event, campaign, *matched),
                )
            )
    return results


def _registered(numbers, token, caller_id, at):
    found = []
    for row in numbers:
        if row.get("number_token") != token or row.get("caller_id") != caller_id:
            continue
        try:
            start, end = interval(row)
        except EvidenceIssue:
            continue
        if start <= at and (end is None or at < end):
            found.append(row)
    return found


def caller_identity(test, context, first, last, params):
    bundle = context["bundle"]
    numbers, blocked = _gate(bundle, "callback_numbers")
    if blocked or numbers is None:
        return blocked
    contacts = bundle.get("communications") or []
    if not isinstance(contacts, list) or not contacts:
        return [
            _result(
                "caller_identity",
                "communications",
                "INSUFFICIENT_DATA",
                "Callback numbers were supplied, but there are no communications to score.",
            )
        ]
    variants = {
        row.get("id"): row
        for row in (bundle.get("message_variants") or [])
        if isinstance(row, dict)
    }
    results = []

    def contact_result(subject, status, reason, refs):
        row = _result("communication", subject, status, reason, refs)
        row["contact_id"] = subject
        return row

    for contact in contacts:
        subject = str(contact.get("id") or "")
        at = _parse_instant(contact.get("occurred_at"))
        displayed = contact.get("displayed_number_token")
        callback = contact.get("callback_number_token")
        variant_id = contact.get("message_variant_id")
        if (
            at is None
            or not _in_pack(at, first, last)
            or not isinstance(displayed, str)
            or not displayed.strip()
            or not isinstance(callback, str)
            or not callback.strip()
            or not isinstance(variant_id, str)
            or not variant_id.strip()
        ):
            results.append(
                contact_result(
                    subject,
                    "INSUFFICIENT_DATA",
                    "Displayed number, callback number, message variant, or contact time is missing.",
                    _refs(contact),
                )
            )
            continue
        caller_id = contact.get("caller_id")
        shown = _registered(numbers, displayed, caller_id, at)
        called = _registered(numbers, callback, caller_id, at)
        variant = variants.get(variant_id)
        missing_numbers = []
        if not shown:
            missing_numbers.append("displayed number")
        if not called:
            missing_numbers.append("callback number")
        review_gap = (
            variant is None or variant.get("disclosure_review_status") != "approved"
        )
        if missing_numbers:
            reason = (
                f"The {', '.join(missing_numbers)} is not registered to the caller at the contact time."
            )
            if review_gap:
                reason += " The message variant also lacks an approved disclosure review."
            results.append(
                contact_result(
                    subject,
                    "POTENTIAL_EXCEPTION",
                    reason,
                    _refs(contact, variant, *shown, *called),
                )
            )
        elif review_gap:
            results.append(
                contact_result(
                    subject,
                    "REVIEW_REQUIRED",
                    "Message variant disclosure review is not approved.",
                    _refs(contact, variant, *shown, *called),
                )
            )
        else:
            results.append(
                contact_result(
                    subject,
                    "NO_EXCEPTION",
                    "Displayed and callback numbers are registered to the caller at the contact time, and the variant disclosure review is approved.",
                    _refs(contact, variant, *shown, *called),
                )
            )
    return results


WAVE3_EXECUTORS = {
    "abandonment": abandonment,
    "dial_timing": dial_timing,
    "ivr_opt_out": ivr_opt_out,
    "caller_identity": caller_identity,
}
