"""Local model assist for TCPA-03 / TCPA-07 inside the auditor workspace.

Two-step flow only: extract labels, then compare / flag exceptions.
No Single item tab.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from thirdcheck.app.evidence_sources import evidence_input
from thirdcheck.app.guided_evidence import (
    confirm_completeness,
    evidence_guide,
    evidence_role_name,
    review_columns,
    show_attached_evidence,
)
from thirdcheck.app.plain_text import plain
from thirdcheck.app.procedure_runner import (
    PROCEDURE_SPECS,
    STATUS_TITLES,
    prepare_procedure_rows,
    procedure_result_cards_html,
    run_procedure_batch,
    subject_of,
)
from thirdcheck.app.slm_demo import (
    SLM_CHANNELS,
    SLM_DISPOSITIONS,
    apply_review_decisions,
    batch_summary,
    build_slm_review_record,
    combined_population_fields,
    default_review_disposition,
    extraction_batches,
    highlighted_html,
    new_messages_after,
    revocation_intake_csv,
    score_slm_batch,
    slm_available,
    summary_cards_html,
)
from thirdcheck.app.upload_state import clear_upload, remember_upload
from thirdcheck.workspace import read_table

if "combined_pipeline" not in st.session_state:
    st.session_state.combined_pipeline = {}
if "slm_reviews" not in st.session_state:
    st.session_state.slm_reviews = []

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def is_packaged_example(uploaded):
    if not uploaded:
        return False
    name = Path(uploaded.name).name
    if name != uploaded.name or not name.startswith("tcpa-"):
        return False
    digest = hashlib.sha256(uploaded.getvalue()).digest()
    path = EXAMPLES_DIR / name
    return path.is_file() and hashlib.sha256(path.read_bytes()).digest() == digest


def map_procedure_upload(uploaded, fields, key_prefix, table):
    headers, records = read_table(uploaded.getvalue(), uploaded.parser_filename)
    stamp = hashlib.sha256(uploaded.getvalue()).hexdigest()[:12]
    mapping = review_columns(headers, fields, uploaded.name, len(records), f"{key_prefix}_{stamp}", table=table)
    prepared = prepare_procedure_rows(records, mapping, fields)
    if prepared:
        st.markdown(f"**Preview · {evidence_role_name(table)}**")
        st.dataframe(pd.DataFrame(prepared).head(8), hide_index=True, width="stretch")
    else:
        st.caption(f"{plain(uploaded.name)} has headers but no data rows.")
    return prepared


def extraction_decision_rows(suggestions, population_rows):
    return [
        {
            "row_number": item["row_number"],
            "id": population_rows[item["row_number"] - 1].get("id"),
            "suggested_label": item["label"],
            "evidence_span": item.get("evidence_span") or "",
            "valid": item["valid"],
            "review_required": item["review_required"],
            "decision": default_review_disposition(item),
        }
        for item in suggestions
    ]


def extraction_signature(filename, evidence_rows):
    payload = json.dumps(
        {
            "filename": filename,
            "rows": [
                [row.get("row_number"), row.get("input_ref"), row.get("text")]
                for row in evidence_rows
            ],
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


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
        "intro": "Identify why messages were sent, then compare reviewed interpretations with the campaign register.",
        "step1": "Identify the purpose of each message",
        "step1_help": "Add communication records and, if available, the campaign register. AI suggests the purpose. Technology comes from the records.",
        "extract_btn": "Analyze {n:,} messages",
        "step2": "Compare message purposes with campaign records",
        "score_btn": "Check for differences",
    },
    "TCPA-07": {
        "intro": "Identify customer opt-out requests, then check whether the bank recorded them.",
        "step1": "Identify customer opt-out requests",
        "step1_help": "Add inbound messages and recorded cases. Review the words supporting each AI suggestion.",
        "extract_btn": "Analyze {n:,} messages",
        "step2": "Check whether opt-out requests were recorded",
        "score_btn": "Match requests to cases",
    },
}


@st.cache_resource(show_spinner=False)
def verified_model():
    from thirdcheck.ai.local_model import find_llama_server, resolve_gguf_path
    find_llama_server()
    return resolve_gguf_path(local_files_only=True)


def ai_ready():
    """True when the model can be used now, without downloading anything."""
    if not slm_available():
        return False
    from thirdcheck.ai.local_model import server_url
    try:
        return bool(server_url() or verified_model())
    except (OSError, ImportError, ValueError, RuntimeError):
        return False


def ai_review_record(suggestions, decisions):
    """Keep what the model suggested beside what the auditor decided."""
    from thirdcheck.ai.local_model import server_url
    return {
        "location": server_url() or "this computer",
        "items": [{
            "row_number": item["row_number"], "input_ref": item.get("input_ref", ""), "message": item.get("text", ""),
            "suggested_label": item["label"], "supporting_words": item.get("evidence_span") or "",
            "flagged_for_review": item["review_required"], "valid_output": item["valid"],
            "auditor_decision": decision["decision"], "reused_from_row": item.get("reused_from_row"),
            "model_repo": item.get("model_repo", ""), "model_revision": item.get("model_revision", ""),
        } for item, decision in zip(suggestions, decisions)],
    }


def progress_text(done, total, elapsed, processed, to_analyze=None):
    """Estimate time from the messages the model must read, not from repeats."""
    remaining = total - done
    to_analyze = remaining if to_analyze is None else to_analyze
    estimate = ""
    if processed >= 3 and to_analyze:
        minutes = to_analyze * elapsed / processed / 60
        estimate = f" · about {max(1, round(minutes))} min left"
    return f"{done:,} of {total:,} messages analyzed · {remaining:,} remaining{estimate}"


def render_slm_review(task_id, on_scored=None):
    st.session_state.slm_task_id = task_id
    copy = TWO_STEP_COPY[task_id]
    st.info(copy["intro"])
    spec = PROCEDURE_SPECS[task_id]
    evidence_guide(task_id, spec)
    ready = False
    if slm_available():
        try:
            from thirdcheck.ai.local_model import server_url
            if server_url():
                st.warning(f"**Message text will be sent to {plain(server_url())}.** Confirm that your organization approves this address.")
            else:
                verified_model()
            ready = True
            st.caption("The AI only suggests labels, and it can miss indirect or hostile wording. "
                       "Check a sample of the messages it does not flag, and accept or reject each suggestion.")
        except (OSError, ImportError, ValueError, RuntimeError) as exc:
            st.warning("**AI suggestions are not ready.** In Terminal, run `thirdcheck setup --connect none --ai` to finish.")
            with st.expander("Setup details"):
                st.text(str(exc))
    else:
        st.info("**AI suggestions are optional and not set up.** To add them, run `thirdcheck setup --connect none --ai`.")
    signature = None
    st.subheader(copy["step1"])
    st.caption(copy["step1_help"])
    up_primary = remember_upload(
        st.session_state,
        task_id,
        "primary",
        evidence_input(task_id, "primary", spec.get("population_table", "communications"),
                       spec.get("primary_label", "Population records (required)"),
                       key=f"combined_primary_{task_id}"),
    )
    show_attached_evidence(
        up_primary, spec.get("population_table", "communications"), f"combined_remove_primary_{task_id}",
        lambda: clear_upload(st.session_state, task_id, "primary"),
        restored=st.session_state.get(f"combined_primary_{task_id}") is None,
    )
    up_supp = None
    supp_complete = True
    supp_ref = "workpaper://batch-reconciliation"
    if spec["supporting_table"]:
        up_supp = remember_upload(
            st.session_state,
            task_id,
            "supporting",
            evidence_input(task_id, "supporting", spec["supporting_table"],
                           f"{spec['supporting_label']} ({'required' if task_id == 'TCPA-07' else 'optional'})",
                           key=f"combined_supp_{task_id}"),
        )
        show_attached_evidence(
            up_supp, spec["supporting_table"], f"combined_remove_supp_{task_id}",
            lambda: clear_upload(st.session_state, task_id, "supporting"),
            restored=st.session_state.get(f"combined_supp_{task_id}") is None,
        )
        if up_supp:
            supp_complete = True
            supp_ref = f"{up_supp.reference_scheme}://{up_supp.name}"
        elif task_id == "TCPA-07":
            supp_complete = False
            supp_ref = ""
        if task_id == "TCPA-07" and not up_supp:
            st.info("Add the revocation records before extracting labels.")

    packaged = is_packaged_example(up_primary) and (not up_supp or is_packaged_example(up_supp))
    practice_run = False
    if up_primary:
        practice_run = packaged or st.checkbox(
            "Label this run as a fictional / practice dataset (not real engagement evidence)",
            value=packaged,
            key=f"combined_practice_{task_id}",
        )
        if practice_run:
            st.caption("Practice runs are marked as fictional in results and workpapers.")

    if up_primary:
        try:
            headers, records = read_table(up_primary.getvalue(), up_primary.parser_filename)
        except (ValueError, UnicodeError) as exc:
            st.error(plain(exc))
        else:
            if not records:
                st.warning("The selected source has no data rows.")
            else:
                stamp = hashlib.sha256(up_primary.getvalue()).hexdigest()[:12]
                field_specs = combined_population_fields(spec["primary_fields"], task_id)
                mapping = review_columns(headers, field_specs, up_primary.name, len(records), f"combined_map_{task_id}_{stamp}", table=spec.get("population_table", "communications"))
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
                except ValueError as exc:
                    map_error = str(exc)

                if prepared_population is not None:
                    preview = pd.DataFrame(prepared_population)
                    if text_choice != text_options[0]:
                        preview["message_text"] = [
                            row.get(text_choice, "") for row in records
                        ]
                    st.markdown(f"**Preview · {evidence_role_name(spec.get('population_table', 'communications'))}**")
                    st.dataframe(preview.head(8), hide_index=True, width="stretch")
                if map_error:
                    st.info(plain(map_error))

                try:
                    if prepared_population is None:
                        raise ValueError(map_error or "Map the required columns.")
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
                except ValueError as exc:
                    if not map_error:
                        st.info(plain(exc))
                    map_error = str(exc)

                if up_supp:
                    try:
                        prepared_supp = map_procedure_upload(
                            up_supp,
                            spec["supporting_fields"],
                            f"combined_smap_{task_id}_{stamp}",
                            spec["supporting_table"],
                        )
                    except (ValueError, UnicodeError) as exc:
                        map_error = str(exc)
                        st.info(f"Could not map {plain(up_supp.name)}: {plain(exc)}")

                if (
                    not map_error
                    and prepared_population is not None
                    and prepared_evidence is not None
                ):
                    signature = hashlib.sha256(json.dumps(
                        [extraction_signature(up_primary.name, prepared_evidence), prepared_population,
                         prepared_evidence, prepared_supp, supp_ref, practice_run], sort_keys=True, default=str
                    ).encode()).hexdigest()
                    progress_store = st.session_state.setdefault("combined_extraction", {})
                    saved = progress_store.get(task_id) or {}
                    resumable = (
                        saved.get("signature") == signature
                        and 0 < len(saved.get("suggestions") or []) < len(prepared_evidence)
                    )
                    if saved.get("signature") == signature and saved.get("error"):
                        st.error(
                            f"Label extraction failed: {plain(saved['error'])}. "
                            f"Extracted labels for {len(saved.get('suggestions') or [])} of {len(prepared_evidence)} row(s) are kept in the table. "
                            "Continue extraction to process the remaining rows."
                        )
                    if resumable:
                        completed_count = len(saved["suggestions"])
                        st.info(
                            f"{completed_count} of {len(prepared_evidence)} row(s) already have extracted labels. "
                            "Continuing starts with the next row."
                        )
                        button_label = (
                            f"Continue label extraction for the remaining "
                            f"{len(prepared_evidence) - completed_count} row(s)"
                        )
                    else:
                        button_label = copy["extract_btn"].format(n=len(prepared_population))
                    job = progress_store.get(task_id) or {}
                    job_active = job.get("signature") == signature and job.get("running")
                    extract_blocked = task_id == "TCPA-07" and not up_supp
                    if st.button(
                        button_label,
                        type="primary",
                        disabled=not ready or job_active or extract_blocked,
                        key=f"combined_suggest_{task_id}",
                    ):
                        progress_store[task_id] = {
                            "signature": signature,
                            "filename": up_primary.name,
                            "population_rows": prepared_population,
                            "supporting_rows": prepared_supp,
                            "supporting_complete": supp_complete,
                                "supporting_ref": supp_ref,
                                "sample": practice_run,
                                "evidence_rows": prepared_evidence,
                            "suggestions": list(saved.get("suggestions") or []) if resumable else [],
                            "running": True,
                            "error": "",
                        }
                        st.rerun()

                    job = progress_store.get(task_id) or {}
                    if job.get("signature") == signature and job.get("running"):
                        suggestions = list(job.get("suggestions") or [])
                        evidence_rows = job.get("evidence_rows") or prepared_evidence
                        population_rows = job.get("population_rows") or prepared_population
                        total = len(evidence_rows)
                        results_frame = pd.DataFrame(
                            extraction_decision_rows(suggestions, population_rows)
                        )
                        st.markdown(
                            f"**Extracted labels · {len(suggestions)} of {total} row(s)**"
                        )
                        table_slot = st.empty()
                        if not results_frame.empty:
                            table_slot.dataframe(results_frame, hide_index=True, width="stretch")
                        remaining = evidence_rows[len(suggestions):]
                        batch = extraction_batches(remaining)[0] if remaining else []
                        batch_count = (total + 99) // 100
                        batch_number = (len(suggestions) // 100) + 1
                        progress = st.progress(
                            len(suggestions) / total if total else 0,
                            text=(
                                f"Batch {batch_number} of {batch_count} · "
                                f"extracted {len(suggestions)} of {total} row(s)..."
                            ),
                        )

                        def keep_result(item):
                            suggestions.append(item)
                            job["suggestions"] = list(suggestions)
                            progress_store[task_id] = job

                        failure = None
                        batch_start = len(suggestions)
                        started = time.monotonic()
                        to_analyze = new_messages_after(evidence_rows)
                        if batch:
                            progress.progress(
                                len(suggestions) / total if total else 0,
                                text=(
                                    f"Batch {batch_number} of {batch_count} · "
                                    f"labeling row {batch[0]['row_number']} of {total}..."
                                ),
                            )
                            try:
                                score_slm_batch(
                                    task_id,
                                    batch,
                                    on_result=keep_result,
                                    known=list(suggestions),
                                    on_progress=lambda done, _batch_total, offset=batch_start: progress.progress(
                                        (offset + done) / total,
                                        text=(
                                            progress_text(offset + done, total, time.monotonic() - started,
                                                          to_analyze[offset] - to_analyze[offset + done], to_analyze[offset + done])
                                        ),
                                    ),
                                )
                            except Exception as exc:
                                failure = exc
                            batch_rows = suggestions[batch_start:]
                            if batch_rows:
                                batch_frame = pd.DataFrame(
                                    extraction_decision_rows(batch_rows, population_rows)
                                )
                                results_frame = pd.concat(
                                    [results_frame, batch_frame], ignore_index=True
                                )
                                table_slot.dataframe(
                                    results_frame, hide_index=True, width="stretch"
                                )

                        complete = failure is None and len(suggestions) == total
                        job["suggestions"] = list(suggestions)
                        job["running"] = failure is None and not complete
                        job["error"] = "" if failure is None else str(failure)
                        progress_store[task_id] = job
                        if suggestions:
                            st.session_state.combined_pipeline[task_id] = {
                                "signature": signature,
                                "filename": job.get("filename") or up_primary.name,
                                "population_rows": population_rows,
                                "supporting_rows": job.get("supporting_rows") or prepared_supp,
                                "supporting_complete": job.get("supporting_complete", supp_complete),
                                "supporting_ref": job.get("supporting_ref", supp_ref),
                                "suggestions": list(suggestions),
                                "decisions": extraction_decision_rows(
                                    suggestions, population_rows
                                ),
                                "report": None,
                                "extraction_complete": complete,
                                "extraction_error": job["error"],
                                "extraction_total": total,
                            }
                        progress.empty()
                        if complete:
                            progress_store.pop(task_id, None)
                            st.rerun()
                        if failure is not None:
                            job["running"] = False
                            progress_store[task_id] = job
                            st.rerun()
                        elif job.get("running"):
                            st.rerun()

    pipeline = st.session_state.combined_pipeline.get(task_id)
    if pipeline and signature and pipeline.get("signature") == signature and pipeline.get("suggestions"):
        suggestions = pipeline["suggestions"]
        summary = batch_summary(task_id, suggestions)
        st.markdown(f"**Review extracted labels · {plain(pipeline['filename'])}**")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Rows extracted", summary["total"])
        m2.metric("Possible opt-outs" if task_id == "TCPA-07" else "Promotional messages", summary["key_hits"])
        m3.metric("Review required", summary["review_required"])
        m4.metric("Unable to interpret", summary["invalid"])

        st.subheader("Review AI suggestions")
        st.caption("Only suggestions you accept become approved inputs. Rejected or uncertain items remain unresolved.")
        decision_frame = pd.DataFrame(pipeline["decisions"])
        revision = pipeline.get("revision", 0)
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
                "suggested_label": "AI interpretation",
                "evidence_span": "Supporting words",
                "review_required": "Flagged for review",
                "row_number": "Row",
                "valid": "Valid output",
                "decision": st.column_config.SelectboxColumn(
                    "Auditor decision",
                    options=list(SLM_DISPOSITIONS),
                    required=True,
                )
            },
            key=f"combined_decisions_{task_id}_{signature}_{revision}",
        )
        decisions = edited.to_dict("records")
        eligible = [row for row, suggestion in zip(decisions, suggestions)
                    if row["decision"] == "Awaiting review" and default_review_disposition(suggestion) == "Awaiting review"]
        invalid = any(row["decision"] == "Accepted suggestion" and
                      (not item["valid"] or item["label"] in {"INVALID", "AMBIGUOUS", "INSUFFICIENT_CONTEXT"})
                      for row, item in zip(decisions, suggestions))
        if invalid:
            st.error("An unclear or invalid suggestion cannot be accepted. Request evidence or reject it.")
        pending = sum(row["decision"] == "Awaiting review" for row in decisions)
        approved = sum(row["decision"] == "Accepted suggestion" for row in decisions)
        st.caption(f"{approved:,} accepted · {pending:,} awaiting review · {len(decisions)-pending-approved:,} unresolved")
        if eligible and pipeline.get("extraction_complete"):
            with st.expander(f"Approve multiple suggestions · {len(eligible):,} eligible"):
                confirm = st.checkbox(f"I reviewed these {len(eligible):,} unflagged suggestions and agree with them.",
                                      key=f"ack_{signature}_{revision}_{len(eligible)}")
                if st.button(f"Approve {len(eligible):,} unflagged suggestions", disabled=not confirm):
                    for row in eligible:
                        row["decision"] = "Accepted suggestion"
                    pipeline["decisions"] = decisions
                    pipeline["revision"] = revision + 1
                    st.rerun()
        inspect_choices = {
            f"Row {item['row_number']} · {item['input_ref']} ({item['label']})": item
            for item in suggestions
        }
        chosen_key = st.selectbox(
            "Inspect a message and its supporting words",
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
        extraction_complete = pipeline.get("extraction_complete", True)
        if not extraction_complete:
            total_rows = pipeline.get("extraction_total") or len(pipeline.get("population_rows") or [])
            error = pipeline.get("extraction_error")
            st.warning(
                f"Label extraction is incomplete: {len(suggestions)} of {total_rows} row(s) have labels."
                + (f" Label extraction failed: {plain(error)}." if error else "")
                + " Continue extraction above before comparing the results."
            )
        if pending:
            st.info("Review the remaining suggestions before comparing records. You can mark uncertain items as needing evidence.")
        answered, confirmed, reference = True, True, "Fictional practice files. Completeness was not checked."
        if not practice_run:
            answered, confirmed, reference = confirm_completeness(task_id)
        compare_blocked = not answered or bool(pending or invalid) or (not extraction_complete) or (
            task_id == "TCPA-07" and not up_supp
        )
        if st.button(
            copy["score_btn"],
            type="primary",
            disabled=compare_blocked,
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
                    window_from=st.session_state.get("engagement", {}).get("start"),
                    window_through=st.session_state.get("engagement", {}).get("end"),
                    supporting_rows=pipeline.get("supporting_rows") or [],
                    supporting_complete=confirmed,
                    supporting_ref=reference,
                )
                pipeline["decisions"] = edited.to_dict("records")
                pipeline["labeled_rows"] = labeled_rows
                pipeline["report"] = output["report"]
                pipeline["bundle"] = output["bundle"]
                pipeline["sample"] = practice_run
                pipeline["completeness"] = {"confirmed": confirmed, "reference": reference}
                pipeline["ai_review"] = ai_review_record(suggestions, pipeline["decisions"])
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
                st.error(f"Could not run {task_id}: {plain(exc)}")

        render_combined_pipeline_results(task_id, pipeline)

    if st.session_state.slm_reviews:
        with st.expander("Saved AI review decisions"):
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
