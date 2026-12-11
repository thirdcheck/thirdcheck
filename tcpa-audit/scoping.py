"""Deterministic TCPA-01 audit scoping and test-recommendation engine."""

from __future__ import annotations

PHASE_ORDER = (
    "Audit Planning",
    "Data Validation",
    "Control Testing",
    "Reporting",
)

PHASE_BY_TEST = {
    "TCPA-01": "Audit Planning",
    "TCPA-28": "Audit Planning",
    "TCPA-02": "Data Validation",
    "TCPA-03": "Data Validation",
    "TCPA-29": "Reporting",
}

BUSINESS_UNIT_OPTIONS = (
    "Consumer Banking",
    "Credit Cards",
    "Mortgage",
    "Auto Lending",
    "Collections",
    "Wealth Management",
    "Commercial Banking",
)

CHANNEL_OPTIONS = ("Voice", "SMS", "Fax")

PURPOSE_OPTIONS = (
    "Marketing",
    "Servicing",
    "Fraud alerts",
    "Collections / Informational",
)

TECHNOLOGY_OPTIONS = (
    "Manual dialing",
    "Predictive dialing",
    "ATDS / automated dialing",
    "Prerecorded / artificial voice",
    "Unknown",
)

TRI_STATE_OPTIONS = ("Yes", "No", "Uncertain")
STATUS_OPTIONS = ("Include", "Exclude", "Review needed")


def procedure_phase(test_id: str) -> str:
    """Return the audit phase for a catalog or custom procedure."""
    if test_id in PHASE_BY_TEST:
        return PHASE_BY_TEST[test_id]
    return "Control Testing"


def default_scope_assessment() -> dict:
    """Start blank so the auditor enters engagement-specific facts instead of demo assumptions."""
    return {
        "answers": {
            "business_units": [],
            "other_business_units": "",
            "channels": [],
            "purposes": [],
            "technologies": [],
            "vendors_involved": "Uncertain",
            "exemptions_claimed": "Uncertain",
            "supporting_doc": "",
            "exclusions_notes": "",
        },
        "recommendations": {},
        "manual_overrides": {},
        "approved": False,
        "version": 0,
        "scope_ref": "",
        "confirmed_at": "",
        "confirmed_by": "",
        "history": [],
    }


def demo_scope_answers() -> dict:
    """Sample bank scope answers for trying out the scoping workflow."""
    return {
        "business_units": ["Consumer Banking", "Credit Cards"],
        "other_business_units": "",
        "channels": ["Voice", "SMS"],
        "purposes": ["Marketing", "Servicing", "Fraud alerts"],
        "technologies": [
            "Manual dialing",
            "Predictive dialing",
            "Prerecorded / artificial voice",
        ],
        "vendors_involved": "Yes",
        "exemptions_claimed": "Yes",
        "supporting_doc": "Legal memo #2026-014",
        "exclusions_notes": "Fax advertising is not used by Consumer Banking or Credit Cards.",
    }


def validate_scope_answers(answers: dict) -> list[str]:
    """Return a list of missing required scoping fields."""
    missing: list[str] = []
    units = answers.get("business_units") or []
    other_units = (answers.get("other_business_units") or "").strip()
    if not units and not other_units:
        missing.append("Business units")
    if not (answers.get("channels") or []):
        missing.append("Communication channels")
    if not (answers.get("purposes") or []):
        missing.append("Communication purpose")
    if not (answers.get("technologies") or []):
        missing.append("Technology used (select at least one or choose Unknown)")
    return missing


def _rec(test_id: str, status: str, reason: str) -> dict:
    return {
        "test_id": test_id,
        "phase": procedure_phase(test_id),
        "status": status,
        "reason": reason,
    }


