"""Helpers for per-procedure interactive and bulk-CSV testing in Streamlit."""

from __future__ import annotations

import html
from datetime import date
from pathlib import Path

from regaudit import run_audit
from regaudit.workspace import bundle_from_tables, csv_bytes

EXAMPLES_DIR = Path(__file__).resolve().parent / "examples"

STATUS_TITLES = {
    "NO_EXCEPTION": "No exception detected",
    "POTENTIAL_EXCEPTION": "Potential exception",
    "INSUFFICIENT_DATA": "Missing or invalid evidence",
    "REVIEW_REQUIRED": "Review needed",
    "NOT_APPLICABLE": "Not applicable",
}

STATUS_TONES = {
    "NO_EXCEPTION": ("#ecfdf3", "#166534", "#bbf7d0"),
    "POTENTIAL_EXCEPTION": ("#fef2f2", "#b91c1c", "#fecaca"),
    "INSUFFICIENT_DATA": ("#fffbeb", "#b45309", "#fde68a"),
    "REVIEW_REQUIRED": ("#eff6ff", "#1d4ed8", "#bfdbfe"),
    "NOT_APPLICABLE": ("#f8fafc", "#475569", "#e2e8f0"),
}

# Auditor-facing method labels. Pack automation fields stay for engineers.
AUDITOR_METHODS = {
    "TCPA-01": "Manual",
    "TCPA-03": "AI-assisted analytics",
    "TCPA-07": "AI-assisted analytics",
    "TCPA-24": "Manual",
    "TCPA-28": "Manual",
    "TCPA-29": "Manual",
}
AUDITOR_METHOD_VALUES = ("Manual", "Analytics", "AI-assisted analytics")

