"""An auditor-first interface over the existing TCPA executors."""

import hashlib
import html
import json
import os
from copy import deepcopy
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from procedure_runner import (
    PROCEDURE_GUIDANCE, PROCEDURE_SPECS, auditor_method,
    prepare_procedure_rows, run_procedure_batch, summarize_tcpa02_reconciliation,
    sample_csv_downloads, subject_of,
)
from engagement_ui import (configure_storage, home_required, render_engagement_home,
                           render_storage_sidebar, persist_engagement, render_save_status, rerun)
from scoping import default_scope_assessment, procedure_phase, scope_decision_for
from test_design_view import method_label, render_test_design
from upload_state import clear_upload, remember_upload
from regaudit import load_catalog
from regaudit.planning import citations, potential_sources
from regaudit.temporal import instant
from regaudit.workspace import read_table, csv_bytes, review_record
from workflow_state import (
    evidence_roles, fingerprint, state_label, invalidate_test, utc_now, engagement_zip,
)

ROOT = Path(__file__).resolve().parent
PACK = load_catalog()
TESTS = {test["id"]: test for test in PACK["tests"]}
MANUAL = {"TCPA-01", "TCPA-24", "TCPA-28", "TCPA-29"}
LABELS = {
    "NO_EXCEPTION": "No exception in this check", "POTENTIAL_EXCEPTION": "Potential exception",
    "INSUFFICIENT_DATA": "Missing or invalid evidence", "REVIEW_REQUIRED": "Auditor review needed",
    "NOT_APPLICABLE": "Outside scope",
}
RESULT_STYLE = {
    "NO_EXCEPTION": ("#e8f7ef", "#17613d", "🟢"),
    "POTENTIAL_EXCEPTION": ("#fff1df", "#925100", "🟠"),
    "INSUFFICIENT_DATA": ("#eaf3ff", "#21588f", "🔵"),
    "REVIEW_REQUIRED": ("#f2ebff", "#6841a0", "🟣"),
    "NOT_APPLICABLE": ("#edf1f4", "#52616d", "⚪"),
}
RESULT_MEANING = {
    "NO_EXCEPTION": "The supplied facts passed this specific automated comparison. Other audit steps may still be needed.",
    "POTENTIAL_EXCEPTION": "A supplied record triggered the rule. Inspect its source evidence and decide whether it is a finding.",
    "INSUFFICIENT_DATA": "A required fact is missing, invalid, or cannot be linked. Obtain or correct evidence and rerun.",
    "REVIEW_REQUIRED": "The rule cannot decide this record from the approved facts alone. Make and document an auditor judgment.",
    "NOT_APPLICABLE": "The approved scope information excluded this record from this test.",
}


def needs_attention(result):
    """Review lists every outcome other than a non-exception."""
    return result.get("status") != "NO_EXCEPTION"
RULE_SUMMARY = {
    "TCPA-09": ("No matching suppression was active when the contact occurred.",
                "A contact fell within an active suppression for the same caller, recipient, channel, and purpose."),
    "TCPA-11": ("The registry snapshot was no more than 31 elapsed days old at the contact time.",
                "The registry snapshot was more than 31 elapsed days old at the contact time."),
    "TCPA-13": ("The contact occurred from 8:00 a.m. through 9:00 p.m. in the recipient’s local time.",
                "The contact occurred before 8:00 a.m. or after 9:00 p.m. in the recipient’s local time."),
}
TABLE_NAMES = {
    "communications": "Communication records", "consents": "Consent records",
    "suppressions": "Suppression history", "dnc_checks": "DNC screening records",
    "control_totals": "Independent control totals", "inbound_messages": "Inbound messages",
    "revocations": "Recorded revocation cases", "form_versions": "Consent form versions",
    "signature_logs": "Signature records", "calendar": "Business-day calendar",
    "destination_systems": "Required destination systems", "rnd_queries": "Number-query records",
    "campaigns": "Campaign register", "suppression_updates": "Suppression updates",
    "internal_dnc_history": "Internal do-not-call history", "affiliate_mapping": "Affiliate mapping",
    "migration_logs": "Migration logs", "opt_out_events": "Opt-out events",
    "notification_queue": "Notification queue", "vendor_acknowledgments": "Vendor acknowledgements",
    "callback_numbers": "Callback numbers", "message_variants": "Message variants",
    "ivr_events": "IVR events", "answer_events": "Answer events",
    "dial_events": "Dial events", "business_line_groups": "Business line groups",
    "exemption_register": "Exemption register", "event_records": "Qualifying events",
    "complaints": "Complaints", "lead_batches": "Lead batches",
    "consent_chain": "Consent chain", "vendor_inventory": "Vendor inventory",
    "suppression_propagation": "Suppression propagation", "artifact_index": "Artifact index",
    "retention_schedule": "Retention schedule",
}


def human(table):
    return TABLE_NAMES.get(table, table.replace("_", " ").capitalize())


st.set_page_config(page_title="RegAudit · Audit workspace", page_icon="◈", layout="wide")
st.markdown("""<style>
.stApp {background:#f7f9fb;color:#182c3b;}
.stMainBlockContainer {max-width:1200px;padding-top:2.5rem;padding-bottom:4rem;}
[data-testid="stSidebar"] {background:#edf2f5;border-right:1px solid #dce4ea;}
h1,h2,h3 {letter-spacing:-.035em;}
h1 {font-size:2.2rem!important;}
[data-testid="stMetric"] {background:white;border:1px solid #dde6eb;border-radius:12px;padding:16px 20px;}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:12px;}
.eyebrow {font-size:.72rem;letter-spacing:.14em;text-transform:uppercase;color:#39717b;font-weight:700;}
.summary {background:#113847;border-radius:16px;padding:25px 30px;color:white;margin:16px 0 22px;}
.summary h3 {color:white;margin:0 0 8px;font-size:1.35rem;}
.summary p {color:#d9e9ed;margin:0;line-height:1.6;}
.step {padding:7px 0;color:#59717e;font-size:.86rem;}
div.stButton>button[kind="primary"] {background:#176d73;border-color:#176d73;}
.evidence-intro {background:#eaf5f4;border:1px solid #b8dcd7;border-left:5px solid #176d73;border-radius:12px;padding:15px 18px;margin:12px 0 20px;}
.evidence-intro strong {display:block;color:#12464b;font-size:1.04rem;margin-bottom:4px;}
.evidence-intro span {color:#3d6268;line-height:1.45;}
.evidence-card {background:#fff;border:1px solid #dbe6e9;border-radius:12px;padding:13px 16px;margin:5px 0 13px;}
.evidence-card strong {color:#143a47;}
.evidence-card small {display:block;color:#617581;margin-top:4px;line-height:1.45;}
.evidence-section {color:#174e58;font-size:.82rem;font-weight:750;letter-spacing:.06em;text-transform:uppercase;margin:18px 0 8px;}
.result-grid {display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;margin:12px 0 20px;}
.result-card {border:1px solid;border-radius:12px;padding:14px 16px;min-height:116px;}
.result-card strong {display:block;font-size:1.5rem;line-height:1.2;margin:5px 0;}
.result-card small {display:block;line-height:1.4;}
</style>""", unsafe_allow_html=True)

DEFAULTS = {
    "nav": "Audit Planning", "selected_tests": [],
    "active_test": "TCPA-24", "stage": "Understand", "library": {}, "prepared": {},
    "runs": {}, "conclusions": {}, "result_reviews": {}, "test_notes": {}, "manual_evidence": {},
    "custom_tests": {}, "test_overrides": {}, "test_versions": {}, "procedure_history": [],
    "archived_work": [], "procedure_uploads": {},
    "engagement": {"name": "TCPA audit", "organization": "", "reviewer": "",
                   "start": date(2026, 10, 1), "end": date(2026, 10, 31)},
    "scope_assessment": default_scope_assessment(),
    "slm_reviews": [], "slm_task_id": "TCPA-07", "combined_pipeline": {}, "proc_single_results": {}, "proc_batch_results": {},
}
for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = deepcopy(value)
ss = st.session_state
source_hash = hashlib.sha256()
for source_file in sorted((ROOT / "regaudit").glob("*.py")):
    source_hash.update(source_file.name.encode())
    source_hash.update(source_file.read_bytes())
configure_storage(Path(os.environ.get("REGAUDIT_DATA_DIR", ROOT / "audit-data")),
                  {"pack": fingerprint(PACK), "engine": source_hash.hexdigest()})
# Preserve navigation for an already-open session after this label update.
ss.nav = {"Audit plan": "Audit Planning", "Perform test": "Fieldwork", "Workpapers": "Reporting"}.get(ss.nav, ss.nav)
if ss.stage in {"Evidence", "Assess"}:
    ss.stage = "Execute Test"
TESTS.update(ss.custom_tests)
for test_id, override in ss.test_overrides.items():
    base = TESTS.get(test_id, {})
    TESTS[test_id] = {**base, **override}
    TESTS[test_id].pop("screening_steps", None)
MANUAL.update(ss.custom_tests)


def procedure_sources(test):
    return test["evidence_requests"] if "evidence_requests" in test else potential_sources(test)


def procedure_snapshot(test_id):
    return {"version": ss.test_versions.get(test_id, 1), "procedure": deepcopy(TESTS[test_id]),
            "additional_instructions": ss.test_notes.get(test_id, "")}


def archive_work(test_id, reason="Procedure or instructions changed"):
    if test_id in ss.runs or test_id in ss.conclusions:
        ss.archived_work.append({"test_id": test_id, "archived_at": utc_now(),
                                 "reason": reason,
                                 "run": deepcopy(ss.runs.get(test_id)),
                                 "conclusion": deepcopy(ss.conclusions.get(test_id)),
                                 "reviews": deepcopy(ss.result_reviews.get(test_id, {}))})
    invalidate_test(test_id, ss)


def save_procedure(test_id, updated):
    previous = deepcopy(TESTS[test_id])
    if updated == previous:
        return
    archive_work(test_id)
    version = ss.test_versions.get(test_id, 1) + 1
    ss.procedure_history.append({"test_id": test_id, "at": utc_now(), "previous": previous,
                                 "current": deepcopy(updated), "version": version})
    ss.test_versions[test_id] = version
    if test_id in ss.custom_tests:
        ss.custom_tests[test_id] = updated
    else:
        ss.test_overrides[test_id] = updated




def navigate(page, test_id=None, stage=None):
    ss.nav = page
    if test_id:
        ss.active_test = test_id
    if stage:
        ss.stage = stage


def open_tcpa01_scoping():
    ss.nav = "Audit Planning"
    ss.planning_view = "scope"


def change_test():
    ss.stage = "Understand"


def go(stage):
    ss.stage = stage


def notice():
    if "notice" in ss:
        st.success(ss.pop("notice"))


def test_status(test_id):
    return state_label(test_id, ss.runs, ss.prepared, ss.conclusions)




def render_plan():
    from planning_view import render_planning
    render_planning(ss, TESTS, PACK, MANUAL, procedure_sources, save_procedure, archive_work, navigate, test_status)


def save_plan(chosen):
    ss.selected_tests = list(chosen)
    if chosen and ss.active_test not in chosen:
        ss.active_test = chosen[0]
    ss.notice = "Audit plan updated."


