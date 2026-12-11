"""Local model assist for TCPA-03 / TCPA-07 inside the auditor workspace.

Two-step flow only: extract labels, then compare / flag exceptions.
No Single item tab.
"""

from __future__ import annotations

import hashlib
import json

import pandas as pd
import streamlit as st

from procedure_runner import (
    PROCEDURE_SPECS,
    STATUS_TITLES,
    prepare_procedure_rows,
    procedure_result_cards_html,
    run_procedure_batch,
    sample_csv_downloads,
    subject_of,
)
from regaudit.workspace import read_table
from slm_demo import (
    SLM_CHANNELS,
    SLM_DISPOSITIONS,
    SLM_SAMPLES,
    apply_review_decisions,
    batch_summary,
    build_slm_review_record,
    combined_population_fields,
    default_review_disposition,
    highlighted_html,
    revocation_intake_csv,
    run_evidence_analysis,
    score_slm_batch,
    slm_available,
    summary_cards_html,
)

if "combined_pipeline" not in st.session_state:
    st.session_state.combined_pipeline = {}
if "slm_reviews" not in st.session_state:
    st.session_state.slm_reviews = []


def map_procedure_upload(uploaded, fields, key_prefix):
    headers, records = read_table(uploaded.getvalue(), uploaded.name)
    stamp = hashlib.sha256(uploaded.getvalue()).hexdigest()[:12]
    mapping = {}
    cols = st.columns(2)
    for idx, (field_key, field_label, is_req) in enumerate(fields):
        placeholder = "— Select column —" if is_req else "— Not mapped —"
        options = [placeholder] + headers
        default_idx = options.index(field_key) if field_key in headers else 0
        choice = cols[idx % 2].selectbox(
            field_label,
            options,
            index=default_idx,
            key=f"{key_prefix}_{stamp}_{field_key}",
        )
        mapping[field_key] = "" if choice == placeholder else choice
    return prepare_procedure_rows(records, mapping, fields)


def render_combined_pipeline_results(task_id, pipeline):
    report = pipeline.get("report")
    if not report:
        return
    res_list = report["results"]
    summary_counts = report["summary"]
    st.subheader("4. Deterministic result view")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Subjects evaluated", len(res_list))
    m2.metric("No exception", summary_counts.get("NO_EXCEPTION", 0))
    m3.metric("Potential exceptions", summary_counts.get("POTENTIAL_EXCEPTION", 0))
    m4.metric(
        "Missing / Review",
        summary_counts.get("INSUFFICIENT_DATA", 0)
        + summary_counts.get("REVIEW_REQUIRED", 0),
    )
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Subject": subject_of(row),
                    "Unit": row.get("subject_type", "communication"),
                    "Result": STATUS_TITLES.get(row["status"], row["status"]),
                    "Reason": row["reason"],
                    "Evidence refs": "; ".join(row.get("evidence_refs", [])),
                }
                for row in res_list
            ]
        ),
        hide_index=True,
        width="stretch",
    )
    inspect_choices = {
        f"{subject_of(row)} · {STATUS_TITLES.get(row['status'], row['status'])}": row
        for row in res_list
    }
    if inspect_choices:
        chosen_label = st.selectbox(
            "Inspect a result",
            list(inspect_choices),
            key=f"combined_inspect_{task_id}",
        )
        chosen = inspect_choices[chosen_label]
        st.markdown(procedure_result_cards_html(chosen), unsafe_allow_html=True)


TWO_STEP_COPY = {
    "TCPA-03": {
        "intro": (
            "Two steps only: extract purpose and technology labels, then compare "
            "them to the bank's campaign register and flag disagreements."
        ),
        "step1": "Step 1 — Extract purpose and technology labels",
        "step1_help": (
            "Upload communications and the campaign register. Map technology from "
            "your source data. The model proposes purpose from the message text; "
            "accept, reject, or send each row for more evidence."
        ),
        "extract_btn": "Extract labels for {n} row(s)",
        "step2": "Step 2 — Compare to campaign register and flag exceptions",
        "score_btn": "Compare to register and flag exceptions",
    },
    "TCPA-07": {
        "intro": (
            "Two steps only: extract revocation labels from inbound messages, then "
            "match cases and flag exceptions."
        ),
        "step1": "Step 1 — Extract revocation labels",
        "step1_help": (
            "Upload inbound messages. The model proposes a revocation label from "
            "the message text; accept, reject, or send each row for more evidence."
        ),
        "extract_btn": "Extract labels for {n} row(s)",
        "step2": "Step 2 — Match cases and flag exceptions",
        "score_btn": "Match cases and flag exceptions",
    },
}


