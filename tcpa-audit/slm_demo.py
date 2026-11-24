"""Optional local SLM helper for the tcpa-audit Streamlit prototype.

Keeps ``regaudit`` standard-library-only by isolating ``audit_llm`` imports here.
"""

from __future__ import annotations

import html
from datetime import datetime, timezone
from typing import Any

SLM_TESTS = ("TCPA-07", "TCPA-03")
SLM_DISPOSITIONS = (
    "Accepted suggestion",
    "Rejected / overridden",
    "Needs further evidence",
)
SLM_CHANNELS = ("sms", "voice_transcript", "email", "chat", "web_form", "letter")
SLM_SAMPLES = {
    "TCPA-07": [
        {
            "name": "Direct STOP keyword",
            "input_ref": "synthetic://tcpa-07/stop-1",
            "channel": "sms",
            "direction": "inbound",
            "context": "Bank: Your card payment is due Friday. Reply HELP for info.",
            "text": "STOP",
        },
        {
            "name": "Partial scope (keep fraud alerts)",
            "input_ref": "synthetic://tcpa-07/partial-2",
            "channel": "sms",
            "direction": "inbound",
            "context": "",
            "text": "Opt me out of all messages but keep fraud alerts.",
        },
        {
            "name": "Frustration / ambiguous complaint",
            "input_ref": "synthetic://tcpa-07/ambiguous-3",
            "channel": "voice_transcript",
            "direction": "inbound",
            "context": "",
            "text": "Why do you keep calling me at dinner every single week?",
        },
    ],
    "TCPA-03": [
        {
            "name": "Account servicing balance alert",
            "input_ref": "synthetic://tcpa-03/servicing-1",
            "channel": "sms",
            "direction": "outbound",
            "context": "",
            "text": "Your checking account balance is $412.18 as of Oct 15.",
        },
        {
            "name": "Mixed servicing + promotional offer",
            "input_ref": "synthetic://tcpa-03/mixed-2",
            "channel": "sms",
            "direction": "outbound",
            "context": "",
            "text": "Your payment of $150.00 was received. Open a CD at 4.5% APY today!",
        },
        {
            "name": "Direct marketing promotion",
            "input_ref": "synthetic://tcpa-03/marketing-3",
            "channel": "email",
            "direction": "outbound",
            "context": "",
            "text": "Refinance your auto loan this month and earn a $200 cash bonus.",
        },
    ],
}


def slm_available() -> bool:
    """Return True when the optional ``audit_llm`` package can be imported."""
    try:
        import audit_llm  # noqa: F401
    except ImportError:
        return False
    return True


def run_evidence_analysis(
    task_id: str, text: str, metadata: dict[str, Any]
) -> dict[str, Any]:
    """Call ``audit_llm.analyze_evidence`` and return a plain JSON-safe dict."""
    from audit_llm import analyze_evidence

    result = analyze_evidence(task_id, text, metadata)
    out = result.output
    return {
        "schema_version": result.schema_version,
        "task": result.task,
        "tcpa_test_id": result.tcpa_test_id,
        "valid": result.valid,
        "label": result.label,
        "evidence_span": result.evidence_span,
        "requested_scope": getattr(out, "requested_scope", None) if out else None,
        "requested_channels": (
            list(getattr(out, "requested_channels", [])) if out else []
        ),
        "review_required": result.review_required or not result.valid,
        "violations": list(result.violations),
        "raw_output": result.raw_output,
        "model_repo": result.model_repo,
        "model_revision": result.model_revision,
        "model_file": result.model_file,
        "input_ref": result.input_ref,
    }


def highlight_span_parts(text: str, span: str | None) -> tuple[str, str, str]:
    """Split ``text`` around the first occurrence of ``span`` if present."""
    if not span:
        return (text, "", "")
    idx = text.find(span)
    if idx < 0:
        return (text, "", "")
    return (text[:idx], span, text[idx + len(span) :])


def highlighted_html(text: str, span: str | None) -> str:
    """Render ``text`` safely as HTML with ``span`` highlighted."""
    before, match, after = highlight_span_parts(text, span)
    if not match:
        return f"<p style='margin:0;white-space:pre-wrap;'>{html.escape(text)}</p>"
    return (
        "<p style='margin:0;white-space:pre-wrap;'>"
        f"{html.escape(before)}"
        "<mark style='background:#fff3a8;padding:1px 3px;border-radius:3px;'>"
        f"{html.escape(match)}</mark>"
        f"{html.escape(after)}</p>"
    )


def build_slm_review_record(
    analysis: dict[str, Any],
    disposition: str,
    reviewer: str,
    note: str,
) -> dict[str, Any]:
    """Build an immutable auditor review entry for an SLM suggestion."""
    if disposition not in SLM_DISPOSITIONS:
        raise ValueError("Unknown SLM review disposition")
    if not reviewer.strip() or not note.strip():
        raise ValueError("Enter a reviewer name and rationale before saving.")
    return {
        "tcpa_test_id": analysis["tcpa_test_id"],
        "input_ref": analysis.get("input_ref") or "",
        "disposition": disposition,
        "reviewer": reviewer.strip(),
        "note": note.strip(),
        "suggested_label": analysis["label"],
        "valid": analysis["valid"],
        "review_required": analysis["review_required"],
        "model_repo": analysis["model_repo"],
        "model_revision": analysis["model_revision"],
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "analysis": dict(analysis),
    }