def render_guidance_panel(test_id):
    """Santosh procedure card: objective, steps, method, applicability, data, boundary."""
    test = TESTS[test_id]
    guidance = PROCEDURE_GUIDANCE[test_id]
    spec = PROCEDURE_SPECS[test_id]
    st.caption(
        f"Method: {guidance['method']} · "
        f"Unit: {spec['unit'].replace('_', ' ').title()} · "
        f"Basis: {guidance['provision']}"
    )
    with st.expander("Procedure objective, test steps & evidence guide", expanded=True):
        st.markdown("**Objective**")
        st.write(guidance["objective"])
        left, right = st.columns([1.3, 1], gap="large")
        with left:
            st.markdown("**Test steps**")
            for i, step in enumerate(guidance["deterministic_steps"], 1):
                st.write(f"{i}. {step}")
        with right:
            st.markdown("**Method**")
            st.write(guidance["method"])
            st.markdown("**Applies to**")
            st.write(guidance["applicability"])
            st.markdown("**Required data**")
            for item in guidance["required_data"]:
                st.write(f"• {item}")
            st.markdown("**Reviewer boundary**")
            st.write(guidance["reviewer_boundary"])
        with st.expander("Regulatory references"):
            for label, url in citations(test):
                st.markdown(f"[{label}]({url})")
    additional_info = guidance.get("additional_info")
    if additional_info:
        with st.expander("Additional details", expanded=False):
            st.markdown(additional_info)
    if test_id in ss.test_overrides and test_id not in MANUAL:
        st.info("You tailored this procedure. The analytical check still uses the original pack rules; review your changed criteria manually.")


def record_run(proc_id, output, source, sample=False):
    """Hand a Santosh procedure result to the auditor review stage."""
    invalidate_test(proc_id, ss)
    ss.runs[proc_id] = {
        **output, "sample": bool(sample), "source": source, "run_at": utc_now(),
        "engagement": deepcopy(ss.engagement),
        "procedure_notes": ss.test_notes.get(proc_id, ""),
        "procedure_snapshot": procedure_snapshot(proc_id),
        "evidence_manifest": [],
    }
    ss.stage = "Review"
    rerun()


def _show_saved_upload(proc_id, slot, uploaded, label):
    """Restore a saved CSV and let the auditor remove it."""
    attached = remember_upload(ss, proc_id, slot, uploaded)
    if attached and uploaded is None:
        note, action = st.columns([5, 1])
        note.caption(f"Attached {label}: `{attached.name}`")
        if action.button("Remove", key=f"proc_remove_{proc_id}_{slot}"):
            clear_upload(ss, proc_id, slot)
            rerun()
    return attached


def render_scope_notice(proc_id, *, row_level=False):
    """Show the confirmed TCPA-01 scope for this test. Returns (apply_scope, scope_ref)."""
    decision = scope_decision_for(ss.get("scope_assessment"), proc_id)
    apply_scope = False
    scope_ref = ""
    if decision["can_inherit"]:
        doc_note = f", {decision['supporting_doc']}" if decision["supporting_doc"] else ""
        if row_level:
            st.info(
                f"**{proc_id}** is in scope (`{decision['scope_ref']}`{doc_note}). "
                "Blank rows count as in scope. Rows marked no or unknown are left alone."
            )
            inherit_label = "Treat blank rows as in scope"
            scope_mode = st.radio(
                "How should blank rows be handled?",
                [
                    inherit_label,
                    "Leave blank rows for review",
                ],
                horizontal=True,
                key=f"proc_scope_mode_{proc_id}",
            )
            if scope_mode == inherit_label:
                apply_scope = True
                scope_ref = decision["scope_ref"]
        else:
            st.info(f"**{proc_id}** is in scope (`{decision['scope_ref']}`{doc_note}).")
        return apply_scope, scope_ref
    if not decision["approved"]:
        reason_msg = "TCPA-01 scope has not been confirmed in Audit Planning."
    elif decision["status"] == "Review needed":
        reason_msg = f"TCPA-01 marked **{proc_id}** as **Review needed** ({decision['reason']})."
    elif decision["status"] == "Exclude":
        reason_msg = f"TCPA-01 marked **{proc_id}** as **Exclude** ({decision['reason']})."
    else:
        reason_msg = f"No confirmed TCPA-01 scope decision was found for **{proc_id}**."
    if not decision["approved"]:
        if row_level:
            st.warning(
                f"{reason_msg} Blank rows will not count as in scope. "
                "Map applicability from the file, or confirm TCPA-01 in Audit Planning."
            )
        else:
            st.warning(f"{reason_msg} Confirm TCPA-01 in Audit Planning.")
    elif row_level:
        st.warning(f"{reason_msg} Blank rows will not count as in scope. Map applicability from the file.")
    else:
        st.warning(reason_msg)
    st.button(
        "Open TCPA-01 scoping in Audit Planning",
        key=f"open_scope_{proc_id}",
        on_click=open_tcpa01_scoping,
    )
    return apply_scope, scope_ref


def render_csv_procedure(proc_id):
    """Upload, map, preview, and run. No single-item path."""
    spec = PROCEDURE_SPECS[proc_id]
    downloads = sample_csv_downloads(proc_id)
    st.write(
        f"Upload the files for **{proc_id}**, map the columns, preview the rows, then run the check."
    )
    if downloads:
        dl_cols = st.columns(len(downloads))
        for col, (btn_label, fname, payload) in zip(dl_cols, downloads):
            col.download_button(
                btn_label, payload, fname, "text/csv", width="stretch",
                key=f"proc_dl_{proc_id}_{fname}",
            )
    st.subheader("1. Upload files")
    up_comm = st.file_uploader(
        spec.get("primary_label", "Upload population CSV (required)"),
        type=["csv"], key=f"proc_comm_csv_{proc_id}",
    )
    up_comm = _show_saved_upload(proc_id, "primary", up_comm, "population CSV")
    supp_table = spec.get("supporting_table")
    up_supp = None
    supp_complete = True
    supp_ref = "workpaper://batch-reconciliation"
    expected_sources_list = []
    ptz_batch, win_from_batch, win_through_batch = "UTC", None, None

    if proc_id == "TCPA-02":
        st.markdown("#### A. Confirm population scope")
        scope_ans = (ss.get("scope_assessment") or {}).get("answers") or {}
        eng_start = ss.engagement.get("start") or date(2026, 10, 1)
        eng_end = ss.engagement.get("end") or date(2026, 10, 31)
        s1, s2, s3 = st.columns(3)
        s1.caption(f"**Audit period:** {eng_start} to {eng_end}")
        s1.caption(f"**Business unit(s):** {', '.join(scope_ans.get('business_units') or []) or ss.engagement.get('organization', '—')}")
        s2.caption(f"**Channels:** {', '.join(scope_ans.get('channels') or []) or 'Not set in TCPA-01'}")
        s2.caption(f"**Third-party vendors:** {scope_ans.get('vendors_involved', 'Uncertain')}")
        expected_sources_raw = s3.text_input(
            "Expected source systems (optional, comma-separated)",
            value="",
            placeholder="e.g. dialer-east, sms-vendor-a",
            key="tcpa02_expected_sources",
        )
        expected_sources_list = [s.strip() for s in expected_sources_raw.split(",") if s.strip()]
        p1, p2, p3 = st.columns(3)
        ptz_batch = p1.selectbox(
            "Reporting / partition timezone",
            ["America/Chicago", "America/New_York", "America/Los_Angeles", "UTC"],
            key="proc_batch_ptz",
        )
        win_from_batch = p2.date_input("Extract window from", value=eng_start, key="proc_batch_wfrom")
        win_through_batch = p3.date_input("Extract window through", value=eng_end, key="proc_batch_wthrough")
        st.markdown("#### B. Upload evidence")
        st.info(
            "**Optional supporting documents (RAG to be implemented):** AI-assisted review of policies and procedures, "
            "extraction SQL, data dictionaries, and vendor reports is planned for a future release."
        )

    if supp_table:
        up_supp = st.file_uploader(
            f"Upload {spec['supporting_label']} (required)",
            type=["csv"], key=f"proc_supp_csv_{proc_id}",
        )
        up_supp = _show_saved_upload(proc_id, "supporting", up_supp, spec["supporting_label"])
        if up_supp:
            supp_complete = True
            supp_ref = f"upload://{up_supp.name}"
        else:
            supp_complete = False
            supp_ref = ""
    extra_uploads = {}
    for file_spec in spec.get("extra_files") or []:
        extra_uploads[file_spec["table"]] = _show_saved_upload(
            proc_id,
            f"extra_{file_spec['table']}",
            st.file_uploader(
                f"Upload {file_spec['label']} (required)",
                type=["csv"],
                key=f"proc_extra_{proc_id}_{file_spec['table']}",
            ),
            file_spec["label"],
        )
    apply_scope, scope_ref = render_scope_notice(
        proc_id, row_level=spec.get("unit") == "communication"
    )
    if not up_comm:
        return
    try:
        comm_headers, comm_records = read_table(up_comm.getvalue(), up_comm.name)
    except (ValueError, UnicodeError) as exc:
        st.error(str(exc))
        return
    if not comm_records:
        st.warning("The uploaded file has headers but no data rows.")
        return
    comm_stamp = hashlib.sha256(up_comm.getvalue()).hexdigest()[:12]
    st.subheader(f"2. Map columns from `{up_comm.name}`")
    st.caption(
        f"{len(comm_records)} row(s) loaded from `{up_comm.name}`. Exact column matches are selected automatically."
    )
    comm_mapping = {}
    cols = st.columns(2)
    for idx, (field_key, field_label, is_req) in enumerate(spec["primary_fields"]):
        placeholder = "— Select column —" if is_req else "— Not mapped —"
        options = [placeholder] + comm_headers
        default_idx = options.index(field_key) if field_key in comm_headers else 0
        choice = cols[idx % 2].selectbox(
            field_label, options, index=default_idx,
            key=f"proc_map_{proc_id}_{comm_stamp}_{field_key}",
        )
        comm_mapping[field_key] = "" if choice == placeholder else choice
    prepared_comm = None
    comm_map_error = None
    try:
        prepared_comm = prepare_procedure_rows(comm_records, comm_mapping, spec["primary_fields"])
    except ValueError as exc:
        comm_map_error = str(exc)
    if comm_map_error:
        st.info(comm_map_error)
    elif prepared_comm is not None:
        st.markdown(f"**Preview mapped rows from `{up_comm.name}`**")
        st.dataframe(pd.DataFrame(prepared_comm).head(8), hide_index=True, width="stretch")
    prepared_supp = []
    supp_map_error = None
    if supp_table and up_supp:
        try:
            supp_headers, supp_records = read_table(up_supp.getvalue(), up_supp.name)
        except (ValueError, UnicodeError) as exc:
            supp_map_error = str(exc)
            st.info(f"Could not read `{up_supp.name}`: {supp_map_error}")
        else:
            supp_stamp = hashlib.sha256(up_supp.getvalue()).hexdigest()[:12]
            st.markdown(f"**Map columns from `{up_supp.name}`**")
            st.caption(
                f"{len(supp_records)} {supp_table.replace('_', ' ')} row(s) loaded from `{up_supp.name}`."
            )
            supp_mapping = {}
            scols = st.columns(2)
            for idx, (field_key, field_label, is_req) in enumerate(spec["supporting_fields"]):
                placeholder = "— Select column —" if is_req else "— Not mapped —"
                options = [placeholder] + supp_headers
                default_idx = options.index(field_key) if field_key in supp_headers else 0
                choice = scols[idx % 2].selectbox(
                    field_label, options, index=default_idx,
                    key=f"proc_smap_{proc_id}_{supp_stamp}_{field_key}",
                )
                supp_mapping[field_key] = "" if choice == placeholder else choice
            try:
                prepared_supp = prepare_procedure_rows(supp_records, supp_mapping, spec["supporting_fields"])
            except ValueError as exc:
                supp_map_error = str(exc)
            if supp_map_error:
                st.info(supp_map_error)
            elif prepared_supp:
                st.markdown(f"**Preview mapped rows from `{up_supp.name}`**")
                st.dataframe(pd.DataFrame(prepared_supp).head(8), hide_index=True, width="stretch")
            elif not supp_records:
                st.caption(f"`{up_supp.name}` has headers but no data rows.")
    prepared_extra = {}
    extra_error = None
    missing_extra = [
        file_spec["label"]
        for file_spec in spec.get("extra_files") or []
        if not extra_uploads.get(file_spec["table"])
    ]
    if missing_extra:
        st.info("Upload the required supporting files before running this check: " + ", ".join(missing_extra) + ".")
    for file_spec in spec.get("extra_files") or []:
        uploaded = extra_uploads.get(file_spec["table"])
        if not uploaded or extra_error:
            continue
        st.markdown(f"**Map columns from `{uploaded.name}`**")
        try:
            extra_headers, extra_records = read_table(uploaded.getvalue(), uploaded.name)
            st.caption(
                f"{len(extra_records)} {file_spec['label']} row(s) loaded from `{uploaded.name}`."
            )
            extra_stamp = hashlib.sha256(uploaded.getvalue()).hexdigest()[:12]
            extra_mapping = {}
            ecols = st.columns(2)
            for idx, (field_key, field_label, is_req) in enumerate(file_spec["fields"]):
                placeholder = "— Select column —" if is_req else "— Not mapped —"
                options = [placeholder] + extra_headers
                default_idx = options.index(field_key) if field_key in extra_headers else 0
                choice = ecols[idx % 2].selectbox(
                    field_label, options, index=default_idx,
                    key=f"proc_emap_{proc_id}_{file_spec['table']}_{extra_stamp}_{field_key}",
                )
                extra_mapping[field_key] = "" if choice == placeholder else choice
            prepared_extra[file_spec["table"]] = prepare_procedure_rows(
                extra_records, extra_mapping, file_spec["fields"],
            )
            if prepared_extra[file_spec["table"]]:
                st.markdown(f"**Preview mapped rows from `{uploaded.name}`**")
                st.dataframe(
                    pd.DataFrame(prepared_extra[file_spec["table"]]).head(8),
                    hide_index=True,
                    width="stretch",
                )
            else:
                st.caption(f"`{uploaded.name}` has headers but no data rows.")
        except (ValueError, UnicodeError) as exc:
            extra_error = str(exc)
            st.info(extra_error)
    missing_supporting = bool(supp_table) and not up_supp
    if missing_supporting:
        st.info(f"Upload the {spec['supporting_label']} before running this check.")
    ready = (
        prepared_comm is not None
        and not comm_map_error
        and not supp_map_error
        and not extra_error
        and not missing_supporting
        and not missing_extra
        and (not supp_table or bool(up_supp))
    )
    if ready:
        if spec.get("unit") == "communication" and apply_scope:
            dec_key = f"{proc_id}_decision"
            row_no = sum(1 for r in prepared_comm if str(r.get(dec_key) or "").strip().lower() == "no")
            row_uncertain = sum(
                1 for r in prepared_comm
                if str(r.get(dec_key) or "").strip().lower() not in {"", "yes", "no"}
            )
            row_blank = sum(1 for r in prepared_comm if not str(r.get(dec_key) or "").strip())
            if row_no or row_uncertain:
                kept = []
                if row_no:
                    kept.append(f"{row_no} row(s) marked no stay out of scope")
                if row_uncertain:
                    kept.append(f"{row_uncertain} row(s) marked unknown stay unresolved")
                st.warning(
                    f"{'. '.join(kept)}. The {row_blank} blank row(s) count as in scope."
                )
    uploaded_files = [up_comm]
    if up_supp:
        uploaded_files.append(up_supp)
    uploaded_files.extend(item for item in extra_uploads.values() if item)
    packaged = bool(uploaded_files) and all(
        is_packaged_example(item.name, item.getvalue()) for item in uploaded_files
    )
    is_practice_upload = st.checkbox(
        "Label this run as a fictional / practice dataset (not real engagement evidence)",
        value=packaged,
        key=f"practice_flag_{proc_id}",
    )
    if is_practice_upload:
        st.caption("Practice datasets are clearly labeled in results and exported workpapers.")
    if st.button(
        f"Run {proc_id} on {len(comm_records)} row(s)",
        type="primary", disabled=not ready, key=f"proc_run_btn_{proc_id}",
    ):
        try:
            output = run_procedure_batch(
                proc_id, prepared_comm, supporting_rows=prepared_supp,
                supporting_complete=supp_complete, supporting_ref=supp_ref,
                apply_scope_to_all=apply_scope, scope_ref=scope_ref,
                partition_timezone=ptz_batch, window_from=win_from_batch,
                window_through=win_through_batch, extra_tables=prepared_extra,
                expected_sources=expected_sources_list if proc_id == "TCPA-02" else None,
            )
            record_run(proc_id, output, up_comm.name, sample=is_practice_upload)
        except (ValueError, TypeError) as exc:
            st.error(f"Could not run {proc_id}: {exc}")


