"""Wave 4 provenance, vendor, fax, and integrity checks.

Reviewed labels, form approvals, vendor inventories, and observed hashes are
supplied by the engagement. These executors only compare those facts.
"""

from __future__ import annotations

from datetime import timedelta

from .temporal import EvidenceIssue, instant, interval, iso_date

INFORMATIONAL = {"informational", "servicing", "service"}
TECHNOLOGIES = {"live", "prerecorded", "artificial_voice"}
FLAGGED = {"POTENTIAL_EXCEPTION", "REVIEW_REQUIRED", "INSUFFICIENT_DATA"}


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


def _rows(bundle, table):
    rows = bundle.get(table) or []
    return rows if isinstance(rows, list) else []


def _refs(*items):
    found = []
    for item in items:
        if isinstance(item, str) and item and item not in found:
            found.append(item)
        elif isinstance(item, dict):
            ref = item.get("evidence_ref") or item.get("artifact_ref") or item.get("source_ref")
            if isinstance(ref, str) and ref and ref not in found:
                found.append(ref)
    return found


def _parse_instant(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return instant(value)
    except EvidenceIssue:
        return None


def _as_date(value):
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if len(text) == 10:
        try:
            return iso_date(text)
        except EvidenceIssue:
            return None
    parsed = _parse_instant(text)
    return parsed.date() if parsed else None


def _values(record, field):
    values = record.get(field)
    if isinstance(values, str):
        values = [part.strip() for part in values.split(";") if part.strip()]
    return values if isinstance(values, list) else []


def _optional_block(bundle, table):
    rows = _rows(bundle, table)
    if rows and not _complete(bundle, table):
        return [
            _result(
                table,
                table,
                "INSUFFICIENT_DATA",
                f"{table} is present but has no approved completeness declaration.",
            )
        ]
    return None


def classification_consistency(test, context, first, last, params):
    bundle = context["bundle"]
    messages = _rows(bundle, "communications")
    campaigns = _rows(bundle, "campaigns")
    triggered = any(
        _text(row, "technology") or _text(row, "purpose_label") or _text(row, "campaign_id")
        for row in messages
    ) or any(
        _text(row, "registered_purpose") or _text(row, "registered_technology") for row in campaigns
    )
    if not triggered:
        return []
    blocked = _optional_block(bundle, "campaigns")
    if blocked:
        return blocked
    by_campaign = {_text(row, "id"): row for row in campaigns}
    results = []
    for row in messages:
        subject = _text(row, "id") or "communication"
        technology = _text(row, "technology").lower()
        purpose = _text(row, "purpose").lower()
        label = _text(row, "purpose_label").upper()
        review = _text(row, "purpose_review_status").lower()
        campaign_id = _text(row, "campaign_id")
        if not technology:
            results.append(
                _result(
                    "communication",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Technology is missing. A missing technology cannot support a clear result.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        if technology not in TECHNOLOGIES:
            results.append(
                _result(
                    "communication",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Technology must be live, prerecorded, or artificial_voice.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        problems = []
        campaign = None
        if campaign_id:
            campaign = by_campaign.get(campaign_id)
            if campaign is None:
                results.append(
                    _result(
                        "communication",
                        subject,
                        "INSUFFICIENT_DATA",
                        f"Campaign {campaign_id} is not in the supplied campaign register.",
                        _refs(row),
                        contact_id=subject,
                    )
                )
                continue
            registered_purpose = _text(campaign, "registered_purpose").lower()
            registered_technology = _text(campaign, "registered_technology").lower()
            if registered_purpose and registered_purpose != purpose:
                problems.append(
                    f"recorded purpose {purpose or 'blank'} disagrees with campaign purpose {registered_purpose}"
                )
            if registered_technology and registered_technology != technology:
                problems.append(
                    f"recorded technology {technology} disagrees with campaign technology {registered_technology}"
                )
        label_conflict = purpose in INFORMATIONAL and label in {"MARKETING", "MIXED"} and review == "approved"
        if label_conflict:
            problems.append(f"approved {label} label on an informational record")
        if problems:
            results.append(
                _result(
                    "communication",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    "Classification disagrees with the supplied register or label: " + "; ".join(problems) + ".",
                    _refs(row, campaign),
                    contact_id=subject,
                )
            )
            continue
        if label and review == "pending":
            results.append(
                _result(
                    "communication",
                    subject,
                    "REVIEW_REQUIRED",
                    "Purpose label is pending. A pending label is not a fact.",
                    _refs(row, campaign),
                    contact_id=subject,
                )
            )
            continue
        if label and review not in {"approved", ""}:
            results.append(
                _result(
                    "communication",
                    subject,
                    "REVIEW_REQUIRED",
                    "Purpose label is not an approved fact.",
                    _refs(row, campaign),
                    contact_id=subject,
                )
            )
            continue
        if label and not review:
            results.append(
                _result(
                    "communication",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Purpose label has no review status.",
                    _refs(row, campaign),
                    contact_id=subject,
                )
            )
            continue
        results.append(
            _result(
                "communication",
                subject,
                "NO_EXCEPTION",
                "Recorded purpose and technology agree with the supplied campaign and approved label. This does not decide ATDS status.",
                _refs(row, campaign),
                contact_id=subject,
            )
        )
    return results


def _form_effective(form, moment):
    start = _as_date(form.get("effective_from"))
    if start is None:
        return False
    end = _as_date(form.get("effective_to")) if _text(form, "effective_to") else None
    day = moment.date()
    if day < start:
        return False
    if end is not None and day >= end:
        return False
    return True


def consent_artifact_linkage(test, context, first, last, params):
    bundle = context["bundle"]
    consents = _rows(bundle, "consents")
    forms = _rows(bundle, "form_versions")
    logs = _rows(bundle, "signature_logs")
    if not any(_text(row, "form_version_id") for row in consents) and not forms:
        return []
    blocked = _optional_block(bundle, "form_versions")
    if blocked:
        return blocked
    by_form = {_text(row, "id"): row for row in forms}
    by_log = {_text(row, "id"): row for row in logs}
    logs_for = {}
    for log in logs:
        logs_for.setdefault(_text(log, "consent_id"), []).append(log)
    results = []
    for consent in consents:
        subject = _text(consent, "id") or "consent"
        form_id = _text(consent, "form_version_id")
        if not form_id:
            results.append(
                _result(
                    "consent",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Consent has no form version. Linkage cannot be cleared.",
                    _refs(consent),
                )
            )
            continue
        try:
            start, _end = interval(consent)
        except EvidenceIssue:
            results.append(
                _result(
                    "consent",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Consent valid_from is missing or invalid.",
                    _refs(consent),
                )
            )
            continue
        form = by_form.get(form_id)
        problems = []
        if form is None or not _form_effective(form, start):
            problems.append("form version is not effective at valid_from")
        level = _text(consent, "level").lower()
        linked_logs = list(logs_for.get(subject, []))
        named = by_log.get(_text(consent, "signature_log_id"))
        if named and named not in linked_logs:
            linked_logs.append(named)
        if level == "written":
            timely = []
            late = False
            for log in linked_logs:
                signed = _parse_instant(log.get("signed_at"))
                if signed is None:
                    continue
                if signed <= start:
                    timely.append(log)
                else:
                    late = True
            if not linked_logs:
                problems.append("written consent has no signature log")
            elif not timely:
                problems.append("signature is after valid_from" if late else "signature time is missing")
        review = _text(form, "disclosure_review_status").lower() if form else ""
        if problems:
            extra = ""
            if form and review != "approved":
                extra = " Disclosure review is also not approved."
            results.append(
                _result(
                    "consent",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    "Consent artifact linkage failed: " + "; ".join(problems) + "." + extra,
                    _refs(consent, form, *linked_logs),
                )
            )
            continue
        if review != "approved":
            results.append(
                _result(
                    "consent",
                    subject,
                    "REVIEW_REQUIRED",
                    "Form version disclosure review is not approved. Meaning and conspicuousness stay with the reviewer.",
                    _refs(consent, form),
                )
            )
            continue
        results.append(
            _result(
                "consent",
                subject,
                "NO_EXCEPTION",
                "Form version is effective and the written signature, when required, is at or before valid_from. This does not authenticate the signature.",
                _refs(consent, form, *linked_logs),
            )
        )
    return results


def _seller_mapped(affiliates, seller_id, caller_id):
    if seller_id and seller_id == caller_id:
        return True
    for row in affiliates:
        covered = set(_values(row, "covered_caller_ids"))
        parent = _text(row, "caller_id")
        if parent == seller_id and caller_id in covered:
            return True
        if parent == caller_id and seller_id in covered:
            return True
    return False


def lead_provenance(test, context, first, last, params):
    bundle = context["bundle"]
    consents = _rows(bundle, "consents")
    batches = _rows(bundle, "lead_batches")
    lead_rows = [row for row in consents if _text(row, "source_type").lower() == "lead"]
    if not lead_rows and not batches:
        return []
    blocked = _optional_block(bundle, "lead_batches")
    if blocked:
        return blocked
    chain = _rows(bundle, "consent_chain")
    affiliates = _rows(bundle, "affiliate_mapping")
    by_batch = {_text(row, "id"): row for row in batches}
    chain_for = {}
    for row in chain:
        chain_for.setdefault(_text(row, "consent_id"), []).append(row)
    results = []
    for consent in lead_rows:
        subject = _text(consent, "id") or "consent"
        links = chain_for.get(subject, [])
        usable = [row for row in links if _text(row, "artifact_ref") and _text(row, "seller_id")]
        batch_id = _text(consent, "lead_batch_id")
        batch = by_batch.get(batch_id)
        problems = []
        if not usable:
            problems.append("lead-sourced consent has no capture artifact and seller")
        if batch is None:
            problems.append("lead batch is not in the supplied register")
        else:
            received = _parse_instant(batch.get("received_at"))
            for link in usable:
                captured = _parse_instant(link.get("captured_at"))
                if received and captured and captured > received:
                    problems.append("capture is after batch receipt")
                    break
                if captured is None:
                    problems.append("capture time is missing")
                    break
        if problems:
            results.append(
                _result(
                    "consent",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    "Lead provenance failed: " + "; ".join(dict.fromkeys(problems)) + ".",
                    _refs(consent, batch, *links),
                )
            )
            continue
        seller_id = _text(usable[0], "seller_id")
        caller_id = _text(consent, "caller_id")
        if not _seller_mapped(affiliates, seller_id, caller_id):
            results.append(
                _result(
                    "consent",
                    subject,
                    "REVIEW_REQUIRED",
                    f"Seller {seller_id} is not mapped to caller {caller_id} through the affiliate register.",
                    _refs(consent, batch, usable[0]),
                )
            )
            continue
        results.append(
            _result(
                "consent",
                subject,
                "NO_EXCEPTION",
                "Lead consent has a capture artifact at or before batch receipt and a seller mapped to the caller. This does not apply the vacated one-to-one rule.",
                _refs(consent, batch, usable[0]),
            )
        )
    counts = {}
    for consent in consents:
        batch_id = _text(consent, "lead_batch_id")
        if batch_id:
            counts[batch_id] = counts.get(batch_id, 0) + 1
    for batch in batches:
        batch_id = _text(batch, "id")
        claimed = batch.get("claimed_count")
        actual = counts.get(batch_id, 0)
        if isinstance(claimed, bool) or not isinstance(claimed, int):
            results.append(
                _result(
                    "lead_batch",
                    batch_id or "batch",
                    "INSUFFICIENT_DATA",
                    "Lead batch claimed_count is missing.",
                    _refs(batch),
                )
            )
            continue
        if claimed != actual:
            results.append(
                _result(
                    "lead_batch",
                    batch_id,
                    "POTENTIAL_EXCEPTION",
                    f"Vendor claimed {claimed} consent record(s); the bank file has {actual}.",
                    _refs(batch),
                )
            )
            continue
        results.append(
            _result(
                "lead_batch",
                batch_id,
                "NO_EXCEPTION",
                f"Claimed count matches the {actual} bank record(s) in this batch.",
                _refs(batch),
            )
        )
    return results


def _fax_permission(consents, contact, at):
    approved, pending, same_time = [], [], []
    for record in consents:
        if record.get("caller_id") != contact.get("caller_id"):
            continue
        if record.get("recipient_id") != contact.get("recipient_id"):
            continue
        if "fax" not in _values(record, "channels") or contact.get("purpose") not in _values(record, "purposes"):
            continue
        try:
            start, end = interval(record)
        except EvidenceIssue:
            continue
        if end is not None and at >= end:
            continue
        if start > at:
            continue
        ref = _text(record, "evidence_ref")
        if start == at:
            same_time.append(ref)
        elif record.get("review_status") == "approved" and record.get("level") in {"express", "written"}:
            approved.append(ref)
        elif record.get("review_status") == "pending":
            pending.append(ref)
    return approved, pending, same_time


def _fax_opt_out(suppressions, contact, at):
    matches = []
    for record in suppressions:
        if record.get("caller_id") != contact.get("caller_id"):
            continue
        if record.get("recipient_id") != contact.get("recipient_id"):
            continue
        if "fax" not in _values(record, "channels"):
            continue
        try:
            start, end = interval(record)
        except EvidenceIssue:
            continue
        if start <= at and (end is None or at < end):
            ref = _text(record, "evidence_ref")
            if ref:
                matches.append(ref)
    return matches


def fax_permissions(test, context, first, last, params):
    bundle = context["bundle"]
    messages = _rows(bundle, "communications")
    if not any(_text(row, "channel").lower() == "fax" for row in messages):
        return []
    consents = _rows(bundle, "consents")
    suppressions = _rows(bundle, "suppressions")
    results = []
    for row in messages:
        subject = _text(row, "id") or "fax"
        channel = _text(row, "channel").lower()
        if channel != "fax":
            results.append(
                _result(
                    "communication",
                    subject,
                    "NOT_APPLICABLE",
                    "TCPA-23 scores fax transmissions.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        decision = (row.get("applicability") or {}).get("TCPA-23", {})
        if not isinstance(decision, dict):
            decision = {}
        scope = _text(row, "fax_scope").lower() or _text(decision, "decision").lower()
        if scope == "no":
            results.append(
                _result(
                    "communication",
                    subject,
                    "NOT_APPLICABLE",
                    "Excluded by an evidenced fax-scope decision.",
                    _refs(row, decision.get("evidence_ref")),
                    contact_id=subject,
                )
            )
            continue
        occurred = _parse_instant(row.get("occurred_at"))
        if occurred is None:
            results.append(
                _result(
                    "communication",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Fax transmission time is missing or invalid.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        advertised = row.get("is_advertisement")
        if not isinstance(advertised, bool):
            results.append(
                _result(
                    "communication",
                    subject,
                    "INSUFFICIENT_DATA",
                    "is_advertisement is missing. A blank advertisement flag cannot be cleared.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        if not advertised:
            results.append(
                _result(
                    "communication",
                    subject,
                    "NOT_APPLICABLE",
                    "The supplied flag says this fax is not an advertisement.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        opt_outs = _fax_opt_out(suppressions, row, occurred)
        approved, pending, same_time = _fax_permission(consents, row, occurred)
        notice = _text(row, "notice_review_status").lower()
        if opt_outs:
            results.append(
                _result(
                    "communication",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    "Fax advertisement was sent during a fax opt-out suppression.",
                    _refs(row, *opt_outs),
                    contact_id=subject,
                )
            )
            continue
        if not approved and (pending or same_time):
            results.append(
                _result(
                    "communication",
                    subject,
                    "REVIEW_REQUIRED",
                    "Fax permission is pending or the permission time equals the send time.",
                    _refs(row, *(pending + same_time)),
                    contact_id=subject,
                )
            )
            continue
        if not approved:
            results.append(
                _result(
                    "communication",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    "Fax advertisement has no approved permission at send time.",
                    _refs(row),
                    contact_id=subject,
                )
            )
            continue
        if notice != "approved":
            results.append(
                _result(
                    "communication",
                    subject,
                    "REVIEW_REQUIRED",
                    "Fax permission metadata matches. The notice review is not approved, and the notice image stays with the reviewer.",
                    _refs(row, *approved),
                    contact_id=subject,
                )
            )
            continue
        results.append(
            _result(
                "communication",
                subject,
                "NO_EXCEPTION",
                "Approved fax permission is on file and no fax opt-out covers the send time. This does not review the notice image.",
                _refs(row, *approved),
                contact_id=subject,
            )
        )
    return results


def vendor_coverage(test, context, first, last, params):
    bundle = context["bundle"]
    messages = _rows(bundle, "communications")
    inventory = _rows(bundle, "vendor_inventory")
    propagation = _rows(bundle, "suppression_propagation")
    if not inventory and not propagation and not any(_text(row, "vendor_id") for row in messages):
        return []
    blocked = _optional_block(bundle, "vendor_inventory")
    if blocked and inventory:
        return blocked
    suppressions = { _text(row, "id"): row for row in _rows(bundle, "suppressions") }
    by_vendor = {}
    for row in inventory:
        by_vendor.setdefault(_text(row, "vendor_id"), []).append(row)
    message_vendors = {}
    for row in messages:
        vendor_id = _text(row, "vendor_id")
        if vendor_id:
            message_vendors.setdefault(vendor_id, []).append(row)
    propagation_for = {}
    for row in propagation:
        propagation_for.setdefault(_text(row, "vendor_id"), []).append(row)
    vendor_ids = sorted(set(by_vendor) | set(message_vendors) | set(propagation_for))
    results = []
    for vendor_id in vendor_ids:
        if not vendor_id:
            continue
        rows = by_vendor.get(vendor_id, [])
        refs = _refs(*rows, *message_vendors.get(vendor_id, []), *propagation_for.get(vendor_id, []))
        if not rows:
            results.append(
                _result(
                    "vendor",
                    vendor_id,
                    "POTENTIAL_EXCEPTION",
                    f"{vendor_id} appears on a communication or suppression acknowledgement and is missing from the vendor inventory.",
                    refs,
                )
            )
            continue
        if len(rows) > 1:
            results.append(
                _result(
                    "vendor",
                    vendor_id,
                    "REVIEW_REQUIRED",
                    f"The vendor inventory has more than one row for {vendor_id}.",
                    refs,
                )
            )
            continue
        in_scope = rows[0].get("in_scope")
        if not isinstance(in_scope, bool):
            results.append(
                _result(
                    "vendor",
                    vendor_id,
                    "INSUFFICIENT_DATA",
                    f"The inventory row for {vendor_id} has no in-scope flag.",
                    refs,
                )
            )
            continue
        late = []
        on_time = []
        missing_time = False
        for item in propagation_for.get(vendor_id, []):
            suppression = suppressions.get(_text(item, "suppression_id"))
            acknowledged = _parse_instant(item.get("acknowledged_at"))
            if suppression is None or acknowledged is None:
                missing_time = True
                continue
            try:
                start, _end = interval(suppression)
            except EvidenceIssue:
                missing_time = True
                continue
            detail = (
                _text(suppression, "id"),
                str(item.get("acknowledged_at") or "").strip(),
                str(suppression.get("valid_from") or "").strip(),
            )
            if acknowledged > start:
                late.append(detail)
            else:
                on_time.append(detail)
        if late:
            parts = []
            for suppression_id, acknowledged_at, valid_from in late:
                parts.append(
                    f"{vendor_id} acknowledged suppression {suppression_id} at {acknowledged_at}. "
                    f"The suppression took effect at {valid_from}. "
                    "The acknowledgement is after the effective time."
                )
            results.append(
                _result(
                    "vendor",
                    vendor_id,
                    "POTENTIAL_EXCEPTION",
                    " ".join(parts),
                    refs,
                )
            )
            continue
        if missing_time:
            results.append(
                _result(
                    "vendor",
                    vendor_id,
                    "INSUFFICIENT_DATA",
                    f"A suppression acknowledgement for {vendor_id} is missing its suppression or acknowledgement time.",
                    refs,
                )
            )
            continue
        if in_scope and vendor_id not in message_vendors:
            results.append(
                _result(
                    "vendor",
                    vendor_id,
                    "REVIEW_REQUIRED",
                    f"{vendor_id} is in scope and has no communications in the supplied export.",
                    refs,
                )
            )
            continue
        if not in_scope and vendor_id not in message_vendors:
            results.append(
                _result(
                    "vendor",
                    vendor_id,
                    "NOT_APPLICABLE",
                    f"{vendor_id} is marked out of scope and has no communications in the export.",
                    refs,
                )
            )
            continue
        if on_time:
            suppression_id, acknowledged_at, valid_from = on_time[0]
            reason = (
                f"{vendor_id} is in the inventory. It acknowledged suppression {suppression_id} "
                f"at {acknowledged_at}. The suppression took effect at {valid_from}, "
                "so the acknowledgement is on time."
            )
        else:
            reason = (
                f"{vendor_id} is in the inventory and has communications in the export. "
                "No late suppression acknowledgement is on file for this vendor."
            )
        results.append(
            _result(
                "vendor",
                vendor_id,
                "NO_EXCEPTION",
                reason,
                refs,
            )
        )
    return results


def _complaint_hits(prior, test_id, communication_id):
    hits = []
    for row in prior.get(test_id, []):
        if row.get("contact_id") == communication_id or row.get("subject_id") == communication_id:
            hits.append(row)
    return hits


def complaint_feedback(test, context, first, last, params):
    bundle = context["bundle"]
    complaints, blocked = _gate(bundle, "complaints")
    if complaints is None:
        return []
    if blocked:
        return blocked
    mapping = params.get("category_to_tests")
    if not isinstance(mapping, dict):
        return [
            _result(
                "complaint",
                "parameters",
                "INSUFFICIENT_DATA",
                "category_to_tests is not configured.",
            )
        ]
    known = {_text(row, "id") for row in _rows(bundle, "communications")}
    prior = context.get("prior_results") or {}
    results = []
    for complaint in complaints:
        subject = _text(complaint, "id") or "complaint"
        communication_id = _text(complaint, "communication_id")
        if not communication_id or communication_id not in known:
            results.append(
                _result(
                    "complaint",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Complaint is not linked to a communication in the supplied population.",
                    _refs(complaint),
                )
            )
            continue
        category = _text(complaint, "category")
        mapped = mapping.get(category)
        if not isinstance(mapped, list) or not mapped:
            results.append(
                _result(
                    "complaint",
                    subject,
                    "REVIEW_REQUIRED",
                    f"Complaint category {category or 'blank'} is not in the approved category map.",
                    _refs(complaint),
                )
            )
            continue
        statuses = []
        missing = []
        for test_id in mapped:
            hits = _complaint_hits(prior, test_id, communication_id)
            if not hits:
                missing.append(test_id)
            statuses.extend(hit.get("status") for hit in hits)
        if any(status in FLAGGED for status in statuses):
            results.append(
                _result(
                    "complaint",
                    subject,
                    "NO_EXCEPTION",
                    "Corroborated by an existing result.",
                    _refs(complaint),
                )
            )
            continue
        if missing:
            results.append(
                _result(
                    "complaint",
                    subject,
                    "REVIEW_REQUIRED",
                    "Mapped tests were not executed for this communication: " + ", ".join(missing) + ".",
                    _refs(complaint),
                )
            )
            continue
        if statuses and all(status == "NO_EXCEPTION" for status in statuses):
            results.append(
                _result(
                    "complaint",
                    subject,
                    "REVIEW_REQUIRED",
                    "Possible false negative. Every mapped test returned no exception.",
                    _refs(complaint),
                )
            )
            continue
        results.append(
            _result(
                "complaint",
                subject,
                "REVIEW_REQUIRED",
                "Mapped tests did not all return no exception for this communication.",
                _refs(complaint),
            )
        )
    return results


def _deadline(created, days):
    return created + timedelta(days=days)


def evidence_integrity(test, context, first, last, params):
    bundle = context["bundle"]
    artifacts, blocked = _gate(bundle, "artifact_index")
    if artifacts is None:
        return []
    if blocked:
        return blocked
    schedule = {_text(row, "record_type"): row for row in _rows(bundle, "retention_schedule")}
    indexed = {_text(row, "evidence_ref") for row in artifacts if _text(row, "evidence_ref")}
    results = []
    for artifact in artifacts:
        subject = _text(artifact, "id") or "artifact"
        recorded = _text(artifact, "recorded_sha256").lower()
        observed = _text(artifact, "observed_sha256").lower()
        if not recorded or not observed:
            results.append(
                _result(
                    "artifact",
                    subject,
                    "INSUFFICIENT_DATA",
                    f"{subject} is missing a recorded or observed hash.",
                    _refs(artifact),
                )
            )
            continue
        record_type = _text(artifact, "record_type")
        policy = schedule.get(record_type)
        problems = []
        if recorded != observed:
            problems.append("the recorded hash differs from the observed hash")
        days = None if policy is None else policy.get("min_retention_days")
        created = _as_date(artifact.get("created_at"))
        deleted = _as_date(artifact.get("deleted_at")) if _text(artifact, "deleted_at") else None
        if policy is None:
            if not problems:
                results.append(
                    _result(
                        "artifact",
                        subject,
                        "REVIEW_REQUIRED",
                        f"Record type {record_type or 'blank'} has no retention schedule.",
                        _refs(artifact),
                    )
                )
                continue
        elif isinstance(days, bool) or not isinstance(days, int) or days < 0:
            results.append(
                _result(
                    "artifact",
                    subject,
                    "INSUFFICIENT_DATA",
                    "Retention days are missing for this record type.",
                    _refs(artifact, policy),
                )
            )
            continue
        elif deleted is not None:
            if created is None:
                results.append(
                    _result(
                        "artifact",
                        subject,
                        "INSUFFICIENT_DATA",
                        "Deleted artifact has no created date.",
                        _refs(artifact, policy),
                    )
                )
                continue
            if deleted < _deadline(created, days):
                problems.append("the artifact was deleted before the retention period ended")
        if problems:
            if problems == ["the recorded hash differs from the observed hash"]:
                reason = (
                    f"{subject} has a recorded hash that differs from the observed hash. "
                    "The file contents changed after the artifact was recorded."
                )
            elif problems == ["the artifact was deleted before the retention period ended"]:
                reason = f"{subject} was deleted before the retention period ended."
            else:
                reason = f"{subject}: " + "; ".join(problems) + "."
            results.append(
                _result(
                    "artifact",
                    subject,
                    "POTENTIAL_EXCEPTION",
                    reason,
                    _refs(artifact, policy),
                )
            )
            continue
        results.append(
            _result(
                "artifact",
                subject,
                "NO_EXCEPTION",
                f"{subject} hashes match, and the artifact was kept for the required retention period.",
                _refs(artifact, policy),
            )
        )
    prior = context.get("prior_results") or {}
    cited = []
    for rows in prior.values():
        for row in rows:
            for ref in row.get("evidence_refs") or []:
                if ref and ref not in cited:
                    cited.append(ref)
    for ref in cited:
        if ref not in indexed:
            results.append(
                _result(
                    "artifact",
                    ref,
                    "INSUFFICIENT_DATA",
                    "An evidence reference cited in another result is absent from the artifact index.",
                    [ref],
                )
            )
    return results


WAVE4_EXECUTORS = {
    "classification_consistency": classification_consistency,
    "consent_artifact_linkage": consent_artifact_linkage,
    "lead_provenance": lead_provenance,
    "fax_permissions": fax_permissions,
    "vendor_coverage": vendor_coverage,
    "complaint_feedback": complaint_feedback,
    "evidence_integrity": evidence_integrity,
}