PROCEDURE_GUIDANCE = {
    "TCPA-02": {
        "provision": "Audit methodology supporting the engagement; no standalone TCPA mandate claimed",
        "objective": "Confirm the population used for testing is complete and free of obvious cutoff or duplicate problems before other results are relied on.",
        "applicability": "All in-scope communication attempts, including failed attempts and vendor-originated attempts.",
        "required_data": [
            "the communication extract (source system, caller, recipient, channel, time, evidence reference)",
            "independent control totals by source system, caller, day, and channel",
            "a documented statement that the control totals are complete, plus the approved extract period and timezone",
        ],
        "deterministic_steps": [
            "Confirm the control totals are marked complete and that the extract period and timezone are documented. If not, stop and request the missing evidence.",
            "Flag any communication that falls outside the approved extract period.",
            "Flag duplicate records that share the same caller, recipient, channel, and time.",
            "Compare extract counts with the control totals by source system, caller, day, and channel. Match, mismatch, and missing groups are reported for review.",
        ],
        "reviewer_boundary": (
            "Matching counts show only that the extract agrees with the supplied control totals. Trace samples back to the source system before concluding the population is complete."
        ),
    },
    "TCPA-04": {
        "provision": "47 CFR 64.1200(a)(1)-(3), (f)(9)",
        "objective": (
            "Find outbound contacts that lack a matching, reviewer-approved prior consent record at the required level "
            "(express or written) active at the time of contact."
        ),
        "applicability": "Contacts with approved TCPA-04 applicability decision = yes (no -> NOT_APPLICABLE; unknown -> REVIEW_REQUIRED).",
        "required_data": [
            "communications (caller_id, recipient_id, channel, purpose, occurred_at, required_consent, evidence_ref)",
            "consents (caller_id, recipient_id, channels, purposes, valid_from, valid_to, level, review_status, evidence_ref)",
            "completeness.consents declaration",
        ],
        "deterministic_steps": [
            "Confirm the consent population is marked complete and has supporting evidence. If not, stop and request the missing evidence.",
            "For each contact, look for a matching consent for the same caller, recipient, channel, and purpose.",
            "Confirm the consent started before the contact, was still in force, was approved by a reviewer, and meets the required consent level.",
            "Flag contacts with no qualifying consent. Send pending consents, and consents that start at the same instant as the contact, for review.",
        ],
        "reviewer_boundary": (
            "Signature authenticity, disclosure conspicuousness, opt-in journey reperformance, and legal validity of the underlying consent artifact."
        ),
    },
    "TCPA-09": {
        "provision": "Control test supporting 47 CFR 64.1200(a)(10), (d)",
        "objective": (
            "Detect outbound communications initiated during an approved suppression interval "
            "(for example, after an opt-out or internal DNC request became effective)."
        ),
        "applicability": "Contacts with approved TCPA-09 applicability decision = yes.",
        "required_data": [
            "communications (caller_id, recipient_id, channel, purpose, occurred_at, evidence_ref)",
            "suppressions (caller_id, recipient_id, channels, purposes, valid_from, valid_to, evidence_ref)",
            "completeness.suppressions declaration",
        ],
        "deterministic_steps": [
            "Confirm the suppression population is marked complete and has supporting evidence. If not, stop and request the missing evidence.",
            "Match each contact to suppressions for the same caller, recipient, channel, and purpose.",
            "Flag contacts that fall inside an approved suppression interval.",
            "Clear contacts with no matching active suppression.",
        ],
        "reviewer_boundary": (
            "Calculating statutory/business-day deadlines for when suppression should have started, cross-category revocation scope, and validating subsequent re-consent."
        ),
    },
    "TCPA-10": {
        "provision": "47 CFR 64.1200(c)(2), (e)",
        "objective": (
            "Identify telephone solicitations placed to numbers listed on the National DNC Registry without an evidenced, "
            "event-specific exception (such as an approved EBR or prior express written permission)."
        ),
        "applicability": "Contacts subject to national DNC screening with approved TCPA-10 applicability decision = yes.",
        "required_data": [
            "communications (id, occurred_at, evidence_ref)",
            "dnc_checks (id, contact_id, snapshot_at, checked_at, is_listed, exception_status, exception_evidence_ref, evidence_ref)",
            "completeness.dnc_checks declaration",
        ],
        "deterministic_steps": [
            "Confirm screening evidence is complete, one screening result exists per contact, and the snapshot, check, and contact times are in order. If not, request the missing evidence.",
            "Confirm the registry snapshot was no older than 31 days at contact. Stale snapshots are tested under TCPA-11.",
            "Clear numbers not listed on the registry. Clear listed numbers that have an approved, evidenced exception.",
            "Flag listed numbers with no exception. Send other exception statuses for review.",
        ],
        "reviewer_boundary": (
            "Reperforming registry matching against raw FTC files and substantiating the legal basis of any claimed EBR or permission exception."
        ),
    },
    "TCPA-11": {
        "provision": "47 CFR 64.1200(c)(2)(i)(D)",
        "objective": (
            "Verify that the National DNC Registry snapshot relied upon for pre-call screening was no older than "
            "31 elapsed days at the time of contact."
        ),
        "applicability": "Contacts assessed against the registry freshness control with TCPA-11 applicability decision = yes.",
        "required_data": [
            "communications (id, occurred_at, evidence_ref)",
            "dnc_checks (id, contact_id, snapshot_at, checked_at, evidence_ref)",
            "completeness.dnc_checks declaration",
        ],
        "deterministic_steps": [
            "Confirm screening evidence is complete and the snapshot, check, and contact times are in order. If not, request the missing evidence.",
            "Measure how many days old the registry snapshot was at contact.",
            "Clear contacts using a snapshot 31 days old or newer. Flag contacts using a snapshot older than 31 days.",
        ],
        "reviewer_boundary": (
            "Verifying registry acquisition timestamps and remaining safe-harbor elements (written procedures, training, list maintenance)."
        ),
    },
    "TCPA-13": {
        "provision": "47 CFR 64.1200(c)(1), (e)",
        "objective": (
            "Flag in-scope telephone solicitations initiated before 08:00 or after 21:00 in the recipient's local timezone."
        ),
        "applicability": "Contacts marked subject to the telephone-solicitation timing restriction with TCPA-13 applicability = yes.",
        "required_data": [
            "communications (occurred_at, recipient_timezone IANA zone, timezone_evidence_ref, evidence_ref)",
        ],
        "deterministic_steps": [
            "Confirm each contact has location evidence and a valid recipient timezone. If not, request the missing evidence.",
            "Convert the contact time into the recipient's local time.",
            "Clear contacts between 8:00 a.m. and 9:00 p.m. local time, inclusive.",
            "Flag contacts before 8:00 a.m. or after 9:00 p.m. local time.",
        ],
        "reviewer_boundary": (
            "Confirming recipient location evidence is not inferred solely from phone area code, and evaluating stricter state calling-hour overlays."
        ),
    },
    "TCPA-03": {
        "provision": "47 CFR 64.1200(a), (f); FCC 24-17",
        "objective": (
            "Obtain purpose and technology labels for each communication, then flag labels that disagree with the bank's campaign register."
        ),
        "applicability": "Campaigns, dialer configurations, artificial voices, and message variants.",
        "required_data": [
            "message text or call transcript for each communication",
            "technology evidence for each communication (system or recorded field)",
            "the bank's campaign register / source of truth for purpose and technology",
        ],
        "deterministic_steps": [
            "Extract a purpose label and a technology label for each record from the message or transcript and the technology evidence.",
            "Compare those labels with the bank's campaign register (or other source of truth) and flag disagreements as exceptions.",
        ],
        "reviewer_boundary": (
            "Approve or correct extracted labels before they are relied on. ATDS status and consent validity are outside this test."
        ),
    },
    "TCPA-07": {
        "provision": "47 CFR 64.1200(a)(10)-(11); applicable orders",
        "objective": (
            "Extract a revocation label for each inbound message, then match approved revocation signals to recorded cases and flag exceptions."
        ),
        "applicability": "Inbound requests across bank and vendor channels.",
        "required_data": [
            "inbound message text or transcript with caller, recipient, and received time",
            "the bank's revocation case register / source of truth",
        ],
        "deterministic_steps": [
            "Extract a revocation label for each inbound message from the message text or transcript.",
            "Compare approved revocation signals with the bank's case register and flag missing or narrower cases as exceptions.",
        ],
        "reviewer_boundary": (
            "Approve or correct extracted labels before they are relied on. Whether unstructured language is a valid revocation remains with the reviewer."
        ),
    },
    "TCPA-08": {
        "provision": "47 CFR 64.1200(a)(10), (d)(3); FCC 24-24",
        "objective": (
            "Measure elapsed time from receipt to propagation using the deadline in effect on the request date."
        ),
        "applicability": "Revocation requests that are not marked financial-institution exempt.",
        "required_data": [
            "revocations, including is_fi_exempt",
            "suppression_updates (revocation_id, system, applied_at)",
            "destination_systems (caller_id, system, required)",
            "calendar (date, is_business_day) covering every day after receipt through the applied date or period_end",
        ],
        "deterministic_steps": [
            "Set financial-institution exempt opt-outs aside; those are tested under TCPA-19.",
            "Use request_type = internal_dnc for pre-April 11, 2025 internal do-not-call requests. Count 30 calendar days for these and 10 business days for covered requests from April 11 onward.",
            "Flag a required system updated after the approved outer bound, or still missing after the period ends past that bound.",
            "Send missing updates still inside the bound for review. Request a complete business calendar when days cannot be counted.",
        ],
        "reviewer_boundary": (
            "Approving the calendar, the destination list, and whether a delay inside the outer bound was still unreasonable."
        ),
    },
    "TCPA-12": {
        "provision": "47 CFR 64.1200(d)",
        "objective": (
            "Check activation timing and show that internal do-not-call requests stay in force across affiliated callers and survive migrations."
        ),
        "applicability": "Internal do-not-call history and platform migrations.",
        "required_data": [
            "internal_dnc_history (valid_from, valid_to, end_reason, end_approval_ref)",
            "affiliate_mapping (covered_caller_ids)",
            "suppressions covering the caller or a mapped affiliate",
            "migration_logs (count_out, count_in)",
        ],
        "deterministic_steps": [
            "Check the delay from request to activation against the date-specific limit.",
            "Review ended internal do-not-call entries. Send endings that cite an existing-customer reason for review.",
            "Flag endings with a missing or unapproved reason.",
            "Request affiliate mapping when an open or properly ended entry has none.",
            "Flag entries with no suppression for the caller or a covered affiliate. Flag migrations that received fewer records than they sent.",
        ],
        "reviewer_boundary": (
            "Approving end reasons and affiliate scope, and tracing sample requests through storage."
        ),
    },
    "TCPA-19": {
        "provision": "47 CFR 64.1200(a)(9)(iii)(G)-(H)",
        "objective": (
            "Confirm that an opt-out from an exempt notification stops later exempt messages immediately, including queued ones."
        ),
        "applicability": "Financial-institution exempt-message opt-outs. The 10-business-day revocation bound does not apply.",
        "required_data": [
            "opt_out_events (received_at, exemption, vendor_ids)",
            "communications.exemption_basis for later exempt messages",
            "notification_queue (scheduled_at, cancelled_at)",
            "vendor_acknowledgments",
            "completeness.communications_lookahead",
        ],
        "deterministic_steps": [
            "Flag an exempt message sent to the same caller and recipient after the opt-out.",
            "Flag a queued message scheduled after the opt-out and not cancelled before it was due.",
            "If later-message coverage is incomplete, or a listed vendor has no acknowledgement, mark the row as missing evidence.",
        ],
        "reviewer_boundary": (
            "Confirming which messages rely on the exemption. The 10-business-day revocation limit does not apply."
        ),
        "additional_info": (
            "TCPA-19 reviews opt-outs from financial-institution exempt messages. "
            "It checks whether a later exempt message or a still-queued alert went out after the opt-out.\n\n"
            "The queue is the bank's list of exempt alerts already scheduled to send later. "
            "A blank cancel time means that alert was still lined up after the opt-out.\n\n"
            "When the fields are filled, the check tests:\n"
            "- an exempt message to the same caller and recipient after the opt-out\n"
            "- a queued message scheduled after the opt-out and not cancelled before its send time\n"
            "- a listed vendor with no acknowledgement row\n"
            "- later-message coverage that is not marked complete"
        ),
    },
    "TCPA-14": {
        "provision": "47 CFR 64.1200(b)(1)-(2), (d)(4)",
        "objective": "Check that the displayed number and callback number belong to the caller at the time of contact.",
        "applicability": "Recorded messages and live-agent scripts with supplied number tokens and a message variant.",
        "required_data": [
            "communications.displayed_number_token, callback_number_token, message_variant_id",
            "callback_numbers (number_token, caller_id, valid_from, valid_to)",
            "message_variants.disclosure_review_status",
        ],
        "deterministic_steps": [
            "Confirm the displayed number, callback number, message variant, and contact time are present. If not, request the missing evidence.",
            "Flag a number that was not registered to the caller at the contact time.",
            "When both numbers match, send variants whose disclosure review is not approved for further review.",
        ],
        "reviewer_boundary": "Judging what the recipient actually heard, and calling the callback number back.",
    },
    "TCPA-15": {
        "provision": "47 CFR 64.1200(b)(3)",
        "objective": "Trace each IVR opt-out keypress to a suppression that starts on time and a call that ends on time.",
        "applicability": "Opt-out keypresses on prerecorded and artificial-voice campaigns.",
        "required_data": [
            "ivr_events (event_type, at, call_ended_at, caller_id, recipient_id)",
            "suppressions whose valid_from falls in the delay window",
            "campaigns.prerecorded and opt_out_review_status",
        ],
        "deterministic_steps": [
            "Flag an opt-out if no suppression starts within 60 seconds.",
            "Flag a call that does not end within 5 seconds.",
            "If both times pass and the campaign opt-out review is not approved, send the row for review.",
        ],
        "reviewer_boundary": (
            "Listening to the message and placing a test call. The 5-second and 60-second limits are settings for this engagement."
        ),
    },
    "TCPA-21": {
        "provision": "47 CFR 64.1200(a)(7)",
        "objective": "Recompute the abandonment rate from live answers only, by campaign and 30-day period.",
        "applicability": "Predictive telemarketing campaigns.",
        "required_data": [
            "campaigns (is_telemarketing, predictive_dialer)",
            "answer_events (answer_type, greeting_end_at, agent_connect_at, fallback_message_played)",
        ],
        "deterministic_steps": [
            "Flag a live answer with no agent connection within two seconds of the greeting.",
            "Flag a campaign period whose abandonment rate is above three percent. Exactly three percent is not an exception.",
            "Flag an abandoned call that has no fallback message.",
            "Request missing greeting or answer-type times. Note a rate within half a point of three percent for the reviewer.",
        ],
        "reviewer_boundary": "Validating live-answer classification and the campaign boundary. The near-threshold note is not an exception.",
        "additional_info": (
            "TCPA-21 reviews predictive telemarketing campaigns. "
            "It recomputes the abandonment rate from live answers only, by campaign and 30-day period.\n\n"
            "A call is abandoned when a person answers and no live agent connects within two seconds of the greeting. "
            "The 3% rule limits how often that can happen.\n\n"
            "When a call is abandoned, the rule still requires a fallback message: a short prerecorded identification and opt-out message. "
            "It has to say the call was for telemarketing, name the business, give a callback number, and offer a way to opt out.\n\n"
            "A campaign can stay at or under 3% and still be flagged if an abandoned call has no fallback message. "
            "In this practice file, CAMP-NCB-21-FALL abandoned 3 of 150 live answers, which is 2.00%. "
            "Those three calls have no fallback message, so the campaign is a potential exception.\n\n"
            "A blank greeting time or answer type is missing evidence. "
            "A rate within half a point of 3% is noted for the reviewer and is not itself an exception."
        ),
    },
    "TCPA-22": {
        "provision": "47 CFR 64.1200(a)(5)-(6)",
        "objective": "Find unanswered calls that ended too soon and overlapping dials to one business's lines.",
        "applicability": "Unanswered telemarketing calls and multiline business groups.",
        "required_data": [
            "dial_events (line_token, ring_started_at, disconnected_at, answered)",
            "business_line_groups (group_id, line_token)",
        ],
        "deterministic_steps": [
            "Flag an unanswered call that disconnected before fifteen seconds. Exactly fifteen seconds is not an exception.",
            "Flag overlapping dial attempts to lines in the same business group. Adjacent intervals that only touch at an endpoint do not overlap.",
            "Request missing ring start, disconnect, or answered evidence.",
        ],
        "reviewer_boundary": (
            "Reperforming identified failures. The pack records a 4-ring minimum, and this telemetry does not count rings."
        ),
    },
    "TCPA-16": {
        "provision": "47 CFR 64.1200(a)(3)",
        "objective": "Count each claimed residential exemption against its own approved limit and period.",
        "applicability": "Communications that name an exemption on the approved register.",
        "required_data": [
            "exemption_register (count_unit, max_count, period_days, requires_opt_out_mechanism, approval_ref)",
            "communications.exemption_basis and the counting-unit field",
            "campaigns.opt_out_review_status when the register requires an opt-out mechanism",
        ],
        "deterministic_steps": [
            "Flag a claimed residential exemption that is missing from the approved register or has no approval reference.",
            "Flag a rolling count above the register limit. A count equal to the limit is not an exception.",
            "When the count is within the limit, send required opt-out mechanisms whose campaign review is not approved for further review.",
        ],
        "reviewer_boundary": "Approving each register row and its conditions. Later opt-out contacts stay with TCPA-09.",
    },
    "TCPA-17": {
        "provision": "47 CFR 64.1200(a)(9)(iii)",
        "objective": "Apply the mechanical eligibility gates to a message that claims the financial-institution exemption.",
        "applicability": "Messages whose exemption_basis is financial_institution.",
        "required_data": [
            "event_records linked by event_id",
            "communications.number_source and charged_to_recipient",
            "communications.purpose_label and purpose_review_status",
        ],
        "deterministic_steps": [
            "Flag a claimed financial-institution exemption that fails a mechanical eligibility gate, such as no qualifying event, a late event, an unlisted event type or number source, a charge to the recipient, or an approved marketing or mixed purpose.",
            "When the other gates pass, send pending purpose labels for review.",
            "Request missing gate evidence. Clear messages that pass every mechanical gate; judgment on whether the exemption applies remains with the reviewer.",
        ],
        "reviewer_boundary": "Whether the exemption actually applies. Review number provenance using the requirements on the send date.",
        "additional_info": (
            "TCPA-17 reviews messages the bank already sent and marked as claiming the financial-institution exemption. "
            "It checks the recorded evidence for each of those messages.\n\n"
            "A blank required field, such as number source, event, charge flag, purpose label, or send time, is missing evidence. "
            "That is the presence part.\n\n"
            "When the fields are filled, the check also tests the values:\n"
            "- the linked event exists, belongs to the same account, and happened before the send\n"
            "- the event type is fraud alert, identity theft, data breach, or money transfer\n"
            "- the number source was permitted on the date of the message\n"
            "- the customer was not charged\n"
            "- the approved purpose is not marketing or mixed"
        ),
    },
    "TCPA-18": {
        "provision": "47 CFR 64.1200(a)(9)(iii)(F)",
        "objective": "Count financial-institution exempt messages per account and event inside a three-day window.",
        "applicability": "Messages whose exemption_basis is financial_institution and that carry an account and event.",
        "required_data": [
            "communications.account_token, event_id, event_started_at, occurred_at",
            "extract_window plus lookback or lookahead completeness when the window crosses the period",
        ],
        "deterministic_steps": [
            "Flag more than three exempt messages for the same account and event inside the three-day window. Exactly three is not an exception.",
            "Measure the window from the event start. A message exactly three days after the start is outside the window.",
            "Send reused or split events, and windows that cross the extract without complete lookback or lookahead, for review.",
        ],
        "reviewer_boundary": "Validating account and event linkage, and choosing event-start versus first-message measurement.",
    },
    "TCPA-20": {
        "provision": "47 CFR 64.1200(m); DA 20-423",
        "objective": "Read the latest Reassigned Numbers Database query before a consent-dependent contact.",
        "applicability": "Contacts whose required consent is express or written.",
        "required_data": [
            "rnd_queries (queried_at, input_date, response)",
            "consents covering the caller, recipient, channel, and purpose",
            "complaints with category wrong_party when that corroboration is available",
        ],
        "deterministic_steps": [
            "Read the latest reassigned-number query before each consent-dependent contact.",
            "Flag a query that answered yes.",
            "Send no-data responses, missing queries, missing consent dates, or input dates after the consent date for review.",
            "Clear a no response for that safe-harbor element, unless a linked wrong-party complaint requires review.",
        ],
        "reviewer_boundary": "The rest of the safe-harbor file. A query is not a universal pre-call mandate, and a no response is not a compliance opinion.",
    },
    "TCPA-05": {
        "provision": "47 CFR 64.1200(f)(9)",
        "objective": "Link each consent record to a form version that was effective when the permission started, and to a signature log when the consent is written.",
        "applicability": "Consent records that cite a form version.",
        "required_data": [
            "consents.form_version_id, level, and valid_from",
            "form_versions (effective_from, effective_to, disclosure_review_status)",
            "signature_logs (consent_id, signed_at) for written consent",
        ],
        "deterministic_steps": [
            "Link each consent to the form version cited on the record.",
            "Flag written consent with no signature log, a signature after the consent start, or a form that was not in force when the consent started.",
            "Treat a signature at the consent start time as timely.",
            "When the linkage itself is intact, send forms whose disclosure review is not approved for further review.",
        ],
        "reviewer_boundary": "Meaning, conspicuousness, and authenticity. Clause location is not a legal conclusion.",
    },
    "TCPA-06": {
        "provision": "47 CFR 64.1200(f)(9)",
        "objective": "Trace lead-sourced consents to a capture artifact and seller, and reconcile each vendor batch count to the bank file.",
        "applicability": "Consents whose source_type is lead, and every supplied lead batch.",
        "required_data": [
            "consents.source_type and lead_batch_id",
            "lead_batches (received_at, claimed_count)",
            "consent_chain (seller_id, captured_at, artifact_ref)",
            "affiliate_mapping when the seller is not the caller",
        ],
        "deterministic_steps": [
            "Trace each lead-sourced consent to a capture artifact and seller.",
            "Flag a lead consent with no artifact, a capture after the batch was received, or a vendor count that does not match the bank file.",
            "Treat a capture at the same time as batch receipt as timely.",
            "Send sellers who are not the caller and not on the affiliate map for review.",
        ],
        "reviewer_boundary": "Permission review under the operative rule. Do not apply the vacated one-to-one amendment.",
    },
    "TCPA-23": {
        "provision": "47 USC 227(b)(1)(C); 47 CFR 64.1200(a)(4)",
        "objective": "Test fax advertisements for an approved permission and for a later fax opt-out.",
        "applicability": "Communications whose channel is fax and whose advertisement flag is true.",
        "required_data": [
            "communications.channel, is_advertisement, notice_review_status, and fax_scope",
            "consents whose channels include fax",
            "suppressions whose channels include fax",
        ],
        "deterministic_steps": [
            "Flag a fax advertisement sent without approved permission, or sent during a fax opt-out.",
            "When no harder exception is present, send pending permission or unapproved notice review for further review.",
            "Treat non-advertising fax, or fax marked out of scope, as not applicable. Request evidence when the advertisement flag is blank.",
        ],
        "reviewer_boundary": "Whether fax advertising is in the engagement, and what the notice image actually says.",
    },
    "TCPA-25": {
        "provision": "47 CFR 64.1200(d)(3)",
        "objective": "Check that each vendor is on the inventory and that suppression acknowledgements arrived by the time the suppression took effect.",
        "applicability": "Vendors named on communications, the vendor inventory, or suppression propagation.",
        "required_data": [
            "vendor_inventory (vendor_id, in_scope)",
            "communications.vendor_id",
            "suppression_propagation (suppression_id, vendor_id, acknowledged_at)",
            "suppressions.valid_from for each propagated suppression",
        ],
        "deterministic_steps": [
            "Flag a vendor on a communication who is missing from the inventory.",
            "Flag a vendor that acknowledged a suppression after it took effect. An acknowledgement at the effective time is on time.",
            "Send an in-scope vendor with no communications for review. Request a missing in-scope flag or duplicate inventory rows.",
        ],
        "reviewer_boundary": "Challenging vendor report exclusions and reperforming the control. A missing acknowledgement row is left for the auditor to follow up.",
        "additional_info": (
            "TCPA-25 reviews vendors that place calls or send messages for the bank. "
            "Each result is one vendor.\n\n"
            "The check asks three things: whether the vendor is on the inventory, "
            "whether an in-scope vendor appears in the communication export, and "
            "whether each suppression acknowledgement arrived by the time the suppression took effect.\n\n"
            "Suppression propagation is the record that a vendor received a do-not-contact suppression. "
            "The acknowledgement time is compared with valid from, the approved time contact should already have stopped. "
            "An acknowledgement at that exact time is on time. One second later is late. "
            "This check has no extra grace period.\n\n"
            "TCPA-08 measures the applicable processing window from when the bank received the opt-out "
            "until each required system was updated. TCPA-25 starts once the suppression is already supposed to be in force.\n\n"
            "In this practice file, SUP-25-0001 takes effect at 2026-10-01T00:00:00Z. "
            "Four vendors acknowledged at that instant. VEND-NCB-LATE acknowledged one second later, "
            "at 2026-10-01T00:00:01Z, so that vendor is a potential exception.\n\n"
            "This comparison flags an acknowledgement that arrived after the effective time. "
            "A missing acknowledgement row is left for the auditor to follow up. "
            "Vendor report exclusions stay with the auditor."
        ),
    },
    "TCPA-26": {
        "provision": "Audit methodology",
        "objective": "Use a linked complaint to challenge a communication that every mapped test cleared.",
        "applicability": "Complaints that name a communication in the supplied population.",
        "required_data": [
            "complaints (category, communication_id)",
            "the category_to_tests map on the pack",
            "results of the mapped tests from the same run",
        ],
        "deterministic_steps": [
            "Request a communication link for any complaint that has none.",
            "If a mapped test already flagged the communication, treat the complaint as corroborated.",
            "If every mapped test cleared the communication, send the complaint for review as a possible miss. Keep unrun mapped tests in review.",
        ],
        "reviewer_boundary": "Root cause, changes to the category map, and remediation retesting.",
    },
    "TCPA-27": {
        "provision": "47 CFR 64.1200(d)(6)",
        "objective": "Confirm each artifact still matches its recorded hash and was kept for the required retention period.",
        "applicability": "Rows on the artifact index, plus evidence references cited by other results in the same run.",
        "required_data": [
            "artifact_index (evidence_ref, record_type, recorded_sha256, observed_sha256, created_at, deleted_at)",
            "retention_schedule (record_type, min_retention_days)",
        ],
        "deterministic_steps": [
            "Flag an artifact whose recorded hash and observed hash differ.",
            "Flag an artifact deleted before its retention period ended. Deletion on the deadline date is on time.",
            "Request a missing hash, or index evidence for a cited artifact that is missing from the index. Send a record type with no retention schedule for review.",
        ],
        "reviewer_boundary": "Access-control testing and which retention obligation applies. This check compares the two supplied hashes and does not open the file.",
        "additional_info": (
            "TCPA-27 reviews the evidence files cited in the audit. Each result is one artifact.\n\n"
            "A hash is a fingerprint of a file's contents. The recorded hash is the fingerprint saved when the artifact was first indexed. "
            "The observed hash is the fingerprint of the file as it exists now. "
            "If the two hashes match, the contents are unchanged. If they differ, the file changed after it was recorded.\n\n"
            "This check compares those two supplied hashes. It does not open the file itself.\n\n"
            "In this practice file, NCB-27-1121 has a recorded hash starting 1412b6c5 and an observed hash starting 0657a420. "
            "Those fingerprints differ, so the artifact is a potential exception.\n\n"
            "A blank recorded or observed hash is missing evidence. The check cannot treat a missing hash as a match.\n\n"
            "The same check also flags an artifact deleted before its retention period ended. "
            "In this practice file, consent, recording, suppression, and complaint records must be kept 365 days. "
            "Deletion on the deadline date is on time."
        ),
    },
    "TCPA-01": {
        "provision": "47 USC 227; 47 CFR 64.1200(a), (c), (e), (f)",
        "objective": "Identify which communications and business activities are subject to TCPA testing.",
        "applicability": "All business units, vendors, channels, purposes, and technologies under review in the engagement.",
        "required_data": [
            "campaign inventory",
            "applicable compliance or legal guidance",
        ],
        "deterministic_steps": [
            "Identify the business units, vendors and communication channels under review.",
            "Classify communications by purpose and technology.",
            "Confirm applicable audit procedures and document any exclusions.",
        ],
        "reviewer_boundary": "The auditor confirms the engagement scope during Audit Planning. Supporting documentation, including legal opinions and compliance guidance, is optional. Unresolved applicability decisions remain flagged for review.",
    },
    "TCPA-24": {
        "provision": "47 CFR 64.1200(c)(2)(i), (d)(1)-(2)",
        "objective": "Show which in-scope roles have no training record, and which training was completed after the person started the role.",
        "applicability": "Bank and vendor staff who operate in-scope campaigns.",
        "required_data": [
            "role inventory with the person and the role start date",
            "training roster with the completion date",
            "the policy mapped to the approved requirements",
        ],
        "deterministic_steps": [
            "Compare the role inventory with the training roster. A role with no matching completion is a gap for the reviewer.",
            "Flag training completed after the role start. Attendance after the period under review does not cover that period.",
            "Walk through the policy against the approved requirements and interview the process owner.",
            "Treat a completion log as attendance. It does not show understanding or operating effectiveness.",
        ],
        "reviewer_boundary": "Design and operating effectiveness. This procedure has no executor and issues no disposition.",
    },
    "TCPA-28": {
        "provision": "47 USC 227; separate state and federal regimes",
        "objective": "Keep the engagement from applying this pack outside its dates or to a jurisdiction with no approved overlay.",
        "applicability": "The engagement period and every population segment's jurisdiction.",
        "required_data": [
            "the engagement start and end dates",
            "a jurisdiction for each population segment",
            "counsel's decision for each gap",
        ],
        "deterministic_steps": [
            "Check each selected procedure against its rule periods and document unresolved historical requirements.",
            "List each segment's jurisdiction. State law, the FTC TSR, FDCPA, Regulation F, and international rules have no overlay in this pack.",
            "Record counsel's decision for each gap. Do not apply a federal screen as if it were the state rule.",
            "Approve the replacement pack and its boundary tests before running changed requirements.",
        ],
        "reviewer_boundary": "Which regime applies. This procedure has no executor and issues no disposition.",
    },
    "TCPA-29": {
        "provision": "Audit methodology",
        "objective": "Keep the workpaper in draft until every potential exception and review-required result has a reviewer decision and the counts reconcile.",
        "applicability": "Every POTENTIAL_EXCEPTION and REVIEW_REQUIRED result, and the finding register.",
        "required_data": [
            "the analytical results",
            "a reviewer decision and evidence reference for each open result",
            "management response, owner, and target date after the facts are validated",
        ],
        "deterministic_steps": [
            "Tie every potential exception and review-required result to a reviewer decision. A missing decision keeps the export in draft.",
            "Reconcile finding counts to the result population. Exception counts are not damages and are not a legal-violation rate.",
            "Record impact, root cause, owner, and target date only after the facts and applicability are validated.",
            "Obtain independent review and a management response, then schedule remediation testing.",
        ],
        "reviewer_boundary": "The audit conclusion. An analytical result remains an evidence lead. This procedure issues no disposition.",
    },
}

