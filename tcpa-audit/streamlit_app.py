"""Run with: streamlit run streamlit_app.py"""

import hashlib
import json
from copy import deepcopy
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from procedure_runner import (
    PROCEDURE_GUIDANCE,
    PROCEDURE_SPECS,
    SINGLE_SAMPLES,
    STATUS_TITLES,
    auditor_method,
    prepare_procedure_rows,
    procedure_result_cards_html,
    run_procedure_batch,
    run_procedure_single,
    sample_csv_downloads,
    subject_of,
)
from regaudit import load_catalog, run_audit
from regaudit.planning import METHODS, citations, potential_sources
from regaudit.workspace import (
    TABLE_FIELDS,
    TEST_IDS,
    bundle_from_tables,
    csv_bytes,
    export_workpapers,
    flatten_bundle,
    map_rows,
    period_issues,
    read_json,
    read_table,
    readiness,
    review_record,
    templates_zip,
    validate_bundle,
)
from slm_demo import (
    SLM_CHANNELS,
    SLM_DIRECTIONS,
    SLM_DISPOSITIONS,
    SLM_SAMPLES,
    SLM_TESTS,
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

ROOT = Path(__file__).resolve().parent
PACK = load_catalog()
TESTS = {test["id"]: test for test in PACK["tests"]}
PAGES = [
    "Overview",
    "Audit checklist",
    "Data workspace",
    "Run analytics",
    "Results & review",
]
MANUAL_PROCEDURES = ("TCPA-01", "TCPA-24", "TCPA-28", "TCPA-29")
PROC_OPTIONS = [
    test["id"]
    for test in PACK["tests"]
    if test["implementation"] == "implemented" or test["id"] in MANUAL_PROCEDURES
]
STATUS_LABELS = {
    "NO_EXCEPTION": "No exception detected",
    "POTENTIAL_EXCEPTION": "Potential exception",
    "INSUFFICIENT_DATA": "Missing or invalid evidence",
    "REVIEW_REQUIRED": "Review needed",
    "NOT_APPLICABLE": "Not applicable",
}


TABLE_LABELS = {
    "communications": "Communication attempts",
    "consents": "Consent history",
    "suppressions": "Effective suppressions",
    "dnc_checks": "Historical DNC checks",
    "control_totals": "Partition control totals",
    "inbound_messages": "Inbound messages",
    "revocations": "Revocation cases",
    "suppression_updates": "Suppression updates",
    "destination_systems": "Destination systems",
    "calendar": "Business calendar",
    "internal_dnc_history": "Internal do-not-call history",
    "migration_logs": "Migration logs",
    "affiliate_mapping": "Affiliate mapping",
    "opt_out_events": "Exempt-message opt-outs",
    "notification_queue": "Notification queue",
    "vendor_acknowledgments": "Vendor acknowledgements",
    "campaigns": "Campaigns",
    "answer_events": "Answer events",
    "dial_events": "Dial events",
    "business_line_groups": "Business line groups",
    "ivr_events": "IVR events",
    "callback_numbers": "Callback numbers",
    "message_variants": "Message variants",
    "exemption_register": "Exemption register",
    "event_records": "Qualifying events",
    "rnd_queries": "RND queries",
    "complaints": "Complaints",
    "form_versions": "Form versions",
    "signature_logs": "Signature logs",
    "lead_batches": "Lead batches",
    "consent_chain": "Consent chain",
    "vendor_inventory": "Vendor inventory",
    "suppression_propagation": "Suppression propagation",
    "artifact_index": "Artifact index",
    "retention_schedule": "Retention schedule",
}

st.set_page_config(
    page_title="RegAudit · Auditor workspace", page_icon="🔎", layout="wide"
)
st.markdown(
    """<style>
.stMainBlockContainer {max-width: 1280px; padding-top: 2.4rem; padding-bottom: 3rem;}
h1, h2, h3 {letter-spacing: -0.035em;}
[data-testid="stMetric"] {background: white; border: 1px solid #dce5eb; border-radius: 12px; padding: 17px 20px;}
[data-testid="stMetricLabel"] {color: #536675;}
[data-testid="stSidebar"] {border-right: 1px solid #dce5eb;}
.hero {background: #102e42; color: #fff; padding: 32px 36px; border-radius: 16px; margin: 8px 0 24px;}
.hero h2 {color: #fff; margin: 8px 0 12px; font-size: 2rem;}
.hero p {color: #d3e5ee; max-width: 740px; font-size: 1.05rem; margin: 0;}
.eyebrow {color: #77d4d6; font-size: .75rem; text-transform: uppercase; letter-spacing: .14em; font-weight: 700;}
</style>""",
    unsafe_allow_html=True,
)

if "page" not in st.session_state:
    st.session_state.page = "Overview"
if "engagement" not in st.session_state:
    st.session_state.engagement = {
        "name": "TCPA audit",
        "organization": "",
        "reviewer": "",
        "start": date(2026, 10, 1),
        "end": date(2026, 10, 31),
    }
if "reviews" not in st.session_state:
    st.session_state.reviews = {}
    st.session_state.review_history = []
if "slm_reviews" not in st.session_state:
    st.session_state.slm_reviews = []
if "slm_task_id" not in st.session_state:
    st.session_state.slm_task_id = "TCPA-07"
if "proc_test_id" not in st.session_state:
    st.session_state.proc_test_id = TEST_IDS[0] if TEST_IDS else "TCPA-02"
if "proc_single_results" not in st.session_state:
    st.session_state.proc_single_results = {}
if "proc_batch_results" not in st.session_state:
    st.session_state.proc_batch_results = {}
if "combined_pipeline" not in st.session_state:
    st.session_state.combined_pipeline = {}


def navigate(page):
    st.session_state.page = page


def open_procedure_runner(test_id):
    st.session_state.proc_test_id = test_id
    st.session_state.page = "Run analytics"


def open_slm_demo(task_id):
    st.session_state.slm_task_id = task_id
    st.session_state.proc_test_id = task_id
    st.session_state.page = "Run analytics"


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


def render_population_procedure(proc_id):
    samples = SINGLE_SAMPLES[proc_id]
    sample_names = [item["name"] for item in samples]
    chosen_name = st.selectbox(
        "Fictional sample scenario",
        sample_names,
        key=f"proc_sample_{proc_id}",
    )
    sample = next(item for item in samples if item["name"] == chosen_name)
    left, right = st.columns([1, 1.1], gap="large")
    with left:
        st.subheader("Inputs")
        st.caption(
            "This procedure joins several evidence tables. Run the fictional scenario here, or use Bulk CSV to map your own files."
        )
        st.write(f"Population rows: {len(sample['primary_rows'])}")
        if sample.get("supporting_rows"):
            st.write(f"Supporting rows: {len(sample['supporting_rows'])}")
        for table_name, rows in (sample.get("extra_tables") or {}).items():
            st.write(f"`{table_name}`: {len(rows)} row(s)")
        if st.button(
            f"Run {proc_id} check",
            type="primary",
            key=f"proc_run_population_{proc_id}",
        ):
            try:
                st.session_state.proc_single_results[proc_id] = run_procedure_single(
                    proc_id, sample
                )
            except (ValueError, TypeError) as exc:
                st.error(f"Could not run {proc_id}: {exc}")
    with right:
        st.subheader("Result view")
        single_out = st.session_state.proc_single_results.get(proc_id)
        if not single_out:
            st.info(f"Run the fictional scenario to inspect the {proc_id} disposition.")
        else:
            for res in single_out["report"]["results"]:
                st.markdown(procedure_result_cards_html(res), unsafe_allow_html=True)
                if res.get("evidence_refs"):
                    st.caption("Evidence references:")
                    for ref in res["evidence_refs"]:
                        st.code(ref, language=None)


def clear_results():
    for key in ("report", "run_bundle", "run_engagement", "run_selection"):
        st.session_state.pop(key, None)
    st.session_state.reviews = {}
    st.session_state.review_history = []
    st.session_state["generation"] = st.session_state.get("generation", 0) + 1


def load_bundle(bundle, label):
    validate_bundle(bundle)
    clear_results()
    st.session_state.bundle = deepcopy(bundle)
    st.session_state.source_label = label


def execute(selected):
    bundle = st.session_state.bundle
    engagement = st.session_state.engagement
    problems = period_issues(bundle, engagement["start"], engagement["end"])
    if problems:
        raise ValueError(" ".join(problems))
    if not bundle["communications"]:
        raise ValueError("Load at least one communication before running analytics.")
    report = run_audit(bundle, test_ids=selected)
    clear_results()
    st.session_state.report = report
    st.session_state.run_bundle = deepcopy(bundle)
    st.session_state.run_engagement = deepcopy(engagement)
    st.session_state.run_selection = list(selected)


def sample_bundle():
    return read_json((ROOT / "examples/tcpa-bank.json").read_bytes())


def demo(run=True):
    load_bundle(sample_bundle(), "Sample bank · fictional data")
    st.session_state.engagement = {
        "name": "Sample bank — October 2026",
        "organization": "Fictional Bank A",
        "reviewer": "",
        "start": date(2026, 10, 1),
        "end": date(2026, 10, 31),
    }
    if run:
        execute(TEST_IDS)
        navigate("Results & review")
    else:
        navigate("Data workspace")


def intro(title, description, step=None):
    if step:
        st.caption(f"AUDITOR WORKSPACE  /  {step}")
    st.title(title)
    st.write(description)


def empty_workspace():
    st.info(
        "Start with the fictional bank example, or upload your own evidence in Data workspace."
    )
    st.button("Try sample bank data", type="primary", on_click=demo)
    st.button("Go to data workspace", on_click=navigate, args=("Data workspace",))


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


def render_slm_review(task_id):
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
                f"Mark `{spec['supporting_table']}` complete (reconciled)",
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
                st.markdown("**Map CSV columns**")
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
                st.rerun()
            except (ValueError, TypeError) as exc:
                st.error(f"Could not run {task_id}: {exc}")

        render_combined_pipeline_results(task_id, pipeline)

    with st.expander("Practice on a single message"):
        samples = SLM_SAMPLES[task_id]
        sample_names = [s["name"] for s in samples]
        sample_choice = st.selectbox(
            "Fictional sample item",
            sample_names,
            key=f"slm_practice_sample_{task_id}",
        )
        selected_sample = next(s for s in samples if s["name"] == sample_choice)
        left, right = st.columns([1, 1.1], gap="large")
        with left:
            with st.form(f"slm_evidence_form_{task_id}"):
                a, b = st.columns(2)
                channel = a.selectbox(
                    "Channel",
                    list(SLM_CHANNELS),
                    index=list(SLM_CHANNELS).index(selected_sample["channel"]),
                )
                direction = b.selectbox(
                    "Direction",
                    list(SLM_DIRECTIONS),
                    index=0 if selected_sample["direction"] == "inbound" else 1,
                )
                input_ref = st.text_input(
                    "Evidence reference",
                    value=selected_sample["input_ref"],
                )
                context = st.text_area(
                    "Context (not quoted as evidence)",
                    value=selected_sample["context"],
                    height=68,
                )
                evidence_text = st.text_area(
                    "Communication text",
                    value=selected_sample["text"],
                    height=110,
                )
                submitted = st.form_submit_button(
                    "Extract label",
                    type="primary",
                    width="stretch",
                    disabled=not slm_available(),
                )
            if submitted:
                if not evidence_text.strip():
                    st.error("Enter communication text to analyze.")
                else:
                    try:
                        st.session_state.slm_analysis = run_evidence_analysis(
                            task_id,
                            evidence_text,
                            {
                                "channel": channel,
                                "direction": direction,
                                "context": context.strip() or None,
                                "input_ref": input_ref.strip() or None,
                            },
                        )
                        st.session_state.slm_analyzed_text = evidence_text
                    except Exception as exc:
                        st.error(f"Local SLM run failed: {exc}")
        with right:
            analysis = st.session_state.get("slm_analysis")
            if not analysis or analysis["tcpa_test_id"] != task_id:
                st.caption("Submit a sample on the left to preview extraction.")
            else:
                if not analysis["valid"]:
                    st.error(
                        "Invalid output routed to human review: "
                        + "; ".join(analysis["violations"])
                    )
                st.markdown(summary_cards_html(analysis), unsafe_allow_html=True)
                span = analysis.get("evidence_span")
                source_text = st.session_state.get(
                    "slm_analyzed_text", selected_sample["text"]
                )
                st.markdown(
                    highlighted_html(source_text, span),
                    unsafe_allow_html=True,
                )
                with st.form(f"slm_auditor_decision_{task_id}"):
                    st.markdown("**Auditor disposition**")
                    c1, c2 = st.columns(2)
                    disposition = c1.selectbox("Decision", list(SLM_DISPOSITIONS))
                    reviewer = c2.text_input(
                        "Reviewer name",
                        value=st.session_state.engagement.get("reviewer", ""),
                    )
                    note = st.text_area(
                        "Auditor rationale",
                        placeholder="Confirm, override, or request supporting evidence.",
                        height=80,
                    )
                    if st.form_submit_button(
                        "Save review decision", width="stretch"
                    ):
                        try:
                            saved = build_slm_review_record(
                                analysis, disposition, reviewer, note
                            )
                            st.session_state.slm_reviews.append(saved)
                            st.session_state.notice = (
                                "SLM review decision saved in this session."
                            )
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))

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


