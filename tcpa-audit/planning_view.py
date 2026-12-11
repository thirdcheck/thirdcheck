"""Guided engagement setup, TCPA-01 scoping, and an editable, phased audit plan."""

import html
from copy import deepcopy
from datetime import date

import pandas as pd
import streamlit as st
from engagement_ui import rerun
from scoping import (
    BUSINESS_UNIT_OPTIONS,
    CHANNEL_OPTIONS,
    PHASE_ORDER,
    PURPOSE_OPTIONS,
    STATUS_OPTIONS,
    TECHNOLOGY_OPTIONS,
    TRI_STATE_OPTIONS,
    default_scope_assessment,
    demo_scope_answers,
    procedure_phase,
    recommend_tests,
    validate_scope_answers,
)
from test_design_view import method_label, render_test_design
from workflow_state import utc_now


STYLE = """<style>
.planning-banner {background:linear-gradient(115deg,#103c4b,#176773);border-radius:16px;padding:22px 26px;color:white;margin:0 0 20px;}
.planning-banner .kicker {font-size:.7rem;letter-spacing:.14em;font-weight:700;color:#9fe2df;text-transform:uppercase;}
.planning-banner h2 {font-size:1.55rem;color:white;margin:6px 0 5px;letter-spacing:-.03em;}
.planning-banner p {color:#d8edef;margin:0;font-size:.92rem;line-height:1.5;}
.planning-steps {display:flex;gap:10px;margin:8px 0 24px;}
.planning-step {flex:1;border:1px solid #dce6eb;background:#fff;border-radius:12px;padding:13px 15px;color:#637884;font-size:.9rem;}
.planning-step.active {background:#e7f5f2;border-color:#208278;color:#12574f;}
.planning-step.done {background:#f0f6f7;color:#245b65;}
.planning-step strong {display:block;font-size:.92rem;}
.planning-step small {display:block;margin-top:3px;font-size:.78rem;}
.regulation-card {border:1px solid #cbdfe3;background:#eff7f8;border-radius:12px;padding:15px 18px;margin-bottom:18px;}
.regulation-card b {color:#14525c;}
.regulation-card span {display:block;color:#536f7a;font-size:.82rem;margin-top:4px;}
.setup-note {border-left:3px solid #5b9f9b;padding:8px 14px;color:#526d78;font-size:.85rem;margin:14px 0;}
.test-tag {font-size:.72rem;font-weight:700;color:#216b73;letter-spacing:.06em;text-transform:uppercase;}
.engagement-summary {border:1px solid #dde6eb;border-radius:12px;background:#fff;padding:17px 20px;margin:0 0 16px;}
.engagement-summary p {margin:4px 0;font-size:.87rem;color:#536a78;}
@media(max-width:700px) {.planning-steps{gap:6px}.planning-step{padding:10px}.planning-step small{font-size:.72rem}.planning-banner{padding:18px}}
</style>"""


def _defaults(ss):
    values = {
        "planning_view": "engagement",
        "engagement_step": 1,
        "engagement_saved": False,
        "engagement_draft": deepcopy(ss.engagement),
        "planning_action": "browse",
        "scope_assessment": default_scope_assessment(),
    }
    for key, value in values.items():
        if key not in ss:
            ss[key] = value
    # Normalize legacy "tests" view into the consolidated Step 2 ("scope")
    if ss.planning_view == "tests":
        ss.planning_view = "scope"


def _change_view(ss, view):
    ss.planning_view = "scope" if view == "tests" else view
    ss.planning_action = "browse"


def _edit_engagement(ss):
    ss.engagement_draft = deepcopy(ss.engagement)
    ss.engagement_step = 1
    _change_view(ss, "engagement")


def _editor(ss, action, key=None):
    ss.planning_view = "scope"
    ss.planning_action = action
    if key:
        ss.editor_test = key


def _toggle_test(ss, key, archive_work=None):
    selected = list(ss.selected_tests)
    checked = bool(ss[f"include_{key}"])
    if checked and key not in selected:
        selected.append(key)
    elif not checked and key in selected:
        selected.remove(key)
    ss.selected_tests = selected

    scope = ss.get("scope_assessment")
    if isinstance(scope, dict) and scope.get("recommendations") and key in scope["recommendations"]:
        if scope.get("approved") and archive_work is not None:
            _invalidate_scope(
                ss,
                archive_work,
                f"Modified test selection ({key} {'included' if checked else 'excluded'}) after scope confirmation",
            )
            scope = ss.get("scope_assessment")
        overrides = dict(scope.get("manual_overrides") or {})
        rec = dict(scope["recommendations"][key])
        existing_reason = (overrides.get(key) or {}).get("reason", "")
        action = "Include" if checked else "Exclude"
        overrides[key] = {"action": action, "reason": existing_reason}
        rec["status"] = action
        if existing_reason:
            rec["reason"] = f"Auditor override: {existing_reason}"
        elif "Auditor override" not in rec.get("reason", ""):
            rec["reason"] = f"Auditor override ({action.lower()}d manually). {rec.get('reason', '')}".strip()
        recs = dict(scope["recommendations"])
        recs[key] = rec
        ss.scope_assessment = {**scope, "recommendations": recs, "manual_overrides": overrides}