def understand(test_id):
    test = TESTS[test_id]
    if test_id in PROCEDURE_GUIDANCE:
        render_guidance_panel(test_id)
    else:
        st.subheader("What are we testing?")
        st.write(test["objective"])
        with st.container(border=True):
            for i, step in enumerate(test["steps"], 1):
                st.write(f"**{i}.** {step}")
        left, right = st.columns([1, 1])
        with left:
            st.markdown("**Evidence to request**")
            for source in procedure_sources(test):
                st.write("• " + source)
        with right:
            st.markdown("**What this test can establish**")
            st.write(test["limitation"])
            if test_id in MANUAL:
                st.info("This procedure is auditor-led. Automated policy reading is not available in this version.")
            else:
                st.caption("The check performs defined comparisons on supplied records. Original artifacts and professional judgment remain part of your review.")
                if test_id in ss.test_overrides:
                    st.info("You tailored this procedure. The analytical check still uses the original pack rules; review your changed criteria manually.")
        with st.expander("Regulatory references and detailed check logic"):
            st.write(test["provision"])
            for label, url in citations(test):
                st.markdown(f"[{label}]({url})")
    with st.form(f"notes_{test_id}"):
        notes = st.text_area("Additional audit instructions", value=ss.test_notes.get(test_id, ""),
                             placeholder="Record extra steps, context, or evidence to request.")
        st.caption("These notes are included in workpapers for manual review. They do not change the automated pack rules.")
        if st.form_submit_button("Save instructions"):
            if notes != ss.test_notes.get(test_id, ""):
                archive_work(test_id)
                ss.test_notes[test_id] = notes
            st.success("Instructions saved.")
    st.button("Continue to Execute Test →", type="primary", on_click=go, args=("Execute Test",))


def is_bundled_practice(item):
    if item.get("source") == "uploaded":
        return False
    name = item.get("name", "")
    path = ROOT / "examples" / name
    return (name.startswith("tcpa-") and "-large-" in name and path.is_file()
            and hashlib.sha256(path.read_bytes()).hexdigest() == hashlib.sha256(item["bytes"]).hexdigest())


def audit_files():
    return {key: item for key, item in ss.library.items() if not is_bundled_practice(item)}


def packaged_example_path(name):
    if name != Path(name).name or not name.startswith("tcpa-"):
        return None
    for folder in (ROOT / "examples", ROOT / "examples" / "archive"):
        path = folder / name
        if path.is_file():
            return path
    return None


def is_packaged_example(name, data):
    path = packaged_example_path(name)
    return bool(path) and hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(data).digest()


def remove_audit_file(digest):
    if digest not in audit_files():
        return
    name = ss.library[digest]["name"]
    for test_id, prepared in list(ss.prepared.items()):
        if any(item.get("sha256") == digest for item in prepared.get("manifests", [])):
            invalidate_test(test_id, ss)
            ss.prepared.pop(test_id, None)
            if ss.active_test == test_id:
                ss.stage = "Execute Test"
    for test_id, run in list(ss.runs.items()):
        if any(item.get("sha256") == digest for item in run.get("evidence_manifest", [])):
            invalidate_test(test_id, ss)
            ss.prepared.pop(test_id, None)
    ss.archived_work = [entry for entry in ss.archived_work
                        if not any(item.get("sha256") == digest
                                   for item in (entry.get("run") or {}).get("evidence_manifest", []))]
    for key in list(ss):
        if key.startswith("role_") and ss[key] == digest:
            del ss[key]
    ss.library.pop(digest, None)
    ss["_upload_epoch"] = ss.get("_upload_epoch", 0) + 1
    ss.notice = f"Removed {name}. Any results based on this file were cleared."


def add_files(test_id):
    files = st.file_uploader("Upload CSV or Excel files", type=["csv", "xlsx"], accept_multiple_files=True,
                             key=f"files_{test_id}_{ss.get('_upload_epoch', 0)}",
                             help="Files are saved locally with this engagement and can be reused across its tests.")
    for file in files:
        data = file.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        fictional = is_packaged_example(file.name, data)
        if digest not in ss.library:
            ss.library[digest] = {"name": file.name, "bytes": data, "sha256": digest,
                                  "source": "uploaded", "fictional": fictional}
        else:
            ss.library[digest]["source"] = "uploaded"
            ss.library[digest]["name"] = file.name
            ss.library[digest]["fictional"] = fictional
        ss[f"_recent_upload_{test_id}"] = digest
    available = audit_files()
    if available:
        st.markdown('<div class="evidence-section">Saved audit files in this engagement</div>', unsafe_allow_html=True)
        for digest, item in available.items():
            label, action = st.columns([5, 1])
            label.caption(f"📄 {item['name']} · {'Fictional practice file' if item.get('fictional') else 'Uploaded evidence'} · Available for reuse")
            action.button("Remove", key=f"remove_{digest}", on_click=remove_audit_file,
                          args=(digest,), width="stretch", help=f"Remove {item['name']} from this engagement")
    else:
        st.caption("No audit files uploaded yet. Practice data stays separate from this file list.")


def choose_table(test_id, role, index, single=False):
    table, fields = role["table"], role["fields"]
    if not single:
        st.markdown(f"**{human(table)}** · {'Main population' if role['primary'] else 'Supporting evidence'}")
    available = audit_files()
    if single and not available:
        st.caption("Upload the communication records file above to continue.")
        return None, None
    options = [None] + list(available)
    file_labels = {None: "Choose an uploaded file…", **{key: f"{value['name']} · uploaded" for key, value in available.items()}}
    saved_manifest = next((m for m in ss.prepared.get(test_id, {}).get("manifests", []) if m["table"] == table), {})
    saved_file = saved_manifest.get("sha256")
    if single and len(available) == 1 and (saved_file in available or ss.get(f"_recent_upload_{test_id}") in available):
        selected = next(iter(available))
        st.success(f"Using {available[selected]['name']} for {human(table).lower()}.")
    else:
        selected = st.selectbox(f"Choose a file for {human(table).lower()}", options,
                                index=options.index(saved_file) if saved_file in options else 0,
                                format_func=file_labels.get,
                                key=f"role_{test_id}_{index}")
    if selected is None:
        return None, None
    item = available[selected]
    try:
        data = item["bytes"]
        if item["name"].lower().endswith(".xlsx"):
            from io import BytesIO
            book = pd.ExcelFile(BytesIO(data))
            sheet = st.selectbox("Worksheet", book.sheet_names, key=f"sheet_{test_id}_{index}_{selected}")
            frame = book.parse(sheet, dtype=str, keep_default_na=False)
            data = frame.to_csv(index=False).encode()
            headers, rows = read_table(data, "sheet.csv")
        else:
            headers, rows = read_table(data, item["name"])
        required_fields = [(key, label) for key, label, required in fields if required]
        auto_matched = sum(key in headers for key, _ in required_fields)
        st.markdown("**Review the data we will test**")
        count_col, found_col = st.columns(2)
        count_col.metric("Records in this file", f"{len(rows):,}")
        found_col.metric("Required information found", f"{auto_matched} of {len(required_fields)}")
        if auto_matched == len(required_fields):
            st.success("We found the information this test needs. Check the sample rows before continuing.")
        else:
            missing_labels = [label.replace(" (required)", "") for key, label in required_fields if key not in headers]
            st.warning("We could not identify: " + ", ".join(missing_labels) + ". Tell us where to find it below.")
        st.caption("Sample rows from your original file. Check that dates, identifiers and other values look right.")
        st.dataframe(pd.DataFrame(rows).head(8), hide_index=True, width="stretch")
        with st.expander(f"Something looks wrong? Correct how we read `{item['name']}`",
                         expanded=auto_matched != len(required_fields)):
            st.write(
                f"For each item the test needs, choose the column in `{item['name']}` that contains it. "
                "For example, your 'Call Date' column may contain the contact time."
            )
            mapping = {}
            a, b = st.columns(2)
            for n, (key, label, required) in enumerate(fields):
                opts = [""] + headers
                default_column = saved_manifest.get("mapping", {}).get(key, key) if selected == saved_file else key
                mapping[key] = (a if n % 2 == 0 else b).selectbox(
                    label, opts, index=opts.index(default_column) if default_column in opts else 0,
                    format_func=lambda value: value or "Not mapped",
                    key=f"map_{test_id}_{index}_{selected}_{key}")
        unmapped = [label.replace(" (required)", "") for key, label in required_fields if not mapping.get(key)]
        if unmapped:
            st.warning("Before testing, tell us where to find: " + ", ".join(unmapped) + ".")
            return None, None
        prepared = prepare_procedure_rows(rows, mapping, fields)
        if role["primary"] and not prepared:
            st.warning("The primary file has no data rows. Choose a populated file.")
            return None, None
        return prepared, {"file": item["name"], "sha256": selected, "table": table, "mapping": mapping}
    except (ValueError, TypeError, UnicodeError, ImportError) as exc:
        st.error(f"Could not prepare {human(table).lower()}: {exc}")
        return None, None


