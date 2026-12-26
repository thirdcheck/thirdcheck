"""Optional local SLM helper for the thirdcheck Streamlit prototype.

Keeps ``thirdcheck`` standard-library-only by isolating ``thirdcheck.ai`` imports here.
"""

from __future__ import annotations

import csv
import time
from datetime import datetime, timezone
from io import StringIO
from typing import Any

from thirdcheck.app.plain_text import html_text

SLM_TESTS = ("TCPA-07", "TCPA-03")
SLM_DISPOSITIONS = (
    "Awaiting review",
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
            "name": "STOP matched to a recorded case",
            "input_ref": "msg://stop-ok",
            "channel": "sms",
            "direction": "inbound",
            "context": "Inbound STOP-OK · case R-STOP-OK on file",
            "text": "STOP",
        },
        {
            "name": "STOP with no recorded case",
            "input_ref": "msg://stop-miss",
            "channel": "sms",
            "direction": "inbound",
            "context": "Inbound STOP-MISS · no case on file",
            "text": "STOP",
        },
        {
            "name": "Stop all channels but keep fraud alerts",
            "input_ref": "msg://partial-narrow",
            "channel": "sms",
            "direction": "inbound",
            "context": "Case R-PARTIAL covers voice marketing only",
            "text": "Please stop all calls and texts. Keep fraud alerts only.",
        },
        {
            "name": "Thanks / no revocation",
            "input_ref": "msg://thanks-none",
            "channel": "sms",
            "direction": "inbound",
            "context": "",
            "text": "Thanks for the balance alert.",
        },
        {
            "name": "Dinner complaint / ambiguous",
            "input_ref": "msg://ambig-dinner",
            "channel": "voice_transcript",
            "direction": "inbound",
            "context": "",
            "text": "Why do you keep calling me at dinner every single week?",
        },
    ],
    "TCPA-03": [
        {
            "name": "Balance alert matches the alert campaign",
            "input_ref": "msg://alert-ok",
            "channel": "sms",
            "direction": "outbound",
            "context": "Campaign CAMP-ALERT · registered servicing / live",
            "text": "Your checking account ending 4412 has a balance of $412.18 as of October 15.",
        },
        {
            "name": "Mixed servicing + CD offer on alert campaign",
            "input_ref": "msg://alert-mix",
            "channel": "sms",
            "direction": "outbound",
            "context": "Campaign CAMP-ALERT · recorded purpose servicing",
            "text": "Your payment of $150.00 posted today. Open a 12-month CD at 4.5% APY before Friday.",
        },
        {
            "name": "Refinance promo recorded as servicing",
            "input_ref": "msg://alert-mkt",
            "channel": "sms",
            "direction": "outbound",
            "context": "Campaign CAMP-ALERT · recorded purpose servicing",
            "text": "Refinance your auto loan this month and earn a $200 statement credit.",
        },
        {
            "name": "Mortgage promo on promo campaign",
            "input_ref": "msg://promo-ok",
            "channel": "sms",
            "direction": "outbound",
            "context": "Campaign CAMP-PROMO · registered marketing / prerecorded",
            "text": "Limited-time offer: refinance your mortgage and lock a rate starting at 5.99% APR.",
        },
    ],
}


def slm_available() -> bool:
    """Return True when the optional ``ai`` components are installed."""
    try:
        import huggingface_hub  # noqa: F401

        import thirdcheck.ai.local_model  # noqa: F401
    except ImportError:
        return False
    return True


def _evidence_model():
    """Reuse the process model client and allow a slow row up to five minutes."""
    import thirdcheck.ai.local_model as local_model

    if local_model._DEFAULT_MODEL is None:
        local_model._DEFAULT_MODEL = local_model.LocalEvidenceModel(request_timeout=300.0)
    else:
        local_model._DEFAULT_MODEL.request_timeout = 300.0
    return local_model._DEFAULT_MODEL


def _timed_out(exc: BaseException) -> bool:
    return isinstance(exc, TimeoutError) or "timed out" in str(exc).lower()