if st.session_state.page not in PAGES:
    st.session_state.page = "Run analytics"

with st.sidebar:
    st.markdown("## 🔎 RegAudit")
    st.caption("REGULATION → EVIDENCE → REVIEW")
    st.radio("Workspace navigation", PAGES, key="page", label_visibility="collapsed")
    st.divider()
    st.caption("CURRENT ENGAGEMENT")
    st.write(st.session_state.engagement["name"])
    st.caption(st.session_state.get("source_label", "No evidence loaded"))
    if "bundle" in st.session_state:
        st.caption(
            f"{len(st.session_state.bundle['communications'])} communication records"
        )
    st.divider()
    st.caption("TCPA · US federal · research prototype")
    st.caption(f"{len(PACK['tests'])} proposed procedures · {len(TEST_IDS)} executable checks")
    st.caption("Supported event dates: Jan 6–Nov 24, 2026 (UTC).")
    st.caption(
        "Session workspace. Download workpapers before closing; notes are not automatically saved to disk."
    )

page = st.session_state.page
if st.session_state.get("notice"):
    st.success(st.session_state.pop("notice"))

if page == "Overview":
    intro(
        "Plan TCPA tests from regulation to evidence.",
        "Identify possible audit tests, understand how each can be performed, and determine which organizational data or procedural evidence you need.",
    )
    st.markdown(
        """<div class="hero"><div class="eyebrow">The purpose of this project</div>
    <h2>What can we test, how can we test it, and what evidence do we need?</h2>
    <p>Connect a TCPA provision to suggested audit steps, assess the role of analytics and procedural review, and identify potential data sources.</p></div>""",
        unsafe_allow_html=True,
    )
    st.subheader("Choose a method for each audit question")
    st.table(
        pd.DataFrame(
            [
                {
                    "Method": "Manual",
                    "What the auditor can do": "Inspect documents, interview owners, walk through processes, and apply judgment. No automated scoring.",
                    "Example": "Confirm engagement scope and legal applicability before relying on other results.",
                },
                {
                    "Method": "Analytics",
                    "What the auditor can do": "Run defined comparisons or calculations across reliable records, then review exceptions.",
                    "Example": "Compare contact timestamps with recipient-local calling hours.",
                },
                {
                    "Method": "AI-assisted analytics",
                    "What the auditor can do": "Review model suggestions, accept or reject each one, then score only approved facts.",
                    "Example": "Extract purpose and technology labels, then compare them to the campaign register.",
                },
            ]
        )
    )
    st.caption(
        "These are auditor-facing method labels. Pack automation fields stay available for engineers. Software readiness (Ready to run vs Procedure only) is separate."
    )
    st.subheader("What is documented, and what is implemented?")
    a, b = st.columns(2)
    a.metric("Candidate procedures documented", len(PACK["tests"]))
    b.metric("Analytical checks implemented so far", len(TEST_IDS))
    st.info(
        f"{len(PACK['tests'])} is the current starter catalog, not an exhaustive count of possible TCPA tests. "
        f"{len(TEST_IDS)} procedures have working analytical code. The other {len(PACK['tests']) - len(TEST_IDS)} have no executor yet; "
        "several also have analytics potential. They are not a group of procedural-only tests."
    )
    st.caption(
        "The catalog also includes supporting audit practices such as population reconciliation and finding review. These are identified as audit methodology rather than separate TCPA mandates."
    )
    st.subheader("Preview a suggested test and its evidence")
    preview_id = st.selectbox(
        "Select a test to understand its design",
        list(TESTS),
        index=list(TESTS).index("TCPA-13"),
        format_func=lambda key: (
            f"{key} · {auditor_method(key)} · {TESTS[key]['title']}"
        ),
    )
    preview_test = TESTS[preview_id]
    with st.container(border=True):
        st.markdown("**Audit question**")
        st.write(preview_test["objective"])
        left, right = st.columns(2)
        with left:
            st.markdown(f"**Method: {auditor_method(preview_id)}**")
            st.caption(METHODS[preview_test["automation"]])
            for i, step in enumerate(preview_test["steps"], 1):
                st.write(f"{i}. {step}")
            st.markdown("**Where analytics or judgment reaches its limit**")
            st.write(preview_test["limitation"])
        with right:
            st.markdown("**Potential organizational data / evidence sources**")
            for source in potential_sources(preview_test):
                st.write("• " + source)
            st.markdown("**Regulatory basis**")
            st.write(preview_test["provision"])
            for label, url in citations(preview_test):
                st.markdown(f"[{label}]({url})")
        st.caption(
            "Software availability: "
            + (
                "Analytical check implemented."
                if preview_test["executor"]
                else "No executor implemented yet. See the testing approach above for analytics potential."
            )
        )
    st.caption(
        "Source links open the official text for auditor reference. Procedure steps are proposed audit methods derived from the mapped provisions; the regulation does not prescribe this exact checklist. The catalog research snapshot remains November 2, 2026; assess the rule version applicable to your audit period."
    )
    st.subheader("Use the workspace")
    left, right = st.columns(2)
    left.button(
        "Explore the checklist",
        type="primary",
        width="stretch",
        on_click=navigate,
        args=("Audit checklist",),
    )
    right.button("Try sample bank data", width="stretch", on_click=demo)
    st.write(
        f"Start with the checklist to choose audit questions and evidence. The sample demonstration uses eight fictional contacts and three partition control totals to illustrate the {len(TEST_IDS)} implemented checks."
    )
    st.caption(
        "Full-population testing requires a complete, reliable population from all relevant systems. Running a check over every uploaded row alone does not establish that completeness."
    )
    with st.expander("What will I see in the sample?"):
        st.table(
            pd.DataFrame(
                [
                    {
                        "Contact": "C001",
                        "Scenario": "All five metadata checks find no exception.",
                    },
                    {
                        "Contact": "C002",
                        "Scenario": "Contact at 9:30 p.m. in the recipient’s timezone.",
                    },
                    {
                        "Contact": "C003",
                        "Scenario": "No matching approved prior consent.",
                    },
                    {
                        "Contact": "C004",
                        "Scenario": "Contact during an effective suppression interval.",
                    },
                    {
                        "Contact": "C005",
                        "Scenario": "National DNC match with no approved exception.",
                    },
                    {
                        "Contact": "C006",
                        "Scenario": "Stale registry snapshot; screening cannot establish a clean result.",
                    },
                    {"Contact": "C007", "Scenario": "Recipient timezone missing."},
                    {
                        "Contact": "C008",
                        "Scenario": "Consent-test applicability unresolved.",
                    },
                    {
                        "Contact": "TCPA-02 partitions",
                        "Scenario": "Oct 15 voice matches (7/7), Oct 16 voice mismatches (1/2), and SMS Oct 15 is missing (0/3).",
                    },
                ]
            )
        )