def _set_override_reason(ss, key):
    scope = ss.get("scope_assessment")
    if not isinstance(scope, dict):
        return
    reason = str(ss.get(f"override_reason_{key}", "")).strip()
    overrides = dict(scope.get("manual_overrides") or {})
    if key in overrides:
        overrides[key] = {**overrides[key], "reason": reason}
        recs = dict(scope.get("recommendations") or {})
        if key in recs:
            rec = dict(recs[key])
            action = overrides[key].get("action", rec.get("status", "Include"))
            rec["reason"] = f"Auditor override: {reason}" if reason else f"Auditor override ({action.lower()}d manually)."
            recs[key] = rec
        ss.scope_assessment = {**scope, "recommendations": recs, "manual_overrides": overrides}


def _step(ss, value):
    ss.engagement_step = value


def _invalidate_scope(ss, archive_work, reason):
    """Invalidate confirmed TCPA-01 scope and archive any prior TCPA-01 conclusion."""
    scope = ss.get("scope_assessment") or default_scope_assessment()
    if scope.get("approved"):
        history = list(scope.get("history") or [])
        history.append({
            "version": scope.get("version", 1),
            "scope_ref": scope.get("scope_ref", ""),
            "confirmed_at": scope.get("confirmed_at", ""),
            "confirmed_by": scope.get("confirmed_by", ""),
            "answers": deepcopy(scope.get("answers", {})),
            "invalidated_at": utc_now(),
            "reason": reason,
        })
        ss.scope_assessment = {
            **scope,
            "approved": False,
            "history": history,
        }
    if "TCPA-01" in ss.conclusions:
        archive_work("TCPA-01", reason=reason)


def render_planning(ss, tests, pack, manual, sources, save_procedure, archive_work,
                    navigate, test_status):
    _defaults(ss)
    st.markdown(STYLE, unsafe_allow_html=True)
    st.markdown('<div class="eyebrow">AUDIT PLANNING</div>', unsafe_allow_html=True)
    st.title("Build your audit plan.")
    st.write("Set the engagement context, complete TCPA-01 scoping to recommend procedures, and finalize your audit plan.")
    setup = ss.planning_view == "engagement"
    order = {"engagement": 1, "scope": 2, "plan": 3}
    current = order.get(ss.planning_view, 1)

    def _cls(idx):
        return "active" if current == idx else "done" if current > idx else ""

    st.markdown(
        f'<div class="planning-steps">'
        f'<div class="planning-step {_cls(1)}"><strong>1 · Engagement Details</strong>'
        '<small>Audit name, business unit, period, reviewer</small></div>'
        f'<div class="planning-step {_cls(2)}"><strong>2 · Scope &amp; Test Selection</strong>'
        '<small>TCPA-01 questionnaire, recommendations &amp; overrides</small></div>'
        f'<div class="planning-step {_cls(3)}"><strong>3 · Audit Plan</strong>'
        '<small>Finalized phased work program</small></div></div>',
        unsafe_allow_html=True,
    )
    if setup:
        _setup(ss, archive_work)
    else:
        _test_program(ss, tests, manual, sources, save_procedure, archive_work, navigate, test_status)