def evidence(test_id):
    if test_id in MANUAL:
        st.subheader("Record the evidence you reviewed")
        st.write("Reference the policies, training records, interviews, or walkthroughs used for this procedure.")
        st.info("Document upload and automated document assessment are not implemented. Record your review and references here.")
        with st.form(f"manual_evidence_{test_id}"):
            text = st.text_area("Evidence references and observations", value=ss.manual_evidence.get(test_id, ""), height=180,
                                placeholder="Document title, version, section/page, or workpaper reference…")
            if st.form_submit_button("Save evidence references", type="primary"):
                if not text.strip():
                    st.error("Enter at least one evidence reference or explain what is missing.")
                else:
                    if text != ss.manual_evidence.get(test_id):
                        invalidate_test(test_id, ss)
                    ss.manual_evidence[test_id] = text
                    ss.prepared[test_id] = {"mode": "manual", "references": text}
                    ss.stage = "Execute Test"
                    rerun()
        return test_id in ss.prepared and ss.prepared[test_id].get("references") == text
    st.subheader("Provide evidence for this test")
    if test_id in {"TCPA-09", "TCPA-11", "TCPA-13"}:
        with st.expander("Practice with fictional data · Download CSV files", expanded=False):
            st.write("Download these fictional files, then upload them below. Practice and organization data use the same check.")
            number = test_id.split("-")[1]
            missing_practice = []
            for role in evidence_roles(PROCEDURE_SPECS[test_id]):
                name = ("tcpa-13-upload-practice-1000.csv" if test_id == "TCPA-13"
                        else f"tcpa-{number}-large-{role['table'].replace('_', '-')}.csv")
                path = ROOT / "examples" / name
                if not path.is_file():
                    path = ROOT / "examples" / "archive" / name
                if path.is_file():
                    st.download_button(f"Download {human(role['table']).lower()} CSV", path.read_bytes(),
                                       name, "text/csv", key=f"practice_download_{test_id}_{role['table']}")
                else:
                    missing_practice.append(name)
            if missing_practice:
                st.info("Practice files for this test are being replaced. Upload your own evidence to continue.")
            else:
                st.caption("Fictional records for interface testing only. They do not establish source completeness.")
    else:
        st.caption("Upload your audit evidence to run this test.")
    spec = PROCEDURE_SPECS[test_id]
    st.markdown('<div class="evidence-intro"><strong>Upload your audit data</strong>'
                '<span>Choose the files requested below. We will show a 10-row preview and match column names before running the check.</span></div>',
                unsafe_allow_html=True)
    st.markdown('<div class="evidence-section">Files this test needs</div>', unsafe_allow_html=True)
    for role in evidence_roles(spec):
        required = [label.replace(" (required)", "") for _, label, needed in role["fields"] if needed]
        st.markdown(f'<div class="evidence-card"><strong>{html.escape(human(role["table"]))}</strong>'
                    f'<small>{"Main population" if role["primary"] else "Supporting evidence"} · '
                    f'{len(required)} required columns: {html.escape(", ".join(required))}</small></div>',
                    unsafe_allow_html=True)
    st.markdown('<div class="evidence-section">Upload files</div>', unsafe_allow_html=True)
    add_files(test_id)
    tables, manifests = {}, []
    roles = evidence_roles(spec)
    if len(roles) > 1:
        st.markdown('<div class="evidence-section">Review each file before testing</div>', unsafe_allow_html=True)
        st.caption("First identify which file contains each type of record. Then check the sample rows and any missing information for that file.")
    else:
        st.markdown('<div class="evidence-section">Review your file before testing</div>', unsafe_allow_html=True)
        st.caption("Confirm that the right file is selected, then check its record count and sample rows. We will ask about anything we cannot identify.")
    for i, role in enumerate(roles):
        if len(roles) > 1:
            with st.container(border=True):
                st.caption(f"Evidence type {i + 1} of {len(roles)}")
                rows, manifest = choose_table(test_id, role, i)
        else:
            rows, manifest = choose_table(test_id, role, i, single=True)
        if rows is not None:
            tables[role["table"]] = rows
            manifests.append(manifest)
    if len(roles) > 1:
        if len(manifests) == len(roles):
            st.success(f"All {len(roles)} evidence types have a file and required column matches.")
        else:
            st.info(f"{len(manifests)} of {len(roles)} evidence types ready. Assign and check each file before saving.")
    primary = spec.get("population_table", "communications")
    files_ready = len(manifests) == len(roles) and primary in tables and bool(tables[primary])
    fictional_upload = any(ss.library[item["sha256"]].get("fictional") for item in manifests)
    practice_only = files_ready and all(ss.library[item["sha256"]].get("fictional") for item in manifests)
    st.markdown('<div class="evidence-section">Before you run</div>', unsafe_allow_html=True)
    complete, reference, apply_scope, scope_ref = False, "", False, ""
    if not files_ready:
        st.info("Finish uploading and reviewing the required files first.")
    elif practice_only:
        st.info("Fictional practice files are ready. You can run the check to explore the results. This does not verify a bank's complete population.")
        complete = True
        reference = "Packaged fictional practice files; no independent source reconciliation"
    else:
        complete = st.checkbox("I checked that these files cover the records for this audit period",
                               key=f"complete_{test_id}")
        reference = st.text_input("How did you check? Add a workpaper or source report reference",
                                  placeholder="For example: dialer control totals, WP-13",
                                  key=f"recon_{test_id}")
        st.caption("A file with the right columns may still omit records. Check its counts against an independent source before confirming.")
        if spec["unit"] == "communication":
            with st.expander("Optional: include every uploaded row in this test"):
                st.write("Use this only when the audit team has approved that every row belongs in this test. Otherwise, the check reads the applicability information in the file.")
                apply_scope = st.checkbox("Every uploaded row is in scope", key=f"scope_{test_id}")
                if apply_scope:
                    scope_ref = st.text_input("Where is that scope decision recorded?", key=f"scope_ref_{test_id}")
    timezone = "UTC"
    if test_id == "TCPA-02":
        timezone = st.selectbox("Source partition timezone", ["UTC", "America/New_York", "America/Chicago", "America/Los_Angeles"])
    ready = files_ready and complete and bool(reference.strip()) and (not apply_scope or bool(scope_ref.strip()))
    payload = {"mode": "uploaded", "tables": tables, "manifests": manifests,
               "fictional": fictional_upload,
               "name": "Downloaded fictional CSVs" if fictional_upload else "Uploaded audit evidence",
               "complete": complete, "reference": reference.strip(), "apply_scope": apply_scope,
               "scope_ref": scope_ref.strip(), "timezone": timezone}
    if st.button("Save evidence for this test", type="primary", disabled=not ready):
        if fingerprint(payload) != fingerprint(ss.prepared.get(test_id)):
            invalidate_test(test_id, ss)
        ss.prepared[test_id] = payload
        ss.stage = "Execute Test"
        rerun()
    return ready and fingerprint(payload) == fingerprint(ss.prepared.get(test_id))


def execute_test(test_id):
    """Santosh procedure execution inside the auditor fieldwork stages."""
    spec = PROCEDURE_SPECS.get(test_id)
    if spec and spec.get("runner") != "manual" and spec.get("primary_fields"):
        if test_id in {"TCPA-03", "TCPA-07"}:
            from model_review_view import render_slm_review

            def _scored(output, pipeline, proc_id=test_id):
                record_run(
                    proc_id,
                    output,
                    pipeline.get("filename") or "uploaded",
                    sample=bool(pipeline.get("sample")),
                )

            render_scope_notice(test_id)
            render_slm_review(test_id, on_scored=_scored)
            return
        render_csv_procedure(test_id)
        return
    render_scope_notice(test_id)
    ready = evidence(test_id)
    if ready:
        st.divider()
        assess(test_id)
    elif ss.prepared.get(test_id):
        st.caption("Save the current evidence choices above before running the check. Previous saved inputs will not be run by mistake.")


def assess(test_id):
    prepared = ss.prepared.get(test_id)
    st.subheader("Perform the test")
    if not prepared:
        st.info("Provide evidence before performing this test.")
        st.button("Provide evidence →", type="primary", on_click=go, args=("Execute Test",))
        return
    if prepared["mode"] == "manual":
        st.write("Carry out the procedure using your referenced evidence. Record any gaps and your conclusion in the next step.")
        st.text(prepared["references"])
        st.button("Record your review →", type="primary", on_click=go, args=("Review",))
        return
    is_sample = prepared["mode"] in {"sample", "large_sample"} or prepared.get("fictional", False)
    st.info("Fictional example · " + prepared["name"] if is_sample else "Your saved evidence will be evaluated using the existing analytical rules.")
    if prepared["mode"] != "sample":
        st.dataframe(pd.DataFrame([{"Evidence": human(k), "Records": len(v)} for k, v in prepared["tables"].items()]), hide_index=True, width="stretch")
    st.caption("This check does not assess the complete audit objective. Unresolved facts and professional judgments remain for review.")
    if test_id in ss.test_overrides:
        st.warning("This run evaluates the original analytical rule, not your edited steps. Include the additional work in your manual review.")
    if prepared.get("mode") == "sample":
        st.warning("Single-item sample runs were removed. Upload CSV evidence for this test.")
        return
    if st.button("Run analytical check", type="primary"):
        try:
            with st.spinner("Checking the supplied evidence…"):
                spec = PROCEDURE_SPECS[test_id]
                tables = deepcopy(prepared["tables"])
                primary = tables.pop(spec.get("population_table", "communications"))
                supporting = tables.pop(spec.get("supporting_table"), [])
                output = run_procedure_batch(
                    test_id, primary, supporting_rows=supporting,
                    supporting_complete=prepared["complete"], supporting_ref=prepared["reference"],
                    apply_scope_to_all=prepared["apply_scope"], scope_ref=prepared["scope_ref"],
                    partition_timezone=prepared["timezone"], window_from=ss.engagement["start"],
                    window_through=ss.engagement["end"], extra_tables=tables)
            if not output["report"]["results"]:
                st.warning("No records were evaluated. Review the evidence requirements; this is not a clear result.")
                return
            invalidate_test(test_id, ss)
            ss.runs[test_id] = {**output, "sample": is_sample,
                                "source": prepared.get("name", "Uploaded engagement evidence"),
                                "run_at": utc_now(), "engagement": deepcopy(ss.engagement),
                                "procedure_notes": ss.test_notes.get(test_id, ""),
                                "procedure_snapshot": procedure_snapshot(test_id),
                                "evidence_manifest": prepared.get("manifests", [])}
            ss.stage = "Review"
            rerun()
        except (ValueError, TypeError, KeyError) as exc:
            st.error(f"The check could not finish: {exc}")