elif page == "Audit checklist":
    intro(
        "TCPA audit checklist",
        "29 proposed procedures. Filter the program, then open a procedure to see the actual steps and evidence requirements.",
        "01 / PLAN",
    )
    a, b, c = st.columns([2, 1, 1])
    query = a.text_input(
        "Search procedures", placeholder="Consent, vendors, exemptions…"
    )
    area = b.selectbox(
        "Audit area", ["All areas"] + sorted({t["area"] for t in PACK["tests"]})
    )
    mode = c.selectbox(
        "Availability", ["All procedures", "Ready to run", "Procedure only"]
    )
    filtered = [
        t
        for t in PACK["tests"]
        if (not query or query.lower() in json.dumps(t).lower())
        and (area == "All areas" or t["area"] == area)
        and (
            mode == "All procedures"
            or (t["implementation"] == "implemented") == (mode == "Ready to run")
        )
    ]
    st.caption(
        f"{len(filtered)} of 29 procedures shown. Population potential depends on complete, reliable data and reviewed applicability."
    )
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "ID": t["id"],
                    "Procedure": t["title"],
                    "Method": auditor_method(t["id"]),
                    "Population potential": t["full_population_feasibility"],
                    "Software": "Ready to run" if t["executor"] else "Procedure only",
                }
                for t in filtered
            ]
        ),
        hide_index=True,
        width="stretch",
    )
    if filtered:
        selected = st.selectbox(
            "Open a procedure",
            [t["id"] for t in filtered],
            format_func=lambda key: (
                f"{key} · {auditor_method(key)} · {TESTS[key]['title']}"
            ),
        )
        test = TESTS[selected]
        with st.container(border=True):
            st.subheader(test["title"])
            st.write(test["objective"])
            st.markdown("**Method**")
            st.write(auditor_method(selected))
            st.markdown("**Applies to**")
            st.write(test["applicability"])
            left, right = st.columns([1.5, 1])
            with left:
                st.markdown("**Audit steps**")
                for i, step in enumerate(test["steps"], 1):
                    st.write(f"{i}. {step}")
                st.markdown("**Automation boundary**")
                st.write(test["limitation"])
            with right:
                st.markdown("**Evidence to request**")
                for source in potential_sources(test):
                    st.write("• " + source)
                st.markdown("**Source mapping**")
                st.write(test["provision"])
                for label, url in citations(test):
                    st.markdown(f"[{label}]({url})")
            if test["executor"]:
                st.success(
                    "This procedure has an executable analytical check. Human evidence review may still be required."
                )
                st.button(
                    f"Run {selected} in Run analytics",
                    on_click=open_procedure_runner,
                    args=(selected,),
                )
            else:
                st.info(
                    "Procedure only: the current engine does not execute this test."
                )
            if selected in SLM_TESTS:
                st.button(
                    f"Open {selected} two-step test",
                    on_click=open_slm_demo,
                    args=(selected,),
                )
    st.download_button(
        "Download the complete checklist",
        (ROOT / "docs/tcpa-test-catalog.md").read_bytes(),
        "tcpa-audit-checklist.md",
        "text/markdown",
    )