def _setup(ss, archive_work):
    st.markdown(
        '<div class="regulation-card"><b>✓ TCPA · Regulation selected</b>'
        '<span>Telephone Consumer Protection Act · US federal · The available regulation for this prototype.</span></div>',
        unsafe_allow_html=True,
    )
    step = ss.engagement_step
    labels = [
        ("Name the audit", "Organization and focus"),
        ("Set the period", "Dates covered by your review"),
        ("Assign the owner", "Review and continue"),
    ]
    with st.container(border=True):
        st.caption(f"ENGAGEMENT SETUP · STEP {step} OF 3")
        st.progress((step - 1) / 3)
        st.subheader(labels[step - 1][0])
        st.caption(labels[step - 1][1])
        draft = ss.engagement_draft
        if step == 1:
            with st.form("setup_identity"):
                name = st.text_input(
                    "Audit name", value=draft.get("name", ""),
                    placeholder="For example: Retail Banking TCPA Review",
                )
                org = st.text_input(
                    "Organization / business unit", value=draft.get("organization", ""),
                    placeholder="For example: Example Bank · Consumer Banking",
                )
                focus = st.text_area(
                    "Audit focus (optional)", value=draft.get("focus", ""),
                    placeholder="Briefly describe the activities or controls this engagement will cover.",
                    height=90,
                )
                if st.form_submit_button("Continue to audit period →", type="primary"):
                    if not name.strip() or not org.strip():
                        st.error("Enter an audit name and the organization or business unit.")
                    else:
                        ss.engagement_draft.update(name=name.strip(), organization=org.strip(), focus=focus.strip())
                        ss.engagement_step = 2
                        rerun()
        elif step == 2:
            st.markdown(
                '<div class="setup-note">Choose the dates of the activity you will audit. The current source pack covers '
                '<b>January 6–November 24, 2026</b>. Later activity needs a reviewed pack update.</div>',
                unsafe_allow_html=True,
            )
            with st.form("setup_period"):
                start = st.date_input("Period from", value=draft["start"])
                end = st.date_input("Period through", value=draft["end"])
                st.caption("The example dates are editable. This is the audit coverage period, not the dates you perform fieldwork.")
                if st.form_submit_button("Continue to audit owner →", type="primary"):
                    if start > end:
                        st.error("The end of the period must be on or after its start.")
                    elif start < date(2026, 1, 6) or end > date(2026, 11, 24):
                        st.error("This pack supports activity from January 6 through November 24, 2026. Choose covered dates or obtain an updated pack.")
                    else:
                        ss.engagement_draft.update(start=start, end=end)
                        ss.engagement_step = 3
                        rerun()
            st.button("← Back to audit details", on_click=_step, args=(ss, 1))
        else:
            with st.form("setup_owner"):
                reviewer = st.text_input(
                    "Lead auditor / reviewer", value=draft.get("reviewer", ""),
                    placeholder="Name of the person responsible for this engagement",
                )
                st.markdown("**Review your engagement**")
                st.write(f"**{draft['name']}**")
                st.write(draft["organization"])
                st.write(f"TCPA · {draft['start']:%b %d, %Y} – {draft['end']:%b %d, %Y}")
                if draft.get("focus"):
                    st.caption(draft["focus"])
                if ss.engagement_saved:
                    st.caption("Changed engagement details move existing test work and prior scope confirmation to history for a fresh review; evidence files are retained.")
                if st.form_submit_button("Save engagement & select tests →", type="primary"):
                    if not reviewer.strip():
                        st.error("Enter the lead auditor or reviewer before continuing.")
                    else:
                        updated = {**draft, "reviewer": reviewer.strip()}
                        if updated != ss.engagement:
                            for key in set(ss.runs) | set(ss.conclusions):
                                archive_work(key, reason="Engagement details changed")
                            _invalidate_scope(ss, archive_work, reason="Engagement details changed")
                            ss.engagement = deepcopy(updated)
                        ss.engagement_draft = deepcopy(updated)
                        ss.engagement_saved = True
                        ss.planning_view = "scope"
                        ss.notice = "Engagement saved. Complete TCPA-01 scoping and select tests for your audit."
                        rerun()
            st.button("← Back to audit period", on_click=_step, args=(ss, 2))
    if ss.engagement_saved:
        st.button("Continue to Scope & Test Selection →", on_click=_change_view, args=(ss, "scope"))