def render_execution_context(test_id, run):
    test = TESTS[test_id]
    guidance = PROCEDURE_GUIDANCE.get(test_id, {})
    st.subheader("What this check did")
    st.write(test["objective"])
    engagement = run.get("engagement", ss.engagement)
    period_start, period_end = engagement.get("start"), engagement.get("end")
    st.caption(f"Audit period: {period_start} to {period_end} · "
               f"Source: {'fictional practice files' if run.get('sample') else 'uploaded engagement evidence'}")
    bundle = run.get("bundle", {})
    inputs = [(human(role["table"]), len(bundle.get(role["table"], [])))
              for role in evidence_roles(PROCEDURE_SPECS[test_id]) if role["table"] in bundle]
    if inputs:
        st.write("**Records supplied:** " + " · ".join(f"{label}: {count:,}" for label, count in inputs))
    if test_id in RULE_SUMMARY:
        clear, potential = RULE_SUMMARY[test_id]
        a, b = st.columns(2)
        a.success("**No exception in this check when:** " + clear)
        b.warning("**Potential exception when:** " + potential)
        with st.expander("See the exact comparisons and limits"):
            for step in guidance.get("deterministic_steps", []):
                st.write("• " + step)
            st.caption("Still for auditor review: " + guidance.get("reviewer_boundary", test["limitation"]))
    else:
        st.markdown("**What was checked**" if test_id in {"TCPA-15", "TCPA-19", "TCPA-21", "TCPA-25", "TCPA-27"} else "**Rules applied to the supplied records**")
        for step in guidance.get("deterministic_steps", []):
            st.write("• " + step)
        note = test["limitation"]
        if test_id not in {"TCPA-15", "TCPA-19", "TCPA-21", "TCPA-25", "TCPA-27"}:
            note = "The automated comparison covers part of this procedure. " + note
        st.caption(note)


def result_disposition(result):
    """Explain the automated outcome from the rule result. No model is required."""
    label = LABELS.get(result["status"], result["status"])
    return f"{label}: {result['reason']}"


def tcpa02_related_rows(result, bundle):
    """Return the full population rows and control-total row behind one TCPA-02 result."""
    from regaudit.temporal import instant, zone

    comms = bundle.get("communications") or []
    controls = bundle.get("control_totals") or []
    subject = str(result.get("subject_id") or "")
    tz = zone((bundle.get("reconciliation") or {}).get("partition_timezone") or "UTC")

    def by_ids(ids):
        wanted = {item.strip() for item in ids if item.strip()}
        return [row for row in comms if str(row.get("id")) in wanted]

    if subject.startswith(("cutoff:", "data_quality:", "unpartitioned:")):
        return by_ids([subject.split(":", 1)[1]]), []
    if subject.startswith("duplicate:"):
        return by_ids(str(result.get("contact_id") or "").split(",")), []
    if subject.startswith("missing_source:"):
        return [], []
    parts = subject.split("|")
    if len(parts) != 4:
        return [], []
    source, caller, day, channel = parts
    rows = []
    for row in comms:
        try:
            local_day = instant(row.get("occurred_at")).astimezone(tz).date().isoformat()
        except Exception:
            continue
        if (
            str(row.get("source_system") or "").strip() == source
            and str(row.get("caller_id") or "").strip() == caller
            and local_day == day
            and str(row.get("channel") or "").strip() == channel
        ):
            rows.append(row)
    matched_controls = [
        row for row in controls
        if str(row.get("source_system") or "").strip() == source
        and str(row.get("caller_id") or "").strip() == caller
        and str(row.get("day") or "").strip() == day
        and str(row.get("channel") or "").strip() == channel
    ]
    return rows, matched_controls


POPULATION_COLUMNS = {
    "id": "Record ID",
    "source_system": "Source system",
    "caller_id": "Caller",
    "recipient_id": "Recipient",
    "channel": "Channel",
    "purpose": "Purpose",
    "attempt_result": "Attempt result",
    "occurred_at": "Time (UTC)",
    "evidence_ref": "Evidence reference",
}
CONTROL_COLUMNS = {
    "id": "Control ID",
    "source_system": "Source system",
    "caller_id": "Caller",
    "day": "Day",
    "channel": "Channel",
    "expected_count": "Expected count",
    "evidence_ref": "Evidence reference",
}


def readable_rows(rows, columns):
    frame = pd.DataFrame(rows)
    keep = [column for column in columns if column in frame.columns]
    if not keep:
        return frame
    return frame[keep].rename(columns=columns)


def tcpa02_issue_label(result):
    subject = str(result.get("subject_id") or "")
    reason = str(result.get("reason") or "")
    if subject.startswith("cutoff:"):
        return f"Record outside the audit period: {subject.split(':', 1)[1]}"
    if subject.startswith("data_quality:"):
        return f"Missing evidence reference: {subject.split(':', 1)[1]}"
    if subject.startswith("duplicate:"):
        return f"Duplicate records: {result.get('contact_id') or subject}"
    if subject.startswith("missing_source:"):
        return f"Expected source missing: {subject.split(':', 1)[1]}"
    if "Missing partition" in reason:
        return f"Population missing for {subject.replace('|', ' · ')}"
    if "no control total" in reason:
        return f"No control total for {subject.replace('|', ' · ')}"
    if "mismatch" in reason.lower():
        return f"Count mismatch for {subject.replace('|', ' · ')}"
    return subject.replace("|", " · ")


def render_tcpa02_review(run):
    report = run["report"]
    bundle = run.get("bundle") or {}
    metrics = summarize_tcpa02_reconciliation(bundle, report)
    readiness = metrics["readiness"]
    if readiness == "Further evidence needed":
        st.error(f"**Population readiness: {readiness}.** Resolve the differences below before relying on this population.")
    elif readiness == "Ready with documented limitations":
        st.warning(f"**Population readiness: {readiness}.**")
    else:
        st.success(f"**Population readiness: {readiness}.**")

    st.markdown("**Count comparison**")
    comparison = pd.DataFrame([
        {"Item": "Records in the population file", "Count": str(metrics["uploaded_records"])},
        {"Item": "Records expected by the control totals", "Count": str(metrics["expected_records"])},
        {"Item": "Population records that have a matching control total", "Count": str(metrics["observed_against_controls"])},
        {"Item": "Records missing from the population compared with control totals", "Count": str(metrics["record_shortfall"])},
        {"Item": "Population records with no control total", "Count": str(metrics["records_without_controls"])},
        {"Item": "Groups of duplicate records", "Count": str(metrics["duplicate_groups"])},
        {
            "Item": "Daily control groups whose counts match",
            "Count": f"{metrics['control_groups_matching']} of {metrics['control_groups_total']}",
        },
    ])
    st.dataframe(comparison, hide_index=True, width="stretch")

    attention = [result for result in report["results"] if needs_attention(result)]
    st.markdown("**Items that need attention**")
    if not attention:
        st.success("No population differences need attention.")
        return
    st.dataframe(
        pd.DataFrame([
            {
                "Item": tcpa02_issue_label(result),
                "Outcome": LABELS.get(result["status"], result["status"]),
                "Disposition": result["reason"],
            }
            for result in attention
        ]),
        hide_index=True,
        width="stretch",
    )
    st.caption("The disposition states why the reconciliation rule flagged the item. These explanations come from the uploaded counts and records.")

    for result in attention:
        population_rows, control_rows = tcpa02_related_rows(result, bundle)
        with st.expander(tcpa02_issue_label(result), expanded=result["status"] == "POTENTIAL_EXCEPTION"):
            st.write(f"**Disposition:** {result['reason']}")
            if control_rows:
                st.caption("Control total")
                st.dataframe(readable_rows(control_rows, CONTROL_COLUMNS), hide_index=True, width="stretch")
            if population_rows:
                st.caption(f"Population records included in this item: {len(population_rows)}")
                st.dataframe(readable_rows(population_rows, POPULATION_COLUMNS), hide_index=True, width="stretch")
            elif str(result.get("subject_id", "")).startswith("missing_source:"):
                st.info("This expected source does not appear in the population file or the control totals.")
            elif control_rows:
                st.info("The control total expects records, but none are present in the population file for this day.")

    st.markdown("**Record an auditor decision**")
    choices = list(range(len(attention)))
    index = st.selectbox(
        "Item",
        choices,
        format_func=lambda n: f"{tcpa02_issue_label(attention[n])} · {LABELS[attention[n]['status']]}",
        key="result_TCPA-02",
    )
    result = attention[index]
    row_key = f"{result.get('subject_type', '')}:{subject_of(result)}"
    previous = ss.result_reviews.get("TCPA-02", {}).get(row_key, {})
    with st.form(f"result_review_TCPA-02_{row_key}"):
        options = ["Open", "Confirmed exception", "Explained / no finding", "More evidence needed"]
        decision = st.selectbox("Your decision", options, index=options.index(previous.get("disposition", "Open")))
        reviewer = st.text_input("Reviewer name", value=previous.get("reviewer", ss.engagement["reviewer"]))
        note = st.text_area("Reason and supporting evidence", value=previous.get("note", ""))
        if st.form_submit_button("Save result review"):
            try:
                record = review_record("TCPA-02", subject_of(result), decision, reviewer, note)
                ss.result_reviews.setdefault("TCPA-02", {})[row_key] = record
                ss.conclusions.pop("TCPA-02", None)
                st.success("Result review saved. Revisit the procedure conclusion if needed.")
            except ValueError as exc:
                st.error(str(exc))


HIDDEN_RESULT_FIELDS = {"applicability", "charged_to_recipient", "is_advertisement"}


def friendly_column(name):
    labels = {
        "id": "Record ID",
        "source_system": "Source system",
        "caller_id": "Caller",
        "recipient_id": "Recipient",
        "channel": "Channel",
        "purpose": "Recorded purpose",
        "occurred_at": "Time (UTC)",
        "evidence_ref": "Evidence reference",
        "purpose_label": "Extracted label",
        "purpose_review_status": "Extracted label review",
        "registered_purpose": "Registered purpose",
        "registered_technology": "Registered technology",
        "message_text": "Message text",
        "technology": "Technology",
        "campaign_id": "Campaign ID",
        "answer_type": "Answer type",
        "greeting_end_at": "Greeting end",
        "agent_connect_at": "Agent connect",
        "fallback_message_played": "Fallback message played",
        "predictive_dialer": "Predictive dialer",
        "is_telemarketing": "Telemarketing",
        "revocation_label": "Extracted label",
        "revocation_review_status": "Extracted label review",
        "revocation_scope": "Requested scope",
        "requested_channels": "Requested channels",
        "received_at": "Received at",
        "required_consent": "Required consent",
        "review_status": "Review status",
        "valid_from": "Valid from",
        "valid_to": "Valid to",
        "vendor_id": "Vendor ID",
        "in_scope": "In scope",
        "suppression_id": "Suppression ID",
        "acknowledged_at": "Acknowledged at",
        "recorded_sha256": "Recorded hash",
        "observed_sha256": "Observed hash",
        "created_at": "Created at",
        "deleted_at": "Deleted at",
        "record_type": "Record type",
        "communication_id": "Communication ID",
        "inbound_message_id": "Inbound message ID",
        "category": "Category",
    }
    if name in labels:
        return labels[name]
    text = str(name).replace("_", " ").strip()
    return text[:1].upper() + text[1:] if text else str(name)


def readable_source_rows(rows, keep_blank=(), column_order=()):
    cleaned = []
    for row in rows:
        item = {}
        keys = list(column_order) + [key for key in row if key not in column_order]
        for key in keys:
            if key not in row:
                continue
            value = row.get(key)
            if key in HIDDEN_RESULT_FIELDS or str(key).endswith("_decision"):
                continue
            if str(key).endswith("_evidence_ref") and key != "evidence_ref":
                continue
            if isinstance(value, (dict, list)):
                continue
            if value is None or value == "":
                if key not in keep_blank:
                    continue
                value = ""
            if key in {"purpose_label", "revocation_label"}:
                value = extracted_label_title(value)
            item[friendly_column(key)] = value
        cleaned.append(item)
    frame = pd.DataFrame(cleaned)
    if column_order:
        ordered = [friendly_column(key) for key in column_order if friendly_column(key) in frame.columns]
        extra = [column for column in frame.columns if column not in ordered]
        frame = frame[ordered + extra]
    return frame