elif page == "Data workspace":
    intro(
        "Prepare your evidence",
        "Inspect the sample, set the audit period, or load your own communication and supporting records.",
        "02 / PREPARE",
    )
    with st.expander("Engagement details", expanded=True):
        e = st.session_state.engagement
        with st.form("engagement_form"):
            a, b = st.columns(2)
            name = a.text_input("Engagement name", value=e["name"])
            organization = b.text_input("Organization", value=e["organization"])
            start = a.date_input("Audit start (UTC)", value=e["start"])
            end = b.date_input("Audit end (UTC)", value=e["end"])
            reviewer = st.text_input("Lead reviewer", value=e["reviewer"])
            st.caption(
                "Changing engagement details clears prior results and review notes. Download existing workpapers first."
            )
            if st.form_submit_button("Save engagement"):
                if not name.strip() or start > end:
                    st.error("Enter an engagement name and a valid date range.")
                else:
                    new = dict(
                        name=name.strip(),
                        organization=organization,
                        reviewer=reviewer,
                        start=start,
                        end=end,
                    )
                    if new != e:
                        clear_results()
                        st.session_state.engagement = new
                    st.session_state.notice = "Engagement details saved."
                    st.rerun()
    preview, uploads = st.tabs(["Current evidence", "Upload / replace evidence"])
    with preview:
        if "bundle" not in st.session_state:
            empty_workspace()
        else:
            bundle = st.session_state.bundle
            st.caption(st.session_state.source_label)
            table = st.selectbox(
                "Evidence table",
                list(TABLE_FIELDS),
                format_func=lambda key: TABLE_LABELS[key],
            )
            flat = flatten_bundle(bundle)
            st.dataframe(
                pd.DataFrame(flat[table], columns=TABLE_FIELDS[table]),
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                "Download this table as CSV",
                csv_bytes(flat[table], TABLE_FIELDS[table]),
                f"{table}.csv",
                "text/csv",
            )
            st.button(
                "Check readiness and run",
                type="primary",
                on_click=navigate,
                args=("Run analytics",),
            )
        st.button("Load / reset sample data", on_click=demo, args=(False,))
    with uploads:
        st.caption(
            "Replacing evidence clears previous results and review notes. Each file is limited to 20 MB in this local prototype."
        )
        a, b = st.columns(2)
        a.download_button(
            "Download blank CSV templates",
            templates_zip(),
            "regaudit-templates.zip",
            "application/zip",
        )
        b.download_button(
            "Download sample CSV tables",
            templates_zip(sample_bundle()),
            "regaudit-sample-tables.zip",
            "application/zip",
        )
        with st.expander("How to prepare the files"):
            st.write(
                "One file per table. Excel uploads read the first worksheet. Use values, not formulas. Keep identifiers and timestamps as text; timestamps need a UTC offset, such as 2026-10-15T18:00:00Z."
            )
            st.write(
                "Separate multiple channels or purposes with semicolons. For each test, applicability is yes, no, or unknown; yes and no need a supporting evidence reference. Blank applicability remains unresolved."
            )
            st.write(
                "Completeness declarations are auditor assertions supported by reconciliation workpapers. Do not mark a missing extract complete."
            )
            st.download_button(
                "Download the full data guide",
                (ROOT / "docs/data-contract.md").read_bytes(),
                "data-contract.md",
                "text/markdown",
            )
        upload_mode = st.radio(
            "Upload format",
            ["CSV / Excel tables", "Prepared JSON bundle"],
            horizontal=True,
        )
        if upload_mode == "Prepared JSON bundle":
            uploaded = st.file_uploader("Upload an evidence bundle", type=["json"])
            if uploaded and st.button("Load JSON evidence", type="primary"):
                try:
                    load_bundle(read_json(uploaded.getvalue()), uploaded.name)
                    st.session_state.notice = "Evidence loaded. Open Current evidence to inspect it, then Run analytics."
                    st.rerun()
                except (ValueError, TypeError, UnicodeError) as exc:
                    st.error(str(exc))
        else:
            tables, declarations = {}, {}
            upload_errors = []
            for table, fields in TABLE_FIELDS.items():
                with st.expander(
                    TABLE_LABELS[table], expanded=table == "communications"
                ):
                    upload = st.file_uploader(
                        f"Upload {TABLE_LABELS[table].lower()}",
                        type=["csv", "xlsx"],
                        key=f"file_{table}",
                    )
                    if upload:
                        try:
                            headers, records = read_table(
                                upload.getvalue(), upload.name
                            )
                            st.caption(
                                f"{len(records)} records found. Map your columns below; exact template headings are matched automatically."
                            )
                            stamp = hashlib.sha256(upload.getvalue()).hexdigest()[:12]
                            mapping = {}
                            with st.expander("Column mapping", expanded=False):
                                cols = st.columns(2)
                                for i, field in enumerate(fields):
                                    options = ["— Not provided —"] + headers
                                    source = cols[i % 2].selectbox(
                                        field,
                                        options,
                                        index=options.index(field)
                                        if field in headers
                                        else 0,
                                        key=f"map_{table}_{stamp}_{field}",
                                    )
                                    mapping[field] = (
                                        "" if source == options[0] else source
                                    )
                            tables[table] = map_rows(records, mapping)
                            st.dataframe(
                                pd.DataFrame(tables[table]).head(5),
                                hide_index=True,
                                width="stretch",
                            )
                        except Exception as exc:
                            upload_errors.append(f"{TABLE_LABELS[table]}: {exc}")
                            st.error(upload_errors[-1])
                    if table != "communications":
                        complete = st.checkbox(
                            "I have reconciled this complete historical table (including an evidenced empty table).",
                            key=f"complete_{table}",
                        )
                        ref = st.text_input(
                            "Completeness evidence reference",
                            key=f"complete_ref_{table}",
                            placeholder="Workpaper or source-system reference",
                        )
                        declarations[table] = {
                            "complete": complete,
                            "evidence_ref": ref.strip(),
                        }
            a, b = st.columns(2)
            expected_text = a.text_input(
                "Independent expected contact count",
                placeholder="Leave blank if not established",
            )
            count_ref = b.text_input("Count reconciliation evidence reference")
            if st.button(
                "Load mapped evidence",
                type="primary",
                disabled=bool(upload_errors) or "communications" not in tables,
            ):
                try:
                    expected = int(expected_text) if expected_text.strip() else None
                    if expected is not None and expected < 0:
                        raise ValueError("Expected count cannot be negative.")
                    bundle = bundle_from_tables(
                        tables,
                        declarations,
                        {
                            "expected_contacts": expected,
                            "evidence_ref": count_ref.strip(),
                        },
                    )
                    load_bundle(bundle, "Uploaded bank evidence")
                    st.session_state.notice = "Evidence loaded. Inspect Current evidence, then open Run analytics."
                    st.rerun()
                except (ValueError, TypeError) as exc:
                    st.error(str(exc))