def _render_scope_section(ss, tests, archive_work):
    scope = ss.scope_assessment or default_scope_assessment()
    answers = scope.get("answers") or default_scope_assessment()["answers"]

    header_col, demo_col = st.columns([3.2, 1.3])
    header_col.subheader("TCPA-01 · Define audit scope")
    if demo_col.button("Load sample bank scope (demo)", width="stretch", key="tcpa01_load_demo"):
        demo = demo_scope_answers()
        recs = recommend_tests(demo)
        _invalidate_scope(ss, archive_work, reason="Loaded sample bank demo scope")
        ss.scope_assessment = {
            **scope,
            "answers": demo,
            "recommendations": recs,
            "approved": False,
        }
        ss.notice = "Sample bank demo scope loaded. Review the recommendations below and confirm when ready."
        rerun()

    with st.container(border=True):
        st.markdown("**Objective:** Identify which communications and business activities are subject to TCPA testing.")
        st.markdown("**Evidence required:** Campaign inventory and applicable compliance or legal guidance.")
        st.markdown(
            "**Procedure:**\n"
            "1. Identify the business units, vendors and communication channels under review.\n"
            "2. Classify communications by purpose and technology.\n"
            "3. Confirm applicable audit procedures and document any exclusions."
        )
        st.caption("**Output:** A confirmed scope assessment with an internal traceability reference that generates a recommended audit program.")

    if scope.get("approved"):
        ref = scope.get("scope_ref") or f"scope://tcpa-01/v{scope.get('version', 1)}"
        doc = (scope.get("answers") or {}).get("supporting_doc", "").strip()
        doc_part = f" · Supporting doc: {doc}" if doc else ""
        st.success(
            f"Scope confirmed (`{ref}`{doc_part}) by {scope.get('confirmed_by') or ss.engagement.get('reviewer', 'auditor')}. "
            "Subsequent communication checks can inherit this scope for blank rows while preserving explicit row-level decisions."
        )
    elif scope.get("recommendations"):
        st.info("Draft recommendations generated. Review and adjust below, then click **Confirm scope & create audit plan**.")

    with st.form("tcpa01_scoping_form"):
        c1, c2 = st.columns(2)
        with c1:
            business_units = st.multiselect(
                "Which business units are in scope? *",
                list(BUSINESS_UNIT_OPTIONS),
                default=[u for u in answers.get("business_units", []) if u in BUSINESS_UNIT_OPTIONS],
            )
            other_units = st.text_input(
                "Additional business units (optional)",
                value=answers.get("other_business_units", ""),
                placeholder="Comma-separated, e.g. Small Business, Treasury",
            )
            channels = st.multiselect(
                "Which communication channels are used? *",
                list(CHANNEL_OPTIONS),
                default=[c for c in answers.get("channels", []) if c in CHANNEL_OPTIONS],
            )
            purposes = st.multiselect(
                "What is the communication purpose? *",
                list(PURPOSE_OPTIONS),
                default=[p for p in answers.get("purposes", []) if p in PURPOSE_OPTIONS],
            )
        with c2:
            technologies = st.multiselect(
                "What technologies are used? * (choose Unknown if unsure)",
                list(TECHNOLOGY_OPTIONS),
                default=[t for t in answers.get("technologies", []) if t in TECHNOLOGY_OPTIONS],
            )
            vendors_involved = st.selectbox(
                "Are third-party vendors involved? *",
                list(TRI_STATE_OPTIONS),
                index=TRI_STATE_OPTIONS.index(answers.get("vendors_involved", "Uncertain"))
                if answers.get("vendors_involved") in TRI_STATE_OPTIONS else 2,
            )
            exemptions_claimed = st.selectbox(
                "Are any regulatory exemptions claimed? *",
                list(TRI_STATE_OPTIONS),
                index=TRI_STATE_OPTIONS.index(answers.get("exemptions_claimed", "Uncertain"))
                if answers.get("exemptions_claimed") in TRI_STATE_OPTIONS else 2,
            )
            supporting_doc = st.text_input(
                "Supporting documentation (optional)",
                value=answers.get("supporting_doc", answers.get("approval_ref", "")),
                placeholder="For example: Legal memo #2026-014, Planning memo WP-01",
                help="Reference any relevant audit planning documents, compliance guidance or legal opinions.",
            )
        exclusions_notes = st.text_area(
            "Additional scoping notes (optional)",
            value=answers.get("exclusions_notes", ""),
            placeholder="Record why specific channels, units, or exemptions are excluded or need follow-up.",
            height=75,
        )
        submitted = st.form_submit_button("Recommend applicable tests", type="primary")

    if submitted:
        new_answers = {
            "business_units": business_units,
            "other_business_units": other_units.strip(),
            "channels": channels,
            "purposes": purposes,
            "technologies": technologies,
            "vendors_involved": vendors_involved,
            "exemptions_claimed": exemptions_claimed,
            "supporting_doc": supporting_doc.strip(),
            "exclusions_notes": exclusions_notes.strip(),
        }
        missing = validate_scope_answers(new_answers)
        if missing:
            st.error("Complete the required scoping fields before generating recommendations: " + ", ".join(missing) + ".")
        else:
            if scope.get("approved"):
                _invalidate_scope(ss, archive_work, reason="Scope questionnaire updated")
                scope = ss.scope_assessment
            recs = recommend_tests(new_answers)
            ss.scope_assessment = {
                **scope,
                "answers": new_answers,
                "recommendations": recs,
                "approved": False,
            }
            ss.notice = "Recommended audit program generated. Review the summary and table below, then confirm scope."
            rerun()

    recs = scope.get("recommendations") or {}
    if not recs:
        st.caption("Complete the required fields above (or click **Load sample bank scope (demo)**) and click **Recommend applicable tests**.")
        return

    # Summary immediately after generating recommendations
    st.markdown("### Recommended audit program")
    include_review = st.checkbox(
        "Include 'Review needed' procedures in the Audit Plan so uncertain scope stays visible for follow-up",
        value=True,
        key="tcpa01_include_review",
    )

    ordered_ids = [tid for tid in tests if tid in recs]
    all_inc = sum(1 for tid in ordered_ids if recs[tid]["status"] == "Include")
    all_rev = sum(1 for tid in ordered_ids if recs[tid]["status"] == "Review needed")
    all_exc = sum(1 for tid in ordered_ids if recs[tid]["status"] == "Exclude")
    subsequent_count = sum(
        1
        for tid in ordered_ids
        if tid != "TCPA-01"
        and (recs[tid]["status"] == "Include" or (include_review and recs[tid]["status"] == "Review needed"))
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Included", all_inc)
    m2.metric("Review needed", all_rev)
    m3.metric("Excluded", all_exc)
    m4.metric("Subsequent procedures selected", subsequent_count)

    status_filter = st.radio(
        "Filter recommendations by status",
        ["All", "Include", "Review needed", "Exclude"],
        horizontal=True,
        key="tcpa01_status_filter",
    )
    visible_ids = [
        tid for tid in ordered_ids
        if status_filter == "All" or recs[tid]["status"] == status_filter
    ]

    if not visible_ids:
        st.info(f"No procedures currently have status **{status_filter}**.")
        edited_records = []
    else:
        rows = [
            {
                "Phase": recs[tid]["phase"],
                "Test ID": tid,
                "Procedure": tests[tid]["title"],
                "Status": recs[tid]["status"],
                "Reason": recs[tid]["reason"],
            }
            for tid in visible_ids
        ]
        edited_df = st.data_editor(
            pd.DataFrame(rows),
            hide_index=True,
            width="stretch",
            disabled=["Phase", "Test ID", "Procedure"],
            column_config={
                "Status": st.column_config.SelectboxColumn(
                    "Recommended status",
                    options=list(STATUS_OPTIONS),
                    required=True,
                ),
                "Reason": st.column_config.TextColumn("Reason", width="large"),
            },
            key=f"tcpa01_rec_editor_{status_filter}",
        )
        edited_records = edited_df.to_dict("records")

    b1, b2 = st.columns([1.5, 1])
    confirm_clicked = b1.button(
        "Confirm scope & create audit plan",
        type="primary",
        width="stretch",
        key="tcpa01_confirm_btn",
    )
    draft_clicked = b2.button(
        "Save as draft (unconfirmed)",
        width="stretch",
        key="tcpa01_draft_btn",
    )

    if confirm_clicked or draft_clicked:
        # Merge any edits from the visible filtered rows back into the full recommendations map
        merged_recs = deepcopy(recs)
        for r in edited_records:
            tid = r["Test ID"]
            merged_recs[tid] = {
                "test_id": tid,
                "phase": r["Phase"],
                "status": r["Status"],
                "reason": r["Reason"],
            }

        if confirm_clicked:
            missing = validate_scope_answers(scope.get("answers") or {})
            if missing:
                st.error("Complete the required scoping fields before confirming scope: " + ", ".join(missing) + ".")
                return

        manual_overrides = dict(scope.get("manual_overrides") or {})
        for tid, ov in manual_overrides.items():
            if tid in merged_recs:
                merged_recs[tid]["status"] = ov.get("action", merged_recs[tid]["status"])
                if ov.get("reason"):
                    merged_recs[tid]["reason"] = f"Auditor override: {ov['reason']}"

        chosen = [
            tid
            for tid in ordered_ids
            if tid != "TCPA-01"
            and (merged_recs[tid]["status"] == "Include" or (include_review and merged_recs[tid]["status"] == "Review needed"))
        ]
        for tid, ov in manual_overrides.items():
            if tid == "TCPA-01":
                continue
            if ov.get("action") == "Include" and tid not in chosen:
                chosen.append(tid)
            elif ov.get("action") == "Exclude" and tid in chosen:
                chosen.remove(tid)
        for existing in ss.selected_tests:
            if existing in ss.custom_tests and existing not in chosen:
                chosen.append(existing)
        ss.selected_tests = chosen
        if chosen and ss.active_test not in chosen:
            ss.active_test = chosen[0]

        if confirm_clicked:
            prev_version = int(scope.get("version") or 0)
            new_version = prev_version + 1
            scope_ref = f"scope://tcpa-01/v{new_version}"
            confirmed_at = utc_now()
            confirmed_by = ss.engagement.get("reviewer") or "Audit Planning"
            history = list(scope.get("history") or [])
            if scope.get("approved") and prev_version > 0:
                history.append({
                    "version": prev_version,
                    "scope_ref": scope.get("scope_ref", ""),
                    "confirmed_at": scope.get("confirmed_at", ""),
                    "confirmed_by": scope.get("confirmed_by", ""),
                    "answers": deepcopy(scope.get("answers", {})),
                    "superseded_at": confirmed_at,
                })
            ss.scope_assessment = {
                **scope,
                "recommendations": merged_recs,
                "approved": True,
                "version": new_version,
                "scope_ref": scope_ref,
                "confirmed_at": confirmed_at,
                "confirmed_by": confirmed_by,
                "history": history,
            }
            doc = (scope.get("answers") or {}).get("supporting_doc", "").strip()
            inc_total = sum(1 for v in merged_recs.values() if v["status"] == "Include")
            rev_total = sum(1 for v in merged_recs.values() if v["status"] == "Review needed")
            exc_total = sum(1 for v in merged_recs.values() if v["status"] == "Exclude")
            ss.conclusions["TCPA-01"] = {
                "test_id": "TCPA-01",
                "disposition": "Scope approved",
                "reviewer": confirmed_by,
                "note": (
                    f"Confirmed TCPA-01 scope ({scope_ref}) in Audit Planning. "
                    f"Included: {inc_total}, Review needed: {rev_total}, Excluded: {exc_total}."
                    + (f" Supporting documentation: {doc}." if doc else "")
                ),
                "at": confirmed_at,
                "evidence": doc or scope_ref,
                "procedure_notes": (scope.get("answers") or {}).get("exclusions_notes", ""),
                "sample": False,
            }
            ss.notice = f"Scope confirmed ({scope_ref}) and {len(chosen)} subsequent procedures added to your Audit Plan."
            ss.planning_view = "plan"
            rerun()
        else:
            # Reverting or saving as draft archives any previous TCPA-01 conclusion
            _invalidate_scope(ss, archive_work, reason="Scope saved as draft (unconfirmed)")
            ss.scope_assessment = {
                **ss.scope_assessment,
                "recommendations": merged_recs,
                "approved": False,
            }
            ss.notice = f"Draft scope saved ({len(chosen)} procedures selected). Confirm scope when ready for engagement-level scope inheritance."
            ss.planning_view = "plan"
            rerun()


def _test_program(ss, tests, manual, sources, save_procedure, archive_work, navigate, test_status):
    e = ss.engagement
    left, right = st.columns([4, 1])
    with left:
        st.markdown(
            '<div class="engagement-summary"><b>' + html.escape(e["name"]) + '</b><p>'
            + html.escape(e["organization"]) + f' · TCPA</p><p>{e["start"]:%b %d} – {e["end"]:%b %d, %Y}'
            + ' · ' + html.escape(e["reviewer"]) + '</p></div>',
            unsafe_allow_html=True,
        )
    right.button("Edit details", on_click=_edit_engagement, args=(ss,), width="stretch")

    fieldwork_count = sum(1 for k in ss.selected_tests if k != "TCPA-01")
    scope_badge = " ✓" if (ss.get("scope_assessment") or {}).get("approved") else ""
    back, forward = st.columns(2)
    back.button(
        f"Scope & Test Selection{scope_badge}",
        on_click=_change_view,
        args=(ss, "scope"),
        width="stretch",
        type="primary" if ss.planning_view == "scope" else "secondary",
    )
    forward.button(
        f"Audit Plan ({fieldwork_count})",
        on_click=_change_view,
        args=(ss, "plan"),
        width="stretch",
        type="primary" if ss.planning_view == "plan" else "secondary",
    )

    if ss.planning_action != "browse":
        _procedure_form(ss, tests, manual, sources, save_procedure)
        return

    recs = (ss.get("scope_assessment") or {}).get("recommendations") or {}

    if ss.planning_view == "scope":
        _render_scope_section(ss, tests, archive_work)
        st.divider()
        st.subheader("Procedure library, edits & custom tests")
        st.write("Fine-tune individual procedures, edit suggested test steps, or add a custom test to your plan.")
        st.caption(f"{fieldwork_count} subsequent procedures in your plan · Selections save automatically.")
        st.button("＋ Add a custom test", on_click=_editor, args=(ss, "add"), type="primary")
        a, b = st.columns([2, 1])
        search = a.text_input("Find a test", placeholder="Search consent, opt-outs, vendors…", key="catalog_search")
        areas = sorted({test.get("area", "custom") for test in tests.values()})
        area = b.selectbox(
            "Topic",
            ["All topics"] + areas,
            format_func=lambda value: value.replace("_", " ").capitalize(),
        )
        filtered = [
            key for key, test in tests.items()
            if (not search or search.lower() in f"{key} {test['title']} {test['objective']}".lower())
            and (area == "All topics" or test.get("area") == area)
        ]
        st.caption(f"Showing {len(filtered)} of {len(tests)} procedures · Inclusion is an auditor scoping decision, not a compliance conclusion.")
        if not filtered:
            st.info("No matching procedures. Try another topic or search term, or add a custom test.")
        overrides_map = (ss.get("scope_assessment") or {}).get("manual_overrides") or {}
        for key in filtered:
            test = tests[key]
            phase = procedure_phase(key)
            rec = recs.get(key)
            ov = overrides_map.get(key)
            rec_text = f" · TCPA-01: {rec['status']} ({rec['reason']})" if rec else ""
            with st.container(border=True):
                content, actions = st.columns([4, 1.2])
                with content:
                    st.markdown(f'<span class="test-tag">{html.escape(key)} · {html.escape(phase)}</span>', unsafe_allow_html=True)
                    st.markdown(f"**{test['title']}**")
                    st.caption(test["objective"])
                    status = "Edited" if key in ss.test_overrides else "Custom" if key in ss.custom_tests else method_label(test)
                    st.caption(status + rec_text)
                    if ov:
                        st.text_input(
                            "Auditor override reason (optional)",
                            value=ov.get("reason", ""),
                            key=f"override_reason_{key}",
                            placeholder="Document why you overrode the TCPA-01 recommendation",
                            on_change=_set_override_reason,
                            args=(ss, key),
                        )
                with actions:
                    if key == "TCPA-01":
                        st.caption("Performed above")
                    else:
                        st.checkbox("Include", value=key in ss.selected_tests, key=f"include_{key}",
                                    on_change=_toggle_test, args=(ss, key, archive_work))
                    st.button("Edit test", key=f"edit_{key}", on_click=_editor, args=(ss, "edit", key), width="stretch")
                with st.expander("View test design & evidence"):
                    render_test_design(test)
        st.button("Continue to Audit Plan →", on_click=_change_view, args=(ss, "plan"), type="primary")

    if ss.planning_view == "plan":
        st.subheader("Audit Plan")
        fieldwork_keys = [k for k in ss.selected_tests if k != "TCPA-01"]
        a, b, c = st.columns(3)
        a.metric("Tests selected", len(fieldwork_keys))
        b.metric("Awaiting review", sum(test_status(k) == "Awaiting review" for k in fieldwork_keys))
        c.metric("Reviews recorded", sum(k in ss.conclusions for k in fieldwork_keys))
        st.caption("Progress is retained as you work. A review note does not establish that every step has been completed.")
        if not fieldwork_keys:
            st.info("Your plan is empty. Complete TCPA-01 scoping to generate recommendations, or select tests manually.")
        else:
            for phase in PHASE_ORDER:
                phase_keys = [k for k in fieldwork_keys if procedure_phase(k) == phase]
                if phase == "Audit Planning":
                    st.markdown(f"#### {phase}")
                    scope = ss.get("scope_assessment") or {}
                    with st.container(border=True):
                        left, right = st.columns([4, 1.2])
                        left.markdown(f"**TCPA-01 · {tests['TCPA-01']['title']}**")
                        left.caption(tests["TCPA-01"]["objective"])
                        if scope.get("approved"):
                            left.caption(f"Audit Planning · Scope approved ({scope.get('scope_ref', '')})")
                        else:
                            left.caption("Audit Planning · Draft / not yet confirmed")
                        right.button("Open scoping", key="plan_open_tcpa01", width="stretch", on_click=_change_view, args=(ss, "scope"))
                elif phase_keys:
                    st.markdown(f"#### {phase}")
                for key in phase_keys:
                    test = tests[key]
                    rec = recs.get(key)
                    rec_badge = f" · Scope: {rec['status']}" if rec else ""
                    with st.container(border=True):
                        left, right = st.columns([4, 1.2])
                        left.markdown(f"**{key} · {test['title']}**")
                        left.caption(test["objective"])
                        left.caption(f"{method_label(test)}{rec_badge} · Applies to: {test.get('applicability', 'Auditor-defined scope')}")
                        left.caption(f"{test_status(key)} · version {ss.test_versions.get(key, 1)}")
                        right.button("Open test", key=f"open_{key}", width="stretch", on_click=navigate,
                                     args=("Fieldwork", key, "Understand"))
                        right.button("Edit test", key=f"plan_edit_{key}", width="stretch", on_click=_editor,
                                     args=(ss, "edit", key))
                        with st.expander("View test design & evidence"):
                            render_test_design(test)
            st.button("Continue to Fieldwork →", type="primary", on_click=navigate,
                      args=("Fieldwork", fieldwork_keys[0], "Understand"))
    st.caption("The catalog is a proposed starting point. Keep professional judgments and unperformed audit steps in view during Fieldwork.")


def _procedure_form(ss, tests, manual, sources, save_procedure):
    adding = ss.planning_action == "add"
    st.button("← Back to Scope & Test Selection", on_click=_change_view, args=(ss, "scope"))
    st.subheader("Add your own test" if adding else "Edit a suggested test")
    if adding:
        st.caption("Custom tests are auditor-led. You can record evidence, perform the review, and include the workpaper in Reporting.")
        with st.form("add_custom_test"):
            title = st.text_input("New test title", placeholder="For example: Review vendor escalation procedures")
            objective = st.text_area("New test objective")
            applicability = st.text_area("Applies to", placeholder="Which activity, team, or records are in scope?")
            steps = st.text_area("New test steps · one per line", height=150)
            required_data = st.text_area("Required data · one item per line", help="Data sources or fields needed to perform this test, if any.")
            required = st.text_area("Evidence to request · one item per line")
            boundary = st.text_area("Automation boundary", value="Auditor-defined manual procedure. No automated assessment is provided.")
            basis = st.text_input("Source or audit rationale")
            if st.form_submit_button("Add test to audit plan", type="primary"):
                step_list = [s.strip() for s in steps.splitlines() if s.strip()]
                if not title.strip() or not objective.strip() or not step_list:
                    st.error("Enter a title, objective, and at least one test step.")
                else:
                    number = 1
                    while f"AUDIT-{number:03d}" in tests:
                        number += 1
                    key = f"AUDIT-{number:03d}"
                    ss.custom_tests[key] = {
                        "id": key, "title": title.strip(), "objective": objective.strip(),
                        "applicability": applicability.strip() or "Defined by the auditor for this engagement.",
                        "steps": step_list,
                        "required_data": [s.strip() for s in required_data.splitlines() if s.strip()],
                        "evidence_requests": [s.strip() for s in required.splitlines() if s.strip()],
                        "provision": basis.strip() or "Auditor-defined procedure", "source_ids": [], "area": "custom",
                        "automation": "manual", "method": "Manual", "implementation": "procedure_only", "executor": None,
                        "limitation": boundary.strip() or "Auditor-defined manual procedure. No automated assessment is provided.",
                    }
                    ss.test_versions[key] = 1
                    ss.selected_tests.append(key)
                    ss.planning_action = "browse"
                    ss.notice = f"{key} added to your audit plan."
                    rerun()
        return
    key = st.selectbox("Procedure to edit", list(tests), format_func=lambda value: f"{value} · {tests[value]['title']}", key="editor_test")
    test = tests[key]
    with st.expander("View current test design & sources"):
        render_test_design(test)
    if key not in manual:
        st.info("Your edits tailor the audit work program. Existing analytical rules stay fixed; changed criteria require manual review.")
    with st.form(f"edit_procedure_{key}_{ss.test_versions.get(key, 1)}"):
        title = st.text_input("Procedure title", value=test["title"])
        objective = st.text_area("Audit objective", value=test["objective"])
        st.caption(f"Method: {method_label(test)} · The available software check is fixed for this catalog test.")
        applicability = st.text_area("Applies to", value=test.get("applicability", ""))
        steps = st.text_area("Test steps · one per line", value="\n".join(test["steps"]), height=180)
        required_data = st.text_area("Required data · one item per line", value="\n".join(test.get("required_data", [])))
        required = st.text_area("Evidence to request · one item per line", value="\n".join(sources(test)))
        boundary = st.text_area("Automation boundary", value=test["limitation"])
        basis = st.text_input("Regulatory or audit basis", value=test["provision"])
        reason = st.text_input("Reason for the change", placeholder="Explain how you are tailoring the procedure")
        st.caption("A saved change creates a new version. Existing results move to history for a fresh review.")
        if st.form_submit_button("Save procedure changes", type="primary"):
            step_list = [s.strip() for s in steps.splitlines() if s.strip()]
            if not title.strip() or not objective.strip() or not step_list or not reason.strip():
                st.error("Enter a title, objective, at least one step, and a reason for the change.")
            else:
                updated = {
                    **test, "title": title.strip(), "objective": objective.strip(),
                    "applicability": applicability.strip(), "steps": step_list,
                    "required_data": [s.strip() for s in required_data.splitlines() if s.strip()],
                    "evidence_requests": [s.strip() for s in required.splitlines() if s.strip()],
                    "limitation": boundary.strip(), "provision": basis.strip(), "edit_reason": reason.strip(),
                }
                save_procedure(key, updated)
                ss.planning_action = "browse"
                ss.notice = f"{key} updated for this engagement."
                rerun()