JOIN_FIELDS = (
    "vendor_id", "event_id", "account_token", "campaign_id",
    "inbound_message_id", "communication_id", "contact_id",
    "revocation_id", "consent_id", "suppression_id",
    "lead_batch_id", "form_version_id", "message_variant_id",
)


def _result_identifiers(result):
    identifiers = set()
    for value in (result.get("subject_id"), result.get("contact_id")):
        for part in str(value or "").replace("|", ",").split(","):
            part = part.strip()
            if part:
                identifiers.add(part)
    reason = str(result.get("reason") or "")
    for token in reason.replace(":", " ").replace(",", " ").replace(".", " ").split():
        cleaned = token.strip("()[]")
        if cleaned and any(ch.isdigit() for ch in cleaned) and any(ch.isalpha() or ch == "-" for ch in cleaned):
            identifiers.add(cleaned)
        elif cleaned[:2].isupper() and "-" in cleaned:
            identifiers.add(cleaned)
    return identifiers


def related_source_rows(result, bundle):
    """Find uploaded rows that belong to one result, grouped by source table."""
    identifiers = _result_identifiers(result)
    references = {str(ref).strip() for ref in result.get("evidence_refs") or [] if str(ref).strip()}

    def row_values(row):
        values = {str(row.get("id") or "").strip(), str(row.get("evidence_ref") or "").strip()}
        values.update(str(row.get(field) or "").strip() for field in JOIN_FIELDS)
        values.discard("")
        return values

    primary = []
    for table, rows in bundle.items():
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            continue
        for row in rows:
            values = row_values(row)
            if values & identifiers or (str(row.get("evidence_ref") or "").strip() in references):
                primary.append((table, row))

    primary_tables = {table for table, _row in primary}
    related_keys = set()
    parties = set()
    callers = set()
    for _table, row in primary:
        related_keys.update(row_values(row))
        caller = str(row.get("caller_id") or "").strip()
        recipient = str(row.get("recipient_id") or "").strip()
        if caller and recipient:
            parties.add((caller, recipient))
        if caller:
            callers.add(caller)

    grouped = {}
    for table, row in primary:
        grouped.setdefault(table, [])
        if row not in grouped[table]:
            grouped[table].append(row)

    for table, rows in bundle.items():
        if table in primary_tables or not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            continue
        specific = [row for row in rows if row_values(row) & related_keys]
        if specific:
            grouped[table] = specific
            continue
        matched = []
        for row in rows:
            caller = str(row.get("caller_id") or "").strip()
            recipient = str(row.get("recipient_id") or "").strip()
            party_hit = (caller, recipient) in parties
            caller_hit = table == "destination_systems" and caller in callers
            if party_hit or caller_hit:
                matched.append(row)
        if matched:
            grouped[table] = matched
    return list(grouped.items())


EXTRACTED_LABEL_TITLES = {
    "MARKETING": "Marketing",
    "ACCOUNT_SERVICING": "Account servicing",
    "FRAUD_SECURITY": "Fraud / security",
    "INFORMATIONAL": "Informational",
    "MIXED": "Mixed content",
    "AMBIGUOUS": "Ambiguous",
    "INSUFFICIENT_CONTEXT": "Insufficient context",
    "REVOCATION": "Revocation",
    "REVOCATION_SIGNAL": "Revocation signal",
    "NO_REVOCATION": "No revocation",
}


def extracted_label_title(label):
    text = str(label or "").strip()
    return EXTRACTED_LABEL_TITLES.get(text.upper(), text.replace("_", " ").title())


def tcpa03_rows(result, bundle):
    communication = None
    campaign = None
    for table, rows in related_source_rows(result, bundle):
        if table == "communications" and rows and communication is None:
            communication = rows[0]
        if table == "campaigns" and rows and campaign is None:
            campaign = rows[0]
    return communication, campaign


def slm_extraction_for(test_id, record):
    if not record:
        return None
    ref = str(record.get("evidence_ref") or "")
    record_id = str(record.get("id") or "")
    for review in ss.get("slm_reviews") or []:
        if review.get("tcpa_test_id") != test_id:
            continue
        if review.get("input_ref") in {ref, record_id}:
            return review
    return None


def tcpa03_extraction(communication):
    return slm_extraction_for("TCPA-03", communication)


def tcpa03_disposition(result, bundle):
    communication, campaign = tcpa03_rows(result, bundle)
    if not communication:
        return result["reason"]
    label = str(communication.get("purpose_label") or "").strip()
    recorded = str(communication.get("purpose") or "").strip() or "blank"
    registered = str((campaign or {}).get("registered_purpose") or "").strip()
    campaign_id = str((campaign or {}).get("id") or communication.get("campaign_id") or "").strip()
    parts = []
    if label:
        parts.append(f"Extracted label is {extracted_label_title(label)}.")
    if registered and recorded and registered != recorded:
        parts.append(
            f"The communication is recorded as {recorded}, and campaign {campaign_id} is registered as {registered}."
        )
    elif label.upper() in {"MARKETING", "MIXED"} and recorded.lower() in {"servicing", "service", "informational"}:
        registered_text = registered or recorded
        parts.append(
            f"The communication is recorded as {recorded}, and campaign {campaign_id} is registered as {registered_text}."
        )
    technology = str(communication.get("technology") or "").strip()
    registered_technology = str((campaign or {}).get("registered_technology") or "").strip()
    if technology and registered_technology and technology != registered_technology:
        parts.append(
            f"Recorded technology is {technology}, and campaign {campaign_id} is registered as {registered_technology}."
        )
    if result["status"] != "POTENTIAL_EXCEPTION" or not parts:
        if label and result["status"] != "NO_EXCEPTION":
            return f"Extracted label is {extracted_label_title(label)}. {result['reason']}"
        return result["reason"]
    return " ".join(parts)


def tcpa07_rows(result, bundle):
    message = None
    case = None
    for table, rows in related_source_rows(result, bundle):
        if table == "inbound_messages" and rows and message is None:
            message = rows[0]
        if table == "revocations" and rows and case is None:
            case = rows[0]
    return message, case


def tcpa07_disposition(result, bundle):
    message, case = tcpa07_rows(result, bundle)
    if not message:
        return result["reason"]
    label = str(message.get("revocation_label") or "").strip()
    parts = []
    if label:
        parts.append(f"Extracted label is {extracted_label_title(label)}.")
    elif result["status"] != "NO_EXCEPTION":
        parts.append("No extracted revocation label is approved for this message.")
    if case:
        parts.append(f"Recorded case {case.get('id')} is linked to this message.")
    elif label.upper() in {"REVOCATION", "REVOCATION_SIGNAL"}:
        parts.append("No recorded revocation case is linked to this message.")
    reason = result["reason"]
    if parts and "no approved revocation label" in reason.lower() and label:
        return " ".join(parts)
    if parts and reason not in " ".join(parts):
        return " ".join(parts + [reason])
    return reason if not parts else " ".join(parts)


def tcpa17_disposition(result, bundle):
    communication = None
    for table, rows in related_source_rows(result, bundle):
        if table == "communications" and rows:
            communication = rows[0]
            break
    label = str((communication or {}).get("purpose_label") or "").strip()
    if label:
        return f"Extracted label is {extracted_label_title(label)}. {result['reason']}"
    return result["reason"]


def tcpa19_disposition(result):
    reason = result["reason"]
    prefix = "No vendor acknowledgement for: "
    if not reason.startswith(prefix):
        return reason
    vendors = [part.strip() for part in reason[len(prefix):].rstrip(".").split(",") if part.strip()]
    opt_out_id = result.get("subject_id") or "this opt-out"
    if len(vendors) == 1:
        return (
            f"No vendor acknowledgement for opt-out {opt_out_id}. "
            f"Vendor {vendors[0]} has no acknowledgement row."
        )
    listed = ", ".join(vendors)
    return (
        f"No vendor acknowledgement for opt-out {opt_out_id}. "
        f"Vendors with no acknowledgement row: {listed}."
    )


def tcpa21_item_label(result):
    subject = str(result.get("subject_id") or "")
    if "|" in subject:
        campaign, start = subject.split("|", 1)
        return f"{campaign} · period starting {start}"
    return subject


def tcpa21_source_rows(result, bundle):
    """Show the campaign and the answer events named by this campaign-period result."""
    subject = str(result.get("subject_id") or "")
    campaign_id = subject.split("|", 1)[0]
    refs = {str(ref).strip() for ref in result.get("evidence_refs") or [] if str(ref).strip()}
    events = [
        row for row in bundle.get("answer_events") or []
        if str(row.get("evidence_ref") or "").strip() in refs
        or str(row.get("id") or "").strip() in refs
    ]
    campaigns = [
        row for row in bundle.get("campaigns") or []
        if str(row.get("id") or "").strip() == campaign_id
        or str(row.get("evidence_ref") or "").strip() in refs
    ]
    groups = []
    if events:
        groups.append(("answer_events", events))
    if campaigns:
        groups.append(("campaigns", campaigns))
    return groups


TCPA21_ANSWER_COLUMNS = (
    "id", "campaign_id", "answer_type", "greeting_end_at", "agent_connect_at",
    "fallback_message_played", "communication_id", "evidence_ref",
)
TCPA21_CAMPAIGN_COLUMNS = (
    "id", "predictive_dialer", "is_telemarketing", "caller_id", "prerecorded",
    "opt_out_review_status", "evidence_ref",
)
TCPA21_BLANK_FIELDS = ("greeting_end_at", "agent_connect_at", "fallback_message_played", "answer_type")
TCPA25_INVENTORY_COLUMNS = ("id", "vendor_id", "in_scope", "contract_ref", "evidence_ref")
TCPA25_PROPAGATION_COLUMNS = ("id", "suppression_id", "vendor_id", "acknowledged_at", "evidence_ref")
TCPA25_SUPPRESSION_COLUMNS = (
    "id", "caller_id", "recipient_id", "channels", "purposes", "valid_from", "valid_to", "evidence_ref",
)
TCPA25_COMMUNICATION_COLUMNS = (
    "id", "vendor_id", "caller_id", "recipient_id", "channel", "purpose", "occurred_at", "evidence_ref",
)


def tcpa25_rows(result, bundle):
    vendor_id = str(result.get("subject_id") or "").strip()
    inventory = [
        row for row in bundle.get("vendor_inventory") or []
        if str(row.get("vendor_id") or "").strip() == vendor_id
    ]
    propagation = [
        row for row in bundle.get("suppression_propagation") or []
        if str(row.get("vendor_id") or "").strip() == vendor_id
    ]
    suppression_ids = {str(row.get("suppression_id") or "").strip() for row in propagation}
    suppressions = [
        row for row in bundle.get("suppressions") or []
        if str(row.get("id") or "").strip() in suppression_ids
    ]
    refs = {str(ref).strip() for ref in result.get("evidence_refs") or [] if str(ref).strip()}
    communications = [
        row for row in bundle.get("communications") or []
        if str(row.get("vendor_id") or "").strip() == vendor_id
        and (
            str(row.get("evidence_ref") or "").strip() in refs
            or str(row.get("id") or "").strip() in refs
        )
    ]
    return inventory, propagation, suppressions, communications


def tcpa25_source_rows(result, bundle):
    inventory, propagation, suppressions, communications = tcpa25_rows(result, bundle)
    groups = []
    if inventory:
        groups.append(("vendor_inventory", inventory))
    if propagation:
        groups.append(("suppression_propagation", propagation))
    if suppressions:
        groups.append(("suppressions", suppressions))
    if communications:
        groups.append(("communications", communications))
    return groups


