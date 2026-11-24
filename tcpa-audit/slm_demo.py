"""Optional local SLM helper for the tcpa-audit Streamlit prototype.

Keeps ``regaudit`` standard-library-only by isolating ``audit_llm`` imports here.
"""

from __future__ import annotations

import csv
import html
from datetime import datetime, timezone
from io import StringIO
from typing import Any

SLM_TESTS = ("TCPA-07", "TCPA-03")
SLM_DISPOSITIONS = (
    "Accepted suggestion",
    "Rejected / overridden",
    "Needs further evidence",
)
SLM_CHANNELS = ("sms", "voice_transcript", "email", "chat", "web_form", "letter")
SLM_DIRECTIONS = ("inbound", "outbound")
SLM_KEY_LABELS = {
    "TCPA-07": {"REVOCATION_SIGNAL"},
    "TCPA-03": {"MARKETING", "MIXED"},
}
LABEL_TITLES = {
    "REVOCATION_SIGNAL": "Revocation signal",
    "NO_REVOCATION": "No revocation",
    "MARKETING": "Marketing",
    "ACCOUNT_SERVICING": "Account servicing",
    "FRAUD_SECURITY": "Fraud / security",
    "INFORMATIONAL": "Informational",
    "MIXED": "Mixed content",
    "AMBIGUOUS": "Ambiguous",
    "INSUFFICIENT_CONTEXT": "Insufficient context",
    "INVALID": "Invalid output",
}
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
    """Render ``text`` safely inside a bordered quote card with ``span`` highlighted."""
    before, match, after = highlight_span_parts(text, span)
    if not match:
        body = html.escape(text)
    else:
        body = (
            f"{html.escape(before)}"
            "<mark style='background:#fff3a8;padding:1px 4px;border-radius:4px;"
            "font-weight:600;'>"
            f"{html.escape(match)}</mark>"
            f"{html.escape(after)}"
        )
    return (
        "<div style='background:#f8fbfd;border:1px solid #dce5eb;border-radius:10px;"
        "padding:14px 16px;font-size:0.95rem;line-height:1.55;color:#172b3a;"
        f"white-space:pre-wrap;'>{body}</div>"
    )