for _test_id, _guidance in PROCEDURE_GUIDANCE.items():
    _guidance["method"] = AUDITOR_METHODS.get(_test_id, "Analytics")


def auditor_method(test_id: str) -> str:
    """Return the auditor-facing method label for a procedure."""
    return PROCEDURE_GUIDANCE[test_id]["method"]


def _manual(unit):
    return {
        "runner": "manual",
        "unit": unit,
        "population_table": "communications",
        "primary_fields": [],
        "supporting_table": None,
    }


PROCEDURE_SPECS = {
    "TCPA-02": {
        "unit": "partition",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("source_system", "Source system (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("occurred_at", "Occurred at ISO-8601 UTC/offset (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "control_totals",
        "supporting_label": "Partition control totals CSV",
        "supporting_fields": [
            ("id", "Control ID (required)", True),
            ("source_system", "Source system (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("day", "Day YYYY-MM-DD (required)", True),
            ("channel", "Channel (required)", True),
            ("expected_count", "Expected count (required)", True),
            ("evidence_ref", "Control evidence reference (optional)", False),
        ],
    },
    "TCPA-04": {
        "unit": "communication",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 UTC/offset (required)", True),
            ("required_consent", "Required consent: express/written (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
            ("TCPA-04_decision", "TCPA-04 applicability decision (optional)", False),
            ("TCPA-04_evidence_ref", "TCPA-04 applicability ref (optional)", False),
        ],
        "supporting_table": "consents",
        "supporting_label": "Consent history CSV",
        "supporting_fields": [
            ("id", "Consent ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channels", "Channels semicolon-separated (required)", True),
            ("purposes", "Purposes semicolon-separated (required)", True),
            ("valid_from", "Valid from ISO-8601 (required)", True),
            ("valid_to", "Valid to ISO-8601 (optional)", False),
            ("level", "Consent level: express/written (required)", True),
            ("review_status", "Review status: approved/pending/rejected (required)", True),
            ("evidence_ref", "Consent evidence reference (optional)", False),
        ],
    },
    "TCPA-09": {
        "unit": "communication",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 UTC/offset (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
            ("TCPA-09_decision", "TCPA-09 applicability decision (optional)", False),
            ("TCPA-09_evidence_ref", "TCPA-09 applicability ref (optional)", False),
        ],
        "supporting_table": "suppressions",
        "supporting_label": "Suppression history CSV",
        "supporting_fields": [
            ("id", "Suppression ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channels", "Channels semicolon-separated (required)", True),
            ("purposes", "Purposes semicolon-separated (required)", True),
            ("valid_from", "Valid from ISO-8601 (required)", True),
            ("valid_to", "Valid to ISO-8601 (optional)", False),
            ("evidence_ref", "Suppression evidence reference (optional)", False),
        ],
    },
    "TCPA-10": {
        "unit": "communication",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 UTC/offset (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
            ("TCPA-10_decision", "TCPA-10 applicability decision (optional)", False),
            ("TCPA-10_evidence_ref", "TCPA-10 applicability ref (optional)", False),
        ],
        "supporting_table": "dnc_checks",
        "supporting_label": "Historical DNC checks CSV",
        "supporting_fields": [
            ("id", "DNC check ID (required)", True),
            ("contact_id", "Contact ID (required)", True),
            ("snapshot_at", "Snapshot at ISO-8601 (required)", True),
            ("checked_at", "Checked at ISO-8601 (required)", True),
            ("is_listed", "Is listed: true/false (required)", True),
            ("exception_status", "Exception status: none/approved/pending (required)", True),
            ("exception_evidence_ref", "Exception evidence ref (optional)", False),
            ("evidence_ref", "DNC evidence reference (optional)", False),
        ],
    },
    "TCPA-11": {
        "unit": "communication",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 UTC/offset (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
            ("TCPA-11_decision", "TCPA-11 applicability decision (optional)", False),
            ("TCPA-11_evidence_ref", "TCPA-11 applicability ref (optional)", False),
        ],
        "supporting_table": "dnc_checks",
        "supporting_label": "Historical DNC checks CSV",
        "supporting_fields": [
            ("id", "DNC check ID (required)", True),
            ("contact_id", "Contact ID (required)", True),
            ("snapshot_at", "Snapshot at ISO-8601 (required)", True),
            ("checked_at", "Checked at ISO-8601 (required)", True),
            ("evidence_ref", "DNC evidence reference (optional)", False),
        ],
    },
    "TCPA-13": {
        "unit": "communication",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 UTC/offset (required)", True),
            ("recipient_timezone", "Recipient IANA timezone (required)", True),
            ("timezone_evidence_ref", "Timezone evidence reference (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
            ("TCPA-13_decision", "TCPA-13 applicability decision (optional)", False),
            ("TCPA-13_evidence_ref", "TCPA-13 applicability ref (optional)", False),
        ],
        "supporting_table": None,
        "supporting_label": None,
        "supporting_fields": [],
    },
    "TCPA-03": {
        "runner": "tables",
        "unit": "classification",
        "population_table": "communications",
        "primary_label": "Upload communications CSV (required)",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Recorded purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 (required)", True),
            ("technology", "Technology: live, prerecorded, or artificial_voice (required)", True),
            ("campaign_id", "Campaign ID (optional)", False),
            ("purpose_label", "Reviewed purpose label (optional)", False),
            ("purpose_review_status", "Purpose review status (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "campaigns",
        "supporting_label": "Campaigns CSV",
        "supporting_fields": [
            ("id", "Campaign ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("is_telemarketing", "Telemarketing true/false (required)", True),
            ("predictive_dialer", "Predictive dialer true/false (required)", True),
            ("prerecorded", "Prerecorded true/false (required)", True),
            ("registered_purpose", "Registered purpose (optional)", False),
            ("registered_technology", "Registered technology (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
    },
    "TCPA-07": {
        "unit": "inbound_message",
        "population_table": "inbound_messages",
        "primary_label": "Upload inbound messages CSV (required)",
        "primary_fields": [
            ("id", "Message ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("received_at", "Received at ISO-8601 (required)", True),
            ("evidence_ref", "Message evidence reference (optional)", False),
            ("revocation_label", "Reviewed label (optional; filled in Step 1)", False),
            ("revocation_review_status", "Review status (optional; filled in Step 1)", False),
            ("revocation_evidence_ref", "Review evidence reference (optional)", False),
            ("revocation_scope", "Purpose scope, or blank (optional)", False),
            ("requested_channels", "Requested channels, semicolon-separated (optional)", False),
            ("method_review", "Auditor assessment of the revocation method", False),
            ("method_evidence_ref", "Reference for method and disclosure review", False),
            ("original_purpose", "Original purpose · marketing or informational", False),
            ("information_category", "Informational message category", False),
        ],
        "supporting_table": "revocations",
        "supporting_label": "Revocation cases CSV",
        "supporting_fields": [
            ("id", "Case ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("received_at", "Received at ISO-8601 (required)", True),
            ("inbound_message_id", "Inbound message ID (optional)", False),
            ("channels", "Channels semicolon-separated (optional)", False),
            ("purposes", "Purposes semicolon-separated (optional)", False),
            ("is_fi_exempt", "FI exempt true/false (optional)", False),
            ("evidence_ref", "Case evidence reference (optional)", False),
        ],
    },
    "TCPA-08": {
        "unit": "revocation_request",
        "population_table": "revocations",
        "primary_label": "Upload revocations CSV (required)",
        "primary_fields": [
            ("id", "Revocation ID (required)", True),
            ("request_type", "Request type · internal_dnc for internal do-not-call", False),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("received_at", "Received at ISO-8601 (required)", True),
            ("inbound_message_id", "Inbound message ID (optional)", False),
            ("channels", "Channels semicolon-separated (optional)", False),
            ("purposes", "Purposes semicolon-separated (optional)", False),
            ("is_fi_exempt", "FI exempt true/false (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "suppression_updates",
        "supporting_label": "Suppression updates CSV",
        "supporting_fields": [
            ("id", "Update ID (required)", True),
            ("revocation_id", "Revocation ID (required)", True),
            ("system", "Destination system (required)", True),
            ("applied_at", "Applied at ISO-8601 (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "destination_systems",
                "label": "Destination systems CSV",
                "fields": [
                    ("id", "System row ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("system", "System name (required)", True),
                    ("required", "Required true/false (required)", True),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
            {
                "table": "calendar",
                "label": "Business calendar CSV",
                "fields": [
                    ("id", "Calendar row ID (required)", True),
                    ("date", "Date YYYY-MM-DD (required)", True),
                    ("is_business_day", "Business day true/false (required)", True),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
        ],
    },
    "TCPA-12": {
        "unit": "revocation_request",
        "population_table": "internal_dnc_history",
        "primary_label": "Upload internal DNC history CSV (required)",
        "primary_fields": [
            ("id", "Record ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("requested_at", "Requested at ISO-8601 (required)", True),
            ("valid_from", "Valid from ISO-8601 (required)", True),
            ("valid_to", "Valid to ISO-8601 (optional)", False),
            ("end_reason", "End reason (optional)", False),
            ("end_approval_ref", "End approval reference (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "affiliate_mapping",
        "supporting_label": "Affiliate mapping CSV",
        "supporting_fields": [
            ("id", "Mapping ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("covered_caller_ids", "Covered caller IDs semicolon-separated (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "suppressions",
                "label": "Suppressions CSV",
                "fields": [
                    ("id", "Suppression ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("recipient_id", "Recipient ID (required)", True),
                    ("channels", "Channels semicolon-separated (required)", True),
                    ("purposes", "Purposes semicolon-separated (required)", True),
                    ("valid_from", "Valid from ISO-8601 (required)", True),
                    ("valid_to", "Valid to ISO-8601 (optional)", False),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
            {
                "table": "migration_logs",
                "label": "Migration logs CSV",
                "fields": [
                    ("id", "Migration ID (required)", True),
                    ("system_from", "Source system (required)", True),
                    ("system_to", "Destination system (required)", True),
                    ("migrated_at", "Migrated at ISO-8601 (required)", True),
                    ("count_out", "Count out (required)", True),
                    ("count_in", "Count in (required)", True),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
        ],
    },
    "TCPA-19": {
        "unit": "revocation_request",
        "population_table": "opt_out_events",
        "lookahead": True,
        "primary_label": "Upload opt-out events CSV (required)",
        "primary_fields": [
            ("id", "Opt-out ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("received_at", "Received at ISO-8601 (required)", True),
            ("exemption", "Exemption basis (required)", True),
            ("vendor_ids", "Vendor IDs semicolon-separated (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "vendor_acknowledgments",
        "supporting_label": "Vendor acknowledgements CSV",
        "supporting_fields": [
            ("id", "Acknowledgement ID (required)", True),
            ("opt_out_id", "Opt-out ID (required)", True),
            ("vendor_id", "Vendor ID (required)", True),
            ("acknowledged_at", "Acknowledged at ISO-8601 (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "communications",
                "label": "Later communications CSV",
                "fields": [
                    ("id", "Contact ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("recipient_id", "Recipient ID (required)", True),
                    ("channel", "Channel (required)", True),
                    ("purpose", "Purpose (required)", True),
                    ("occurred_at", "Occurred at ISO-8601 (required)", True),
                    ("exemption_basis", "Exemption basis (optional)", False),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
            {
                "table": "notification_queue",
                "label": "Notification queue CSV",
                "fields": [
                    ("id", "Queue ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("recipient_id", "Recipient ID (required)", True),
                    ("scheduled_at", "Scheduled at ISO-8601 (required)", True),
                    ("cancelled_at", "Cancelled at ISO-8601 (optional)", False),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
        ],
    },
    "TCPA-14": {
        "runner": "tables",
        "unit": "caller_identity",
        "population_table": "communications",
        "primary_label": "Upload communications CSV (required)",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 (required)", True),
            ("displayed_number_token", "Displayed number token (required)", True),
            ("callback_number_token", "Callback number token (required)", True),
            ("message_variant_id", "Message variant ID (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "callback_numbers",
        "supporting_label": "Callback numbers CSV",
        "supporting_fields": [
            ("id", "Number ID (required)", True),
            ("number_token", "Number token (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("valid_from", "Valid from ISO-8601 (required)", True),
            ("valid_to", "Valid to ISO-8601, exclusive (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "message_variants",
                "label": "Message variants CSV",
                "fields": [
                    ("id", "Variant ID (required)", True),
                    ("disclosure_review_status", "Disclosure review status (required)", True),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            }
        ],
    },
    "TCPA-15": {
        "unit": "revocation_request",
        "population_table": "ivr_events",
        "primary_label": "Upload IVR events CSV (required)",
        "primary_fields": [
            ("id", "Event ID (required)", True),
            ("communication_id", "Communication ID (optional)", False),
            ("campaign_id", "Campaign ID (required)", True),
            ("event_type", "Event type (required)", True),
            ("at", "Keypress at ISO-8601 (required)", True),
            ("call_ended_at", "Call ended at ISO-8601 (optional)", False),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "campaigns",
        "supporting_label": "Campaigns CSV",
        "supporting_fields": [
            ("id", "Campaign ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("is_telemarketing", "Telemarketing true/false (required)", True),
            ("predictive_dialer", "Predictive dialer true/false (required)", True),
            ("prerecorded", "Prerecorded true/false (required)", True),
            ("opt_out_review_status", "Opt-out review status (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "suppressions",
                "label": "Suppressions CSV",
                "fields": [
                    ("id", "Suppression ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("recipient_id", "Recipient ID (required)", True),
                    ("channels", "Channels semicolon-separated (required)", True),
                    ("purposes", "Purposes semicolon-separated (required)", True),
                    ("valid_from", "Valid from ISO-8601 (required)", True),
                    ("valid_to", "Valid to ISO-8601 (optional)", False),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            }
        ],
    },
    "TCPA-21": {
        "unit": "campaign_period",
        "population_table": "answer_events",
        "primary_label": "Upload answer events CSV (required)",
        "primary_fields": [
            ("id", "Answer ID (required)", True),
            ("communication_id", "Communication ID (optional)", False),
            ("campaign_id", "Campaign ID (required)", True),
            ("answer_type", "Answer type live/machine (required)", True),
            ("greeting_end_at", "Greeting end ISO-8601 (optional)", False),
            ("agent_connect_at", "Agent connect ISO-8601 (optional)", False),
            ("fallback_message_played", "Fallback message played true/false (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "campaigns",
        "supporting_label": "Campaigns CSV",
        "supporting_fields": [
            ("id", "Campaign ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("is_telemarketing", "Telemarketing true/false (required)", True),
            ("predictive_dialer", "Predictive dialer true/false (required)", True),
            ("prerecorded", "Prerecorded true/false (required)", True),
            ("opt_out_review_status", "Opt-out review status (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
    },
    "TCPA-22": {
        "unit": "dial_attempt",
        "population_table": "dial_events",
        "primary_label": "Upload dial events CSV (required)",
        "primary_fields": [
            ("id", "Dial ID (required)", True),
            ("communication_id", "Communication ID (optional)", False),
            ("line_token", "Line token (required)", True),
            ("ring_started_at", "Ring started ISO-8601 (optional)", False),
            ("disconnected_at", "Disconnected ISO-8601 (optional)", False),
            ("answered", "Answered true/false (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "business_line_groups",
        "supporting_label": "Business line groups CSV",
        "supporting_fields": [
            ("id", "Group row ID (required)", True),
            ("group_id", "Business group ID (required)", True),
            ("line_token", "Line token (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
    },
    "TCPA-16": {
        "runner": "tables",
        "unit": "event_account",
        "population_table": "communications",
        "primary_label": "Upload communications CSV (required)",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 (required)", True),
            ("exemption_basis", "Exemption code or register ID (required)", True),
            ("account_token", "Account token (optional)", False),
            ("event_id", "Event ID (optional)", False),
            ("campaign_id", "Campaign ID (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "exemption_register",
        "supporting_label": "Exemption register CSV",
        "supporting_fields": [
            ("id", "Register ID (required)", True),
            ("exemption_code", "Exemption code (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("count_unit", "Count unit: recipient_id, account_token, or event_id (required)", True),
            ("max_count", "Maximum count (required)", True),
            ("period_days", "Period days (required)", True),
            ("requires_opt_out_mechanism", "Requires opt-out true/false (required)", True),
            ("source_id", "Source ID (optional)", False),
            ("approval_ref", "Approval reference (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "campaigns",
                "label": "Campaigns CSV",
                "fields": [
                    ("id", "Campaign ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("is_telemarketing", "Telemarketing true/false (required)", True),
                    ("predictive_dialer", "Predictive dialer true/false (required)", True),
                    ("prerecorded", "Prerecorded true/false (required)", True),
                    ("opt_out_review_status", "Opt-out review status (optional)", False),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            }
        ],
    },
    "TCPA-17": {
        "runner": "tables",
        "unit": "fi_eligibility",
        "population_table": "communications",
        "primary_label": "Upload communications CSV (required)",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 (required)", True),
            ("exemption_basis", "Exemption basis (required)", True),
            ("account_token", "Account token (required)", True),
            ("event_id", "Event ID (required)", True),
            ("number_source", "Number source (required)", True),
            ("number_source_ref", "Reference for number provenance", False),
            ("charged_to_recipient", "Charged to recipient true/false (required)", True),
            ("purpose_label", "Reviewed purpose label (required)", True),
            ("purpose_review_status", "Purpose review status (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "event_records",
        "supporting_label": "Qualifying events CSV",
        "supporting_fields": [
            ("id", "Event ID (required)", True),
            ("account_token", "Account token (required)", True),
            ("event_type", "Event type (required)", True),
            ("occurred_at", "Event time ISO-8601 (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
    },
    "TCPA-18": {
        "runner": "tables",
        "unit": "event_account",
        "population_table": "communications",
        "primary_label": "Upload communications CSV (required)",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 (required)", True),
            ("exemption_basis", "Exemption basis (required)", True),
            ("account_token", "Account token (required)", True),
            ("event_id", "Event ID (required)", True),
            ("event_started_at", "Event started ISO-8601 (required)", True),
            ("event_type", "Event type (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": None,
    },
    "TCPA-20": {
        "runner": "tables",
        "unit": "rnd_query",
        "population_table": "communications",
        "primary_label": "Upload communications CSV (required)",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 (required)", True),
            ("required_consent", "Required consent express/written (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "rnd_queries",
        "supporting_label": "RND queries CSV",
        "supporting_fields": [
            ("id", "Query ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("queried_at", "Queried at ISO-8601 (required)", True),
            ("input_date", "Input date YYYY-MM-DD (required)", True),
            ("response", "Response yes/no/no_data (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "consents",
                "label": "Consents CSV",
                "fields": [
                    ("id", "Consent ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("recipient_id", "Recipient ID (required)", True),
                    ("channels", "Channels semicolon-separated (required)", True),
                    ("purposes", "Purposes semicolon-separated (required)", True),
                    ("valid_from", "Valid from ISO-8601 (required)", True),
                    ("valid_to", "Valid to ISO-8601 (optional)", False),
                    ("level", "Level express/written (required)", True),
                    ("review_status", "Review status (required)", True),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
            {
                "table": "complaints",
                "label": "Complaints CSV",
                "fields": [
                    ("id", "Complaint ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("recipient_id", "Recipient ID (required)", True),
                    ("received_at", "Received at ISO-8601 (required)", True),
                    ("category", "Category (required)", True),
                    ("communication_id", "Communication ID (required)", True),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
        ],
    },
    "TCPA-05": {
        "runner": "tables",
        "unit": "artifact",
        "population_table": "consents",
        "primary_label": "Upload consents CSV (required)",
        "primary_fields": [
            ("id", "Consent ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channels", "Channels semicolon-separated (required)", True),
            ("purposes", "Purposes semicolon-separated (required)", True),
            ("valid_from", "Valid from ISO-8601 (required)", True),
            ("valid_to", "Valid to ISO-8601 (optional)", False),
            ("level", "Level express/written (required)", True),
            ("review_status", "Review status (required)", True),
            ("form_version_id", "Form version ID (required)", True),
            ("signature_log_id", "Signature log ID (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "form_versions",
        "supporting_label": "Form versions CSV",
        "supporting_fields": [
            ("id", "Form version ID (required)", True),
            ("effective_from", "Effective from YYYY-MM-DD (required)", True),
            ("effective_to", "Effective to YYYY-MM-DD, exclusive (optional)", False),
            ("disclosure_review_status", "Disclosure review status (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "signature_logs",
                "label": "Signature logs CSV",
                "fields": [
                    ("id", "Signature log ID (required)", True),
                    ("consent_id", "Consent ID (required)", True),
                    ("signed_at", "Signed at ISO-8601 (required)", True),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            }
        ],
    },
    "TCPA-06": {
        "runner": "tables",
        "unit": "artifact",
        "population_table": "consents",
        "primary_label": "Upload consents CSV (required)",
        "primary_fields": [
            ("id", "Consent ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channels", "Channels semicolon-separated (required)", True),
            ("purposes", "Purposes semicolon-separated (required)", True),
            ("valid_from", "Valid from ISO-8601 (required)", True),
            ("valid_to", "Valid to ISO-8601 (optional)", False),
            ("level", "Level express/written (required)", True),
            ("review_status", "Review status (required)", True),
            ("source_type", "Source type, lead for a purchased lead (required)", True),
            ("lead_batch_id", "Lead batch ID (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "lead_batches",
        "supporting_label": "Lead batches CSV",
        "supporting_fields": [
            ("id", "Batch ID (required)", True),
            ("vendor_id", "Vendor ID (required)", True),
            ("received_at", "Received at ISO-8601 (required)", True),
            ("claimed_count", "Claimed count (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "consent_chain",
                "label": "Consent chain CSV",
                "fields": [
                    ("id", "Chain ID (required)", True),
                    ("consent_id", "Consent ID (required)", True),
                    ("seller_id", "Seller ID (required)", True),
                    ("captured_at", "Captured at ISO-8601 (required)", True),
                    ("artifact_ref", "Capture artifact reference (required)", True),
                ],
            },
            {
                "table": "affiliate_mapping",
                "label": "Affiliate mapping CSV",
                "fields": [
                    ("id", "Mapping ID (required)", True),
                    ("caller_id", "Caller or seller ID (required)", True),
                    ("covered_caller_ids", "Covered caller IDs, semicolon-separated (optional)", False),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
        ],
    },
    "TCPA-23": {
        "runner": "tables",
        "unit": "fax_communication",
        "population_table": "communications",
        "primary_label": "Upload communications CSV (required)",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel, fax for this procedure (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 (required)", True),
            ("is_advertisement", "Advertisement true/false (required)", True),
            ("notice_review_status", "Notice review status (optional)", False),
            ("fax_scope", "Fax scope yes/no (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "consents",
        "supporting_label": "Fax permissions CSV",
        "supporting_fields": [
            ("id", "Consent ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channels", "Channels, include fax (required)", True),
            ("purposes", "Purposes semicolon-separated (required)", True),
            ("valid_from", "Valid from ISO-8601 (required)", True),
            ("valid_to", "Valid to ISO-8601 (optional)", False),
            ("level", "Level express/written (required)", True),
            ("review_status", "Review status (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "suppressions",
                "label": "Fax opt-outs CSV",
                "fields": [
                    ("id", "Suppression ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("recipient_id", "Recipient ID (required)", True),
                    ("channels", "Channels, include fax (required)", True),
                    ("purposes", "Purposes semicolon-separated (required)", True),
                    ("valid_from", "Valid from ISO-8601 (required)", True),
                    ("valid_to", "Valid to ISO-8601 (optional)", False),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            }
        ],
    },
    "TCPA-25": {
        "runner": "tables",
        "unit": "vendor",
        "population_table": "communications",
        "primary_label": "Upload communications CSV (required)",
        "primary_fields": [
            ("id", "Contact ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("channel", "Channel (required)", True),
            ("purpose", "Purpose (required)", True),
            ("occurred_at", "Occurred at ISO-8601 (required)", True),
            ("vendor_id", "Vendor ID (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": "vendor_inventory",
        "supporting_label": "Vendor inventory CSV",
        "supporting_fields": [
            ("id", "Inventory row ID (required)", True),
            ("vendor_id", "Vendor ID (required)", True),
            ("in_scope", "In scope true/false (required)", True),
            ("contract_ref", "Contract reference (optional)", False),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "extra_files": [
            {
                "table": "suppressions",
                "label": "Suppressions CSV",
                "fields": [
                    ("id", "Suppression ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("recipient_id", "Recipient ID (required)", True),
                    ("channels", "Channels semicolon-separated (required)", True),
                    ("purposes", "Purposes semicolon-separated (required)", True),
                    ("valid_from", "Valid from ISO-8601 (required)", True),
                    ("valid_to", "Valid to ISO-8601 (optional)", False),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
            {
                "table": "suppression_propagation",
                "label": "Suppression propagation CSV",
                "fields": [
                    ("id", "Propagation ID (required)", True),
                    ("suppression_id", "Suppression ID (required)", True),
                    ("vendor_id", "Vendor ID (required)", True),
                    ("acknowledged_at", "Acknowledged at ISO-8601 (required)", True),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            },
        ],
    },
    "TCPA-26": {
        "runner": "tables",
        "unit": "complaint",
        "population_table": "complaints",
        "primary_label": "Upload complaints CSV (required)",
        "primary_fields": [
            ("id", "Complaint ID (required)", True),
            ("caller_id", "Caller ID (required)", True),
            ("recipient_id", "Recipient ID (required)", True),
            ("received_at", "Received at ISO-8601 (required)", True),
            ("category", "Category (required)", True),
            ("communication_id", "Communication ID (required)", True),
            ("evidence_ref", "Evidence reference (optional)", False),
        ],
        "supporting_table": None,
        "extra_files": [
            {
                "table": "communications",
                "label": "Communications CSV",
                "fields": [
                    ("id", "Contact ID (required)", True),
                    ("caller_id", "Caller ID (required)", True),
                    ("recipient_id", "Recipient ID (required)", True),
                    ("channel", "Channel (required)", True),
                    ("purpose", "Purpose (required)", True),
                    ("occurred_at", "Occurred at ISO-8601 (required)", True),
                    ("evidence_ref", "Evidence reference (optional)", False),
                ],
            }
        ],
    },
    "TCPA-27": {
        "runner": "tables",
        "unit": "artifact",
        "population_table": "artifact_index",
        "primary_label": "Upload artifact index CSV (required)",
        "primary_fields": [
            ("id", "Artifact ID (required)", True),
            ("evidence_ref", "Evidence reference (required)", True),
            ("record_type", "Record type (required)", True),
            ("recorded_sha256", "Recorded SHA-256 (required)", True),
            ("observed_sha256", "Observed SHA-256 (required)", True),
            ("created_at", "Created on YYYY-MM-DD (required)", True),
            ("deleted_at", "Deleted on YYYY-MM-DD (optional)", False),
        ],
        "supporting_table": "retention_schedule",
        "supporting_label": "Retention schedule CSV",
        "supporting_fields": [
            ("record_type", "Record type (required)", True),
            ("min_retention_days", "Minimum retention days (required)", True),
            ("source_ref", "Source reference (optional)", False),
        ],
    },
    "TCPA-01": _manual("engagement"),
    "TCPA-24": _manual("governance"),
    "TCPA-28": _manual("governance"),
    "TCPA-29": _manual("reporting"),
}


SINGLE_SAMPLES = {
    "TCPA-02": [
        {
            "name": "Matching partition (1/1)",
            "id": "C-101",
            "source_system": "DIALER-1",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-101",
            "channel": "voice",
            "occurred_at": "2026-10-15T18:00:00Z",
            "evidence_ref": "dialer://C-101",
            "ctrl_day": "2026-10-15",
            "expected_count": 1,
            "ctrl_ref": "control://dialer1-2026-10-15",
            "partition_timezone": "UTC",
            "window_from": "2026-10-01",
            "window_through": "2026-10-31",
            "duplicate_contact": False,
        },
        {
            "name": "Count mismatch (expected 3, observed 1)",
            "id": "C-102",
            "source_system": "DIALER-1",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-102",
            "channel": "voice",
            "occurred_at": "2026-10-16T01:30:00Z",
            "evidence_ref": "dialer://C-102",
            "ctrl_day": "2026-10-16",
            "expected_count": 3,
            "ctrl_ref": "control://dialer1-2026-10-16",
            "partition_timezone": "UTC",
            "window_from": "2026-10-01",
            "window_through": "2026-10-31",
            "duplicate_contact": False,
        },
        {
            "name": "Duplicate natural key + DST boundary",
            "id": "C-103",
            "source_system": "DIALER-1",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-103",
            "channel": "voice",
            "occurred_at": "2026-11-01T01:00:00Z",
            "evidence_ref": "dialer://C-103",
            "ctrl_day": "2026-10-31",
            "expected_count": 2,
            "ctrl_ref": "control://dialer1-2026-10-31",
            "partition_timezone": "America/New_York",
            "window_from": "2026-10-01",
            "window_through": "2026-10-31",
            "duplicate_contact": True,
        },
    ],
    "TCPA-04": [
        {
            "name": "Approved written consent before call",
            "id": "C-201",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-201",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "required_consent": "written",
            "evidence_ref": "dialer://C-201",
            "consent_valid_from": "2026-09-01T12:00:00Z",
            "consent_level": "written",
            "consent_review_status": "approved",
            "consent_ref": "consent://201",
            "has_consent": True,
        },
        {
            "name": "Express consent for written-level requirement",
            "id": "C-202",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-202",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "required_consent": "written",
            "evidence_ref": "dialer://C-202",
            "consent_valid_from": "2026-09-01T12:00:00Z",
            "consent_level": "express",
            "consent_review_status": "approved",
            "consent_ref": "consent://202",
            "has_consent": True,
        },
    ],
    "TCPA-09": [
        {
            "name": "Call during active suppression",
            "id": "C-301",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-301",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "evidence_ref": "dialer://C-301",
            "sup_valid_from": "2026-10-10T12:00:00Z",
            "sup_valid_to": "",
            "sup_ref": "suppression://301",
            "has_suppression": True,
        },
        {
            "name": "Call after suppression ended",
            "id": "C-302",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-302",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "evidence_ref": "dialer://C-302",
            "sup_valid_from": "2026-10-01T00:00:00Z",
            "sup_valid_to": "2026-10-15T18:00:00Z",
            "sup_ref": "suppression://302",
            "has_suppression": True,
        },
    ],
    "TCPA-10": [
        {
            "name": "DNC listed with no exception",
            "id": "C-401",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-401",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "evidence_ref": "dialer://C-401",
            "snapshot_at": "2026-10-01T00:00:00Z",
            "checked_at": "2026-10-15T12:00:00Z",
            "is_listed": True,
            "exception_status": "none",
            "exception_evidence_ref": "",
            "dnc_ref": "dnc://401",
        },
        {
            "name": "DNC listed with approved exception",
            "id": "C-402",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-402",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "evidence_ref": "dialer://C-402",
            "snapshot_at": "2026-10-01T00:00:00Z",
            "checked_at": "2026-10-15T12:00:00Z",
            "is_listed": True,
            "exception_status": "approved",
            "exception_evidence_ref": "exception://402",
            "dnc_ref": "dnc://402",
        },
    ],
    "TCPA-11": [
        {
            "name": "Fresh snapshot (14.75 days)",
            "id": "C-501",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-501",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "evidence_ref": "dialer://C-501",
            "snapshot_at": "2026-10-01T00:00:00Z",
            "checked_at": "2026-10-15T12:00:00Z",
            "dnc_ref": "dnc://501",
        },
        {
            "name": "Stale snapshot (44.75 days)",
            "id": "C-502",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-502",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "evidence_ref": "dialer://C-502",
            "snapshot_at": "2026-09-01T00:00:00Z",
            "checked_at": "2026-10-15T12:00:00Z",
            "dnc_ref": "dnc://502",
        },
    ],
    "TCPA-13": [
        {
            "name": "Compliant local afternoon (2:00 p.m. EDT)",
            "id": "C-601",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-601",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "recipient_timezone": "America/New_York",
            "timezone_evidence_ref": "location://601",
            "evidence_ref": "dialer://C-601",
        },
        {
            "name": "After 9:00 p.m. local (9:30 p.m. EDT)",
            "id": "C-602",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-602",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-16T01:30:00Z",
            "recipient_timezone": "America/New_York",
            "timezone_evidence_ref": "location://602",
            "evidence_ref": "dialer://C-602",
        },
        {
            "name": "Missing timezone evidence",
            "id": "C-603",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-603",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "recipient_timezone": "",
            "timezone_evidence_ref": "",
            "evidence_ref": "dialer://C-603",
        },
    ],
    "TCPA-07": [
        {
            "name": "STOP matched to a recorded case",
            "primary_rows": [
                {
                    "id": "STOP-OK",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-201",
                    "channel": "sms",
                    "received_at": "2026-10-01T12:05:00-05:00",
                    "evidence_ref": "msg://stop-ok",
                    "revocation_label": "REVOCATION",
                    "revocation_review_status": "approved",
                    "revocation_evidence_ref": "review://stop-ok",
                    "revocation_scope": "marketing",
                    "requested_channels": "voice;sms",
                }
            ],
            "supporting_rows": [
                {
                    "id": "R-STOP-OK",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-201",
                    "received_at": "2026-10-01T12:06:00-05:00",
                    "inbound_message_id": "STOP-OK",
                    "channels": "voice;sms",
                    "purposes": "marketing",
                    "is_fi_exempt": "false",
                    "evidence_ref": "case://stop-ok",
                }
            ],
        },
        {
            "name": "STOP with no recorded case",
            "primary_rows": [
                {
                    "id": "STOP-MISS",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-202",
                    "channel": "sms",
                    "received_at": "2026-10-01T12:10:00-05:00",
                    "evidence_ref": "msg://stop-miss",
                    "revocation_label": "REVOCATION",
                    "revocation_review_status": "approved",
                    "revocation_evidence_ref": "review://stop-miss",
                    "revocation_scope": "marketing",
                    "requested_channels": "sms",
                }
            ],
            "supporting_rows": [],
        },
    ],
    "TCPA-08": [
        {
            "name": "Both systems updated the next business day",
            "primary_rows": [
                {
                    "id": "R-ONTIME",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "received_at": "2026-10-05T15:00:00Z",
                    "inbound_message_id": "",
                    "channels": "voice",
                    "purposes": "marketing",
                    "is_fi_exempt": "false",
                    "evidence_ref": "case://ontime",
                }
            ],
            "supporting_rows": [
                {
                    "id": "U1",
                    "revocation_id": "R-ONTIME",
                    "system": "DIALER",
                    "applied_at": "2026-10-06T15:00:00Z",
                    "evidence_ref": "upd://1",
                },
                {
                    "id": "U2",
                    "revocation_id": "R-ONTIME",
                    "system": "CRM",
                    "applied_at": "2026-10-06T15:00:00Z",
                    "evidence_ref": "upd://2",
                },
            ],
            "extra_tables": {
                "destination_systems": [
                    {
                        "id": "SYS-DIALER",
                        "caller_id": "BANK-A",
                        "system": "DIALER",
                        "required": "true",
                        "evidence_ref": "sys://dialer",
                    },
                    {
                        "id": "SYS-CRM",
                        "caller_id": "BANK-A",
                        "system": "CRM",
                        "required": "true",
                        "evidence_ref": "sys://crm",
                    },
                ],
                "calendar": [
                    {
                        "id": "CAL-5",
                        "date": "2026-10-05",
                        "is_business_day": "true",
                        "evidence_ref": "cal://2026-10-05",
                    },
                    {
                        "id": "CAL-6",
                        "date": "2026-10-06",
                        "is_business_day": "true",
                        "evidence_ref": "cal://2026-10-06",
                    },
                ],
            },
        }
    ],
    "TCPA-12": [
        {
            "name": "Open request covered by an affiliate suppression",
            "primary_rows": [
                {
                    "id": "D-OPEN",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "requested_at": "2026-10-01T00:00:00Z",
                    "valid_from": "2026-10-01T00:00:00Z",
                    "valid_to": "",
                    "end_reason": "",
                    "end_approval_ref": "",
                    "evidence_ref": "dnc://open",
                }
            ],
            "supporting_rows": [
                {
                    "id": "A1",
                    "caller_id": "BANK-A",
                    "covered_caller_ids": "BANK-A;AFF-1",
                    "evidence_ref": "aff://a",
                }
            ],
            "extra_tables": {
                "suppressions": [
                    {
                        "id": "S1",
                        "caller_id": "AFF-1",
                        "recipient_id": "CUST-1",
                        "channels": "voice",
                        "purposes": "marketing",
                        "valid_from": "2026-09-01T00:00:00Z",
                        "valid_to": "",
                        "evidence_ref": "sup://1",
                    }
                ],
                "migration_logs": [
                    {
                        "id": "M-OK",
                        "system_from": "OLD",
                        "system_to": "NEW",
                        "migrated_at": "2026-10-02T00:00:00Z",
                        "count_out": "10",
                        "count_in": "10",
                        "evidence_ref": "mig://ok",
                    }
                ],
            },
        }
    ],
    "TCPA-19": [
        {
            "name": "Message at the opt-out instant, queue cancelled",
            "primary_rows": [
                {
                    "id": "OO-OK",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channel": "sms",
                    "received_at": "2026-10-15T12:00:00Z",
                    "exemption": "fraud_alert",
                    "vendor_ids": "VEND-1",
                    "evidence_ref": "opt://ok",
                }
            ],
            "supporting_rows": [
                {
                    "id": "ACK-1",
                    "opt_out_id": "OO-OK",
                    "vendor_id": "VEND-1",
                    "acknowledged_at": "2026-10-15T12:05:00Z",
                    "evidence_ref": "ack://1",
                }
            ],
            "extra_tables": {
                "communications": [
                    {
                        "id": "C-SAME",
                        "caller_id": "BANK-A",
                        "recipient_id": "CUST-1",
                        "channel": "sms",
                        "purpose": "servicing",
                        "occurred_at": "2026-10-15T12:00:00Z",
                        "exemption_basis": "fraud_alert",
                        "evidence_ref": "msg://same",
                    }
                ],
                "notification_queue": [
                    {
                        "id": "Q-CANCELLED",
                        "caller_id": "BANK-A",
                        "recipient_id": "CUST-1",
                        "scheduled_at": "2026-10-15T13:00:00Z",
                        "cancelled_at": "2026-10-15T12:30:00Z",
                        "evidence_ref": "q://cancel",
                    }
                ],
            },
        }
    ],
    "TCPA-14": [
        {
            "name": "Numbers registered and disclosure approved",
            "primary_rows": [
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
                }
            ],
            "supporting_rows": [
                {
                    "id": "N-DISPLAY",
                    "number_token": "8005550100",
                    "caller_id": "BANK-A",
                    "valid_from": "2026-01-01T00:00:00Z",
                    "valid_to": "",
                    "evidence_ref": "num://display",
                },
                {
                    "id": "N-CALLBACK",
                    "number_token": "8005550199",
                    "caller_id": "BANK-A",
                    "valid_from": "2026-01-01T00:00:00Z",
                    "valid_to": "",
                    "evidence_ref": "num://callback",
                },
            ],
            "extra_tables": {
                "message_variants": [
                    {
                        "id": "VAR-OK",
                        "disclosure_review_status": "approved",
                        "evidence_ref": "var://ok",
                    }
                ]
            },
        }
    ],
    "TCPA-15": [
        {
            "name": "Suppression and hangup within the engagement window",
            "primary_rows": [
                {
                    "id": "IVR-OK",
                    "communication_id": "C-1",
                    "campaign_id": "CAMP-1",
                    "event_type": "opt_out",
                    "at": "2026-10-15T15:00:00Z",
                    "call_ended_at": "2026-10-15T15:00:03Z",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "evidence_ref": "ivr://ok",
                }
            ],
            "supporting_rows": [
                {
                    "id": "CAMP-1",
                    "caller_id": "BANK-A",
                    "is_telemarketing": "true",
                    "predictive_dialer": "false",
                    "prerecorded": "true",
                    "opt_out_review_status": "approved",
                    "evidence_ref": "camp://1",
                }
            ],
            "extra_tables": {
                "suppressions": [
                    {
                        "id": "S-OK",
                        "caller_id": "BANK-A",
                        "recipient_id": "CUST-1",
                        "channels": "voice",
                        "purposes": "marketing",
                        "valid_from": "2026-10-15T15:00:10Z",
                        "valid_to": "",
                        "evidence_ref": "sup://ok",
                    }
                ]
            },
        }
    ],
    "TCPA-21": [
        {
            "name": "One live answer connected inside 2 seconds",
            "primary_rows": [
                {
                    "id": "A-OK",
                    "communication_id": "C-1",
                    "campaign_id": "CAMP-OK",
                    "answer_type": "live",
                    "greeting_end_at": "2026-10-15T15:00:00Z",
                    "agent_connect_at": "2026-10-15T15:00:02Z",
                    "fallback_message_played": "false",
                    "evidence_ref": "ans://ok",
                }
            ],
            "supporting_rows": [
                {
                    "id": "CAMP-OK",
                    "caller_id": "BANK-A",
                    "is_telemarketing": "true",
                    "predictive_dialer": "true",
                    "prerecorded": "false",
                    "opt_out_review_status": "",
                    "evidence_ref": "camp://ok",
                }
            ],
        }
    ],
    "TCPA-22": [
        {
            "name": "Unanswered call rings for exactly 15 seconds",
            "primary_rows": [
                {
                    "id": "D-15",
                    "communication_id": "C-1",
                    "line_token": "LINE-1",
                    "ring_started_at": "2026-10-15T15:00:00.000Z",
                    "disconnected_at": "2026-10-15T15:00:15.000Z",
                    "answered": "false",
                    "evidence_ref": "dial://15",
                }
            ],
            "supporting_rows": [
                {
                    "id": "G-1",
                    "group_id": "BIZ-1",
                    "line_token": "LINE-1",
                    "evidence_ref": "grp://1",
                }
            ],
        }
    ],
    "TCPA-16": [
        {
            "name": "Within the approved exemption maximum",
            "primary_rows": [
                {
                    "id": "C-OK",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channel": "voice",
                    "purpose": "servicing",
                    "occurred_at": "2026-10-15T15:00:00Z",
                    "exemption_basis": "healthcare",
                    "account_token": "",
                    "event_id": "",
                    "campaign_id": "",
                    "evidence_ref": "msg://ok",
                }
            ],
            "supporting_rows": [
                {
                    "id": "EX-HEALTH",
                    "exemption_code": "healthcare",
                    "caller_id": "BANK-A",
                    "count_unit": "recipient_id",
                    "max_count": "2",
                    "period_days": "7",
                    "requires_opt_out_mechanism": "false",
                    "source_id": "CFR",
                    "approval_ref": "approve://health",
                    "evidence_ref": "reg://health",
                }
            ],
            "extra_tables": {"campaigns": []},
        }
    ],
    "TCPA-17": [
        {
            "name": "Qualifying fraud alert before the message",
            "primary_rows": [
                {
                    "id": "C-OK",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channel": "sms",
                    "purpose": "servicing",
                    "occurred_at": "2026-10-15T15:00:00Z",
                    "exemption_basis": "financial_institution",
                    "account_token": "ACCT-1",
                    "event_id": "EVT-1",
                    "number_source": "customer_provided",
                    "charged_to_recipient": "false",
                    "purpose_label": "INFORMATIONAL",
                    "purpose_review_status": "approved",
                    "evidence_ref": "msg://ok",
                }
            ],
            "supporting_rows": [
                {
                    "id": "EVT-1",
                    "account_token": "ACCT-1",
                    "event_type": "fraud_alert",
                    "occurred_at": "2026-10-15T14:00:00Z",
                    "evidence_ref": "evt://1",
                }
            ],
        }
    ],
    "TCPA-18": [
        {
            "name": "One exempt message inside the three-day window",
            "primary_rows": [
                {
                    "id": "M-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channel": "sms",
                    "purpose": "servicing",
                    "occurred_at": "2026-10-02T12:00:00Z",
                    "exemption_basis": "financial_institution",
                    "account_token": "ACCT-1",
                    "event_id": "EVT-1",
                    "event_started_at": "2026-10-01T00:00:00Z",
                    "event_type": "fraud_alert",
                    "evidence_ref": "msg://1",
                }
            ],
        }
    ],
    "TCPA-20": [
        {
            "name": "RND no response on or before the consent date",
            "primary_rows": [
                {
                    "id": "C-NO",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channel": "voice",
                    "purpose": "marketing",
                    "occurred_at": "2026-10-15T15:00:00Z",
                    "required_consent": "express",
                    "evidence_ref": "call://no",
                }
            ],
            "supporting_rows": [
                {
                    "id": "Q-NO",
                    "recipient_id": "CUST-1",
                    "queried_at": "2026-10-15T12:00:00Z",
                    "input_date": "2026-01-01",
                    "response": "no",
                    "evidence_ref": "rnd://no",
                }
            ],
            "extra_tables": {
                "consents": [
                    {
                        "id": "CON-1",
                        "caller_id": "BANK-A",
                        "recipient_id": "CUST-1",
                        "channels": "voice",
                        "purposes": "marketing",
                        "valid_from": "2026-01-01T00:00:00Z",
                        "valid_to": "",
                        "level": "express",
                        "review_status": "approved",
                        "evidence_ref": "con://1",
                    }
                ],
                "complaints": [],
            },
        }
    ],
    "TCPA-03": [
        {
            "name": "Balance alert matches the alert campaign",
            "primary_rows": [
                {
                    "id": "ALERT-OK",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-101",
                    "channel": "sms",
                    "purpose": "servicing",
                    "occurred_at": "2026-10-15T14:05:00-05:00",
                    "technology": "live",
                    "campaign_id": "CAMP-ALERT",
                    "purpose_label": "INFORMATIONAL",
                    "purpose_review_status": "approved",
                    "evidence_ref": "msg://alert-ok",
                }
            ],
            "supporting_rows": [
                {
                    "id": "CAMP-ALERT",
                    "caller_id": "BANK-A",
                    "is_telemarketing": "false",
                    "predictive_dialer": "false",
                    "prerecorded": "false",
                    "registered_purpose": "servicing",
                    "registered_technology": "live",
                    "evidence_ref": "camp://alert",
                }
            ],
        },
        {
            "name": "Promotional text recorded as servicing",
            "primary_rows": [
                {
                    "id": "ALERT-MKT",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-103",
                    "channel": "sms",
                    "purpose": "servicing",
                    "occurred_at": "2026-10-15T14:20:00-05:00",
                    "technology": "live",
                    "campaign_id": "CAMP-ALERT",
                    "purpose_label": "MARKETING",
                    "purpose_review_status": "approved",
                    "evidence_ref": "msg://alert-mkt",
                }
            ],
            "supporting_rows": [
                {
                    "id": "CAMP-ALERT",
                    "caller_id": "BANK-A",
                    "is_telemarketing": "false",
                    "predictive_dialer": "false",
                    "prerecorded": "false",
                    "registered_purpose": "servicing",
                    "registered_technology": "live",
                    "evidence_ref": "camp://alert",
                }
            ],
        },
    ],
    "TCPA-05": [
        {
            "name": "Written consent signed on the effective form",
            "primary_rows": [
                {
                    "id": "CON-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channels": "voice",
                    "purposes": "marketing",
                    "valid_from": "2026-02-01T00:00:00Z",
                    "valid_to": "",
                    "level": "written",
                    "review_status": "approved",
                    "form_version_id": "FORM-1",
                    "signature_log_id": "SIG-1",
                    "evidence_ref": "con://1",
                }
            ],
            "supporting_rows": [
                {
                    "id": "FORM-1",
                    "effective_from": "2026-01-01",
                    "effective_to": "",
                    "disclosure_review_status": "approved",
                    "evidence_ref": "form://1",
                }
            ],
            "extra_tables": {
                "signature_logs": [
                    {
                        "id": "SIG-1",
                        "consent_id": "CON-1",
                        "signed_at": "2026-02-01T00:00:00Z",
                        "evidence_ref": "sig://1",
                    }
                ]
            },
        }
    ],
    "TCPA-06": [
        {
            "name": "Lead captured before the batch was received",
            "primary_rows": [
                {
                    "id": "CON-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channels": "voice",
                    "purposes": "marketing",
                    "valid_from": "2026-02-01T00:00:00Z",
                    "valid_to": "",
                    "level": "express",
                    "review_status": "approved",
                    "source_type": "lead",
                    "lead_batch_id": "BATCH-1",
                    "evidence_ref": "con://1",
                }
            ],
            "supporting_rows": [
                {
                    "id": "BATCH-1",
                    "vendor_id": "VENDOR-1",
                    "received_at": "2026-02-02T00:00:00Z",
                    "claimed_count": "1",
                    "evidence_ref": "batch://1",
                }
            ],
            "extra_tables": {
                "consent_chain": [
                    {
                        "id": "CHAIN-1",
                        "consent_id": "CON-1",
                        "seller_id": "BANK-A",
                        "captured_at": "2026-02-01T00:00:00Z",
                        "artifact_ref": "artifact://lead",
                    }
                ],
                "affiliate_mapping": [],
            },
        }
    ],
    "TCPA-23": [
        {
            "name": "Fax advertisement with prior permission and an approved notice",
            "primary_rows": [
                {
                    "id": "FAX-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channel": "fax",
                    "purpose": "marketing",
                    "occurred_at": "2026-10-15T15:00:00Z",
                    "is_advertisement": "true",
                    "notice_review_status": "approved",
                    "fax_scope": "yes",
                    "evidence_ref": "fax://1",
                }
            ],
            "supporting_rows": [
                {
                    "id": "CON-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channels": "fax",
                    "purposes": "marketing",
                    "valid_from": "2026-01-01T00:00:00Z",
                    "valid_to": "",
                    "level": "written",
                    "review_status": "approved",
                    "evidence_ref": "con://fax",
                }
            ],
            "extra_tables": {"suppressions": []},
        }
    ],
    "TCPA-25": [
        {
            "name": "In-scope vendor present in the export",
            "primary_rows": [
                {
                    "id": "C-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "channel": "voice",
                    "purpose": "marketing",
                    "occurred_at": "2026-10-15T15:00:00Z",
                    "vendor_id": "VENDOR-1",
                    "evidence_ref": "call://1",
                }
            ],
            "supporting_rows": [
                {
                    "id": "INV-1",
                    "vendor_id": "VENDOR-1",
                    "in_scope": "true",
                    "contract_ref": "contract://1",
                    "evidence_ref": "vendor://1",
                }
            ],
            "extra_tables": {"suppressions": [], "suppression_propagation": []},
        }
    ],
    "TCPA-26": [
        {
            "name": "Complaint whose mapped test was not run",
            "primary_rows": [
                {
                    "id": "CMP-1",
                    "caller_id": "BANK-A",
                    "recipient_id": "CUST-1",
                    "received_at": "2026-10-20T00:00:00Z",
                    "category": "consent",
                    "communication_id": "C-1",
                    "evidence_ref": "cmp://1",
                }
            ],
            "extra_tables": {
                "communications": [
                    {
                        "id": "C-1",
                        "caller_id": "BANK-A",
                        "recipient_id": "CUST-1",
                        "channel": "voice",
                        "purpose": "marketing",
                        "occurred_at": "2026-10-15T15:00:00Z",
                        "evidence_ref": "call://1",
                    }
                ]
            },
        }
    ],
    "TCPA-27": [
        {
            "name": "Hash matches and the artifact is still retained",
            "primary_rows": [
                {
                    "id": "ART-1",
                    "evidence_ref": "artifact://1",
                    "record_type": "consent",
                    "recorded_sha256": "abc",
                    "observed_sha256": "abc",
                    "created_at": "2026-01-01",
                    "deleted_at": "",
                }
            ],
            "supporting_rows": [
                {
                    "record_type": "consent",
                    "min_retention_days": "365",
                    "source_ref": "schedule://consent",
                }
            ],
        }
    ],
}


def sample_csv_downloads(test_id: str) -> list[tuple[str, str, bytes]]:
    """Return [(button_label, filename, csv_bytes), ...] for a procedure's Bulk CSV tab."""
    file_map = {
        "TCPA-02": [
            ("Download practice population CSV", "tcpa-02-communications.csv"),
            ("Download practice control totals CSV", "tcpa-02-control-totals.csv"),
        ],
        "TCPA-04": [
            ("Download practice communications CSV", "tcpa-04-communications.csv"),
            ("Download practice consents CSV", "tcpa-04-consents.csv"),
        ],
        "TCPA-09": [
            ("Download practice communications CSV", "tcpa-09-communications.csv"),
            ("Download practice suppressions CSV", "tcpa-09-suppressions.csv"),
        ],
        "TCPA-10": [
            ("Download practice communications CSV", "tcpa-10-communications.csv"),
            ("Download practice DNC checks CSV", "tcpa-10-dnc-checks.csv"),
        ],
        "TCPA-11": [
            ("Download practice communications CSV", "tcpa-11-communications.csv"),
            ("Download practice DNC checks CSV", "tcpa-11-dnc-checks.csv"),
        ],
        "TCPA-13": [
            ("Download practice TCPA-13 CSV", "tcpa-13-communications.csv"),
        ],
        "TCPA-07": [
            ("Download practice inbound messages CSV", "tcpa-07-inbound-messages.csv"),
            ("Download practice revocation cases CSV", "tcpa-07-revocations.csv"),
        ],
        "TCPA-08": [
            ("Download practice revocations CSV", "tcpa-08-revocations.csv"),
            ("Download practice suppression updates CSV", "tcpa-08-suppression-updates.csv"),
            ("Download practice destination systems CSV", "tcpa-08-destination-systems.csv"),
            ("Download practice calendar CSV", "tcpa-08-calendar.csv"),
        ],
        "TCPA-12": [
            ("Download practice internal DNC history CSV", "tcpa-12-internal-dnc-history.csv"),
            ("Download practice affiliate mapping CSV", "tcpa-12-affiliate-mapping.csv"),
            ("Download practice suppressions CSV", "tcpa-12-suppressions.csv"),
            ("Download practice migration logs CSV", "tcpa-12-migration-logs.csv"),
        ],
        "TCPA-19": [
            ("Download practice opt-out events CSV", "tcpa-19-opt-out-events.csv"),
            ("Download practice vendor acknowledgements CSV", "tcpa-19-vendor-acknowledgments.csv"),
            ("Download practice communications CSV", "tcpa-19-communications.csv"),
            ("Download practice notification queue CSV", "tcpa-19-notification-queue.csv"),
        ],
        "TCPA-14": [
            ("Download practice communications CSV", "tcpa-14-communications.csv"),
            ("Download practice callback numbers CSV", "tcpa-14-callback-numbers.csv"),
            ("Download practice message variants CSV", "tcpa-14-message-variants.csv"),
        ],
        "TCPA-15": [
            ("Download practice IVR events CSV", "tcpa-15-ivr-events.csv"),
            ("Download practice campaigns CSV", "tcpa-15-campaigns.csv"),
            ("Download practice suppressions CSV", "tcpa-15-suppressions.csv"),
        ],
        "TCPA-21": [
            ("Download practice answer events CSV", "tcpa-21-answer-events.csv"),
            ("Download practice campaigns CSV", "tcpa-21-campaigns.csv"),
        ],
        "TCPA-22": [
            ("Download practice dial events CSV", "tcpa-22-dial-events.csv"),
            ("Download practice business line groups CSV", "tcpa-22-business-line-groups.csv"),
        ],
        "TCPA-16": [
            ("Download practice communications CSV", "tcpa-16-communications.csv"),
            ("Download practice exemption register CSV", "tcpa-16-exemption-register.csv"),
            ("Download practice campaigns CSV", "tcpa-16-campaigns.csv"),
        ],
        "TCPA-17": [
            ("Download practice communications CSV", "tcpa-17-communications.csv"),
            ("Download practice qualifying events CSV", "tcpa-17-event-records.csv"),
        ],
        "TCPA-18": [
            ("Download practice communications CSV", "tcpa-18-communications.csv"),
        ],
        "TCPA-20": [
            ("Download practice communications CSV", "tcpa-20-communications.csv"),
            ("Download practice RND queries CSV", "tcpa-20-rnd-queries.csv"),
            ("Download practice consents CSV", "tcpa-20-consents.csv"),
            ("Download practice complaints CSV", "tcpa-20-complaints.csv"),
        ],
        "TCPA-03": [
            ("Download practice communications CSV", "tcpa-03-communications.csv"),
            ("Download practice campaign register CSV", "tcpa-03-campaigns.csv"),
        ],
        "TCPA-05": [
            ("Download practice consents CSV", "tcpa-05-consents.csv"),
            ("Download practice form versions CSV", "tcpa-05-form-versions.csv"),
            ("Download practice signature logs CSV", "tcpa-05-signature-logs.csv"),
        ],
        "TCPA-06": [
            ("Download practice consents CSV", "tcpa-06-consents.csv"),
            ("Download practice lead batches CSV", "tcpa-06-lead-batches.csv"),
            ("Download practice consent chain CSV", "tcpa-06-consent-chain.csv"),
            ("Download practice affiliate mapping CSV", "tcpa-06-affiliate-mapping.csv"),
        ],
        "TCPA-23": [
            ("Download practice communications CSV", "tcpa-23-communications.csv"),
            ("Download practice consents CSV", "tcpa-23-consents.csv"),
            ("Download practice suppressions CSV", "tcpa-23-suppressions.csv"),
        ],
        "TCPA-25": [
            ("Download practice communications CSV", "tcpa-25-communications.csv"),
            ("Download practice vendor inventory CSV", "tcpa-25-vendor-inventory.csv"),
            ("Download practice suppressions CSV", "tcpa-25-suppressions.csv"),
            ("Download practice propagation CSV", "tcpa-25-suppression-propagation.csv"),
        ],
        "TCPA-26": [
            ("Download practice complaints CSV", "tcpa-26-complaints.csv"),
            ("Download practice communications CSV", "tcpa-26-communications.csv"),
        ],
        "TCPA-27": [
            ("Download practice artifact index CSV", "tcpa-27-artifact-index.csv"),
            ("Download practice retention schedule CSV", "tcpa-27-retention-schedule.csv"),
        ],
    }
    if test_id in file_map:
        loaded = []
        for label, fname in file_map[test_id]:
            path = EXAMPLES_DIR / fname
            if not path.exists():
                path = EXAMPLES_DIR / "archive" / fname
            if path.exists():
                loaded.append((label, fname, path.read_bytes()))
        if len(loaded) == len(file_map[test_id]):
            return loaded

    if test_id == "TCPA-02":
        comms = [
            {
                "id": "C001",
                "source_system": "DIALER-1",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "voice",
                "occurred_at": "2026-10-15T14:00:00Z",
                "evidence_ref": "dialer://C001",
            },
            {
                "id": "C002",
                "source_system": "DIALER-1",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-2",
                "channel": "voice",
                "occurred_at": "2026-10-15T16:00:00Z",
                "evidence_ref": "dialer://C002",
            },
            {
                "id": "C003",
                "source_system": "DIALER-1",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-3",
                "channel": "voice",
                "occurred_at": "2026-10-16T12:00:00Z",
                "evidence_ref": "dialer://C003",
            },
        ]
        ctrls = [
            {
                "id": "CTRL-1",
                "source_system": "DIALER-1",
                "caller_id": "BANK-A",
                "day": "2026-10-15",
                "channel": "voice",
                "expected_count": 2,
                "evidence_ref": "control://dialer1-2026-10-15",
            },
            {
                "id": "CTRL-2",
                "source_system": "DIALER-1",
                "caller_id": "BANK-A",
                "day": "2026-10-16",
                "channel": "voice",
                "expected_count": 2,
                "evidence_ref": "control://dialer1-2026-10-16",
            },
            {
                "id": "CTRL-3",
                "source_system": "VENDOR-SMS",
                "caller_id": "BANK-A",
                "day": "2026-10-15",
                "channel": "sms",
                "expected_count": 1,
                "evidence_ref": "control://vendorsms-2026-10-15",
            },
        ]
        return [
            (
                "Download practice communications CSV",
                "sample-tcpa-02-communications.csv",
                csv_bytes(comms, list(comms[0])),
            ),
            (
                "Download practice control totals CSV",
                "sample-tcpa-02-control-totals.csv",
                csv_bytes(ctrls, list(ctrls[0])),
            ),
        ]

    if test_id == "TCPA-04":
        comms = [
            {
                "id": "C001",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T18:00:00Z",
                "required_consent": "written",
                "evidence_ref": "dialer://C001",
                "TCPA-04_decision": "yes",
                "TCPA-04_evidence_ref": "scope://1",
            },
            {
                "id": "C002",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-2",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T19:00:00Z",
                "required_consent": "written",
                "evidence_ref": "dialer://C002",
                "TCPA-04_decision": "yes",
                "TCPA-04_evidence_ref": "scope://1",
            },
        ]
        consents = [
            {
                "id": "CON-1",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channels": "voice",
                "purposes": "marketing",
                "valid_from": "2026-09-01T12:00:00Z",
                "valid_to": "",
                "level": "written",
                "review_status": "approved",
                "evidence_ref": "consent://1",
            }
        ]
        return [
            (
                "Download practice communications CSV",
                "sample-tcpa-04-communications.csv",
                csv_bytes(comms, list(comms[0])),
            ),
            (
                "Download practice consents CSV",
                "sample-tcpa-04-consents.csv",
                csv_bytes(consents, list(consents[0])),
            ),
        ]

    if test_id == "TCPA-09":
        comms = [
            {
                "id": "C001",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T18:00:00Z",
                "evidence_ref": "dialer://C001",
                "TCPA-09_decision": "yes",
                "TCPA-09_evidence_ref": "scope://1",
            },
            {
                "id": "C002",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-2",
                "channel": "sms",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T19:00:00Z",
                "evidence_ref": "sms://C002",
                "TCPA-09_decision": "yes",
                "TCPA-09_evidence_ref": "scope://1",
            },
        ]
        supps = [
            {
                "id": "SUP-1",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-2",
                "channels": "voice;sms",
                "purposes": "marketing",
                "valid_from": "2026-10-10T12:00:00Z",
                "valid_to": "",
                "evidence_ref": "suppression://1",
            }
        ]
        return [
            (
                "Download practice communications CSV",
                "sample-tcpa-09-communications.csv",
                csv_bytes(comms, list(comms[0])),
            ),
            (
                "Download practice suppressions CSV",
                "sample-tcpa-09-suppressions.csv",
                csv_bytes(supps, list(supps[0])),
            ),
        ]

    if test_id in {"TCPA-10", "TCPA-11"}:
        comms = [
            {
                "id": "C001",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-1",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T18:00:00Z",
                "evidence_ref": "dialer://C001",
                f"{test_id}_decision": "yes",
                f"{test_id}_evidence_ref": "scope://1",
            },
            {
                "id": "C002",
                "caller_id": "BANK-A",
                "recipient_id": "CUST-2",
                "channel": "voice",
                "purpose": "marketing",
                "occurred_at": "2026-10-15T18:00:00Z",
                "evidence_ref": "dialer://C002",
                f"{test_id}_decision": "yes",
                f"{test_id}_evidence_ref": "scope://1",
            },
        ]
        dnc = [
            {
                "id": "DNC-1",
                "contact_id": "C001",
                "snapshot_at": "2026-10-01T00:00:00Z",
                "checked_at": "2026-10-15T12:00:00Z",
                "is_listed": "true",
                "exception_status": "none",
                "exception_evidence_ref": "",
                "evidence_ref": "dnc://1",
            },
            {
                "id": "DNC-2",
                "contact_id": "C002",
                "snapshot_at": "2026-09-01T00:00:00Z",
                "checked_at": "2026-10-15T12:00:00Z",
                "is_listed": "false",
                "exception_status": "none",
                "exception_evidence_ref": "",
                "evidence_ref": "dnc://2",
            },
        ]
        return [
            (
                "Download practice communications CSV",
                f"sample-{test_id.lower()}-communications.csv",
                csv_bytes(comms, list(comms[0])),
            ),
            (
                "Download practice DNC checks CSV",
                f"sample-{test_id.lower()}-dnc-checks.csv",
                csv_bytes(dnc, list(dnc[0])),
            ),
        ]

    # TCPA-13
    comms = [
        {
            "id": "C001",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-1",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-15T18:00:00Z",
            "recipient_timezone": "America/New_York",
            "timezone_evidence_ref": "loc://1",
            "evidence_ref": "dialer://C001",
            "TCPA-13_decision": "yes",
            "TCPA-13_evidence_ref": "scope://1",
        },
        {
            "id": "C002",
            "caller_id": "BANK-A",
            "recipient_id": "CUST-2",
            "channel": "voice",
            "purpose": "marketing",
            "occurred_at": "2026-10-16T01:30:00Z",
            "recipient_timezone": "America/New_York",
            "timezone_evidence_ref": "loc://2",
            "evidence_ref": "dialer://C002",
            "TCPA-13_decision": "yes",
            "TCPA-13_evidence_ref": "scope://1",
        },
    ]
    return [
        (
            "Download practice TCPA-13 CSV",
            "sample-tcpa-13-communications.csv",
            csv_bytes(comms, list(comms[0])),
        )
    ]


def prepare_procedure_rows(
    records: list[dict],
    mapping: dict[str, str],
    field_specs: list[tuple[str, str, bool]],
    *,
    defaults: dict[str, str] | None = None,
) -> list[dict]:
    """Validate required mappings, check uniqueness, and extract normalized row dicts."""
    selected = [source for source in mapping.values() if source]
    if len(set(selected)) != len(selected):
        raise ValueError("Map each CSV column to at most one target field.")
    missing_req = [
        label for key, label, required in field_specs if required and not mapping.get(key)
    ]
    if missing_req:
        raise ValueError("Map required column(s): " + "; ".join(missing_req))

    defaults = defaults or {}
    prepared = []
    for row in records:
        item = {}
        for key, _, _ in field_specs:
            source = mapping.get(key, "")
            value = row.get(source, "") if source else ""
            if not value and key in defaults:
                value = defaults[key]
            item[key] = value
        for key, value in defaults.items():
            if key not in item or not item[key]:
                item[key] = value
        prepared.append(item)
    return prepared


def run_procedure_batch(
    test_id: str,
    comm_rows: list[dict],
    *,
    supporting_rows: list[dict] | None = None,
    supporting_complete: bool = True,
    supporting_ref: str = "workpaper://batch-reconciliation",
    apply_scope_to_all: bool = False,
    scope_ref: str = "workpaper://batch-scope",
    partition_timezone: str = "UTC",
    window_from: date | None = None,
    window_through: date | None = None,
    extra_tables: dict | None = None,
    expected_sources: list[str] | None = None,
) -> dict:
    """Build a valid bundle for one procedure and execute run_audit for that test_id."""
    spec = PROCEDURE_SPECS[test_id]
    supporting_table = spec["supporting_table"]
    population = spec.get("population_table", "communications")
    extras = {name: list(rows) for name, rows in (extra_tables or {}).items()}

    completeness: dict[str, dict] = {}
    if population == "communications":
        normalized_comms = []
        for row in comm_rows:
            item = dict(row)
            item.setdefault("purpose", "marketing")
            if spec["unit"] == "communication" and apply_scope_to_all:
                existing_decision = str(item.get(f"{test_id}_decision") or "").strip()
                if not existing_decision:
                    item[f"{test_id}_decision"] = "yes"
                    item[f"{test_id}_evidence_ref"] = scope_ref.strip()
            normalized_comms.append(item)
        tables: dict[str, list[dict]] = {"communications": normalized_comms}
    else:
        tables = {"communications": list(extras.pop("communications", []))}
        tables[population] = [dict(row) for row in comm_rows]
        completeness[population] = {
            "complete": True,
            "evidence_ref": supporting_ref.strip() or "workpaper://population",
        }

    if supporting_table is not None:
        tables[supporting_table] = list(supporting_rows or [])
        completeness[supporting_table] = {
            "complete": bool(supporting_complete),
            "evidence_ref": supporting_ref.strip(),
        }
    for name, rows in extras.items():
        tables[name] = rows
    if spec.get("lookahead"):
        completeness["communications_lookahead"] = {
            "complete": True,
            "evidence_ref": supporting_ref.strip() or "workpaper://lookahead",
        }

    if test_id == "TCPA-02":
        ctrl_rows = tables.get("control_totals") or []
        valid_counts = [
            row["expected_count"]
            for row in ctrl_rows
            if type(row.get("expected_count")) is int and row["expected_count"] >= 0
        ]
        reconciliation: dict = {
            "partition_timezone": partition_timezone,
        }
        if supporting_complete and supporting_ref.strip() and valid_counts:
            reconciliation["expected_contacts"] = sum(valid_counts)
            reconciliation["evidence_ref"] = supporting_ref.strip()
        if window_from is not None and window_through is not None:
            reconciliation["extract_window"] = {
                "from": window_from.isoformat(),
                "through": window_through.isoformat(),
            }
        if expected_sources:
            reconciliation["expected_sources"] = [
                s.strip() for s in expected_sources if str(s).strip()
            ]
    else:
        reconciliation = {
            "expected_contacts": len(tables.get("communications", [])),
            "evidence_ref": "workpaper://batch-count",
        }

    if window_from is not None and window_through is not None:
        if window_from > window_through:
            raise ValueError("The audit period ends before it starts.")
        reconciliation["extract_window"] = {"from": window_from.isoformat(), "through": window_through.isoformat()}
        reconciliation["period_end"] = window_through.isoformat()
        reconciliation["audit_period"] = dict(reconciliation["extract_window"])
    bundle = bundle_from_tables(tables, completeness, reconciliation)
    report = run_audit(bundle, test_ids=[test_id])
    return {"bundle": bundle, "report": report}


def summarize_tcpa02_reconciliation(bundle: dict, report: dict) -> dict:
    """Compute the 8-metric TCPA-02 population reconciliation summary."""
    from collections import Counter

    from regaudit.wave1 import instant, iso_date, zone

    comms = bundle.get("communications") or []
    ctrls = bundle.get("control_totals") or []
    recon = bundle.get("reconciliation") or {}
    tz = zone(recon.get("partition_timezone") or "UTC")

    ctrl_by_key: dict[tuple[str, str, str, str], int] = {}
    for row in ctrls:
        exp = row.get("expected_count")
        if type(exp) is not int or exp < 0:
            continue
        try:
            day_str = iso_date(row.get("day"), "control_totals.day").isoformat()
        except Exception:
            continue
        pkey = (
            str(row.get("source_system") or "").strip(),
            str(row.get("caller_id") or "").strip(),
            day_str,
            str(row.get("channel") or "").strip(),
        )
        if all(pkey):
            ctrl_by_key[pkey] = exp

    obs_by_key: Counter[tuple[str, str, str, str]] = Counter()
    for c in comms:
        try:
            at = instant(c.get("occurred_at"))
            day_str = at.astimezone(tz).date().isoformat()
        except Exception:
            continue
        pkey = (
            str(c.get("source_system") or "").strip(),
            str(c.get("caller_id") or "").strip(),
            day_str,
            str(c.get("channel") or "").strip(),
        )
        if all(pkey):
            obs_by_key[pkey] += 1

    expected_total = sum(ctrl_by_key.values())
    observed_against_controls = sum(obs_by_key.get(k, 0) for k in ctrl_by_key)
    record_shortfall = max(0, expected_total - observed_against_controls)
    records_without_controls = sum(
        cnt for k, cnt in obs_by_key.items() if k not in ctrl_by_key
    )
    matching_groups = sum(
        1 for k, exp in ctrl_by_key.items() if obs_by_key.get(k, 0) == exp
    )
    control_groups_total = len(ctrl_by_key)
    matching_pct = (
        round(100 * matching_groups / control_groups_total)
        if control_groups_total
        else 0
    )

    results = report.get("results") or []
    duplicate_groups = sum(
        1 for r in results if str(r.get("subject_id", "")).startswith("duplicate:")
    )
    summary = report.get("summary") or {}
    pot_exc = summary.get("POTENTIAL_EXCEPTION", 0)
    insuff = summary.get("INSUFFICIENT_DATA", 0)
    review_req = summary.get("REVIEW_REQUIRED", 0)

    if pot_exc > 0 or record_shortfall > 0 or control_groups_total == 0:
        readiness = "Further evidence needed"
    elif insuff > 0 or review_req > 0 or records_without_controls > 0 or duplicate_groups > 0:
        readiness = "Ready with documented limitations"
    else:
        readiness = "Ready for testing"

    return {
        "uploaded_records": len(comms),
        "expected_records": expected_total,
        "observed_against_controls": observed_against_controls,
        "record_shortfall": record_shortfall,
        "records_without_controls": records_without_controls,
        "duplicate_groups": duplicate_groups,
        "control_groups_matching": matching_groups,
        "control_groups_total": control_groups_total,
        "control_groups_matching_pct": matching_pct,
        "readiness": readiness,
    }


def run_procedure_single(test_id: str, payload: dict) -> dict:
    """Execute one procedure on a single-item form payload and return {bundle, report}."""
    spec = PROCEDURE_SPECS[test_id]
    if spec.get("runner") == "tables" or spec.get(
        "population_table", "communications"
    ) != "communications":
        return run_procedure_batch(
            test_id,
            payload["primary_rows"],
            supporting_rows=payload.get("supporting_rows") or [],
            extra_tables=payload.get("extra_tables") or {},
            supporting_complete=True,
        )
    if test_id == "TCPA-02":
        comms = [
            {
                "id": payload["id"],
                "source_system": payload["source_system"],
                "caller_id": payload["caller_id"],
                "recipient_id": payload["recipient_id"],
                "channel": payload["channel"],
                "purpose": "marketing",
                "occurred_at": payload["occurred_at"],
                "evidence_ref": payload["evidence_ref"],
            }
        ]
        if payload.get("duplicate_contact"):
            comms.append({**comms[0], "id": f"{payload['id']}-DUP"})
        ctrls = [
            {
                "id": "CTRL-SINGLE",
                "source_system": payload["source_system"],
                "caller_id": payload["caller_id"],
                "day": payload["ctrl_day"],
                "channel": payload["channel"],
                "expected_count": str(payload["expected_count"]),
                "evidence_ref": payload["ctrl_ref"],
            }
        ]
        return run_procedure_batch(
            "TCPA-02",
            comms,
            supporting_rows=ctrls,
            supporting_complete=True,
            supporting_ref="workpaper://single-item",
            partition_timezone=payload["partition_timezone"],
            window_from=payload["window_from"],
            window_through=payload["window_through"],
        )

    if test_id == "TCPA-04":
        comms = [
            {
                "id": payload["id"],
                "caller_id": payload["caller_id"],
                "recipient_id": payload["recipient_id"],
                "channel": payload["channel"],
                "purpose": payload["purpose"],
                "occurred_at": payload["occurred_at"],
                "required_consent": payload["required_consent"],
                "evidence_ref": payload["evidence_ref"],
            }
        ]
        consents = (
            [
                {
                    "id": "CON-SINGLE",
                    "caller_id": payload["caller_id"],
                    "recipient_id": payload["recipient_id"],
                    "channels": payload["channel"],
                    "purposes": payload["purpose"],
                    "valid_from": payload["consent_valid_from"],
                    "valid_to": "",
                    "level": payload["consent_level"],
                    "review_status": payload["consent_review_status"],
                    "evidence_ref": payload["consent_ref"],
                }
            ]
            if payload.get("has_consent")
            else []
        )
        return run_procedure_batch(
            "TCPA-04",
            comms,
            supporting_rows=consents,
            supporting_complete=True,
            supporting_ref="workpaper://single-item",
            apply_scope_to_all=True,
            scope_ref="workpaper://single-scope",
        )

    if test_id == "TCPA-09":
        comms = [
            {
                "id": payload["id"],
                "caller_id": payload["caller_id"],
                "recipient_id": payload["recipient_id"],
                "channel": payload["channel"],
                "purpose": payload["purpose"],
                "occurred_at": payload["occurred_at"],
                "evidence_ref": payload["evidence_ref"],
            }
        ]
        supps = (
            [
                {
                    "id": "SUP-SINGLE",
                    "caller_id": payload["caller_id"],
                    "recipient_id": payload["recipient_id"],
                    "channels": payload["channel"],
                    "purposes": payload["purpose"],
                    "valid_from": payload["sup_valid_from"],
                    "valid_to": payload.get("sup_valid_to", ""),
                    "evidence_ref": payload["sup_ref"],
                }
            ]
            if payload.get("has_suppression")
            else []
        )
        return run_procedure_batch(
            "TCPA-09",
            comms,
            supporting_rows=supps,
            supporting_complete=True,
            supporting_ref="workpaper://single-item",
            apply_scope_to_all=True,
            scope_ref="workpaper://single-scope",
        )

    if test_id in {"TCPA-10", "TCPA-11"}:
        comms = [
            {
                "id": payload["id"],
                "caller_id": payload["caller_id"],
                "recipient_id": payload["recipient_id"],
                "channel": payload["channel"],
                "purpose": payload["purpose"],
                "occurred_at": payload["occurred_at"],
                "evidence_ref": payload["evidence_ref"],
            }
        ]
        dnc = [
            {
                "id": "DNC-SINGLE",
                "contact_id": payload["id"],
                "snapshot_at": payload["snapshot_at"],
                "checked_at": payload["checked_at"],
                "is_listed": "true" if payload.get("is_listed") else "false",
                "exception_status": payload.get("exception_status", "none"),
                "exception_evidence_ref": payload.get("exception_evidence_ref", ""),
                "evidence_ref": payload["dnc_ref"],
            }
        ]
        return run_procedure_batch(
            test_id,
            comms,
            supporting_rows=dnc,
            supporting_complete=True,
            supporting_ref="workpaper://single-item",
            apply_scope_to_all=True,
            scope_ref="workpaper://single-scope",
        )

    # TCPA-13
    comms = [
        {
            "id": payload["id"],
            "caller_id": payload["caller_id"],
            "recipient_id": payload["recipient_id"],
            "channel": payload["channel"],
            "purpose": payload["purpose"],
            "occurred_at": payload["occurred_at"],
            "recipient_timezone": payload["recipient_timezone"],
            "timezone_evidence_ref": payload["timezone_evidence_ref"],
            "evidence_ref": payload["evidence_ref"],
        }
    ]
    return run_procedure_batch(
        "TCPA-13",
        comms,
        apply_scope_to_all=True,
        scope_ref="workpaper://single-scope",
    )


def subject_of(result: dict) -> str:
    """Subject label for communication rows and population-level rows."""
    subject = result.get("subject_id")
    if subject:
        return str(subject)
    contact = result.get("contact_id")
    return str(contact) if contact else ""


def procedure_result_cards_html(result: dict) -> str:
    """Render clean bordered summary cards for one analytical result."""
    status = result["status"]
    bg, fg, border = STATUS_TONES.get(status, ("#f8fafc", "#334155", "#cbd5e1"))
    title = html.escape(STATUS_TITLES.get(status, status))
    subject = html.escape(subject_of(result))
    unit = html.escape(str(result.get("subject_type", "communication")).replace("_", " ").title())
    reason = html.escape(str(result.get("reason", "")))
    return (
        '<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:8px 0 14px;">'
        f'<div style="border:1px solid {border};border-radius:10px;padding:12px 14px;background:{bg};">'
        '<div style="font-size:0.75rem;color:#475569;text-transform:uppercase;letter-spacing:.05em;font-weight:600;">Disposition</div>'
        f'<div style="font-size:1.05rem;font-weight:700;color:{fg};margin-top:4px;line-height:1.3;">{title}</div>'
        "</div>"
        '<div style="border:1px solid #dce5eb;border-radius:10px;padding:12px 14px;background:#ffffff;">'
        '<div style="font-size:0.75rem;color:#475569;text-transform:uppercase;letter-spacing:.05em;font-weight:600;">Unit</div>'
        f'<div style="font-size:1.05rem;font-weight:700;color:#0f172a;margin-top:4px;line-height:1.3;">{unit}</div>'
        "</div>"
        '<div style="border:1px solid #dce5eb;border-radius:10px;padding:12px 14px;background:#ffffff;">'
        '<div style="font-size:0.75rem;color:#475569;text-transform:uppercase;letter-spacing:.05em;font-weight:600;">Subject</div>'
        f'<div style="font-size:0.95rem;font-weight:700;color:#0f172a;margin-top:4px;line-height:1.3;word-break:break-word;">{subject}</div>'
        "</div>"
        "</div>"
        '<div style="border:1px solid #dce5eb;border-radius:10px;padding:12px 14px;background:#f8fafc;margin-bottom:12px;">'
        '<div style="font-size:0.75rem;color:#475569;text-transform:uppercase;letter-spacing:.05em;font-weight:600;">Reason</div>'
        f'<div style="font-size:0.95rem;color:#0f172a;margin-top:4px;line-height:1.45;">{reason}</div>'
        "</div>"
    )