elif page == "Run analytics":
    intro(
        "Run analytical procedures.",
        "Select a procedure to test a single item or upload and map a bulk CSV, or run checks over the loaded workspace bundle.",
        "03 / EXECUTE",
    )
    proc_tab, bundle_tab = st.tabs(
        ["Run a single procedure", "Run loaded workspace bundle"]
    )

    with proc_tab:
        proc_id = st.selectbox(
            "TCPA procedure",
            PROC_OPTIONS,
            index=PROC_OPTIONS.index(st.session_state.get("proc_test_id", PROC_OPTIONS[0]))
            if st.session_state.get("proc_test_id") in PROC_OPTIONS
            else 0,
            format_func=lambda key: (
                f"{key} · {auditor_method(key)} · {TESTS[key]['title']}"
            ),
            key="proc_runner_select",
        )
        st.session_state.proc_test_id = proc_id
        spec = PROCEDURE_SPECS[proc_id]
        guidance = PROCEDURE_GUIDANCE[proc_id]
        st.caption(
            f"Method: {guidance['method']} · "
            f"Unit: {spec['unit'].replace('_', ' ').title()} · "
            f"Basis: {guidance['provision']}"
        )
        manual = spec.get("runner") == "manual"
        with st.expander(
            "Procedure objective, test steps & evidence guide",
            expanded=True,
        ):
            st.markdown("**Objective**")
            st.write(guidance["objective"])
            g_left, g_right = st.columns([1.3, 1], gap="large")
            with g_left:
                st.markdown("**Test steps**")
                for idx, step_text in enumerate(guidance["deterministic_steps"], 1):
                    st.write(f"{idx}. {step_text}")
            with g_right:
                st.markdown("**Method**")
                st.write(guidance["method"])
                st.markdown("**Applies to**")
                st.write(guidance["applicability"])
                st.markdown("**Required data**")
                for item in guidance["required_data"]:
                    st.write(f"• `{item}`")
                st.markdown("**Reviewer boundary**")
                st.write(guidance["reviewer_boundary"])

        if manual:
            st.info(
                "This procedure stays with the reviewer. The steps above are the work program. The engine does not issue a disposition for it."
            )
        elif proc_id in SLM_TESTS or spec.get("runner") == "slm":
            render_slm_review(proc_id)
        else:
            tab_names = ["Single item", "Bulk CSV"]
            _proc_tabs = st.tabs(tab_names)
            single_proc_tab, bulk_proc_tab = _proc_tabs[0], _proc_tabs[1]
            with single_proc_tab:
                if spec.get("runner") == "tables" or spec.get(
                    "population_table", "communications"
                ) != "communications":
                    render_population_procedure(proc_id)
                else:
                    samples = SINGLE_SAMPLES[proc_id]
                    sample_names = [s["name"] for s in samples]
                    chosen_sample_name = st.selectbox(
                        "Fictional sample scenario",
                        sample_names,
                        key=f"proc_sample_{proc_id}",
                    )
                    sample = next(s for s in samples if s["name"] == chosen_sample_name)

                    left, right = st.columns([1, 1.1], gap="large")
                    with left:
                        st.subheader("Inputs")
                        with st.form(f"proc_single_form_{proc_id}_{chosen_sample_name}"):
                            a, b = st.columns(2)
                            cid = a.text_input("Contact ID", value=sample["id"])
                            caller_id = b.text_input("Caller ID", value=sample["caller_id"])
                            recipient_id = a.text_input(
                                "Recipient ID", value=sample["recipient_id"]
                            )
                            channel = b.selectbox(
                                "Channel",
                                ["voice", "sms"],
                                index=0 if sample["channel"] == "voice" else 1,
                            )
                            occurred_at = st.text_input(
                                "Occurred at (ISO-8601 with UTC offset)",
                                value=sample["occurred_at"],
                            )
                            evidence_ref = st.text_input(
                                "Communication evidence reference",
                                value=sample["evidence_ref"],
                            )

                            form_payload = {
                                "id": cid.strip(),
                                "caller_id": caller_id.strip(),
                                "recipient_id": recipient_id.strip(),
                                "channel": channel,
                                "occurred_at": occurred_at.strip(),
                                "evidence_ref": evidence_ref.strip(),
                            }

                            if proc_id == "TCPA-02":
                                c1, c2 = st.columns(2)
                                src_sys = c1.text_input(
                                    "Source system", value=sample["source_system"]
                                )
                                ptz = c2.selectbox(
                                    "Partition timezone",
                                    ["UTC", "America/New_York", "America/Chicago", "America/Los_Angeles"],
                                    index=["UTC", "America/New_York", "America/Chicago", "America/Los_Angeles"].index(
                                        sample["partition_timezone"]
                                    )
                                    if sample["partition_timezone"]
                                    in ["UTC", "America/New_York", "America/Chicago", "America/Los_Angeles"]
                                    else 0,
                                )
                                d1, d2, d3 = st.columns(3)
                                ctrl_day = d1.text_input(
                                    "Control total day (YYYY-MM-DD)", value=sample["ctrl_day"]
                                )
                                exp_cnt = d2.number_input(
                                    "Expected partition count",
                                    min_value=0,
                                    value=int(sample["expected_count"]),
                                    step=1,
                                )
                                dup_flag = d3.checkbox(
                                    "Include duplicate row",
                                    value=bool(sample.get("duplicate_contact", False)),
                                )
                                ctrl_ref = st.text_input(
                                    "Control total evidence ref", value=sample["ctrl_ref"]
                                )
                                w1, w2 = st.columns(2)
                                win_from = w1.date_input(
                                    "Extract window from",
                                    value=date.fromisoformat(sample["window_from"]),
                                )
                                win_through = w2.date_input(
                                    "Extract window through",
                                    value=date.fromisoformat(sample["window_through"]),
                                )
                                form_payload.update(
                                    {
                                        "source_system": src_sys.strip(),
                                        "partition_timezone": ptz,
                                        "ctrl_day": ctrl_day.strip(),
                                        "expected_count": int(exp_cnt),
                                        "ctrl_ref": ctrl_ref.strip(),
                                        "window_from": win_from,
                                        "window_through": win_through,
                                        "duplicate_contact": dup_flag,
                                    }
                                )
                            elif proc_id == "TCPA-04":
                                p1, p2 = st.columns(2)
                                purpose = p1.text_input("Purpose", value=sample["purpose"])
                                req_consent = p2.selectbox(
                                    "Required consent",
                                    ["written", "express"],
                                    index=0 if sample["required_consent"] == "written" else 1,
                                )
                                has_consent = st.checkbox(
                                    "Supply matching consent record",
                                    value=bool(sample.get("has_consent", True)),
                                )
                                c1, c2, c3 = st.columns(3)
                                c_from = c1.text_input(
                                    "Consent valid_from", value=sample["consent_valid_from"]
                                )
                                c_level = c2.selectbox(
                                    "Consent level",
                                    ["written", "express"],
                                    index=0 if sample["consent_level"] == "written" else 1,
                                )
                                c_status = c3.selectbox(
                                    "Consent review_status",
                                    ["approved", "pending", "rejected"],
                                    index=["approved", "pending", "rejected"].index(
                                        sample["consent_review_status"]
                                    ),
                                )
                                c_ref = st.text_input(
                                    "Consent evidence ref", value=sample["consent_ref"]
                                )
                                form_payload.update(
                                    {
                                        "purpose": purpose.strip(),
                                        "required_consent": req_consent,
                                        "has_consent": has_consent,
                                        "consent_valid_from": c_from.strip(),
                                        "consent_level": c_level,
                                        "consent_review_status": c_status,
                                        "consent_ref": c_ref.strip(),
                                    }
                                )
                            elif proc_id == "TCPA-09":
                                purpose = st.text_input("Purpose", value=sample["purpose"])
                                has_supp = st.checkbox(
                                    "Supply suppression interval",
                                    value=bool(sample.get("has_suppression", True)),
                                )
                                s1, s2 = st.columns(2)
                                s_from = s1.text_input(
                                    "Suppression valid_from", value=sample["sup_valid_from"]
                                )
                                s_to = s2.text_input(
                                    "Suppression valid_to (optional)",
                                    value=sample.get("sup_valid_to", ""),
                                )
                                s_ref = st.text_input(
                                    "Suppression evidence ref", value=sample["sup_ref"]
                                )
                                form_payload.update(
                                    {
                                        "purpose": purpose.strip(),
                                        "has_suppression": has_supp,
                                        "sup_valid_from": s_from.strip(),
                                        "sup_valid_to": s_to.strip(),
                                        "sup_ref": s_ref.strip(),
                                    }
                                )
                            elif proc_id in {"TCPA-10", "TCPA-11"}:
                                purpose = st.text_input("Purpose", value=sample["purpose"])
                                d1, d2 = st.columns(2)
                                snap = d1.text_input(
                                    "DNC snapshot_at", value=sample["snapshot_at"]
                                )
                                checked = d2.text_input(
                                    "DNC checked_at", value=sample["checked_at"]
                                )
                                d_ref = st.text_input(
                                    "DNC evidence ref", value=sample["dnc_ref"]
                                )
                                form_payload.update(
                                    {
                                        "purpose": purpose.strip(),
                                        "snapshot_at": snap.strip(),
                                        "checked_at": checked.strip(),
                                        "dnc_ref": d_ref.strip(),
                                    }
                                )
                                if proc_id == "TCPA-10":
                                    e1, e2 = st.columns(2)
                                    listed = e1.checkbox(
                                        "Number listed on National DNC",
                                        value=bool(sample.get("is_listed", False)),
                                    )
                                    exc_stat = e2.selectbox(
                                        "Exception status",
                                        ["none", "approved", "pending"],
                                        index=["none", "approved", "pending"].index(
                                            sample.get("exception_status", "none")
                                        ),
                                    )
                                    exc_ref = st.text_input(
                                        "Exception evidence ref (if approved)",
                                        value=sample.get("exception_evidence_ref", ""),
                                    )
                                    form_payload.update(
                                        {
                                            "is_listed": listed,
                                            "exception_status": exc_stat,
                                            "exception_evidence_ref": exc_ref.strip(),
                                        }
                                    )
                            else:  # TCPA-13
                                p1, p2 = st.columns(2)
                                purpose = p1.text_input("Purpose", value=sample["purpose"])
                                rtz = p2.text_input(
                                    "Recipient IANA timezone",
                                    value=sample["recipient_timezone"],
                                )
                                tz_ref = st.text_input(
                                    "Timezone evidence ref",
                                    value=sample["timezone_evidence_ref"],
                                )
                                form_payload.update(
                                    {
                                        "purpose": purpose.strip(),
                                        "recipient_timezone": rtz.strip(),
                                        "timezone_evidence_ref": tz_ref.strip(),
                                    }
                                )

                            run_single = st.form_submit_button(
                                f"Run {proc_id} check", type="primary", width="stretch"
                            )
                        if run_single:
                            try:
                                st.session_state.proc_single_results[proc_id] = (
                                    run_procedure_single(proc_id, form_payload)
                                )
                            except (ValueError, TypeError) as exc:
                                st.error(f"Could not run {proc_id}: {exc}")

                    with right:
                        st.subheader("Result view")
                        single_out = st.session_state.proc_single_results.get(proc_id)
                        if not single_out:
                            st.info(
                                f"Submit inputs on the left to execute {proc_id} and inspect the disposition."
                            )
                        else:
                            for res in single_out["report"]["results"]:
                                st.markdown(
                                    procedure_result_cards_html(res), unsafe_allow_html=True
                                )
                                if res.get("evidence_refs"):
                                    st.caption("Evidence references:")
                                    for ref in res["evidence_refs"]:
                                        st.code(ref, language=None)
                            with st.expander("Generated bundle & report JSON"):
                                st.json(single_out["report"])

            with bulk_proc_tab:
                downloads = sample_csv_downloads(proc_id)
                st.write(
                    f"Upload your CSV file(s) for **{proc_id}**, map the columns below, preview the mapped rows, then run the check and inspect results."
                )
                dl_cols = st.columns(len(downloads))
                for col, (btn_label, fname, payload) in zip(dl_cols, downloads):
                    col.download_button(
                        btn_label,
                        payload,
                        fname,
                        "text/csv",
                        width="stretch",
                        key=f"proc_dl_{proc_id}_{fname}",
                    )

                st.subheader("1. Upload CSV(s)")
                up_comm = st.file_uploader(
                    spec.get("primary_label", "Upload communications CSV (required)"),
                    type=["csv"],
                    key=f"proc_comm_csv_{proc_id}",
                )
                supp_table = spec["supporting_table"]
                up_supp = None
                supp_complete = True
                supp_ref = "workpaper://batch-reconciliation"
                if supp_table:
                    u1, u2 = st.columns([1.2, 1])
                    up_supp = u1.file_uploader(
                        f"Upload {spec['supporting_label']} (optional)",
                        type=["csv"],
                        key=f"proc_supp_csv_{proc_id}",
                    )
                    with u2:
                        supp_complete = st.checkbox(
                            f"Mark `{supp_table}` complete (reconciled)",
                            value=True,
                            key=f"proc_supp_complete_{proc_id}",
                        )
                        supp_ref = st.text_input(
                            "Completeness evidence reference",
                            value="workpaper://batch-reconciliation",
                            key=f"proc_supp_ref_{proc_id}",
                        )

                extra_uploads = []
                for file_spec in spec.get("extra_files") or []:
                    extra_uploads.append(
                        (
                            file_spec,
                            st.file_uploader(
                                f"Upload {file_spec['label']} (optional)",
                                type=["csv"],
                                key=f"proc_extra_{proc_id}_{file_spec['table']}",
                            ),
                        )
                    )

                apply_scope = False
                scope_ref = "workpaper://batch-scope"
                if spec["unit"] == "communication":
                    s1, s2 = st.columns([1.3, 1])
                    scope_mode = s1.radio(
                        "Applicability for uploaded rows",
                        [
                            "Apply 'yes' to all uploaded rows with scope ref",
                            "Map applicability columns from CSV (blank = Review needed)",
                        ],
                        horizontal=True,
                        key=f"proc_scope_mode_{proc_id}",
                    )
                    apply_scope = scope_mode.startswith("Apply")
                    if apply_scope:
                        scope_ref = s2.text_input(
                            "Scope evidence reference",
                            value="workpaper://batch-scope",
                            key=f"proc_scope_ref_{proc_id}",
                        )

                ptz_batch = "UTC"
                win_from_batch = None
                win_through_batch = None
                if proc_id == "TCPA-02":
                    p1, p2, p3 = st.columns(3)
                    ptz_batch = p1.selectbox(
                        "Partition timezone",
                        ["UTC", "America/New_York", "America/Chicago", "America/Los_Angeles"],
                        key="proc_batch_ptz",
                    )
                    win_from_batch = p2.date_input(
                        "Extract window from",
                        value=date(2026, 1, 6),
                        key="proc_batch_wfrom",
                    )
                    win_through_batch = p3.date_input(
                        "Extract window through",
                        value=date(2026, 11, 24),
                        key="proc_batch_wthrough",
                    )

                if up_comm:
                    try:
                        comm_headers, comm_records = read_table(
                            up_comm.getvalue(), up_comm.name
                        )
                    except (ValueError, UnicodeError) as exc:
                        st.error(str(exc))
                    else:
                        if not comm_records:
                            st.warning(
                                "The uploaded communications CSV has headers but no data rows."
                            )
                        else:
                            comm_stamp = hashlib.sha256(up_comm.getvalue()).hexdigest()[:12]
                            st.subheader("2. Map CSV columns")
                            st.caption(
                                f"{len(comm_records)} communication row(s) loaded from `{up_comm.name}`. Exact column matches are selected automatically."
                            )
                            comm_mapping: dict[str, str] = {}
                            cols = st.columns(2)
                            for idx, (field_key, field_label, is_req) in enumerate(
                                spec["primary_fields"]
                            ):
                                placeholder = (
                                    "— Select column —" if is_req else "— Not mapped —"
                                )
                                options = [placeholder] + comm_headers
                                default_idx = (
                                    options.index(field_key)
                                    if field_key in comm_headers
                                    else 0
                                )
                                choice = cols[idx % 2].selectbox(
                                    field_label,
                                    options,
                                    index=default_idx,
                                    key=f"proc_map_{proc_id}_{comm_stamp}_{field_key}",
                                )
                                comm_mapping[field_key] = (
                                    "" if choice == placeholder else choice
                                )

                            prepared_comm = None
                            comm_map_error = None
                            try:
                                prepared_comm = prepare_procedure_rows(
                                    comm_records,
                                    comm_mapping,
                                    spec["primary_fields"],
                                )
                            except ValueError as exc:
                                comm_map_error = str(exc)

                            prepared_supp: list[dict] = []
                            supp_map_error = None
                            if supp_table and up_supp:
                                try:
                                    supp_headers, supp_records = read_table(
                                        up_supp.getvalue(), up_supp.name
                                    )
                                except (ValueError, UnicodeError) as exc:
                                    supp_map_error = str(exc)
                                else:
                                    supp_stamp = hashlib.sha256(
                                        up_supp.getvalue()
                                    ).hexdigest()[:12]
                                    st.markdown(f"**Map `{supp_table}` columns**")
                                    st.caption(
                                        f"{len(supp_records)} supporting row(s) loaded from `{up_supp.name}`."
                                    )
                                    supp_mapping: dict[str, str] = {}
                                    scols = st.columns(2)
                                    for idx, (field_key, field_label, is_req) in enumerate(
                                        spec["supporting_fields"]
                                    ):
                                        placeholder = (
                                            "— Select column —"
                                            if is_req
                                            else "— Not mapped —"
                                        )
                                        options = [placeholder] + supp_headers
                                        default_idx = (
                                            options.index(field_key)
                                            if field_key in supp_headers
                                            else 0
                                        )
                                        choice = scols[idx % 2].selectbox(
                                            field_label,
                                            options,
                                            index=default_idx,
                                            key=f"proc_smap_{proc_id}_{supp_stamp}_{field_key}",
                                        )
                                        supp_mapping[field_key] = (
                                            "" if choice == placeholder else choice
                                        )
                                    try:
                                        prepared_supp = prepare_procedure_rows(
                                            supp_records,
                                            supp_mapping,
                                            spec["supporting_fields"],
                                        )
                                    except ValueError as exc:
                                        supp_map_error = str(exc)

                            if comm_map_error:
                                st.info(comm_map_error)
                            if supp_map_error:
                                st.info(supp_map_error)

                        prepared_extra = {}
                        extra_error = None
                        for file_spec, uploaded in extra_uploads:
                            if not uploaded or extra_error:
                                continue
                            st.markdown(f"**Map `{file_spec['table']}` columns**")
                            try:
                                prepared_extra[file_spec["table"]] = map_procedure_upload(
                                    uploaded,
                                    file_spec["fields"],
                                    f"proc_emap_{proc_id}_{file_spec['table']}",
                                )
                            except (ValueError, UnicodeError) as exc:
                                extra_error = str(exc)
                        if extra_error:
                            st.info(extra_error)

                        ready_to_score = (
                            prepared_comm is not None
                            and not comm_map_error
                            and not supp_map_error
                            and not extra_error
                        )
                        if ready_to_score:
                            st.subheader("3. Preview mapped rows")
                            st.dataframe(
                                pd.DataFrame(prepared_comm).head(5),
                                hide_index=True,
                                width="stretch",
                            )
                            if prepared_supp:
                                st.caption(f"Preview of mapped `{supp_table}` rows")
                                st.dataframe(
                                    pd.DataFrame(prepared_supp).head(5),
                                    hide_index=True,
                                    width="stretch",
                                )

                        if st.button(
                            f"Run {proc_id} on {len(comm_records)} row(s)",
                            type="primary",
                            disabled=not ready_to_score,
                            key=f"proc_run_btn_{proc_id}",
                        ):
                            try:
                                output = run_procedure_batch(
                                    proc_id,
                                    prepared_comm,
                                    supporting_rows=prepared_supp,
                                    supporting_complete=supp_complete,
                                    supporting_ref=supp_ref,
                                    apply_scope_to_all=apply_scope,
                                    scope_ref=scope_ref,
                                    partition_timezone=ptz_batch,
                                    window_from=win_from_batch,
                                    window_through=win_through_batch,
                                    extra_tables=prepared_extra,
                                )
                                st.session_state.proc_batch_results[proc_id] = {
                                    "filename": up_comm.name,
                                    **output,
                                }
                            except (ValueError, TypeError) as exc:
                                st.error(f"Could not run {proc_id}: {exc}")

                batch_out = st.session_state.proc_batch_results.get(proc_id)
                if batch_out:
                    rep = batch_out["report"]
                    res_list = rep["results"]
                    summary_counts = rep["summary"]
                    st.subheader(f"4. Result view · {batch_out['filename']}")
                    m1, m2, m3, m4 = st.columns(4)
                    m1.metric("Subjects evaluated", len(res_list))
                    m2.metric("No exception", summary_counts.get("NO_EXCEPTION", 0))
                    m3.metric(
                        "Potential exceptions",
                        summary_counts.get("POTENTIAL_EXCEPTION", 0),
                    )
                    m4.metric(
                        "Missing / Review",
                        summary_counts.get("INSUFFICIENT_DATA", 0)
                        + summary_counts.get("REVIEW_REQUIRED", 0),
                    )

                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Subject": subject_of(r),
                                    "Unit": r.get("subject_type", "communication"),
                                    "Result": STATUS_TITLES.get(r["status"], r["status"]),
                                    "Reason": r["reason"],
                                    "Evidence refs": "; ".join(r.get("evidence_refs", [])),
                                }
                                for r in res_list
                            ]
                        ),
                        hide_index=True,
                        width="stretch",
                    )

                    b_dl1, b_dl2, b_open = st.columns(3)
                    b_dl1.download_button(
                        "Download results CSV",
                        csv_bytes(
                            res_list,
                            [
                                "test_id",
                                "subject_type",
                                "subject_id",
                                "contact_id",
                                "status",
                                "reason",
                                "evidence_refs",
                            ],
                        ),
                        f"{proc_id.lower()}-results.csv",
                        "text/csv",
                        width="stretch",
                        key=f"proc_dl_csv_{proc_id}",
                    )
                    b_dl2.download_button(
                        "Download report JSON",
                        json.dumps(rep, indent=2),
                        f"{proc_id.lower()}-report.json",
                        "application/json",
                        width="stretch",
                        key=f"proc_dl_json_{proc_id}",
                    )
                    if b_open.button(
                        "Open in Results & review",
                        width="stretch",
                        key=f"proc_open_review_{proc_id}",
                    ):
                        clear_results()
                        st.session_state.bundle = deepcopy(batch_out["bundle"])
                        st.session_state.source_label = (
                            f"{proc_id} batch · {batch_out['filename']}"
                        )
                        st.session_state.report = rep
                        st.session_state.run_bundle = deepcopy(batch_out["bundle"])
                        st.session_state.run_engagement = deepcopy(
                            st.session_state.engagement
                        )
                        st.session_state.run_selection = [proc_id]
                        navigate("Results & review")
                        st.rerun()

                    if res_list:
                        inspect_choices = {
                            f"{subject_of(r)} ({STATUS_TITLES.get(r['status'], r['status'])})": r
                            for r in res_list
                        }
                        chosen_label = st.selectbox(
                            "Inspect a result",
                            list(inspect_choices),
                            key=f"proc_inspect_{proc_id}",
                        )
                        chosen_res = inspect_choices[chosen_label]
                        st.markdown(
                            procedure_result_cards_html(chosen_res),
                            unsafe_allow_html=True,
                        )
                        if chosen_res.get("evidence_refs"):
                            st.caption("Evidence references:")
                            for ref in chosen_res["evidence_refs"]:
                                st.code(ref, language=None)

    with bundle_tab:
        if "bundle" not in st.session_state:
            empty_workspace()
        else:
            bundle, engagement = st.session_state.bundle, st.session_state.engagement
            st.write(
                f"**{engagement['name']}** · {engagement['start']} to {engagement['end']} (UTC)"
            )
            st.dataframe(
                pd.DataFrame(readiness(bundle)), hide_index=True, width="stretch"
            )
            issues = period_issues(bundle, engagement["start"], engagement["end"])
            for issue in issues:
                st.error(issue)
            st.caption(
                "Pack support: Jan 6–Nov 24, 2026. Contacts outside these dates will receive missing-evidence results; use a reviewed pack for other periods."
            )
            selected = st.multiselect(
                "Checks to run",
                TEST_IDS,
                default=TEST_IDS,
                format_func=lambda key: (
                    f"{key} · {auditor_method(key)} · {TESTS[key]['title']}"
                ),
            )
            st.info(
                f"The other {len(PACK['tests']) - len(TEST_IDS)} catalog procedures require separate audit work. Matching source counts alone does not establish full-population assurance."
            )
            if "report" in st.session_state:
                st.caption(
                    "Running again replaces the current results and clears reviewer notes. Download workpapers first."
                )
            if st.button(
                "Run selected checks",
                type="primary",
                disabled=bool(issues) or not selected or not bundle["communications"],
            ):
                try:
                    execute(selected)
                    st.success(
                        "Analysis complete. Open Results & review to inspect the output."
                    )
                except (ValueError, TypeError) as exc:
                    st.error(str(exc))
            if "report" in st.session_state:
                st.button(
                    "View results",
                    type="primary",
                    on_click=navigate,
                    args=("Results & review",),
                )