def render_slm_review(task_id, on_scored=None):
    st.session_state.slm_task_id = task_id
    copy = TWO_STEP_COPY[task_id]
    if not slm_available():
        st.warning(
            "Optional `audit-llm` extra is not installed in this environment. Install `../audit-llm` alongside `regaudit[app]` to run local SLM inference. The core `regaudit` engine requires no model dependency."
        )
    else:
        st.caption(
            "Private dev build · Qwen3-4B Q4_K_M with GBNF grammar constraints (`audit_llm.analyze_evidence`). Suggestions never clear a finding automatically."
        )
    st.info(copy["intro"])

    spec = PROCEDURE_SPECS[task_id]
    downloads = sample_csv_downloads(task_id)
    dl_cols = st.columns(min(3, len(downloads)) or 1)
    for col, (btn_label, fname, payload) in zip(dl_cols, downloads):
        col.download_button(
            btn_label,
            payload,
            fname,
            "text/csv",
            width="stretch",
            key=f"combined_dl_{task_id}_{fname}",
        )

    st.subheader(copy["step1"])
    st.caption(copy["step1_help"])
    up_primary = st.file_uploader(
        spec.get("primary_label", "Upload population CSV (required)"),
        type=["csv"],
        key=f"combined_primary_{task_id}",
    )
    up_supp = None
    supp_complete = True
    supp_ref = "workpaper://batch-reconciliation"
    if spec["supporting_table"]:
        s1, s2 = st.columns([1.2, 1])
        up_supp = s1.file_uploader(
            f"Upload {spec['supporting_label']} (optional)",
            type=["csv"],
            key=f"combined_supp_{task_id}",
        )
        with s2:
            supp_complete = st.checkbox(
                f"Mark {spec['supporting_table'].replace('_', ' ')} complete (reconciled)",
                value=True,
                key=f"combined_supp_complete_{task_id}",
            )
            supp_ref = st.text_input(
                "Completeness evidence reference",
                value="workpaper://batch-reconciliation",
                key=f"combined_supp_ref_{task_id}",
            )

    if up_primary:
        try:
            headers, records = read_table(up_primary.getvalue(), up_primary.name)
        except (ValueError, UnicodeError) as exc:
            st.error(str(exc))
        else:
            if not records:
                st.warning("The uploaded CSV has headers but no data rows.")
            else:
                stamp = hashlib.sha256(up_primary.getvalue()).hexdigest()[:12]
                st.markdown("**Map columns**")
                st.caption(
                    f"{len(records)} row(s) from `{up_primary.name}`. Purpose/revocation "
                    "label columns are optional — Step 1 fills them after review."
                )
                field_specs = combined_population_fields(
                    spec["primary_fields"], task_id
                )
                mapping: dict[str, str] = {}
                cols = st.columns(2)
                for idx, (field_key, field_label, is_req) in enumerate(field_specs):
                    placeholder = (
                        "— Select column —" if is_req else "— Not mapped —"
                    )
                    options = [placeholder] + headers
                    default_idx = (
                        options.index(field_key) if field_key in headers else 0
                    )
                    choice = cols[idx % 2].selectbox(
                        field_label,
                        options,
                        index=default_idx,
                        key=f"combined_map_{task_id}_{stamp}_{field_key}",
                    )
                    mapping[field_key] = "" if choice == placeholder else choice

                text_options = ["— Select message text —"] + headers
                text_default = 0
                for candidate in ("message_text", "message_body", "text"):
                    if candidate in headers:
                        text_default = text_options.index(candidate)
                        break
                text_choice = st.selectbox(
                    "Message / transcript text (required for extraction)",
                    text_options,
                    index=text_default,
                    key=f"combined_text_{task_id}_{stamp}",
                )
                default_direction = "inbound" if task_id == "TCPA-07" else "outbound"

                prepared_population = None
                prepared_evidence = None
                prepared_supp: list[dict] = []
                map_error = None
                try:
                    prepared_population = prepare_procedure_rows(
                        records, mapping, field_specs
                    )
                    if text_choice == text_options[0]:
                        raise ValueError(
                            "Map the message text column before extracting labels."
                        )
                    evidence_records = []
                    for idx, row in enumerate(records, start=1):
                        evidence_records.append(
                            {
                                "row_number": idx,
                                "input_ref": prepared_population[idx - 1].get(
                                    "evidence_ref"
                                )
                                or prepared_population[idx - 1].get("id")
                                or f"row-{idx}",
                                "channel": prepared_population[idx - 1].get(
                                    "channel"
                                )
                                or "sms",
                                "direction": default_direction,
                                "context": None,
                                "text": row.get(text_choice, ""),
                            }
                        )
                    channel_fix = {
                        "sms": "sms",
                        "voice": "voice_transcript",
                        "email": "email",
                        "chat": "chat",
                        "web_form": "web_form",
                        "letter": "letter",
                    }
                    for item in evidence_records:
                        raw = str(item["channel"]).strip().lower()
                        item["channel"] = channel_fix.get(
                            raw, raw if raw in SLM_CHANNELS else "sms"
                        )
                    prepared_evidence = evidence_records
                    if up_supp:
                        prepared_supp = map_procedure_upload(
                            up_supp,
                            spec["supporting_fields"],
                            f"combined_smap_{task_id}_{stamp}",
                        )
                except ValueError as exc:
                    map_error = str(exc)

                if map_error:
                    st.info(map_error)
                elif (
                    prepared_population is not None
                    and prepared_evidence is not None
                ):
                    preview_cols = {
                        "id": [row.get("id") for row in prepared_population],
                        "channel": [
                            row.get("channel") for row in prepared_population
                        ],
                        "text": [ev["text"][:80] for ev in prepared_evidence],
                    }
                    if task_id == "TCPA-03":
                        preview_cols["technology"] = [
                            row.get("technology") for row in prepared_population
                        ]
                    st.dataframe(
                        pd.DataFrame(preview_cols).head(5),
                        hide_index=True,
                        width="stretch",
                    )
                    if st.button(
                        copy["extract_btn"].format(n=len(prepared_population)),
                        type="primary",
                        disabled=not slm_available(),
                        key=f"combined_suggest_{task_id}",
                    ):
                        progress = st.progress(0, text="Starting local SLM...")
                        try:
                            suggestions = score_slm_batch(
                                task_id,
                                prepared_evidence,
                                on_progress=lambda done, total: progress.progress(
                                    done / total,
                                    text=f"Extracted {done} of {total} row(s)...",
                                ),
                            )
                            decisions = [
                                {
                                    "row_number": item["row_number"],
                                    "id": prepared_population[
                                        item["row_number"] - 1
                                    ].get("id"),
                                    "suggested_label": item["label"],
                                    "evidence_span": item.get("evidence_span") or "",
                                    "valid": item["valid"],
                                    "review_required": item["review_required"],
                                    "decision": default_review_disposition(item),
                                }
                                for item in suggestions
                            ]
                            st.session_state.combined_pipeline[task_id] = {
                                "filename": up_primary.name,
                                "population_rows": prepared_population,
                                "supporting_rows": prepared_supp,
                                "supporting_complete": supp_complete,
                                "supporting_ref": supp_ref,
                                "suggestions": suggestions,
                                "decisions": decisions,
                                "report": None,
                            }
                            progress.empty()
                            st.rerun()
                        except Exception as exc:
                            progress.empty()
                            st.error(f"Label extraction failed: {exc}")

    pipeline = st.session_state.combined_pipeline.get(task_id)
    if pipeline and pipeline.get("suggestions"):
        suggestions = pipeline["suggestions"]
        summary = batch_summary(task_id, suggestions)
        st.markdown(f"**Review extracted labels · {pipeline['filename']}**")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Rows extracted", summary["total"])
        m2.metric("Signals / promo hits", summary["key_hits"])
        m3.metric("Review required", summary["review_required"])
        m4.metric("Invalid outputs", summary["invalid"])

        decision_frame = pd.DataFrame(pipeline["decisions"])
        edited = st.data_editor(
            decision_frame,
            hide_index=True,
            width="stretch",
            disabled=[
                "row_number",
                "id",
                "suggested_label",
                "evidence_span",
                "valid",
                "review_required",
            ],
            column_config={
                "decision": st.column_config.SelectboxColumn(
                    "Auditor decision",
                    options=list(SLM_DISPOSITIONS),
                    required=True,
                )
            },
            key=f"combined_decisions_{task_id}",
        )
        inspect_choices = {
            f"Row {item['row_number']} · {item['input_ref']} ({item['label']})": item
            for item in suggestions
        }
        chosen_key = st.selectbox(
            "Inspect an extracted label",
            list(inspect_choices),
            key=f"combined_suggest_inspect_{task_id}",
        )
        chosen = inspect_choices[chosen_key]
        st.markdown(summary_cards_html(chosen), unsafe_allow_html=True)
        st.markdown(
            highlighted_html(chosen["text"], chosen.get("evidence_span")),
            unsafe_allow_html=True,
        )

        st.subheader(copy["step2"])
        if st.button(
            copy["score_btn"],
            type="primary",
            key=f"combined_run_{task_id}",
        ):
            try:
                labeled_rows = apply_review_decisions(
                    task_id,
                    pipeline["population_rows"],
                    suggestions,
                    edited.to_dict("records"),
                )
                output = run_procedure_batch(
                    task_id,
                    labeled_rows,
                    supporting_rows=pipeline.get("supporting_rows") or [],
                    supporting_complete=pipeline.get("supporting_complete", True),
                    supporting_ref=pipeline.get(
                        "supporting_ref", "workpaper://batch-reconciliation"
                    ),
                )
                pipeline["decisions"] = edited.to_dict("records")
                pipeline["labeled_rows"] = labeled_rows
                pipeline["report"] = output["report"]
                pipeline["bundle"] = output["bundle"]
                st.session_state.combined_pipeline[task_id] = pipeline
                st.session_state.proc_batch_results[task_id] = {
                    "filename": pipeline["filename"],
                    **output,
                }
                for row, suggestion, decision in zip(
                    labeled_rows, suggestions, edited.to_dict("records")
                ):
                    try:
                        st.session_state.slm_reviews.append(
                            build_slm_review_record(
                                suggestion,
                                decision["decision"],
                                st.session_state.engagement.get("reviewer")
                                or "combined-pipeline",
                                f"Combined {task_id} review for {row.get('id')}.",
                            )
                        )
                    except ValueError:
                        continue
                if on_scored:
                    on_scored(output, pipeline)
                else:
                    st.rerun()
            except (ValueError, TypeError) as exc:
                st.error(f"Could not run {task_id}: {exc}")

        render_combined_pipeline_results(task_id, pipeline)

    if st.session_state.slm_reviews:
        with st.expander("Saved SLM review decisions (this session)"):
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Test": r["tcpa_test_id"],
                            "Ref": r["input_ref"],
                            "Suggested": r["suggested_label"],
                            "Valid": r["valid"],
                            "Review flag": r["review_required"],
                            "Decision": r["disposition"],
                            "Reviewer": r["reviewer"],
                        }
                        for r in st.session_state.slm_reviews
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                "Download SLM review log (.json)",
                json.dumps(st.session_state.slm_reviews, indent=2),
                "slm-evidence-reviews.json",
                "application/json",
            )
            if any(
                item.get("tcpa_test_id") == "TCPA-07"
                for item in st.session_state.slm_reviews
            ):
                st.download_button(
                    "Download TCPA-07 labels as inbound messages CSV",
                    revocation_intake_csv(st.session_state.slm_reviews),
                    "tcpa-07-inbound-messages-from-review.csv",
                    "text/csv",
                )