def tcpa25_disposition(result, bundle):
    vendor_id = str(result.get("subject_id") or "this vendor").strip() or "this vendor"
    inventory, propagation, suppressions, communications = tcpa25_rows(result, bundle)
    status = result.get("status")
    if status == "POTENTIAL_EXCEPTION" and not inventory:
        if len(communications) == 1:
            call_id = communications[0].get("id") or "one communication"
            return (
                f"{vendor_id} is on communication {call_id} and is missing from the vendor inventory."
            )
        if communications:
            return (
                f"{vendor_id} is on {len(communications)} communications and is missing from the vendor inventory."
            )
        return (
            f"{vendor_id} appears on a suppression acknowledgement and is missing from the vendor inventory."
        )
    if status == "REVIEW_REQUIRED" and len(inventory) > 1:
        return (
            f"The vendor inventory has {len(inventory)} rows for {vendor_id}. "
            "The check cannot tell which row is the approved vendor."
        )
    if status == "INSUFFICIENT_DATA" and inventory and not isinstance(inventory[0].get("in_scope"), bool):
        return f"The inventory row for {vendor_id} has no in-scope flag."
    by_suppression = {str(row.get("id") or "").strip(): row for row in suppressions}
    late = []
    on_time = []
    missing_time = False
    for item in propagation:
        suppression = by_suppression.get(str(item.get("suppression_id") or "").strip())
        acknowledged_at = str(item.get("acknowledged_at") or "").strip()
        valid_from = str((suppression or {}).get("valid_from") or "").strip()
        suppression_id = str(item.get("suppression_id") or "").strip() or "the suppression"
        if suppression is None or not acknowledged_at or not valid_from:
            missing_time = True
            continue
        try:
            late_ack = instant(acknowledged_at) > instant(valid_from)
        except ValueError:
            missing_time = True
            continue
        if late_ack:
            late.append((suppression_id, acknowledged_at, valid_from))
        else:
            on_time.append((suppression_id, acknowledged_at, valid_from))
    if late:
        parts = []
        for suppression_id, acknowledged_at, valid_from in late:
            parts.append(
                f"{vendor_id} acknowledged suppression {suppression_id} at {acknowledged_at}. "
                f"The suppression took effect at {valid_from}. "
                "The acknowledgement is after the effective time."
            )
        return " ".join(parts)
    if status == "INSUFFICIENT_DATA" or missing_time:
        return (
            f"A suppression acknowledgement for {vendor_id} is missing its suppression or acknowledgement time."
        )
    if status == "REVIEW_REQUIRED":
        return f"{vendor_id} is in scope and has no communications in the supplied export."
    if status == "NOT_APPLICABLE":
        return f"{vendor_id} is marked out of scope and has no communications in the export."
    if on_time:
        suppression_id, acknowledged_at, valid_from = on_time[0]
        return (
            f"{vendor_id} is in the inventory. It acknowledged suppression {suppression_id} "
            f"at {acknowledged_at}. The suppression took effect at {valid_from}, "
            "so the acknowledgement is on time."
        )
    if status == "NO_EXCEPTION":
        return (
            f"{vendor_id} is in the inventory and has communications in the export. "
            "No late suppression acknowledgement is on file for this vendor."
        )
    return result["reason"]


TCPA27_ARTIFACT_COLUMNS = (
    "id", "record_type", "recorded_sha256", "observed_sha256",
    "created_at", "deleted_at", "evidence_ref",
)
TCPA27_BLANK_FIELDS = ("recorded_sha256", "observed_sha256", "deleted_at")


def tcpa27_artifact(result, bundle):
    subject = str(result.get("subject_id") or "").strip()
    refs = {str(ref).strip() for ref in result.get("evidence_refs") or [] if str(ref).strip()}
    for row in bundle.get("artifact_index") or []:
        if str(row.get("id") or "").strip() == subject:
            return row
        if str(row.get("evidence_ref") or "").strip() in refs:
            return row
    return None


def tcpa27_source_rows(result, bundle):
    artifact = tcpa27_artifact(result, bundle)
    groups = []
    if artifact:
        groups.append(("artifact_index", [artifact]))
        record_type = str(artifact.get("record_type") or "").strip()
        schedule = [
            row for row in bundle.get("retention_schedule") or []
            if str(row.get("record_type") or "").strip() == record_type
        ]
        if schedule:
            groups.append(("retention_schedule", schedule))
    return groups


def tcpa27_disposition(result, bundle):
    subject = str(result.get("subject_id") or "this artifact").strip() or "this artifact"
    artifact = tcpa27_artifact(result, bundle)
    if artifact is None:
        if result.get("status") == "INSUFFICIENT_DATA":
            return f"{subject} is cited in another result and is missing from the artifact index."
        return result["reason"]
    recorded = str(artifact.get("recorded_sha256") or "").strip()
    observed = str(artifact.get("observed_sha256") or "").strip()
    if not recorded or not observed:
        return f"{subject} is missing a recorded or observed hash."
    if recorded.lower() != observed.lower():
        return (
            f"{subject} has a recorded hash that differs from the observed hash. "
            "The file contents changed after the artifact was recorded."
        )
    record_type = str(artifact.get("record_type") or "").strip() or "blank"
    schedule = {
        str(row.get("record_type") or "").strip(): row
        for row in bundle.get("retention_schedule") or []
    }
    if record_type not in schedule:
        return f"Record type {record_type} has no retention schedule."
    deleted = str(artifact.get("deleted_at") or "").strip()
    created = str(artifact.get("created_at") or "").strip()
    days = schedule[record_type].get("min_retention_days")
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = None
    if deleted and created and isinstance(days, int):
        try:
            deleted_on = date.fromisoformat(deleted[:10])
            created_on = date.fromisoformat(created[:10])
        except ValueError:
            deleted_on = created_on = None
        if deleted_on and created_on and (deleted_on - created_on).days < days:
            return (
                f"{subject} was deleted on {deleted}. "
                f"It was created on {created} and must be kept {days} days."
            )
    if result.get("status") == "NO_EXCEPTION":
        return f"{subject} hashes match, and the artifact was kept for the required retention period."
    return result["reason"]


def review_disposition(test_id, result, bundle):
    if test_id == "TCPA-03":
        return tcpa03_disposition(result, bundle)
    if test_id == "TCPA-07":
        return tcpa07_disposition(result, bundle)
    if test_id == "TCPA-17":
        return tcpa17_disposition(result, bundle)
    if test_id == "TCPA-19":
        return tcpa19_disposition(result)
    if test_id == "TCPA-25":
        return tcpa25_disposition(result, bundle)
    if test_id == "TCPA-27":
        return tcpa27_disposition(result, bundle)
    return result["reason"]


def render_generic_review(test_id, run):
    report = run["report"]
    results = report["results"]
    bundle = run.get("bundle") or {}
    st.subheader("Results")
    counts = []
    for status in ("NO_EXCEPTION", "POTENTIAL_EXCEPTION", "INSUFFICIENT_DATA", "REVIEW_REQUIRED", "NOT_APPLICABLE"):
        count = report["summary"].get(status, 0)
        if count:
            counts.append({"Outcome": LABELS[status], "Results": str(count)})
    if counts:
        st.dataframe(pd.DataFrame(counts), hide_index=True, width="stretch")
    if test_id == "TCPA-21":
        st.caption(
            "Each result is one campaign and 30-day period. "
            f"These {len(results)} campaign-period results cover the "
            f"{len(bundle.get('answer_events') or []):,} answer events supplied."
        )
    if test_id == "TCPA-25":
        st.caption("Each result is one vendor.")
    if test_id == "TCPA-27":
        st.caption("Each result is one artifact.")

    focus = st.radio("Show results", ["Needs attention", "All results"], horizontal=True, key=f"focus_{test_id}")
    displayed = [
        result for result in results
        if focus == "All results" or needs_attention(result)
    ]
    if not displayed:
        st.success("No results need attention. Choose All results to see the records that passed.")
    else:
        st.dataframe(
            pd.DataFrame([
                {
                    "Item": tcpa21_item_label(result) if test_id == "TCPA-21" else subject_of(result),
                    "Outcome": LABELS.get(result["status"], result["status"]),
                    "Disposition": review_disposition(test_id, result, bundle),
                }
                for result in displayed
            ]),
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "The disposition states the extracted label and why the test rule assigned that outcome."
            if test_id in {"TCPA-03", "TCPA-07", "TCPA-17"}
            else "The disposition states why the test rule assigned that outcome."
        )

        attention = [result for result in displayed if needs_attention(result)]
        if attention:
            st.markdown("**Source rows for items that need attention**")
        for result in attention:
            item_label = tcpa21_item_label(result) if test_id == "TCPA-21" else subject_of(result)
            with st.expander(
                f"{item_label} · {LABELS.get(result['status'], result['status'])}",
                expanded=result["status"] == "POTENTIAL_EXCEPTION",
            ):
                disposition = review_disposition(test_id, result, bundle)
                st.write(f"**Disposition:** {disposition}")
                if test_id == "TCPA-03":
                    communication, _campaign = tcpa03_rows(result, bundle)
                    extraction = tcpa03_extraction(communication)
                    label = str((communication or {}).get("purpose_label") or "").strip()
                    if label:
                        st.write(f"**Extracted label:** {extracted_label_title(label)}")
                    message = str((extraction or {}).get("analysis", {}).get("text") or "").strip()
                    span = str((extraction or {}).get("analysis", {}).get("evidence_span") or "").strip()
                    if message:
                        st.write(f"**Message text:** {message}")
                    if span:
                        st.write(f"**Text used for the extracted label:** {span}")
                if test_id == "TCPA-07":
                    inbound, _case = tcpa07_rows(result, bundle)
                    extraction = slm_extraction_for("TCPA-07", inbound)
                    label = str((inbound or {}).get("revocation_label") or "").strip()
                    if label:
                        st.write(f"**Extracted label:** {extracted_label_title(label)}")
                    message = str((extraction or {}).get("analysis", {}).get("text") or (inbound or {}).get("message_text") or "").strip()
                    span = str((extraction or {}).get("analysis", {}).get("evidence_span") or "").strip()
                    if message:
                        st.write(f"**Message text:** {message}")
                    if span:
                        st.write(f"**Text used for the extracted label:** {span}")
                if test_id == "TCPA-17":
                    communication = None
                    for table, rows in related_source_rows(result, bundle):
                        if table == "communications" and rows:
                            communication = rows[0]
                            break
                    label = str((communication or {}).get("purpose_label") or "").strip()
                    if label:
                        st.write(f"**Extracted label:** {extracted_label_title(label)}")
                if test_id == "TCPA-21":
                    groups = tcpa21_source_rows(result, bundle)
                elif test_id == "TCPA-25":
                    groups = tcpa25_source_rows(result, bundle)
                elif test_id == "TCPA-27":
                    groups = tcpa27_source_rows(result, bundle)
                else:
                    groups = related_source_rows(result, bundle)
                if not groups:
                    st.info("No uploaded source row could be matched to this result.")
                for table, rows in groups:
                    st.caption(f"{human(table)}: {len(rows)} row(s)")
                    if test_id == "TCPA-21" and table == "answer_events":
                        st.dataframe(
                            readable_source_rows(
                                rows,
                                keep_blank=TCPA21_BLANK_FIELDS,
                                column_order=TCPA21_ANSWER_COLUMNS,
                            ),
                            hide_index=True,
                            width="stretch",
                        )
                    elif test_id == "TCPA-21" and table == "campaigns":
                        st.dataframe(
                            readable_source_rows(rows, column_order=TCPA21_CAMPAIGN_COLUMNS),
                            hide_index=True,
                            width="stretch",
                        )
                    elif test_id == "TCPA-25" and table == "vendor_inventory":
                        st.dataframe(
                            readable_source_rows(
                                rows,
                                keep_blank=("in_scope",),
                                column_order=TCPA25_INVENTORY_COLUMNS,
                            ),
                            hide_index=True,
                            width="stretch",
                        )
                    elif test_id == "TCPA-25" and table == "suppression_propagation":
                        st.dataframe(
                            readable_source_rows(rows, column_order=TCPA25_PROPAGATION_COLUMNS),
                            hide_index=True,
                            width="stretch",
                        )
                    elif test_id == "TCPA-25" and table == "suppressions":
                        st.dataframe(
                            readable_source_rows(
                                rows,
                                keep_blank=("valid_to",),
                                column_order=TCPA25_SUPPRESSION_COLUMNS,
                            ),
                            hide_index=True,
                            width="stretch",
                        )
                    elif test_id == "TCPA-25" and table == "communications":
                        st.dataframe(
                            readable_source_rows(rows, column_order=TCPA25_COMMUNICATION_COLUMNS),
                            hide_index=True,
                            width="stretch",
                        )
                    elif test_id == "TCPA-27" and table == "artifact_index":
                        st.dataframe(
                            readable_source_rows(
                                rows,
                                keep_blank=TCPA27_BLANK_FIELDS,
                                column_order=TCPA27_ARTIFACT_COLUMNS,
                            ),
                            hide_index=True,
                            width="stretch",
                        )
                    else:
                        st.dataframe(readable_source_rows(rows), hide_index=True, width="stretch")
                refs = [ref for ref in result.get("evidence_refs") or [] if ref]
                if refs:
                    st.caption("Evidence references: " + ", ".join(refs))

        st.markdown("**Record an auditor decision**")
        index = st.selectbox(
            "Item",
            range(len(displayed)),
            format_func=lambda n: (
                f"{tcpa21_item_label(displayed[n]) if test_id == 'TCPA-21' else subject_of(displayed[n])}"
                f" · {LABELS.get(displayed[n]['status'], displayed[n]['status'])}"
            ),
            key=f"result_{test_id}",
        )
        result = displayed[index]
        row_key = f"{result.get('subject_type', '')}:{subject_of(result)}"
        previous = ss.result_reviews.get(test_id, {}).get(row_key, {})
        with st.form(f"result_review_{test_id}_{row_key}"):
            options = ["Open", "Confirmed exception", "Explained / no finding", "More evidence needed"]
            disposition = st.selectbox("Your decision", options, index=options.index(previous.get("disposition", "Open")))
            reviewer = st.text_input("Reviewer name", value=previous.get("reviewer", ss.engagement["reviewer"]))
            note = st.text_area("Reason and supporting evidence", value=previous.get("note", ""))
            if st.form_submit_button("Save result review"):
                try:
                    record = review_record(test_id, subject_of(result), disposition, reviewer, note)
                    ss.result_reviews.setdefault(test_id, {})[row_key] = record
                    ss.conclusions.pop(test_id, None)
                    st.success("Result review saved. Revisit the procedure conclusion if needed.")
                except ValueError as exc:
                    st.error(str(exc))