def recommend_tests(answers: dict) -> dict[str, dict]:
    """Deterministically map TCPA-01 scoping answers to recommended test statuses."""
    channels = set(answers.get("channels") or [])
    purposes = set(answers.get("purposes") or [])
    technologies = set(answers.get("technologies") or [])
    vendors = answers.get("vendors_involved", "Uncertain")
    exemptions = answers.get("exemptions_claimed", "Uncertain")

    has_voice = "Voice" in channels
    has_sms = "SMS" in channels
    has_fax = "Fax" in channels
    has_voice_or_sms = has_voice or has_sms

    has_marketing = "Marketing" in purposes
    has_fraud = "Fraud alerts" in purposes

    tech_unknown = "Unknown" in technologies
    has_predictive = "Predictive dialing" in technologies
    has_atds = "ATDS / automated dialing" in technologies
    has_prerecorded = "Prerecorded / artificial voice" in technologies
    has_automated_tech = has_predictive or has_atds or has_prerecorded

    recs: dict[str, dict] = {}

    # Audit Planning
    recs["TCPA-01"] = _rec(
        "TCPA-01",
        "Include",
        "Completed in Audit Planning to define scope and generate the audit program",
    )
    recs["TCPA-28"] = _rec(
        "TCPA-28",
        "Include",
        "Confirm pack window and applicable federal or state overlays",
    )

    # Data Validation
    recs["TCPA-02"] = _rec("TCPA-02", "Include", "All selected populations")
    recs["TCPA-03"] = _rec(
        "TCPA-03",
        "Include" if has_voice_or_sms else "Review needed",
        "Classify communications by purpose and technology"
        if has_voice_or_sms
        else "No voice or SMS channel selected — confirm before excluding",
    )

    # Control Testing: Consent (TCPA-04, 05, 06, 20)
    recs["TCPA-04"] = _rec(
        "TCPA-04",
        "Include" if (has_automated_tech or has_marketing or has_voice_or_sms) else "Review needed",
        "Potential consent requirements"
        if (has_automated_tech or has_marketing or has_voice_or_sms)
        else "Confirm whether any in-scope channel requires prior consent",
    )
    recs["TCPA-05"] = _rec(
        "TCPA-05",
        "Include" if has_marketing else ("Review needed" if (has_automated_tech or tech_unknown) else "Exclude"),
        "Marketing activity — written consent disclosures and signatures"
        if has_marketing
        else (
            "Technology used is automated or unknown — confirm whether written consent applies"
            if (has_automated_tech or tech_unknown)
            else "No marketing or automated consent disclosures indicated"
        ),
    )
    if vendors == "Yes" and has_marketing:
        recs["TCPA-06"] = _rec("TCPA-06", "Include", "Vendors involved with marketing activity")
    elif vendors == "Uncertain" or (vendors == "Yes" and has_voice_or_sms):
        recs["TCPA-06"] = _rec(
            "TCPA-06",
            "Review needed",
            "Confirm whether third-party leads or affiliate consents are used",
        )
    else:
        recs["TCPA-06"] = _rec("TCPA-06", "Exclude", "No third-party lead or consent provenance indicated")

    # Control Testing: Revocation (TCPA-07, 08, 09)
    recs["TCPA-07"] = _rec(
        "TCPA-07",
        "Include" if has_voice_or_sms else "Review needed",
        "Revocation intake across in-scope voice/SMS channels"
        if has_voice_or_sms
        else "Confirm whether recipients can revoke consent on selected channels",
    )
    recs["TCPA-08"] = _rec(
        "TCPA-08",
        "Include" if has_voice_or_sms else "Review needed",
        "Revocation processing timeliness across in-scope channels"
        if has_voice_or_sms
        else "Confirm revocation processing requirements",
    )
    recs["TCPA-09"] = _rec(
        "TCPA-09",
        "Include" if has_voice_or_sms else "Review needed",
        "Prevent contacts after effective suppression"
        if has_voice_or_sms
        else "Confirm suppression controls for selected channels",
    )

    # Control Testing: DNC & Timing (TCPA-10, 11, 12, 13)
    recs["TCPA-10"] = _rec(
        "TCPA-10",
        "Include" if has_marketing else "Exclude",
        "Marketing activity" if has_marketing else "No marketing activity",
    )
    recs["TCPA-11"] = _rec(
        "TCPA-11",
        "Include" if has_marketing else "Exclude",
        "Marketing activity — national DNC registry freshness"
        if has_marketing
        else "No marketing activity",
    )
    recs["TCPA-12"] = _rec(
        "TCPA-12",
        "Include" if has_marketing else ("Review needed" if has_voice_or_sms else "Exclude"),
        "Marketing activity — internal DNC history and affiliate scope"
        if has_marketing
        else (
            "Confirm whether internal DNC lists apply to non-marketing outreach"
            if has_voice_or_sms
            else "No voice or SMS outreach selected"
        ),
    )
    recs["TCPA-13"] = _rec(
        "TCPA-13",
        "Include" if has_marketing else ("Review needed" if has_voice_or_sms else "Exclude"),
        "Marketing activity — recipient-local contact hours"
        if has_marketing
        else (
            "Confirm whether quiet-hours rules apply to selected outreach"
            if has_voice_or_sms
            else "No voice or SMS outreach selected"
        ),
    )

    # Control Testing: Content & Interactive Opt-Out (TCPA-14, 15)
    recs["TCPA-14"] = _rec(
        "TCPA-14",
        "Include" if (has_voice and (has_prerecorded or has_marketing)) else ("Review needed" if has_voice else "Exclude"),
        "Voice caller ID and callback disclosures"
        if (has_voice and (has_prerecorded or has_marketing))
        else (
            "Voice channel in scope — confirm caller ID disclosure applicability"
            if has_voice
            else "No voice activity"
        ),
    )
    recs["TCPA-15"] = _rec(
        "TCPA-15",
        "Include" if (has_voice and has_prerecorded) else ("Review needed" if (has_voice and tech_unknown) or has_voice else "Exclude"),
        "Prerecorded voice interactive opt-out mechanism"
        if (has_voice and has_prerecorded)
        else (
            "Voice channel in scope — confirm whether prerecorded messages are used"
            if has_voice
            else "No voice activity"
        ),
    )

    # Control Testing: Exemptions (TCPA-16, 17, 18, 19)
    recs["TCPA-16"] = _rec(
        "TCPA-16",
        "Include" if exemptions == "Yes" else ("Review needed" if exemptions == "Uncertain" else "Exclude"),
        "Exemptions claimed"
        if exemptions == "Yes"
        else (
            "Exemption claims uncertain — confirm before excluding"
            if exemptions == "Uncertain"
            else "No regulatory exemptions claimed"
        ),
    )
    fi_status = (
        "Include"
        if (exemptions == "Yes" or has_fraud)
        else ("Review needed" if exemptions == "Uncertain" else "Exclude")
    )
    fi_reason = (
        "Exemptions claimed"
        if exemptions == "Yes"
        else (
            "Fraud alerts in scope — confirm financial-institution exemption conditions"
            if has_fraud
            else (
                "Exemption claims uncertain — confirm before excluding"
                if exemptions == "Uncertain"
                else "No regulatory exemptions claimed"
            )
        )
    )
    recs["TCPA-17"] = _rec("TCPA-17", fi_status, fi_reason)
    recs["TCPA-18"] = _rec("TCPA-18", fi_status, fi_reason)
    recs["TCPA-19"] = _rec("TCPA-19", fi_status, fi_reason)

    # Control Testing: Reassigned numbers & Dialer (TCPA-20, 21, 22)
    recs["TCPA-20"] = _rec(
        "TCPA-20",
        "Include" if (has_automated_tech or has_voice_or_sms) else "Review needed",
        "Reassigned-number risk for outbound voice/SMS"
        if (has_automated_tech or has_voice_or_sms)
        else "Confirm reassigned-number exposure",
    )
    recs["TCPA-21"] = _rec(
        "TCPA-21",
        "Include" if (has_voice and has_predictive) else ("Review needed" if (has_voice and (has_atds or tech_unknown)) else "Exclude"),
        "Predictive dialing used — abandonment and latency"
        if (has_voice and has_predictive)
        else (
            "Voice dialing technology automated or unknown — confirm whether predictive dialing is used"
            if (has_voice and (has_atds or tech_unknown))
            else "No predictive dialing selected"
        ),
    )
    recs["TCPA-22"] = _rec(
        "TCPA-22",
        "Include" if (has_voice and (has_predictive or has_atds)) else ("Review needed" if has_voice else "Exclude"),
        "Automated voice dialing — unanswered calls and multiline rules"
        if (has_voice and (has_predictive or has_atds))
        else (
            "Voice channel in scope — confirm dialer and multiline configuration"
            if has_voice
            else "No voice activity"
        ),
    )

    # Control Testing: Fax (TCPA-23)
    recs["TCPA-23"] = _rec(
        "TCPA-23",
        "Include" if has_fax else "Exclude",
        "Fax activity in scope" if has_fax else "No fax activity",
    )

    # Control Testing: Governance, Vendors, Monitoring, Retention (TCPA-24, 25, 26, 27)
    recs["TCPA-24"] = _rec("TCPA-24", "Include", "Policy and staff readiness for in-scope units")
    recs["TCPA-25"] = _rec(
        "TCPA-25",
        "Include" if vendors == "Yes" else ("Review needed" if vendors == "Uncertain" else "Exclude"),
        "Vendors involved"
        if vendors == "Yes"
        else (
            "Vendor involvement uncertain — confirm before excluding"
            if vendors == "Uncertain"
            else "No third-party vendors involved"
        ),
    )
    recs["TCPA-26"] = _rec("TCPA-26", "Include", "Complaint monitoring and remediation feedback")
    recs["TCPA-27"] = _rec("TCPA-27", "Include", "Evidence retention and integrity")

    # Reporting
    recs["TCPA-29"] = _rec("TCPA-29", "Include", "Final finding validation and audit reporting")

    return recs


def scope_decision_for(scope_assessment: dict | None, test_id: str) -> dict:
    """Return the engagement-level TCPA-01 scope decision for a test."""
    if not scope_assessment:
        return {
            "approved": False,
            "status": None,
            "reason": "TCPA-01 scope has not been confirmed in Audit Planning.",
            "scope_ref": "",
            "supporting_doc": "",
            "can_inherit": False,
        }
    approved = bool(scope_assessment.get("approved"))
    answers = scope_assessment.get("answers") or {}
    supporting_doc = (answers.get("supporting_doc") or answers.get("approval_ref") or "").strip()
    scope_ref = (scope_assessment.get("scope_ref") or "").strip()
    if approved and not scope_ref:
        version = scope_assessment.get("version") or 1
        scope_ref = f"scope://tcpa-01/v{version}"
    rec = (scope_assessment.get("recommendations") or {}).get(test_id)
    status = rec.get("status") if rec else None
    reason = rec.get("reason", "") if rec else ""
    can_inherit = approved and bool(scope_ref) and status == "Include"
    return {
        "approved": approved,
        "status": status,
        "reason": reason,
        "scope_ref": scope_ref,
        "supporting_doc": supporting_doc,
        "can_inherit": can_inherit,
    }