def run_evidence_analysis(
    task_id: str, text: str, metadata: dict[str, Any]
) -> dict[str, Any]:
    """Ask the local model and return a plain JSON-safe dict."""
    from thirdcheck.ai.local_model import analyze_evidence

    result = analyze_evidence(task_id, text, metadata, model=_evidence_model())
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
        body = html_text(text)
    else:
        body = (
            f"{html_text(before)}"
            "<mark style='background:#fff3a8;padding:1px 4px;border-radius:4px;"
            "font-weight:600;'>"
            f"{html_text(match)}</mark>"
            f"{html_text(after)}"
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
            f"{html_text(pretty_label)}</div>"
            f"<div style='font-size:0.75rem;color:#536675;font-family:monospace;"
            f"margin-top:3px;'>{html_text(raw_label)}</div>",
            "#ffffff",
            "#dce5eb",
        ),
        (
            "Review routing",
            f"<div style='font-size:1.05rem;font-weight:700;color:{review_fg};'>"
            f"{html_text(review_title)}</div>"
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
                f"{html_text(str(scope))}</div>"
                f"<div style='font-size:0.78rem;color:#536675;margin-top:3px;'>"
                f"Channels: {html_text(channels)}</div>",
                "#ffffff",
                "#dce5eb",
            )
        )
    items = "".join(
        f"<div style='flex:1;min-width:170px;background:{bg};"
        f"border:1px solid {border};border-radius:12px;padding:12px 15px;'>"
        f"<div style='font-size:0.75rem;color:#536675;margin-bottom:4px;'>"
        f"{html_text(title)}</div>{inner}</div>"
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


EXTRACTION_BATCH_SIZE = 100


def extraction_batches(
    rows: list[dict[str, Any]], batch_size: int = EXTRACTION_BATCH_SIZE
) -> list[list[dict[str, Any]]]:
    """Split extraction input into consecutive batches of at most ``batch_size`` rows."""
    if batch_size < 1:
        raise ValueError("Batch size must be at least 1.")
    return [rows[start : start + batch_size] for start in range(0, len(rows), batch_size)]


def message_key(row: dict[str, Any]) -> tuple[str, ...]:
    """Everything the model is shown. Rows that match get the same answer."""
    return tuple(str(row.get(key) or "") for key in ("text", "channel", "direction", "context"))


def new_messages_after(rows: list[dict[str, Any]]) -> list[int]:
    """For each position, count the different messages first seen from there on."""
    seen: set[tuple[str, ...]] = set()
    first = []
    for row in rows:
        key = message_key(row)
        first.append(bool(key[0].strip()) and key not in seen)
        seen.add(key)
    counts = [0]
    for is_new in reversed(first):
        counts.append(counts[-1] + is_new)
    return counts[::-1]


def score_slm_batch(
    task_id: str,
    rows: list[dict[str, Any]],
    *,
    analyzer: Any = None,
    on_progress: Any = None,
    on_result: Any = None,
    known: Any = (),
) -> list[dict[str, Any]]:
    """Run SLM inference row by row and always route empty/invalid rows to review.

    The model gives the same answer to the same message, so repeats of a message in
    ``rows`` or ``known`` reuse it. ``reused_from_row`` records where it came from.
    """
    answered: dict[tuple[str, ...], dict[str, Any]] = {}
    for earlier in known:
        answered.setdefault(message_key(earlier), earlier)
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
        elif message_key(row) in answered:
            earlier = answered[message_key(row)]
            item = {
                **earlier,
                "input_ref": row["input_ref"],
                "reused_from_row": earlier.get("reused_from_row") or earlier["row_number"],
            }
        else:
            metadata = {
                "channel": row["channel"],
                "direction": row["direction"],
                "context": row.get("context"),
                "input_ref": row["input_ref"],
            }
            item = None
            for attempt in range(3):
                try:
                    item = fn(task_id, text, metadata)
                    break
                except Exception as exc:
                    if not _timed_out(exc) or attempt == 2:
                        raise
                    time.sleep(2)
            if item is None:
                raise RuntimeError(f"No label was returned for row {row['row_number']}.")
        result = {
            **item,
            "row_number": row["row_number"],
            "channel": row["channel"],
            "direction": row["direction"],
            "context": row.get("context") or "",
            "text": text,
        }
        results.append(result)
        answered.setdefault(message_key(result), result)
        if on_result is not None:
            on_result(result)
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


def engine_label_from_suggestion(
    task_id: str, suggestion: dict[str, Any], disposition: str
) -> dict[str, str]:
    """Translate one reviewed SLM suggestion into columns the executor accepts.

    Only ``Accepted suggestion`` becomes an approved fact. Rejected or unfinished
    reviews stay pending so a raw model label cannot clear a finding.
    """
    if task_id not in SLM_TESTS:
        raise ValueError(f"Unsupported combined procedure: {task_id}")
    if disposition not in SLM_DISPOSITIONS:
        raise ValueError("Unknown SLM review disposition")
    label = str(suggestion.get("label") or "")
    accepted = disposition == "Accepted suggestion" and bool(suggestion.get("valid"))
    if task_id == "TCPA-03":
        if accepted and label not in {"", "INVALID", "AMBIGUOUS", "INSUFFICIENT_CONTEXT"}:
            return {"purpose_label": label, "purpose_review_status": "approved"}
        return {
            "purpose_label": "" if label in {"", "INVALID"} else label,
            "purpose_review_status": "pending",
        }

    scope = suggestion.get("requested_scope") or ""
    if scope == "unspecified":
        scope = ""
    channels = ";".join(suggestion.get("requested_channels") or [])
    ref = str(suggestion.get("input_ref") or "")
    if accepted and label == "REVOCATION_SIGNAL":
        engine_label, status = "REVOCATION", "approved"
    elif accepted and label in {"NO_REVOCATION", "AMBIGUOUS", "REVOCATION"}:
        engine_label, status = label, "approved"
    else:
        engine_label = "" if label in {"", "INVALID"} else label
        status = "pending"
    return {
        "revocation_label": engine_label,
        "revocation_review_status": status,
        "revocation_evidence_ref": ref if status == "approved" else ref,
        "revocation_scope": scope,
        "requested_channels": channels,
    }


def default_review_disposition(suggestion: dict[str, Any]) -> str:
    """Choose the starting auditor decision for one suggestion."""
    if not suggestion.get("valid") or suggestion.get("review_required"):
        return "Needs further evidence"
    if suggestion.get("label") in {"AMBIGUOUS", "INSUFFICIENT_CONTEXT", "INVALID"}:
        return "Needs further evidence"
    return "Awaiting review"


def apply_review_decisions(
    task_id: str,
    population_rows: list[dict[str, Any]],
    suggestions: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Copy population rows and stamp reviewed labels from SLM suggestions.

    ``decisions`` entries need ``row_number`` and ``decision``. Suggestions are
    matched on ``row_number``. Rows without a decision stay pending.
    """
    if len(population_rows) != len(suggestions):
        raise ValueError("Each population row needs exactly one SLM suggestion.")
    by_row = {int(item["row_number"]): item for item in suggestions}
    decision_by_row = {
        int(item["row_number"]): str(item.get("decision") or "")
        for item in decisions
    }
    labeled: list[dict[str, Any]] = []
    for index, row in enumerate(population_rows, start=1):
        suggestion = by_row.get(index)
        if suggestion is None:
            raise ValueError(f"Missing SLM suggestion for row {index}.")
        disposition = decision_by_row.get(index) or "Awaiting review"
        stamped = dict(row)
        stamped.update(engine_label_from_suggestion(task_id, suggestion, disposition))
        labeled.append(stamped)
    return labeled


COMBINED_OPTIONAL_FIELDS = {
    "TCPA-03": {"purpose_label", "purpose_review_status"},
    "TCPA-07": {
        "revocation_label",
        "revocation_review_status",
        "revocation_evidence_ref",
        "revocation_scope",
        "requested_channels",
    },
}


def combined_population_fields(
    field_specs: list[tuple[str, str, bool]], task_id: str
) -> list[tuple[str, str, bool]]:
    """Mark label/review columns optional so the SLM+review step can fill them."""
    optional = COMBINED_OPTIONAL_FIELDS[task_id]
    return [
        (key, label, False if key in optional else required)
        for key, label, required in field_specs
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
        stamped = engine_label_from_suggestion(
            "TCPA-07",
            analysis,
            review.get("disposition") or "Needs further evidence",
        )
        writer.writerow(
            {
                "id": f"IN-REVIEW-{index}",
                "caller_id": "",
                "recipient_id": "",
                "channel": analysis.get("channel") or "",
                "received_at": "",
                "evidence_ref": review.get("input_ref") or "",
                **stamped,
            }
        )
    return buffer.getvalue().encode()