def summary_cards_html(analysis: dict[str, Any]) -> str:
    """Render clean non-truncating summary cards for label, review, and scope."""
    raw_label = str(analysis["label"])
    pretty_label = LABEL_TITLES.get(raw_label, raw_label)
    review_req = bool(analysis["review_required"])
    valid = bool(analysis["valid"])
    if not valid:
        review_title = "Invalid · Review required"
        review_bg, review_fg, review_border = "#fdecec", "#8f1d1d", "#f5c2c2"
    elif review_req:
        review_title = "Review required"
        review_bg, review_fg, review_border = "#fff8e1", "#7a5200", "#f3dfa2"
    else:
        review_title = "No review flag"
        review_bg, review_fg, review_border = "#eaf7ef", "#135d32", "#bfe5cd"

    cards = [
        (
            "Suggested label",
            f"<div style='font-size:1.15rem;font-weight:700;color:#102e42;'>"
            f"{html.escape(pretty_label)}</div>"
            f"<div style='font-size:0.75rem;color:#536675;font-family:monospace;"
            f"margin-top:3px;'>{html.escape(raw_label)}</div>",
            "#ffffff",
            "#dce5eb",
        ),
        (
            "Review routing",
            f"<div style='font-size:1.05rem;font-weight:700;color:{review_fg};'>"
            f"{html.escape(review_title)}</div>"
            "<div style='font-size:0.75rem;color:#536675;margin-top:3px;'>"
            "Auditor sign-off required</div>",
            review_bg,
            review_border,
        ),
    ]
    if analysis.get("task") == "revocation_intent":
        scope = analysis.get("requested_scope") or "—"
        channels = ", ".join(analysis.get("requested_channels") or []) or "none named"
        cards.append(
            (
                "Scope & channels",
                f"<div style='font-size:1.0rem;font-weight:600;color:#102e42;'>"
                f"{html.escape(str(scope))}</div>"
                f"<div style='font-size:0.78rem;color:#536675;margin-top:3px;'>"
                f"Channels: {html.escape(channels)}</div>",
                "#ffffff",
                "#dce5eb",
            )
        )
    items = "".join(
        f"<div style='flex:1;min-width:170px;background:{bg};"
        f"border:1px solid {border};border-radius:12px;padding:12px 15px;'>"
        f"<div style='font-size:0.75rem;color:#536675;margin-bottom:4px;'>"
        f"{html.escape(title)}</div>{inner}</div>"
        for title, inner, bg, border in cards
    )
    return (
        "<div style='display:flex;flex-wrap:wrap;gap:12px;margin:8px 0 14px;'>"
        f"{items}</div>"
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


def prepare_slm_batch_rows(
    records: list[dict[str, str]],
    mapping: dict[str, str],
    *,
    default_channel: str = "sms",
    default_direction: str = "inbound",
) -> list[dict[str, Any]]:
    """Map uploaded CSV records into SLM evidence items after validation."""
    text_col = (mapping.get("text") or "").strip()
    if not text_col:
        raise ValueError("Map the communication text column before processing.")
    selected = [col.strip() for col in mapping.values() if col and col.strip()]
    if len(set(selected)) != len(selected):
        raise ValueError("Map each CSV column to at most one evidence field.")
    if default_channel not in SLM_CHANNELS:
        raise ValueError(f"Unsupported default channel: {default_channel}")
    if default_direction not in SLM_DIRECTIONS:
        raise ValueError(f"Unsupported default direction: {default_direction}")

    prepared: list[dict[str, Any]] = []
    for idx, row in enumerate(records, start=1):
        ref_col = (mapping.get("input_ref") or "").strip()
        chan_col = (mapping.get("channel") or "").strip()
        dir_col = (mapping.get("direction") or "").strip()
        ctx_col = (mapping.get("context") or "").strip()

        raw_channel = (row.get(chan_col, "") if chan_col else "").strip().lower()
        channel = raw_channel or default_channel
        if channel not in SLM_CHANNELS:
            raise ValueError(
                f"Row {idx}: channel {channel!r} must be one of "
                f"{', '.join(SLM_CHANNELS)}."
            )
        raw_dir = (row.get(dir_col, "") if dir_col else "").strip().lower()
        direction = raw_dir or default_direction
        if direction not in SLM_DIRECTIONS:
            raise ValueError(
                f"Row {idx}: direction {direction!r} must be inbound or outbound."
            )
        ref = (row.get(ref_col, "") if ref_col else "").strip() or f"row-{idx}"
        context = (row.get(ctx_col, "") if ctx_col else "").strip() or None
        text = row.get(text_col, "")
        prepared.append(
            {
                "row_number": idx,
                "input_ref": ref,
                "channel": channel,
                "direction": direction,
                "context": context,
                "text": text,
            }
        )
    return prepared


def score_slm_batch(
    task_id: str,
    rows: list[dict[str, Any]],
    *,
    analyzer: Any = None,
    on_progress: Any = None,
) -> list[dict[str, Any]]:
    """Run SLM inference row by row and always route empty/invalid rows to review."""
    fn = analyzer or run_evidence_analysis
    results: list[dict[str, Any]] = []
    total = len(rows)
    for idx, row in enumerate(rows, start=1):
        text = str(row.get("text") or "")
        if not text.strip():
            item = {
                "schema_version": "evidence_v1",
                "task": "revocation_intent"
                if task_id == "TCPA-07"
                else "message_purpose",
                "tcpa_test_id": task_id,
                "valid": False,
                "label": "INVALID",
                "evidence_span": None,
                "requested_scope": None,
                "requested_channels": [],
                "review_required": True,
                "violations": ["communication text is empty"],
                "raw_output": "",
                "model_repo": "",
                "model_revision": "",
                "model_file": "",
                "input_ref": row["input_ref"],
            }
        else:
            item = fn(
                task_id,
                text,
                {
                    "channel": row["channel"],
                    "direction": row["direction"],
                    "context": row.get("context"),
                    "input_ref": row["input_ref"],
                },
            )
        results.append(
            {
                **item,
                "row_number": row["row_number"],
                "channel": row["channel"],
                "direction": row["direction"],
                "context": row.get("context") or "",
                "text": text,
            }
        )
        if on_progress is not None:
            on_progress(idx, total)
    return results


def batch_summary(task_id: str, results: list[dict[str, Any]]) -> dict[str, int]:
    """Summarize counts for a batch SLM scoring run."""
    keys = SLM_KEY_LABELS.get(task_id, set())
    return {
        "total": len(results),
        "key_hits": sum(1 for r in results if r["label"] in keys),
        "review_required": sum(1 for r in results if r["review_required"]),
        "invalid": sum(1 for r in results if not r["valid"]),
    }


def sample_batch_rows(task_id: str) -> list[dict[str, str]]:
    """Return fictional CSV sample rows with realistic non-identical headings."""
    return [
        {
            "message_id": item["input_ref"],
            "source_channel": item["channel"],
            "direction": item["direction"],
            "prior_message": item["context"],
            "message_body": item["text"],
        }
        for item in SLM_SAMPLES[task_id]
    ]


def revocation_intake_csv(reviews: list[dict[str, Any]]) -> bytes:
    """Export accepted TCPA-07 review decisions as inbound_messages columns.

    REVOCATION_SIGNAL becomes the engine label REVOCATION only when the reviewer
    accepted the suggestion. Other decisions stay pending so the deterministic
    check cannot treat a raw model label as a fact.
    """
    fields = [
        "id",
        "caller_id",
        "recipient_id",
        "channel",
        "received_at",
        "evidence_ref",
        "revocation_label",
        "revocation_review_status",
        "revocation_evidence_ref",
        "revocation_scope",
        "requested_channels",
    ]
    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    for index, review in enumerate(reviews, start=1):
        if review.get("tcpa_test_id") != "TCPA-07":
            continue
        analysis = review.get("analysis") or {}
        label = analysis.get("label") or ""
        accepted = review.get("disposition") == "Accepted suggestion"
        if accepted and label == "REVOCATION_SIGNAL":
            engine_label, status = "REVOCATION", "approved"
        elif accepted and label in {"NO_REVOCATION", "AMBIGUOUS", "REVOCATION"}:
            engine_label, status = label, "approved"
        else:
            engine_label = "" if label in {"", "INVALID"} else label
            status = "pending"
        scope = analysis.get("requested_scope") or ""
        if scope == "unspecified":
            scope = ""
        channels = analysis.get("requested_channels") or []
        writer.writerow(
            {
                "id": f"IN-REVIEW-{index}",
                "caller_id": "",
                "recipient_id": "",
                "channel": analysis.get("channel") or "",
                "received_at": "",
                "evidence_ref": review.get("input_ref") or "",
                "revocation_label": engine_label,
                "revocation_review_status": status,
                "revocation_evidence_ref": review.get("input_ref") or "",
                "revocation_scope": scope,
                "requested_channels": ";".join(channels),
            }
        )
    return buffer.getvalue().encode()
