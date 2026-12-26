"""An auditor-first interface over the existing TCPA executors."""

import hashlib
import html
from collections import Counter
from copy import deepcopy
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from thirdcheck import load_catalog
from thirdcheck.app.audit_period_view import engagement_period, future_notice
from thirdcheck.app.databricks_source import (
    connect_sidebar as connect_databricks_sidebar,
)
from thirdcheck.app.engagement_store import data_directory
from thirdcheck.app.engagement_ui import (
    configure_storage,
    home_required,
    persist_engagement,
    render_engagement_home,
    render_save_status,
    render_storage_sidebar,
    rerun,
)
from thirdcheck.app.evidence_sources import (
    CONNECTOR_LABELS,
    choose_connector_file,
    choose_source,
    evidence_input,
)
from thirdcheck.app.guided_evidence import (
    SOURCE_STYLES,
    confirm_completeness,
    evidence_guide,
    evidence_role_name,
    review_columns,
    show_attached_evidence,
    show_evidence_source,
)
from thirdcheck.app.plain_text import html_text, plain
from thirdcheck.app.procedure_runner import (
    PROCEDURE_GUIDANCE,
    PROCEDURE_SPECS,
    prepare_procedure_rows,
    run_procedure_batch,
    subject_of,
    summarize_tcpa02_reconciliation,
)
from thirdcheck.app.result_output import (
    render_result_output,
    result_csv_bytes,
    show_output_columns,
)
from thirdcheck.app.scoping import (
    default_scope_assessment,
    procedure_phase,
    scope_decision_for,
)
from thirdcheck.app.snowflake_source import connect_sidebar as connect_snowflake_sidebar
from thirdcheck.app.test_design_view import render_test_design
from thirdcheck.app.testing_methods import (
    BOTH,
    CONTROL,
    DATA,
    available,
    chosen,
    coverage,
)
from thirdcheck.app.upload_state import CONNECTORS, clear_upload, remember_upload
from thirdcheck.app.workflow_state import (
    engagement_zip,
    evidence_roles,
    fingerprint,
    invalidate_test,
    ordered_test_ids,
    same_run,
    state_label,
    supersede_test,
    utc_now,
)
from thirdcheck.planning import citations, potential_sources
from thirdcheck.temporal import instant
from thirdcheck.workspace import read_table, review_record