elif page == "Results & review":
    intro(
        "From results to evidence.",
        "Review each analytical result, inspect the source records, and document your conclusion.",
        "04 / REVIEW",
    )
    if "report" not in st.session_state:
        st.info(
            "No analytical run yet. Try the sample or run checks against your loaded evidence."
        )
        st.button("Try sample bank data", type="primary", on_click=demo)
        st.button("Go to run analytics", on_click=navigate, args=("Run analytics",))
    else:
        report = st.session_state.report
        bundle = st.session_state.run_bundle
        count = report["population"]["supplied_contacts"]
        if st.session_state.source_label.startswith("Sample"):
            st.info(
                "SAMPLE RUN · All eight contacts and their evidence are fictional. The dataset includes deliberate exceptions and evidence gaps."
            )
        st.caption(
            f"{st.session_state.run_engagement['name']} · {len(report['selected_test_ids'])} checks · {report['generated_at'][:19].replace('T', ' ')} UTC"
        )
        a, b, c, d = st.columns(4)
        a.metric("Contacts processed", count)
        b.metric(
            "Contacts with potential exceptions",
            report["unique_contacts_with_potential_exceptions"],
        )
        c.metric(
            "Results needing evidence or review",
            report["summary"].get("INSUFFICIENT_DATA", 0)
            + report["summary"].get("REVIEW_REQUIRED", 0),
        )
        d.metric("Reviewer notes saved", len(st.session_state.reviews))
        st.subheader("Results by analytical test")
        coverage = [
            row
            for row in report["coverage"]
            if row["test_id"] in report["selected_test_ids"]
        ]
        rows = []
        for row in coverage:
            counts = row["counts"]
            rows.append(
                {
                    "Test": row["test_id"],
                    "Analytical check": row["title"],
                    "Unit": row.get("unit", "communication").replace("_", " ").title(),
                    "No exception": counts["NO_EXCEPTION"],
                    "Potential exceptions": counts["POTENTIAL_EXCEPTION"],
                    "Missing evidence": counts["INSUFFICIENT_DATA"],
                    "Review needed": counts["REVIEW_REQUIRED"],
                    "Excluded": counts["NOT_APPLICABLE"],
                    "Assessment coverage": f"{row['assessment_coverage']:.0%}"
                    if row["assessment_coverage"] is not None
                    else "—",
                }
            )
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(
            "Counts above reflect each test’s unit of analysis (for example, communications or partitions), not legal violations. Assessment coverage is not a compliance score."
        )
        findings_tab, evidence_tab, download_tab = st.tabs(
            ["Inspect & review", "Input evidence", "Workpapers & coverage"]
        )
        with findings_tab:
            a, b = st.columns([1, 2])
            control = a.selectbox(
                "Filter by check",
                ["All checks"] + report["selected_test_ids"],
                format_func=lambda key: (
                    key if key == "All checks" else f"{key} · {TESTS[key]['title']}"
                ),
            )
            statuses = b.multiselect(
                "Show dispositions",
                list(STATUS_LABELS),
                default=["POTENTIAL_EXCEPTION", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"],
                format_func=lambda key: STATUS_LABELS[key],
            )
            filtered = [
                r
                for r in report["results"]
                if r["status"] in statuses
                and (control == "All checks" or r["test_id"] == control)
            ]
            st.caption(
                f"Showing {len(filtered)} of {len(report['results'])} analytical results. Add “No exception detected” to see clean results."
            )
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Test": r["test_id"],
                            "Unit": r.get("subject_type", "communication"),
                            "Subject": subject_of(r),
                            "Result": STATUS_LABELS[r["status"]],
                            "Reason": r["reason"],
                            "Reviewer disposition": st.session_state.reviews.get(
                                (r["test_id"], subject_of(r)), {}
                            ).get("disposition", "Open"),
                        }
                        for r in filtered
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
            if filtered:
                choices = {
                    f"{r['test_id']} / {subject_of(r)}": r
                    for r in filtered
                }
                choice = st.selectbox("Open a result", list(choices))
                result = choices[choice]
                subject_id = subject_of(result)
                subject_type = result.get("subject_type", "communication")
                st.markdown(
                    f"**{TESTS[result['test_id']]['title']} · {subject_id}**"
                )
                st.write(result["reason"])
                st.caption(
                    "Evidence references (recorded references; artifacts are not downloaded or authenticated):"
                )
                for ref in result["evidence_refs"]:
                    st.code(ref, language=None)
                if subject_type == "communication":
                    contact = next(
                        row
                        for row in bundle["communications"]
                        if row["id"] == result["contact_id"]
                    )
                    with st.expander("Contact and linked supporting records"):
                        st.json(contact)
                        for table in ("consents", "suppressions", "dnc_checks"):
                            related = [
                                row
                                for row in bundle.get(table, [])
                                if row.get("contact_id") == contact["id"]
                                or (
                                    contact.get("caller_id")
                                    and contact.get("recipient_id")
                                    and row.get("caller_id") == contact.get("caller_id")
                                    and row.get("recipient_id")
                                    == contact.get("recipient_id")
                                )
                            ]
                            st.write(TABLE_LABELS[table])
                            st.json(related)
                else:
                    with st.expander("Subject and linked partition records"):
                        parts = subject_id.split("|")
                        if len(parts) == 4 and ":" not in parts[0]:
                            src, caller, day_str, ch = parts
                            matched_ctrls = [
                                row
                                for row in bundle.get("control_totals", [])
                                if row.get("source_system") == src
                                and row.get("caller_id") == caller
                                and row.get("day") == day_str
                                and row.get("channel") == ch
                            ]
                            matched_comms = [
                                row
                                for row in bundle.get("communications", [])
                                if row.get("source_system") == src
                                and row.get("caller_id") == caller
                                and row.get("channel") == ch
                            ]
                            st.write(TABLE_LABELS["control_totals"])
                            st.json(matched_ctrls)
                            st.write(f"Communications for {src} / {caller} / {ch}")
                            st.json(matched_comms)
                        else:
                            st.write("Partition control totals")
                            st.json(bundle.get("control_totals", []))
                key = (result["test_id"], subject_id)
                previous = st.session_state.reviews.get(key, {})
                generation = st.session_state.get("generation", 0)
                with st.form(f"review_{generation}_{choice}"):
                    a, b = st.columns(2)
                    options = [
                        "Open",
                        "Confirmed exception",
                        "Explained / no finding",
                        "More evidence needed",
                    ]
                    disposition = a.selectbox(
                        "Reviewer disposition",
                        options,
                        index=options.index(previous.get("disposition", "Open")),
                    )
                    reviewer = b.text_input(
                        "Reviewer name",
                        value=previous.get(
                            "reviewer", st.session_state.run_engagement["reviewer"]
                        ),
                    )
                    note = st.text_area(
                        "Rationale and supporting evidence",
                        value=previous.get("note", ""),
                        placeholder="Explain your assessment and reference supporting evidence.",
                    )
                    st.caption(
                        "Notes are kept in this session and included in your download. The original analytical result remains unchanged."
                    )
                    if st.form_submit_button("Save review note", type="primary"):
                        try:
                            saved = review_record(
                                result["test_id"],
                                subject_id,
                                disposition,
                                reviewer,
                                note,
                            )
                            st.session_state.reviews[key] = saved
                            st.session_state.review_history.append(saved.copy())
                            st.session_state.notice = "Review note saved in this session. Download workpapers to retain it."
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
        with evidence_tab:
            table = st.selectbox(
                "Inspect input table",
                list(TABLE_FIELDS),
                format_func=lambda key: TABLE_LABELS[key],
            )
            flat = flatten_bundle(bundle)
            st.dataframe(
                pd.DataFrame(flat[table], columns=TABLE_FIELDS[table]),
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                "Download original run input",
                json.dumps(bundle, indent=2),
                "run-input.json",
                "application/json",
            )
        with download_tab:
            st.write(
                "The download contains the original input, results, readable report, engagement details, current reviewer notes, and the session’s review history."
            )
            st.download_button(
                "Download audit workpapers (.zip)",
                export_workpapers(
                    report,
                    bundle,
                    st.session_state.run_engagement,
                    list(st.session_state.reviews.values()),
                    st.session_state.review_history,
                ),
                "regaudit-workpapers.zip",
                "application/zip",
                type="primary",
            )
            st.download_button(
                "Download results as CSV",
                csv_bytes(
                    report["results"],
                    [
                        "test_id",
                        "subject_type",
                        "subject_id",
                        "contact_id",
                        "status",
                        "reason",
                        "evidence_refs",
                    ],
                ),
                "analytical-results.csv",
                "text/csv",
            )
            st.subheader("Procedures not executed")
            remaining = [
                row for row in report["coverage"] if row["execution"] == "NOT_EXECUTED"
            ]
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Test": row["test_id"],
                            "Procedure": row["title"],
                            "Status": "Not executed",
                        }
                        for row in remaining
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
            st.write(
                "**Population reconciliation:** "
                + report["population"]["count_reconciliation"]
            )
            st.write(
                "Full-population assurance has not been established by this application."
            )
            with st.expander("Run provenance and limitations"):
                st.json(
                    {
                        key: report[key]
                        for key in [
                            "pack_version",
                            "input_sha256",
                            "pack_sha256",
                            "code_sha256",
                            "supported_event_dates",
                        ]
                    }
                )
                for limitation in report["limitations"]:
                    st.write("• " + limitation)