def render_result_review(test_id, run):
    if run["sample"]:
        st.info("FICTIONAL EXAMPLE · Results below are from sample evidence.")
    render_execution_context(test_id, run)
    st.divider()
    if test_id == "TCPA-02":
        st.subheader("Reconciliation results")
        render_tcpa02_review(run)
        return
    render_generic_review(test_id, run)


def review(test_id):
    st.subheader("Review the evidence and record your conclusion")
    run = ss.runs.get(test_id)
    if run:
        render_result_review(test_id, run)
    elif test_id in MANUAL and test_id in ss.manual_evidence:
        st.text(ss.manual_evidence[test_id])
    else:
        st.info("Perform the test or record manual evidence before saving a conclusion.")
        st.button("Open Execute Test →", type="primary", on_click=go, args=("Execute Test",))
        return
    st.divider()
    st.markdown("**Procedure review note**")
    st.caption("Record what you actually performed and what remains. This note is not an independent sign-off or proof of complete coverage.")
    previous = ss.conclusions.get(test_id, {})
    with st.form(f"conclusion_{test_id}"):
        if test_id == "TCPA-02":
            opts = ["Further evidence needed", "Ready with documented limitations", "Ready for testing"]
            default_disp = previous.get("disposition") if previous.get("disposition") in opts else opts[0]
            disposition = st.selectbox("Population reliance decision", opts, index=opts.index(default_disp))
        else:
            opts = ["Further work needed", "Potential finding", "No finding from work performed", "Out of scope"]
            default_disp = previous.get("disposition") if previous.get("disposition") in opts else opts[0]
            disposition = st.selectbox("Procedure conclusion", opts, index=opts.index(default_disp))
        reviewer = st.text_input("Reviewer", value=previous.get("reviewer", ss.engagement["reviewer"]))
        note = st.text_area("Work performed, rationale, and remaining steps", value=previous.get("note", ""), height=130)
        if st.form_submit_button("Save procedure review", type="primary"):
            unresolved_tcpa02 = False
            if test_id == "TCPA-02" and run:
                summary = run["report"].get("summary") or {}
                m = summarize_tcpa02_reconciliation(run["bundle"], run["report"])
                unresolved_tcpa02 = (
                    summary.get("POTENTIAL_EXCEPTION", 0) > 0
                    or summary.get("INSUFFICIENT_DATA", 0) > 0
                    or summary.get("REVIEW_REQUIRED", 0) > 0
                    or m["record_shortfall"] > 0
                )
            if not reviewer.strip() or not note.strip():
                st.error("Enter a reviewer and explain the work performed, evidence, and any remaining steps.")
            elif test_id == "TCPA-02" and disposition == "Ready for testing" and unresolved_tcpa02:
                st.error(
                    "Unresolved population discrepancies remain. Choose 'Ready with documented limitations' "
                    "or 'Further evidence needed' and document the impact on subsequent testing."
                )
            else:
                ss.conclusions[test_id] = {"test_id": test_id, "disposition": disposition,
                                           "reviewer": reviewer.strip(), "note": note.strip(), "at": utc_now(),
                                           "evidence": ss.manual_evidence.get(test_id, ""),
                                           "procedure_notes": ss.test_notes.get(test_id, ""),
                                           "procedure_snapshot": procedure_snapshot(test_id),
                                           "sample": bool(run and run.get("sample"))}
                ss.notice = "Procedure review recorded. Your workpaper is available under Reporting."
                rerun()
    if test_id in ss.conclusions:
        st.button("Open reporting →", on_click=navigate, args=("Reporting",))


def render_test():
    fieldwork_tests = [k for k in ss.selected_tests if k != "TCPA-01"]
    if not fieldwork_tests:
        st.info("TCPA-01 is performed in Audit Planning. Select or recommend tests in Audit Planning to begin Fieldwork.")
        st.button("Open Audit Planning", on_click=open_tcpa01_scoping)
        return
    if ss.active_test not in fieldwork_tests:
        ss.active_test = fieldwork_tests[0]
    st.markdown('<div class="eyebrow">FIELDWORK</div>', unsafe_allow_html=True)
    test_id = st.selectbox(
        "Current test",
        fieldwork_tests,
        format_func=lambda k: f"{k} · {procedure_phase(k)} · {TESTS[k]['title']}",
        key="active_test",
        on_change=change_test,
    )
    st.title(TESTS[test_id]["title"])
    if test_id != "TCPA-02":
        pop_conc = ss.conclusions.get("TCPA-02")
        if pop_conc and pop_conc.get("disposition") in {"Ready with documented limitations", "Further evidence needed"}:
            st.warning(
                f"Inherited TCPA-02 population status: **{pop_conc['disposition']}** — {pop_conc.get('note', '')}"
            )
    method = auditor_method(test_id) if test_id in PROCEDURE_GUIDANCE else (
        "Manual" if test_id in MANUAL else "Analytics"
    )
    st.caption(
        f"{test_id}  ·  {procedure_phase(test_id)}  ·  {method}  ·  {test_status(test_id)}  ·  "
        f"{'Auditor-led review' if test_id in MANUAL else 'Analytical check with auditor review'}"
    )
    stages = ["Understand", "Execute Test", "Review"]
    stage_labels = {
        "Understand": "Test Overview",
        "Execute Test": "Execute Test",
        "Review": "Review Results",
    }
    cols = st.columns(3)
    for n, (col, stage) in enumerate(zip(cols, stages), 1):
        col.button(f"{n}. {stage_labels[stage]}", key=f"step_{stage}", type="primary" if ss.stage == stage else "secondary",
                   width="stretch", on_click=go, args=(stage,))
    st.divider()
    {"Understand": understand, "Execute Test": execute_test, "Review": review}[ss.stage](test_id)


def render_workpapers():
    st.markdown('<div class="eyebrow">REPORTING</div>', unsafe_allow_html=True)
    st.title("Reporting")
    st.write("Your test results, evidence references, and reviewer notes, together in one download.")
    st.caption("DRAFT · Review notes are not independent sign-off. Engagement work is saved locally; download workpapers for review and sharing.")
    if not ss.runs and not ss.conclusions:
        st.info("No test work has been recorded yet. Open a procedure to begin.")
        st.button("Go to audit planning", type="primary", on_click=navigate, args=("Audit Planning",))
        return
    keys = list(dict.fromkeys(ss.selected_tests + list(ss.runs) + list(ss.conclusions)))
    rows = [{"Test": k, "Procedure": TESTS[k]["title"], "Method": method_label(TESTS[k]), "Status": test_status(k),
             "Evidence": "Fictional example" if ss.runs.get(k, {}).get("sample") else "Engagement evidence" if k in ss.runs else "Manual / not run",
             "Conclusion": ss.conclusions.get(k, {}).get("disposition", "Not recorded")} for k in keys]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    payload = engagement_zip(ss.engagement, keys, TESTS, ss.runs, ss.conclusions, ss.result_reviews, ss.test_notes,
                             history=ss.procedure_history, archived=ss.archived_work,
                             scope_assessment=ss.get("scope_assessment"))
    st.download_button("Download engagement workpapers", payload, "regaudit-engagement-workpapers.zip", "application/zip", type="primary")
    if ss.procedure_history or ss.archived_work:
        with st.expander("Procedure revisions and superseded work"):
            st.caption("Older results are retained for traceability, not presented as current assessments.")
            st.json(ss.procedure_history)
            st.caption(f"{len(ss.archived_work)} superseded work record(s) included in the export.")
    for key in keys:
        with st.expander(f"{key} · {TESTS[key]['title']}"):
            render_test_design(TESTS[key])
            if key in ss.conclusions:
                record = ss.conclusions[key]
                st.write(f"**{record['disposition']}** · {record['reviewer']}")
                st.write(record["note"])
            if key in ss.runs:
                results = ss.runs[key]["report"]["results"]
                st.download_button("Download test results", csv_bytes(results, ["test_id", "subject_type", "subject_id", "status", "reason", "evidence_refs"]), f"{key}-results.csv", "text/csv", key=f"csv_{key}")
            st.button("Return to this test", on_click=navigate, args=("Fieldwork", key, "Review"), key=f"return_{key}")


if home_required():
    render_engagement_home()
    st.stop()

with st.sidebar:
    st.markdown("## ◈ RegAudit")
    st.caption("AUDITOR WORKSPACE")
    st.radio("Navigation", ["Audit Planning", "Fieldwork", "Reporting"], key="nav", label_visibility="collapsed")
    st.divider()
    st.markdown(f"**{html.escape(ss.engagement['name'])}**")
    st.caption(f"{ss.engagement['start']:%b %d} – {ss.engagement['end']:%b %d, %Y}")
    st.caption(f"{len(ss.selected_tests)} tests selected · {len(audit_files())} uploaded audit files")
    st.divider()
    render_storage_sidebar()
    with st.expander("Source and coverage"):
        st.caption("TCPA starter catalog · 29 procedures. Automated checks cover limited assertions.")
        st.caption("Pack supports Jan 6–Nov 24, 2026. This is a research prototype.")
        st.caption("Branch santosh-dev-ui-changes · Arun auditor UI + Santosh test logic.")

notice()
{"Audit Planning": render_plan, "Fieldwork": render_test, "Reporting": render_workpapers}[ss.nav]()

persist_engagement()
render_save_status()