PACKAGE = Path(__file__).resolve().parents[1]
PACK = load_catalog()
TESTS = {test["id"]: test for test in PACK["tests"]}
MANUAL = {"TCPA-01", "TCPA-24", "TCPA-28", "TCPA-29"}
LABELS = {
    "NO_EXCEPTION": "No exception in this check", "POTENTIAL_EXCEPTION": "Potential exception",
    "INSUFFICIENT_DATA": "Missing or invalid evidence", "REVIEW_REQUIRED": "Auditor judgment required",
    "NOT_APPLICABLE": "Outside scope",
}
RESULT_STYLE = {
    "NO_EXCEPTION": ("#e8f7ef", "#17613d", "🟢"),
    "POTENTIAL_EXCEPTION": ("#fff1df", "#925100", "🟠"),
    "INSUFFICIENT_DATA": ("#fff0ef", "#a12c28", "🔴"),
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


REVIEW_ACTIONS = {
    "POTENTIAL_EXCEPTION": "Investigate the discrepancy against the source records.",
    "INSUFFICIENT_DATA": "Obtain or correct the evidence, then rerun the check.",
    "REVIEW_REQUIRED": "Interpret the evidence and document your judgment.",
}
FINAL_DECISIONS = {"Confirmed exception", "Explained / no finding"}


def review_key(row):
    return f"{row.get('subject_type', '')}:{subject_of(row)}"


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


st.set_page_config(page_title="ThirdCheck · Audit workspace", page_icon="◈", layout="wide")
st.markdown("""<style>
.stApp {background:#f7f9fb;color:#182c3b;}
.stMainBlockContainer {max-width:1200px;padding-top:2.5rem;padding-bottom:4rem;}
[data-testid="stSidebar"] {background:#edf2f5;border-right:1px solid #dce4ea;}
/* Page titles, working sections and field labels have different jobs. */
.stMainBlockContainer h1 {
  font-size:clamp(1.9rem, 4vw, 2.65rem);
  font-weight:750; line-height:1.12; letter-spacing:-.036em;
}
.stMainBlockContainer :is(h2,h3) {
  font-size:clamp(1.4rem, 2.6vw, 1.65rem);
  font-weight:700; line-height:1.25; letter-spacing:-.022em;
}
.stMainBlockContainer h4 {
  font-size:1.18rem; font-weight:650; line-height:1.35; letter-spacing:-.012em;
}
.stApp [data-testid="stWidgetLabel"] p {
  font-size:.875rem; font-weight:500;
}
.stApp [data-testid="stExpander"] summary p {
  font-size:.95rem; font-weight:550;
}
.stApp button:is([kind="primary"], [kind="primaryFormSubmit"], [kind="primaryDownload"]) p {
  font-weight:650;
}
.stMainBlockContainer .st-key-results_export [data-testid="stExpander"]:first-child summary p {
  font-size:1.15rem; font-weight:650;
}
.stMainBlockContainer .st-key-results_export [data-testid="stExpander"] [data-testid="stExpander"] summary p {
  font-size:.95rem; font-weight:550;
}
.stMainBlockContainer .evidence-input-title {
  display:flex; flex-wrap:wrap; align-items:center; gap:.45rem .75rem;
  padding:.55rem 0 .2rem; color:#143a47;
  font-size:1.3rem; font-weight:700;
}
.evidence-input-status {
  display:inline-block; padding:.16rem .55rem; border-radius:999px;
  background:#eaf0f4; color:#455963; font-size:.78rem; font-weight:600; letter-spacing:0;
}
.evidence-input-status.required {background:#dff3ee;color:#12574f;}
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
.st-key-review_categories button {
  width:100%;
  justify-content:flex-start;
  text-align:left;
  padding-inline:0.875rem;
}
.st-key-review_categories button p { text-align:left; }
[class*="st-key-outcome_"] button {min-height:6rem;border-radius:14px;border:1px solid transparent;}
[class*="st-key-outcome_"] button p {font-size:.98rem;line-height:1.45;}
[class*="st-key-outcome_"] button strong {font-size:1.65rem;}
.st-key-outcome_NO_EXCEPTION div.stButton>button[kind] {background:#e8f7ef;color:#17613d;border-color:#b6dfca;}
.st-key-outcome_REVIEW div.stButton>button[kind] {background:#fff1df;color:#854808;border-color:#f0cc97;}
.st-key-outcome_NOT_APPLICABLE div.stButton>button[kind] {background:#edf1f4;color:#455963;border-color:#d3dce2;}
[class*="st-key-outcome_"] button:hover,[class*="st-key-outcome_"] button[kind="primary"] {box-shadow:inset 0 0 0 2px currentColor;}
</style>""", unsafe_allow_html=True)

DEFAULTS = {
    "nav": "Audit Planning", "selected_tests": [], "testing_methods": {}, "skip_reasons": {},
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
for source_file in sorted(PACKAGE.glob("*.py")):
    source_hash.update(source_file.name.encode())
    source_hash.update(source_file.read_bytes())
configure_storage(data_directory(),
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
    return {"rule_coverage": engagement_period(TESTS[test_id], ss.engagement), "testing_method": chosen(ss, test_id), "version": ss.test_versions.get(test_id, 1), "procedure": deepcopy(TESTS[test_id]),
            "additional_instructions": ss.test_notes.get(test_id, "")}


def archive_work(test_id, reason="Procedure or instructions changed"):
    if test_id in ss.runs or test_id in ss.conclusions or test_id in ss.manual_evidence:
        ss.archived_work.append({"test_id": test_id, "archived_at": utc_now(),
                                 "reason": reason, "coverage": coverage(ss, test_id),
                                 "run": deepcopy(ss.runs.get(test_id)),
                                 "conclusion": deepcopy(ss.conclusions.get(test_id)),
                                 "reviews": deepcopy(ss.result_reviews.get(test_id, {}))})
    ss.manual_evidence.pop(test_id, None)
    ss.skip_reasons.pop(test_id, None)
    ss.prepared.pop(test_id, None)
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
    if test_id in ss.manual_evidence and test_id not in ss.conclusions:
        if chosen(ss, test_id) == CONTROL and available(test_id) and not ss.skip_reasons.get(test_id):
            return "Skip reason needed"
        if chosen(ss, test_id) == BOTH and test_id not in ss.runs:
            return "Analytics pending"
        return "Awaiting review"
    if chosen(ss, test_id) == BOTH and test_id in ss.runs and test_id not in ss.manual_evidence:
        return "Control testing pending"
    return state_label(test_id, ss.runs, ss.prepared, ss.conclusions)




def render_plan():
    from thirdcheck.app.planning_view import render_planning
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
    render_test_design(test)
    if chosen(ss, test_id) != CONTROL:
        with st.expander("What the automated check covers"):
            st.caption("Each result represents a " + spec["unit"].replace("_", " ") + ".")
            for step in guidance["deterministic_steps"]:
                st.write("• " + step)
            st.info(guidance["reviewer_boundary"])
    else:
        st.info("Review the evidence yourself. In Execute Test, record the documents and sections you checked.")
    additional_info = guidance.get("additional_info")
    if additional_info:
        with st.expander("Additional details", expanded=False):
            st.markdown(additional_info)
    if test_id in ss.test_overrides and chosen(ss, test_id) != CONTROL:
        st.info("You tailored this procedure. The analytical check still uses the original pack rules; review your changed criteria manually.")


def record_run(proc_id, output, source, sample=False, completeness=None, ai_review=None):
    """Hand a Santosh procedure result to the auditor review stage."""
    if not same_run(ss.runs.get(proc_id), output):
        supersede_test(proc_id, ss, "The test was run again with different data or rules")
    ss.pop(f"focus_{proc_id}", None)
    ss.runs[proc_id] = {
        **output, "sample": bool(sample), "source": source, "run_at": utc_now(),
        "engagement": deepcopy(ss.engagement),
        "procedure_notes": ss.test_notes.get(proc_id, ""),
        "procedure_snapshot": procedure_snapshot(proc_id),
        "evidence_manifest": connector_manifest(proc_id),
        "files": [{"file": item["name"], "used_as": slot.removeprefix("extra_"),
                   "sha256": hashlib.sha256(item["bytes"]).hexdigest()}
                  for slot, item in ss.procedure_uploads.get(proc_id, {}).items()],
        "completeness": None if sample else completeness, "ai_review": ai_review,
    }
    ss.stage = "Review"
    rerun()


def connector_manifest(proc_id):
    spec = PROCEDURE_SPECS[proc_id]
    slots = {"primary": spec.get("population_table", "communications"),
             "supporting": spec.get("supporting_table")}
    return [
        {"file": item["name"].removesuffix(".csv"), "table": slots.get(slot, slot.removeprefix("extra_")),
         "sha256": hashlib.sha256(item["bytes"]).hexdigest(),
         **{key: item[key] for key in ("source", "source_table", "source_account", "query_id")}}
        for slot, item in ss.procedure_uploads.get(proc_id, {}).items()
        if item.get("source") in CONNECTORS
    ]


def _show_saved_upload(proc_id, slot, uploaded, label):
    """Restore a saved CSV and let the auditor remove it."""
    attached = remember_upload(ss, proc_id, slot, uploaded)
    show_attached_evidence(attached, label, f"proc_remove_{proc_id}_{slot}",
                           lambda: clear_upload(ss, proc_id, slot), restored=uploaded is None)
    return attached


def render_row_scope(proc_id, rows):
    """Ask how to handle records that have no test-level scope decision."""
    key = f"{proc_id}_decision"
    blank_count = sum(not str(row.get(key) or "").strip() for row in rows)
    if not blank_count:
        return False, ""

    decision = scope_decision_for(ss.get("scope_assessment"), proc_id)
    if decision["can_inherit"]:
        inherit_label = "Include them using the approved scope"
        scope_mode = st.radio(
            f"How should we handle records with no scope decision ({blank_count:,})?",
            [inherit_label, "Leave them for review"],
            horizontal=True,
            key=f"proc_scope_mode_{proc_id}",
            help="This choice applies only to blank scope decisions. Existing row decisions are kept.",
        )
        return (True, decision["scope_ref"]) if scope_mode == inherit_label else (False, "")

    if not decision["approved"]:
        reason_msg = "TCPA-01 scope has not been confirmed in Audit Planning."
    elif decision["status"] == "Review needed":
        reason_msg = f"TCPA-01 marked **{proc_id}** as **Review needed** ({decision['reason']})."
    elif decision["status"] == "Exclude":
        reason_msg = f"TCPA-01 marked **{proc_id}** as **Exclude** ({decision['reason']})."
    else:
        reason_msg = f"No confirmed TCPA-01 scope decision was found for **{proc_id}**."
    st.warning(
        f"{reason_msg} Records with no scope decision ({blank_count:,}) will be left for review. "
        "Map the scope column from the file or review the test's scope in Audit Planning."
    )
    st.button(
        "Open TCPA-01 scoping in Audit Planning",
        key=f"open_scope_{proc_id}",
        on_click=open_tcpa01_scoping,
    )
    return False, ""


PRACTICE_REFERENCE = "Fictional practice files. Completeness was not checked."
METHOD_LABELS = {
    DATA: "Run the automated check on records",
    CONTROL: "Review the evidence myself",
    BOTH: "Do both",
}
AI_LABELS, FILE_LABELS = "Suggest labels with AI", "My file already has labels that a person reviewed"


def change_method(test_id):
    method = ss[f"method_{test_id}"]
    ss.testing_methods[test_id] = method
    if method == CONTROL and test_id in ss.runs:
        supersede_test(test_id, ss, "Testing method changed to evidence review")
    elif test_id in ss.conclusions:
        ss.conclusions[test_id]["recheck"] = "The testing method changed after this conclusion was written."


def choose_method(test_id):
    """Let the auditor decide how to test, and say what a manual review leaves out."""
    method = chosen(ss, test_id)
    st.radio("How do you want to do this test?", list(METHOD_LABELS), index=list(METHOD_LABELS).index(method),
             format_func=METHOD_LABELS.get, horizontal=True, key=f"method_{test_id}",
             on_change=change_method, args=(test_id,),
             help="The automated check compares every record you supply. Reviewing evidence yourself covers policies, "
                  "samples and walkthroughs, but does not test the whole population.")


def choose_label_source(test_id):
    """Allow TCPA-03 and TCPA-07 without the AI model."""
    from thirdcheck.app.model_review_view import ai_ready

    started = test_id in ss.combined_pipeline or test_id in ss.get("combined_extraction", {})
    return st.radio("Where do the message labels come from?", [AI_LABELS, FILE_LABELS],
                    index=0 if started or ai_ready() else 1, horizontal=True, key=f"label_source_{test_id}",
                    help="A label says what a message means, such as an opt-out request. AI is optional: people can "
                         "read and label the messages in your file instead.")


def render_csv_procedure(proc_id):
    """Upload, map, preview, and run. No single-item path."""
    spec = deepcopy(PROCEDURE_SPECS[proc_id])
    if proc_id in {"TCPA-08", "TCPA-12"}:
        if proc_id == "TCPA-12":
            calendar = next(item for item in PROCEDURE_SPECS["TCPA-08"]["extra_files"] if item["table"] == "calendar")
            spec["extra_files"].append({**calendar, "optional": True})
        elif ss.engagement["end"] < date(2025, 4, 11):
            for item in spec["extra_files"]:
                if item["table"] == "calendar":
                    item["optional"] = True
    if proc_id in {"TCPA-03", "TCPA-07"}:
        spec["primary_fields"] = [(key, label.replace("optional; filled in Step 1", "reviewed by a person"), required)
                                  for key, label, required in spec["primary_fields"]]
        spec["primary_fields"].append(("message_text", "Message text, shown during review (optional)", False))
        st.caption("Messages without a reviewed label are left for auditor judgment.")
    evidence_guide(proc_id, spec)
    st.subheader("Add your audit data")
    population_table = spec.get("population_table", "communications")
    up_comm = evidence_input(proc_id, "primary", population_table,
                             human(population_table) + " (required)", key=f"proc_comm_csv_{proc_id}")
    up_comm = _show_saved_upload(proc_id, "primary", up_comm, population_table)
    supp_table = spec.get("supporting_table")
    up_supp = None
    expected_sources_list = []
    ptz_batch, win_from_batch, win_through_batch = "UTC", ss.engagement["start"], ss.engagement["end"]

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
        st.caption("Use independent totals to check whether the uploaded records cover the audit period.")

    if supp_table:
        up_supp = evidence_input(proc_id, "supporting", supp_table,
                                 human(supp_table) + " (required)", key=f"proc_supp_csv_{proc_id}")
        up_supp = _show_saved_upload(proc_id, "supporting", up_supp, supp_table)
    extra_uploads = {}
    for file_spec in spec.get("extra_files") or []:
        extra_uploads[file_spec["table"]] = _show_saved_upload(
            proc_id,
            f"extra_{file_spec['table']}",
            evidence_input(proc_id, f"extra_{file_spec['table']}", file_spec["table"],
                           f"{file_spec['label']} ({'optional' if file_spec.get('optional') else 'required'})",
                           key=f"proc_extra_{proc_id}_{file_spec['table']}"),
            file_spec["table"],
        )
    if not up_comm:
        return
    try:
        comm_headers, comm_records = read_table(up_comm.getvalue(), up_comm.parser_filename)
    except (ValueError, UnicodeError) as exc:
        st.error(plain(exc))
        return
    if not comm_records:
        st.warning("The uploaded file has headers but no data rows.")
        return
    comm_stamp = hashlib.sha256(up_comm.getvalue()).hexdigest()[:12]
    st.subheader("Review the data we will test")
    comm_mapping = review_columns(comm_headers, spec["primary_fields"], up_comm.name, len(comm_records), f"proc_map_{proc_id}_{comm_stamp}", table=population_table)
    prepared_comm = None
    comm_map_error = None
    try:
        prepared_comm = prepare_procedure_rows(comm_records, comm_mapping, spec["primary_fields"])
    except ValueError as exc:
        comm_map_error = str(exc)
    if comm_map_error:
        st.info(plain(comm_map_error))
    elif prepared_comm is not None:
        st.markdown(f"**Preview · {evidence_role_name(population_table)}**")
        st.dataframe(pd.DataFrame(prepared_comm).head(8), hide_index=True, width="stretch")
    prepared_supp = []
    supp_map_error = None
    if supp_table and up_supp:
        try:
            supp_headers, supp_records = read_table(up_supp.getvalue(), up_supp.parser_filename)
        except (ValueError, UnicodeError) as exc:
            supp_map_error = str(exc)
            st.info(f"Could not read {plain(up_supp.name)}: {plain(supp_map_error)}")
        else:
            supp_stamp = hashlib.sha256(up_supp.getvalue()).hexdigest()[:12]
            supp_mapping = review_columns(supp_headers, spec["supporting_fields"], up_supp.name, len(supp_records), f"proc_smap_{proc_id}_{supp_stamp}", table=supp_table)
            try:
                prepared_supp = prepare_procedure_rows(supp_records, supp_mapping, spec["supporting_fields"])
            except ValueError as exc:
                supp_map_error = str(exc)
            if supp_map_error:
                st.info(plain(supp_map_error))
            elif prepared_supp:
                st.markdown(f"**Preview · {evidence_role_name(supp_table)}**")
                st.dataframe(pd.DataFrame(prepared_supp).head(8), hide_index=True, width="stretch")
            elif not supp_records:
                st.caption(f"{plain(up_supp.name)} has headers but no data rows.")
    prepared_extra = {}
    extra_error = None
    missing_extra = [
        file_spec["label"]
        for file_spec in spec.get("extra_files") or []
        if not file_spec.get("optional") and not extra_uploads.get(file_spec["table"])
    ]
    if missing_extra:
        st.info("Upload the required supporting files before running this check: " + ", ".join(missing_extra) + ".")
    for file_spec in spec.get("extra_files") or []:
        uploaded = extra_uploads.get(file_spec["table"])
        if not uploaded or extra_error:
            continue
        try:
            extra_headers, extra_records = read_table(uploaded.getvalue(), uploaded.parser_filename)
            extra_stamp = hashlib.sha256(uploaded.getvalue()).hexdigest()[:12]
            extra_mapping = review_columns(extra_headers, file_spec["fields"], uploaded.name, len(extra_records),
                                           f"proc_emap_{proc_id}_{file_spec['table']}_{extra_stamp}", table=file_spec["table"])
            prepared_extra[file_spec["table"]] = prepare_procedure_rows(
                extra_records, extra_mapping, file_spec["fields"],
            )
            if prepared_extra[file_spec["table"]]:
                st.markdown(f"**Preview · {evidence_role_name(file_spec['table'])}**")
                st.dataframe(
                    pd.DataFrame(prepared_extra[file_spec["table"]]).head(8),
                    hide_index=True,
                    width="stretch",
                )
            else:
                st.caption(f"{plain(uploaded.name)} has headers but no data rows.")
        except (ValueError, UnicodeError) as exc:
            extra_error = str(exc)
            st.info(plain(extra_error))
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
    uploaded_files = [up_comm]
    if up_supp:
        uploaded_files.append(up_supp)
    uploaded_files.extend(item for item in extra_uploads.values() if item)
    packaged = bool(uploaded_files) and all(
        is_packaged_example(item.name, item.getvalue()) for item in uploaded_files
    )
    st.subheader("Before you run")
    apply_scope, scope_ref = False, ""
    if ready and population_table == "communications" and spec.get("unit") == "communication":
        apply_scope, scope_ref = render_row_scope(proc_id, prepared_comm)
    is_practice_upload = packaged or st.checkbox(
        "Label this run as a fictional / practice dataset (not real engagement evidence)",
        value=packaged,
        key=f"practice_flag_{proc_id}",
    )
    supp_complete, supp_ref = True, PRACTICE_REFERENCE
    if not is_practice_upload:
        answered, supp_complete, supp_ref = confirm_completeness(proc_id)
        ready = ready and answered
    if is_practice_upload:
        st.info("Practice run · Results and workpapers will be marked as fictional.")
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
            record_run(proc_id, output, up_comm.name, sample=is_practice_upload,
                       completeness={"confirmed": supp_complete, "reference": supp_ref})
        except (ValueError, TypeError) as exc:
            st.error(f"Could not run {proc_id}: {plain(exc)}")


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
    path = PACKAGE / "examples" / name
    return (name.startswith("tcpa-") and "-large-" in name and path.is_file()
            and hashlib.sha256(path.read_bytes()).hexdigest() == hashlib.sha256(item["bytes"]).hexdigest())


def audit_files():
    return {key: item for key, item in ss.library.items() if not is_bundled_practice(item)}


def packaged_example_path(name):
    if name != Path(name).name or not name.startswith("tcpa-"):
        return None
    path = PACKAGE / "examples" / name
    return path if path.is_file() else None


def is_packaged_example(name, data):
    if name == "tcpa-13-2025-practice.csv":
        from thirdcheck.app.guided_evidence import historical_hours_sample
        return data == historical_hours_sample()
    path = packaged_example_path(name)
    return bool(path) and hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(data).digest()


def remove_audit_file(digest):
    if digest not in audit_files():
        return
    name = ss.library[digest]["name"]
    for test_id, prepared in list(ss.prepared.items()):
        if any(item.get("sha256") == digest for item in prepared.get("manifests", [])):
            supersede_test(test_id, ss, "An audit file was removed")
            ss.prepared.pop(test_id, None)
            if ss.active_test == test_id:
                ss.stage = "Execute Test"
    for test_id, run in list(ss.runs.items()):
        if any(item.get("sha256") == digest for item in run.get("evidence_manifest", [])):
            supersede_test(test_id, ss, "An audit file was removed")
            ss.prepared.pop(test_id, None)
    for entry in ss.archived_work:
        # Drop the copied evidence, but keep what the auditor concluded from it.
        if any(item.get("sha256") == digest for item in (entry.get("run") or {}).get("evidence_manifest", [])):
            entry["run"] = None
    for key in list(ss):
        if key.startswith("role_") and ss[key] == digest:
            del ss[key]
    ss.library.pop(digest, None)
    ss["_upload_epoch"] = ss.get("_upload_epoch", 0) + 1
    ss.notice = f"Removed {plain(name)}. Any results based on this file were cleared."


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
        st.markdown("#### Saved audit files in this engagement")
        for digest, item in available.items():
            label, action = st.columns([5, 1])
            name = item["name"]
            provider = item.get("source")
            if provider in CONNECTORS:
                name = name.removesuffix(".csv")
                icon = SOURCE_STYLES[provider][0]
                description = f"{CONNECTOR_LABELS[provider]} snapshot"
            else:
                extension = Path(name).suffix.lower().lstrip(".")
                icon = SOURCE_STYLES.get(extension, SOURCE_STYLES["csv"])[0]
                description = "Fictional practice file" if item.get("fictional") else "Uploaded evidence"
            label.caption(f"{icon} {plain(name)} · {description} · Available for reuse")
            action.button("Remove", key=f"remove_{digest}", on_click=remove_audit_file,
                          args=(digest,), width="stretch", help=f"Remove {plain(item['name'])} from this engagement")
    else:
        st.caption("No audit files uploaded yet. Practice data stays separate from this file list.")


def choose_table(test_id, role, index, single=False):
    table, fields = role["table"], role["fields"]
    if not single:
        st.markdown(f"**{human(table)}** · {'Main population' if role['primary'] else 'Supporting evidence'}")
    available = audit_files()
    saved_manifest = next((m for m in ss.prepared.get(test_id, {}).get("manifests", []) if m["table"] == table), {})
    saved_file = saved_manifest.get("sha256")
    connector = choose_source(f"Data source for {human(table).lower()}", "Uploaded file",
                              available.get(saved_file, {}).get("source"), key=f"source_{test_id}_{table}")
    if connector:
        st.caption("Bring in the full table or view. Check date coverage below before running the procedure.")
        imported = choose_connector_file(connector, test_id, table)
        selection_key = f"_{connector}_evidence_{test_id}_{table}"
        if imported:
            digest, item = imported
            ss.library[digest] = {**item, "sha256": digest}
            if digest != ss.get(selection_key):
                for key in (f"complete_{test_id}", f"recon_{test_id}", f"scope_{test_id}", f"scope_ref_{test_id}"):
                    ss.pop(key, None)
            ss[selection_key] = digest
        available = audit_files()
        selected = ss.get(selection_key) or saved_file
        if available.get(selected, {}).get("source") != connector:
            return None, None
    else:
        available = {key: item for key, item in available.items() if item.get("source") not in CONNECTORS}
        if single and not available:
            st.caption("Upload the communication records file above to continue.")
            return None, None
        options = [None] + list(available)
        file_labels = {None: "Choose an uploaded file…", **{key: f"{value['name']} · uploaded" for key, value in available.items()}}
        if single and len(available) == 1 and (saved_file in available or ss.get(f"_recent_upload_{test_id}") in available):
            selected = next(iter(available))
            st.success(f"Using {plain(available[selected]['name'])} for {human(table).lower()}.")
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
        display_name = item["name"].removesuffix(".csv") if item.get("source") in CONNECTORS else item["name"]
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
        show_evidence_source(display_name, source=item.get("source") if item.get("source") in
                             CONNECTORS else Path(item["name"]).suffix.lower().lstrip("."),
                             count=len(rows), role=evidence_role_name(table))
        count_col, found_col = st.columns(2)
        count_col.metric("Records", f"{len(rows):,}")
        found_col.metric("Required information found", f"{auto_matched} of {len(required_fields)}")
        if auto_matched == len(required_fields):
            st.success("We found the information this test needs. Check the sample rows before continuing.")
        else:
            missing_labels = [label.replace(" (required)", "") for key, label in required_fields if key not in headers]
            st.warning("We could not identify: " + ", ".join(missing_labels) + ". Tell us where to find it below.")
        st.caption("Sample rows from your source. Check that dates, identifiers and other values look right.")
        st.dataframe(pd.DataFrame(rows).head(8), hide_index=True, width="stretch")
        with st.expander(f"Column mapping · {evidence_role_name(table)}",
                         expanded=auto_matched != len(required_fields)):
            st.write(
                f"For each item the test needs, choose the column in {plain(display_name)} that contains it. "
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
        return prepared, {"file": display_name, "sha256": selected, "table": table, "mapping": mapping,
                          **{key: item[key] for key in ("source", "source_table", "source_account", "query_id") if key in item}}
    except (ValueError, TypeError, UnicodeError, ImportError) as exc:
        st.error(f"Could not prepare {human(table).lower()}: {plain(exc)}")
        return None, None


def evidence(test_id):
    if chosen(ss, test_id) != DATA:
        st.subheader("Record the evidence you reviewed")
        for source in procedure_sources(TESTS[test_id]):
            st.write("• " + source)
        skipped = available(test_id) and chosen(ss, test_id) == CONTROL
        st.write("Reference the policies, training records, interviews, or walkthroughs used for this procedure.")
        st.info("Document upload and automated document assessment are not implemented. Record your review and references here.")
        with st.form(f"manual_evidence_{test_id}"):
            text = st.text_area("Evidence references and observations", value=ss.manual_evidence.get(test_id, ""), height=180,
                                placeholder="Document title, version, section/page, or workpaper reference…")
            reason = st.text_input("Why are you skipping analytics?", value=ss.skip_reasons.get(test_id, ""),
                                   placeholder="For example, source records were unavailable for this period.") if skipped else ""
            if st.form_submit_button("Save evidence references", type="primary"):
                if not text.strip():
                    st.error("Enter at least one evidence reference or explain what is missing.")
                elif skipped and not reason.strip():
                    st.error("Explain why analytics was not performed so the limitation appears in the workpaper.")
                else:
                    if text != ss.manual_evidence.get(test_id) or reason.strip() != ss.skip_reasons.get(test_id, ""):
                        if test_id in ss.conclusions or test_id in ss.manual_evidence:
                            ss.archived_work.append({"test_id": test_id, "archived_at": utc_now(),
                                "reason": "Control evidence changed", "coverage": coverage(ss, test_id),
                                "conclusion": ss.conclusions.pop(test_id, None)})
                    ss.manual_evidence[test_id] = text
                    if skipped:
                        ss.skip_reasons[test_id] = reason.strip()
                    ss.prepared[test_id] = {"mode": "manual", "references": text}
                    ss.stage = "Execute Test"
                    rerun()
        return bool(ss.manual_evidence.get(test_id)) and (not skipped or bool(ss.skip_reasons.get(test_id)))
    st.subheader("Provide evidence for this test")
    if test_id in {"TCPA-09", "TCPA-11", "TCPA-13"}:
        with st.expander("Practice with fictional data · Download CSV files", expanded=False):
            st.write("Download these fictional files, then upload them below. Practice and organization data use the same check.")
            number = test_id.split("-")[1]
            missing_practice = []
            for role in evidence_roles(PROCEDURE_SPECS[test_id]):
                name = ("tcpa-13-upload-practice-1000.csv" if test_id == "TCPA-13"
                        else f"tcpa-{number}-large-{role['table'].replace('_', '-')}.csv")
                path = PACKAGE / "examples" / name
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
    st.markdown('<div class="evidence-intro"><strong>Add your audit data</strong>'
                '<span>Upload a file or choose a Snowflake or Databricks table for each dataset. We will show a 10-row preview and match column names before running the check.</span></div>',
                unsafe_allow_html=True)
    st.markdown("#### Files this test needs")
    for role in evidence_roles(spec):
        required = [label.replace(" (required)", "") for _, label, needed in role["fields"] if needed]
        st.markdown(f'<div class="evidence-card"><strong>{html.escape(human(role["table"]))}</strong>'
                    f'<small>{"Main population" if role["primary"] else "Supporting evidence"} · '
                    f'{len(required)} required columns: {html.escape(", ".join(required))}</small></div>',
                    unsafe_allow_html=True)
    st.subheader("Upload files")
    add_files(test_id)
    tables, manifests = {}, []
    roles = evidence_roles(spec)
    if len(roles) > 1:
        st.subheader("Review each file before testing")
        st.caption("First identify which file contains each type of record. Then check the sample rows and any missing information for that file.")
    else:
        st.subheader("Review your file before testing")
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
    st.subheader("Before you run")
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
        if spec["unit"] == "communication" and any(
            not str(row.get(f"{test_id}_decision") or "").strip() for row in tables[primary]
        ):
            with st.expander("Optional: apply scope to records with no decision"):
                st.write("Use this only when the audit team has approved that the records with no scope decision belong in this test.")
                apply_scope = st.checkbox("Include records with no scope decision", key=f"scope_{test_id}")
                if apply_scope:
                    scope_ref = st.text_input("Where is that scope decision recorded?", key=f"scope_ref_{test_id}")
    timezone = "UTC"
    if test_id == "TCPA-02":
        timezone = st.selectbox("Source partition timezone", ["UTC", "America/New_York", "America/Chicago", "America/Los_Angeles"])
    ready = files_ready and complete and bool(reference.strip()) and (not apply_scope or bool(scope_ref.strip()))
    connected = [title for name, title in CONNECTOR_LABELS.items()
                 if any(item.get("source") == name for item in manifests)]
    payload = {"mode": "uploaded", "tables": tables, "manifests": manifests,
               "fictional": fictional_upload,
               "name": f"Audit evidence including {' and '.join(connected)} snapshots" if connected else
               "Downloaded fictional CSVs" if fictional_upload else "Uploaded audit evidence",
               "complete": complete, "reference": reference.strip(), "apply_scope": apply_scope,
               "scope_ref": scope_ref.strip(), "timezone": timezone}
    if st.button("Save evidence for this test", type="primary", disabled=not ready):
        if fingerprint(payload) != fingerprint(ss.prepared.get(test_id)):
            supersede_test(test_id, ss, "The evidence for this test changed")
        ss.prepared[test_id] = payload
        ss.stage = "Execute Test"
        rerun()
    return ready and fingerprint(payload) == fingerprint(ss.prepared.get(test_id))


def execute_test(test_id):
    """Santosh procedure execution inside the auditor fieldwork stages."""
    with st.expander("Review test design & sources"):
        render_test_design(TESTS[test_id])
    if available(test_id):
        choose_method(test_id)
    method = chosen(ss, test_id)
    if method != DATA:
        if method == BOTH:
            st.markdown("#### 1 · Control testing")
        if not evidence(test_id):
            if method == BOTH:
                st.caption("Save your control evidence to continue to analytics.")
            return
        st.success("Control evidence saved.")
        if method == CONTROL:
            st.button("Record your review →", type="primary", on_click=go, args=("Review",))
            return
        st.divider()
        st.markdown("#### 2 · Analytics")
        if test_id in ss.runs:
            st.button("Review both results →", on_click=go, args=("Review",))
    spec = PROCEDURE_SPECS.get(test_id)
    if spec and spec.get("runner") != "manual" and spec.get("primary_fields"):
        if test_id in {"TCPA-03", "TCPA-07"} and choose_label_source(test_id) == AI_LABELS:
            from thirdcheck.app.model_review_view import render_slm_review

            def _scored(output, pipeline, proc_id=test_id):
                record_run(
                    proc_id,
                    output,
                    pipeline.get("filename") or "uploaded",
                    sample=bool(pipeline.get("sample")),
                    completeness=pipeline.get("completeness"),
                    ai_review=pipeline.get("ai_review"),
                )

            render_slm_review(test_id, on_scored=_scored)
            return
        render_csv_procedure(test_id)
        return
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
            if not same_run(ss.runs.get(test_id), output):
                supersede_test(test_id, ss, "The test was run again with different data or rules")
            ss.runs[test_id] = {**output, "sample": is_sample,
                                "source": prepared.get("name", "Uploaded engagement evidence"),
                                "run_at": utc_now(), "engagement": deepcopy(ss.engagement),
                                "procedure_notes": ss.test_notes.get(test_id, ""),
                                "procedure_snapshot": procedure_snapshot(test_id),
                                "evidence_manifest": prepared.get("manifests", []),
                                "completeness": None if is_sample else {
                                    "confirmed": prepared["complete"], "reference": prepared["reference"]}}
            ss.stage = "Review"
            rerun()
        except (ValueError, TypeError, KeyError) as exc:
            st.error(f"The check could not finish: {plain(exc)}")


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
    if run["report"].get("rules_used", {}).get(test_id, {}).get("UNVERIFIED") == len(run["report"]["results"]):
        st.info("No matching rule was available for this population. Review the supplied records against the historical source.")
        return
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
    from thirdcheck.temporal import instant, zone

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
    if result.get("rule_version") in {"UNVERIFIED", "OUTSIDE_PERIOD"}:
        return result["reason"]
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


def result_title(test_id, result):
    if test_id == "TCPA-02":
        return tcpa02_issue_label(result)
    if test_id == "TCPA-21":
        return tcpa21_item_label(result)
    return subject_of(result)


def outcome_label(status):
    return f"{RESULT_STYLE[status][2]} {LABELS[status]}"


def set_result_filter(test_id, value):
    ss[f"focus_{test_id}"] = value


def review_filters(test_id, results, decisions):
    counts = Counter(r["status"] for r in results)
    flagged = [r for r in results if r["status"] in REVIEW_ACTIONS]
    total = len(flagged)
    counts["REVIEW"] = total
    focus = ss.get(f"focus_{test_id}", "REVIEW")
    if not counts[focus]:
        focus = "REVIEW" if total else ("NO_EXCEPTION" if counts["NO_EXCEPTION"] else "NOT_APPLICABLE")
    reviewing = focus == "REVIEW" or focus in REVIEW_ACTIONS
    st.caption(f"{len(results):,} results · Choose a group to see its records.")
    for col, (group, label) in zip(st.columns(3), [
        ("NO_EXCEPTION", "🟢 No exception"),
        ("REVIEW", "🟠 Items requiring review"),
        ("NOT_APPLICABLE", "⚪ Outside scope"),
    ]):
        with col, st.container(key=f"outcome_{group}"):
            active = group == focus or (group == "REVIEW" and reviewing)
            st.button(f"{label}  \n**{counts[group]:,}**", width="stretch",
                      key=f"filter_{test_id}_{group}", disabled=not counts[group],
                      type="primary" if active else "secondary",
                      on_click=set_result_filter, args=(test_id, group))
    if total:
        completed = sum(decisions.get(review_key(r), {}).get("disposition") in FINAL_DECISIONS for r in flagged)
        st.progress(completed / total, text=f"{completed:,} of {total:,} items reviewed · {total-completed:,} still open")
        st.caption("Confirmed exceptions and explained items count as reviewed. Requests for more evidence stay open.")
    if reviewing and total:
        with st.expander(f"Items requiring review · {total:,} — filter by category", expanded=True):
            with st.container(key="review_categories"):
                for status, action in REVIEW_ACTIONS.items():
                    button, help_text = st.columns([1.2, 1.6], vertical_alignment="center")
                    button.button(f"{outcome_label(status)} · {counts[status]:,}", width="stretch",
                                  key=f"filter_{test_id}_{status}", disabled=not counts[status],
                                  type="primary" if focus == status else "secondary",
                                  on_click=set_result_filter, args=(test_id, status))
                    help_text.caption(action)
        if focus != "REVIEW":
            st.button("Show all items requiring review", on_click=set_result_filter, args=(test_id, "REVIEW"))
    shown = flagged if focus == "REVIEW" else [r for r in results if r["status"] == focus]
    title = "Items requiring review" if focus == "REVIEW" else outcome_label(focus)
    st.markdown(f"**{title} · {len(shown):,}**")
    return focus, shown


def render_generic_review(test_id, run):
    report = run["report"]
    results = report["results"]
    bundle = run.get("bundle") or {}
    st.subheader("Results by outcome")
    if not results:
        st.warning("No records were evaluated. Check the evidence before drawing a conclusion.")
        return
    decisions = ss.result_reviews.get(test_id, {})
    focus, displayed = review_filters(test_id, results, decisions)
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

    if displayed:
        st.dataframe(
            pd.DataFrame([
                {
                    "Item": result_title(test_id, result),
                    "Outcome": outcome_label(result["status"]),
                    "Your decision": decisions.get(review_key(result), {}).get("disposition", "—"),
                    "Why this outcome": review_disposition(test_id, result, bundle),
                }
                for result in displayed
            ]),
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "The explanation shows the extracted label and why the test rule assigned that outcome."
            if test_id in {"TCPA-03", "TCPA-07", "TCPA-17"}
            else "The explanation shows why the test rule assigned that outcome."
        )

        index = st.selectbox(
            "Inspect a result",
            range(len(displayed)),
            format_func=lambda n: (
                f"{result_title(test_id, displayed[n])}"
                f" · {outcome_label(displayed[n]['status'])}"
            ),
            key=f"result_{test_id}_{focus}",
        )
        result = displayed[index]
        with st.container(border=True):
            bg, fg, _ = RESULT_STYLE[result["status"]]
            st.markdown(f'<div style="background:{bg};color:{fg};padding:12px 16px;border-radius:10px;font-weight:650">'
                        f'{outcome_label(result["status"])} · {html_text(result_title(test_id, result))}</div>',
                        unsafe_allow_html=True)
            st.caption(RESULT_MEANING[result["status"]])
            st.caption("Audit basis · " + TESTS[test_id]["provision"])
            disposition = review_disposition(test_id, result, bundle)
            st.markdown(f"**Why this outcome** · {plain(disposition)}")
            if test_id == "TCPA-03":
                communication, _campaign = tcpa03_rows(result, bundle)
                extraction = tcpa03_extraction(communication)
                label = str((communication or {}).get("purpose_label") or "").strip()
                if label:
                    st.write(f"**Extracted label:** {plain(extracted_label_title(label))}")
                message = str((extraction or {}).get("analysis", {}).get("text") or (communication or {}).get("message_text") or "").strip()
                span = str((extraction or {}).get("analysis", {}).get("evidence_span") or "").strip()
                if message:
                    st.markdown("**Message text:**")
                    st.text(message)
                if span:
                    st.markdown(f"**Text used for the extracted label:** {plain(span)}")
            if test_id == "TCPA-07":
                inbound, _case = tcpa07_rows(result, bundle)
                extraction = slm_extraction_for("TCPA-07", inbound)
                label = str((inbound or {}).get("revocation_label") or "").strip()
                if label:
                    st.write(f"**Extracted label:** {plain(extracted_label_title(label))}")
                message = str((extraction or {}).get("analysis", {}).get("text") or (inbound or {}).get("message_text") or "").strip()
                span = str((extraction or {}).get("analysis", {}).get("evidence_span") or "").strip()
                if message:
                    st.markdown("**Message text:**")
                    st.text(message)
                if span:
                    st.markdown(f"**Text used for the extracted label:** {plain(span)}")
            if test_id == "TCPA-17":
                communication = None
                for table, rows in related_source_rows(result, bundle):
                    if table == "communications" and rows:
                        communication = rows[0]
                        break
                label = str((communication or {}).get("purpose_label") or "").strip()
                if label:
                    st.write(f"**Extracted label:** {plain(extracted_label_title(label))}")
            if test_id == "TCPA-02":
                population, controls = tcpa02_related_rows(result, bundle)
                groups = [(table, rows) for table, rows in (("control_totals", controls), ("communications", population)) if rows]
                if controls and not population:
                    st.info("The control total expects records, but no population records matched.")
            elif test_id == "TCPA-21":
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
                if test_id == "TCPA-02":
                    fields = CONTROL_COLUMNS if table == "control_totals" else POPULATION_COLUMNS
                    st.dataframe(readable_rows(rows, fields), hide_index=True, width="stretch")
                elif test_id == "TCPA-21" and table == "answer_events":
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
                st.caption("Evidence references: " + ", ".join(plain(ref) for ref in refs))

    render_result_output(test_id, run)
    if not displayed:
        return

    st.divider()
    st.subheader("Record an auditor decision")
    row_key = review_key(result)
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
                ss.notice = "Result review saved."
                if test_id in ss.conclusions:
                    ss.conclusions[test_id]["recheck"] = "A record decision changed after this conclusion was written."
                    ss.notice += " Your conclusion was kept. Check that it still fits, then save it again."
                rerun()
            except ValueError as exc:
                st.error(plain(exc))


def render_result_review(test_id, run):
    if run["sample"]:
        st.info("FICTIONAL EXAMPLE · Results below are from sample evidence.")
    render_execution_context(test_id, run)
    st.divider()
    if test_id == "TCPA-02":
        st.subheader("Reconciliation results")
        render_tcpa02_review(run)
    render_generic_review(test_id, run)


def review(test_id):
    st.subheader("Review the evidence and record your conclusion")
    with st.expander("Review test design & sources"):
        render_test_design(TESTS[test_id])
    run = ss.runs.get(test_id)
    method = chosen(ss, test_id)
    pending = []
    if method != DATA:
        if ss.manual_evidence.get(test_id):
            st.markdown("**Control evidence and observations**")
            st.text(ss.manual_evidence[test_id])
            if ss.skip_reasons.get(test_id):
                st.markdown("**Reason for skipping analytics** · " + plain(ss.skip_reasons[test_id]))
        else:
            pending.append("record control evidence")
    if method == CONTROL and available(test_id) and not ss.skip_reasons.get(test_id):
        pending.append("explain why analytics was skipped")
    if method != CONTROL:
        if run:
            render_result_review(test_id, run)
        else:
            pending.append("run analytics")
    if pending:
        st.info("Before recording a conclusion, " + " and ".join(pending) + ".")
        st.button("Open Execute Test →", type="primary", on_click=go, args=("Execute Test",))
        return
    st.divider()
    st.markdown("#### Procedure review note")
    st.caption("Record what you actually performed and what remains. This note is not an independent sign-off or proof of complete coverage.")
    previous = ss.conclusions.get(test_id, {})
    if previous.get("recheck"):
        st.warning(f"**Check your conclusion.** {previous['recheck']} Update it if needed, then save it again.")
    with st.form(f"conclusion_{test_id}"):
        if test_id == "TCPA-02":
            opts = ["Further evidence needed", "Ready with documented limitations", "Ready for testing"]
            if not run:
                opts.remove("Ready for testing")
            default_disp = previous.get("disposition") if previous.get("disposition") in opts else opts[0]
            disposition = st.selectbox("Population reliance decision", opts, index=opts.index(default_disp))
        else:
            opts = ["Further work needed", "Potential finding", "No finding from work performed", "Out of scope"]
            default_disp = previous.get("disposition") if previous.get("disposition") in opts else opts[0]
            disposition = st.selectbox("Procedure conclusion", opts, index=opts.index(default_disp))
        reviewer = st.text_input("Reviewer", value=previous.get("reviewer", ss.engagement["reviewer"]))
        needs_source = bool(engagement_period(TESTS[test_id], ss.engagement)["unverified_periods"]
                            or (run and run["report"].get("rules_used", {}).get(test_id, {}).get("UNVERIFIED")))
        source = st.text_input("Historical requirement or approved memo reviewed", value=previous.get("historical_source", ""),
                               placeholder="Cite the version, date and section before concluding.") if needs_source else ""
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
            elif needs_source and not source.strip() and disposition not in {"Further work needed", "Further evidence needed", "Out of scope"}:
                st.error("Cite the historical requirement you verified or leave this test open for further work.")
            elif test_id == "TCPA-02" and disposition == "Ready for testing" and unresolved_tcpa02:
                st.error(
                    "Unresolved population discrepancies remain. Choose 'Ready with documented limitations' "
                    "or 'Further evidence needed' and document the impact on subsequent testing."
                )
            else:
                if previous and (previous.get("note"), previous.get("disposition")) != (note.strip(), disposition):
                    ss.archived_work.append({"test_id": test_id, "archived_at": utc_now(),
                                             "reason": "Conclusion revised", "conclusion": deepcopy(previous)})
                ss.conclusions[test_id] = {"test_id": test_id, "historical_source": source.strip(), "coverage": coverage(ss, test_id), "disposition": disposition,
                                           "reviewer": reviewer.strip(), "note": note.strip(), "at": utc_now(),
                                           "evidence": ss.manual_evidence.get(test_id, ""),
                                           "procedure_notes": ss.test_notes.get(test_id, ""),
                                           "procedure_snapshot": procedure_snapshot(test_id),
                                           "sample": bool(run and run.get("sample"))}
                ss.notice = "Procedure review recorded. Your workpaper is available under Reporting."
                rerun()
    if test_id in ss.conclusions:
        st.button("Open reporting →", on_click=navigate, args=("Reporting",))


def source_title(url):
    if "govinfo.gov" in url:
        return "2024 CFR" if "CFR-2024" in url else "2025 CFR"
    return url.rsplit("/", 1)[-1].replace("_Rcd", "").replace(".pdf", "")


def show_period(test_id):
    period = engagement_period(TESTS[test_id], ss.engagement)
    gaps = period["unverified_periods"]
    if gaps:
        st.warning("**Verify uncovered dates** · " + ", ".join(gaps)
                   + ". Use the catalog as guidance. Verify the applicable source and record it in your review. "
                   + ("Rows without a matching rule go to auditor review." if chosen(ss, test_id) != CONTROL else ""))
    elif period["status"] == "Data comparison only":
        st.caption("This check compares supplied records. Verify the requirements in force during the audit separately.")
    if period["versions"] and period["status"] != "Audit procedure":
        with st.expander("Which rules apply to this period?", expanded=len(period["versions"]) > 1 and ss.stage == "Understand" and ss.nav == "Fieldwork"):
            for rule in period["versions"]:
                st.markdown(f"**{rule['applied_from']} to {rule['applied_through']}**")
                st.write(rule["basis"])
                urls = rule.get("sources", [])
                if urls:
                    st.markdown(" · ".join(f"[{source_title(url)}]({url})" for url in urls))
    if ss.nav == "Fieldwork" and ss.stage == "Execute Test" and chosen(ss, test_id) != CONTROL:
        if test_id == "TCPA-07":
            if any(v.get("mode") == "prior" for v in period["versions"]):
                st.info("Before April 11, 2025, supply prior_confirmed and a method evidence reference for reviewed revocations.")
            if any(v.get("mode") == "designated" for v in period["versions"]):
                st.info("From November 25, 2026, include method_review (reasonable or designated_valid), method_evidence_ref and original_purpose (marketing or informational). Include information_category for informational messages. Unclear requests go to review.")
        if test_id == "TCPA-08" and any(v.get("unit") == "calendar" for v in period["versions"]):
            st.info("Before April 11, 2025, use internal_dnc in request_type only for internal do-not-call requests. Other requests need individual review.")
        if test_id == "TCPA-12" and any(v.get("unit") == "business" for v in period["versions"]):
            st.caption("Provide a business calendar for activations after the request date. Missing dates are flagged for follow-up.")
        if test_id == "TCPA-17" and any(len(v.get("number_sources", [])) > 1 for v in period["versions"]):
            st.info("Use customer_provided or, from November 25, 2026, authorized_family, customer_inbound_call or other_financial_institution_records. Include number_source_ref for these additional sources.")
    run = ss.runs.get(test_id, {})
    versions = run.get("report", {}).get("rules_used", {}).get(test_id, {})
    if versions:
        st.caption("Results by rule version · " + " · ".join(f"{v} ({n:,})" for v,n in versions.items()))
        if versions.get("OUTSIDE_PERIOD"):
            st.warning(f"{versions['OUTSIDE_PERIOD']:,} events fall outside this engagement. Check the dates on your upload.")
        if versions.get("UNVERIFIED"):
            st.warning(f"{versions['UNVERIFIED']:,} results require historical review. No automatic conclusion was made for these items.")


def render_test():
    fieldwork_tests = ordered_test_ids(k for k in ss.selected_tests if k != "TCPA-01")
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
    future_notice(ss.engagement)
    if test_id != "TCPA-02":
        pop_conc = ss.conclusions.get("TCPA-02")
        if pop_conc and pop_conc.get("disposition") in {"Ready with documented limitations", "Further evidence needed"}:
            st.warning(
                f"Inherited TCPA-02 population status: **{pop_conc['disposition']}** — {plain(pop_conc.get('note', ''))}"
            )
    method = chosen(ss, test_id)
    st.caption(f"{test_id}  ·  {procedure_phase(test_id)}  ·  {test_status(test_id)}")
    if method == CONTROL and available(test_id):
        st.warning("Analytics not performed · This review covers control evidence only.")
    show_period(test_id)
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
    from thirdcheck.app.planning_view import _scroll_hint

    target = {"Understand": "overview", "Execute Test": "execute", "Review": "review"}[ss.stage]
    with st.container(key=f"next_{target}"):
        {"Understand": understand, "Execute Test": execute_test, "Review": review}[ss.stage](test_id)
    _scroll_hint(target)


def render_workpapers():
    st.markdown('<div class="eyebrow">REPORTING</div>', unsafe_allow_html=True)
    st.title("Reporting")
    future_notice(ss.engagement)
    st.write("Review outstanding work and preview each workpaper before downloading the engagement.")
    st.caption("DRAFT · Review notes are not independent sign-off. Engagement work is saved locally; download workpapers for review and sharing.")
    if not ss.runs and not ss.conclusions and not ss.manual_evidence and not ss.selected_tests:
        st.info("No test work has been recorded yet. Open a procedure to begin.")
        st.button("Go to audit planning", type="primary", on_click=navigate, args=("Audit Planning",))
        return
    keys = ordered_test_ids([*ss.selected_tests, *ss.runs, *ss.conclusions])
    planned = [k for k in keys if k != "TCPA-01"]
    recorded = sum(k in ss.conclusions for k in planned)
    unresolved = [k for k in planned if k not in ss.conclusions or ss.conclusions[k]["disposition"] in
                  {"Further work needed", "Further evidence needed", "Ready with documented limitations"}
                  or ss.conclusions[k].get("recheck")]
    first, second, third = st.columns(3)
    first.metric("Reviews recorded", f"{recorded} / {len(planned)}")
    second.metric("Tests to follow up", len(unresolved))
    third.metric("Practice runs", sum(bool(ss.runs[k].get("sample")) for k in ss.runs))
    if unresolved:
        st.caption("Outstanding work · " + ", ".join(unresolved))
    pending_items = 0
    for key, run in ss.runs.items():
        for item in run["report"]["results"]:
            if item["status"] in {"NO_EXCEPTION", "NOT_APPLICABLE"} or key == "TCPA-02":
                continue
            row_key = review_key(item)
            decision = ss.result_reviews.get(key, {}).get(row_key, {}).get("disposition")
            if decision not in FINAL_DECISIONS:
                pending_items += 1
    if pending_items:
        st.warning(f"{pending_items:,} analytical results still need a decision or more evidence. Population reconciliation is tracked separately.")
    details = {k: {**coverage(ss, k), "rule_coverage": engagement_period(TESTS[k], ss.engagement),
                   "rules_used": ss.runs.get(k, {}).get("report", {}).get("rules_used", {}).get(k, {})} for k in keys}
    gaps = [k for k in keys if details[k]["rule_coverage"]["unverified_periods"] or details[k]["rules_used"].get("UNVERIFIED")]
    if gaps:
        st.warning("Rule coverage needs verification · " + ", ".join(gaps) + ". See each workpaper for the affected dates.")
    skipped = [k for k in keys if details[k]["analytics"] == "Analytics not performed"]
    if skipped:
        st.warning("Analytics not performed · " + ", ".join(skipped) + ". Control testing alone does not establish population coverage.")
    rows = [{"Test": k, "Procedure": TESTS[k]["title"], "Status": test_status(k),
             "Control testing": details[k]["control"], "Analytics": details[k]["analytics"],
             "Rule coverage": details[k]["rule_coverage"]["status"], "Held for review": details[k]["rules_used"].get("UNVERIFIED", 0),
             "Reason skipped": details[k].get("skip_reason", ""),
             "Conclusion": ss.conclusions.get(k, {}).get("disposition", "Not recorded")} for k in keys]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    payload = engagement_zip(ss.engagement, keys, TESTS, ss.runs, ss.conclusions, ss.result_reviews, ss.test_notes,
                             history=ss.procedure_history, archived=ss.archived_work,
                             scope_assessment=ss.get("scope_assessment"), coverage=details)
    if ss.procedure_history or ss.archived_work:
        with st.expander("Procedure revisions and superseded work"):
            st.caption("Older results are retained for traceability, not presented as current assessments.")
            st.json(ss.procedure_history)
            st.caption(f"{len(ss.archived_work)} superseded work record(s) included in the export.")
            for entry in ss.archived_work:
                old = entry.get("conclusion") or {}
                if old.get("note"):
                    st.text(f"{entry['test_id']} · {entry['reason']} · {str(entry.get('archived_at', ''))[:10]}\n"
                            f"{old.get('disposition', '')} · {old.get('reviewer', '')}\n{old['note']}")
    st.subheader("Workpapers by test")
    for key in keys:
        with st.expander(f"{key} · {TESTS[key]['title']}"):
            show_period(key)
            st.caption(f"Control testing · {details[key]['control']}   /   Analytics · {details[key]['analytics']}")
            if details[key].get("skip_reason"):
                st.markdown("**Reason for skipping analytics** · " + plain(details[key]["skip_reason"]))
            render_test_design(TESTS[key])
            if key in ss.runs:
                run = ss.runs[key]
                source = str(run.get("source", "See evidence references"))
                connected = next((item for item in run.get("evidence_manifest", [])
                                  if item.get("source") in CONNECTORS and
                                  item.get("file", "").removesuffix(".csv") == source.removesuffix(".csv")), None)
                if connected:
                    show_evidence_source(source.removesuffix(".csv"), source=connected["source"])
                else:
                    st.markdown("**Evidence source** · " + plain(source))
                st.caption(" · ".join(f"{LABELS.get(k, k)} · {v:,}" for k, v in run["report"]["summary"].items() if v))
            if key in ss.manual_evidence:
                st.text(ss.manual_evidence[key])
            if key in ss.conclusions:
                record = ss.conclusions[key]
                st.markdown(f"**{record['disposition']}** · {plain(record['reviewer'])}")
                st.text(record["note"])
                if record.get("historical_source"):
                    st.text("Historical source · " + record["historical_source"])
            if key in ss.runs:
                show_output_columns()
                st.download_button(
                    "Download test results", result_csv_bytes(key, ss.runs[key], st.context.timezone),
                    f"{'PRACTICE-' if ss.runs[key].get('sample') else ''}{key}-results.csv", "text/csv", key=f"csv_{key}",
                )
            if key == "TCPA-01":
                st.button("Review scope", on_click=open_tcpa01_scoping)
            else:
                stage = "Review" if key in ss.runs or key in ss.conclusions else "Understand"
                st.button("Return to this test", on_click=navigate, args=("Fieldwork", key, stage), key=f"return_{key}")

    with st.container(key="next_report"):
        st.download_button("Download engagement workpapers", payload, "thirdcheck-engagement-workpapers.zip", "application/zip", type="primary")
    from thirdcheck.app.planning_view import _scroll_hint

    _scroll_hint("report")


if home_required():
    render_engagement_home()
    st.stop()

with st.sidebar:
    st.markdown("## ◈ ThirdCheck")
    st.radio("Navigation", ["Audit Planning", "Fieldwork", "Reporting"], key="nav", label_visibility="collapsed")
    st.divider()
    st.markdown(f"**{plain(ss.engagement['name'])}**")
    st.caption(f"{ss.engagement['start']:%b %d} – {ss.engagement['end']:%b %d, %Y}")
    st.caption(f"{len(ss.selected_tests)} tests selected · {sum(len(slots) for slots in ss.procedure_uploads.values())} attached files")
    st.divider()
    connect_snowflake_sidebar()
    connect_databricks_sidebar()
    st.divider()
    render_storage_sidebar()
    with st.expander("Source and coverage"):
        st.caption("TCPA starter catalog · 29 procedures. Automated checks cover limited assertions.")
        st.caption("Rule coverage is shown for each test using the selected audit period.")
        st.caption("Local preview · Practice files and results are stored separately from both original apps.")

notice()
{"Audit Planning": render_plan, "Fieldwork": render_test, "Reporting": render_workpapers}[ss.nav]()

persist_engagement()
render_save_status()
