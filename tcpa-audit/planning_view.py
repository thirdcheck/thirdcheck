"""Guided engagement setup and an editable, engagement-specific test program."""

import html
from copy import deepcopy
from datetime import date

import streamlit as st
from engagement_ui import rerun
from test_design_view import method_label, render_test_design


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
    values = {"planning_view": "engagement", "engagement_step": 1,
              "engagement_saved": False, "engagement_draft": deepcopy(ss.engagement),
              "planning_action": "browse"}
    for key, value in values.items():
        if key not in ss:
            ss[key] = value


def _change_view(ss, view):
    ss.planning_view = view
    ss.planning_action = "browse"


def _edit_engagement(ss):
    ss.engagement_draft = deepcopy(ss.engagement)
    ss.engagement_step = 1
    _change_view(ss, "engagement")


def _editor(ss, action, key=None):
    ss.planning_view = "tests"
    ss.planning_action = action
    if key:
        ss.editor_test = key


def _toggle_test(ss, key):
    selected = list(ss.selected_tests)
    if ss[f"include_{key}"] and key not in selected:
        selected.append(key)
    elif not ss[f"include_{key}"] and key in selected:
        selected.remove(key)
    ss.selected_tests = selected


def _step(ss, value):
    ss.engagement_step = value


def render_planning(ss, tests, pack, manual, sources, save_procedure, archive_work,
                    navigate, test_status):
    _defaults(ss)
    st.markdown(STYLE, unsafe_allow_html=True)
    st.markdown('<div class="eyebrow">AUDIT PLANNING</div>', unsafe_allow_html=True)
    st.title("Build your audit plan.")
    st.write("Set the engagement context, then select and edit the tests you want to perform.")
    setup = ss.planning_view == "engagement"
    step1 = "active" if setup else "done"
    step2 = "active" if ss.planning_view == "tests" else "done" if ss.planning_view == "plan" else ""
    step3 = "active" if ss.planning_view == "plan" else ""
    st.markdown(
        f'<div class="planning-steps"><div class="planning-step {step1}"><strong>1 · Engagement Details</strong>'
        '<small>Regulation, scope, period, and owner</small></div>'
        f'<div class="planning-step {step2}"><strong>2 · Select &amp; Edit Tests</strong>'
        '<small>Choose, edit, and add tests</small></div>'
        f'<div class="planning-step {step3}"><strong>3 · Audit Plan</strong>'
        '<small>Your selected work and progress</small></div></div>', unsafe_allow_html=True)
    if setup:
        _setup(ss, archive_work)
    else:
        _test_program(ss, tests, manual, sources, save_procedure, navigate, test_status)


def _setup(ss, archive_work):
    st.markdown('<div class="regulation-card"><b>✓ TCPA · Regulation selected</b>'
                '<span>Telephone Consumer Protection Act · US federal · The available regulation for this prototype.</span></div>',
                unsafe_allow_html=True)
    step = ss.engagement_step
    labels = [("Name the audit", "Organization and focus"),
              ("Set the period", "Dates covered by your review"),
              ("Assign the owner", "Review and continue")]
    with st.container(border=True):
        st.caption(f"ENGAGEMENT SETUP · STEP {step} OF 3")
        st.progress((step - 1) / 3)
        st.subheader(labels[step - 1][0])
        st.caption(labels[step - 1][1])
        draft = ss.engagement_draft
        if step == 1:
            with st.form("setup_identity"):
                name = st.text_input("Audit name", value=draft.get("name", ""),
                                     placeholder="For example: Retail Banking TCPA Review")
                org = st.text_input("Organization / business unit", value=draft.get("organization", ""),
                                    placeholder="For example: Example Bank · Consumer Banking")
                focus = st.text_area("Audit focus (optional)", value=draft.get("focus", ""),
                                    placeholder="Briefly describe the activities or controls this engagement will cover.", height=90)
                if st.form_submit_button("Continue to audit period →", type="primary"):
                    if not name.strip() or not org.strip():
                        st.error("Enter an audit name and the organization or business unit.")
                    else:
                        ss.engagement_draft.update(name=name.strip(), organization=org.strip(), focus=focus.strip())
                        ss.engagement_step = 2
                        rerun()
        elif step == 2:
            st.markdown('<div class="setup-note">Choose the dates of the activity you will audit. The current source pack covers '
                        '<b>January 6–November 24, 2026</b>. Later activity needs a reviewed pack update.</div>', unsafe_allow_html=True)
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
                reviewer = st.text_input("Lead auditor / reviewer", value=draft.get("reviewer", ""),
                                         placeholder="Name of the person responsible for this engagement")
                st.markdown("**Review your engagement**")
                st.write(f"**{draft['name']}**")
                st.write(draft["organization"])
                st.write(f"TCPA · {draft['start']:%b %d, %Y} – {draft['end']:%b %d, %Y}")
                if draft.get("focus"):
                    st.caption(draft["focus"])
                if ss.engagement_saved:
                    st.caption("Changed engagement details move existing test work to history for a fresh review; evidence files are retained.")
                if st.form_submit_button("Save engagement & select tests →", type="primary"):
                    if not reviewer.strip():
                        st.error("Enter the lead auditor or reviewer before continuing.")
                    else:
                        updated = {**draft, "reviewer": reviewer.strip()}
                        if updated != ss.engagement:
                            for key in set(ss.runs) | set(ss.conclusions):
                                archive_work(key, reason="Engagement details changed")
                            ss.engagement = deepcopy(updated)
                        ss.engagement_draft = deepcopy(updated)
                        ss.engagement_saved = True
                        ss.planning_view = "tests"
                        ss.notice = "Engagement saved. Select and edit the tests for your audit."
                        rerun()
            st.button("← Back to audit period", on_click=_step, args=(ss, 2))
    if ss.engagement_saved:
        st.button("Continue to test selection →", on_click=_change_view, args=(ss, "tests"))


def _test_program(ss, tests, manual, sources, save_procedure, navigate, test_status):
    e = ss.engagement
    left, right = st.columns([4, 1])
    with left:
        st.markdown('<div class="engagement-summary"><b>' + html.escape(e["name"]) + '</b><p>'
                    + html.escape(e["organization"]) + f' · TCPA</p><p>{e["start"]:%b %d} – {e["end"]:%b %d, %Y}'
                    + ' · ' + html.escape(e["reviewer"]) + '</p></div>', unsafe_allow_html=True)
    right.button("Edit details", on_click=_edit_engagement, args=(ss,), width="stretch")
    back, forward = st.columns(2)
    back.button("Select & Edit Tests", on_click=_change_view, args=(ss, "tests"), width="stretch",
                type="primary" if ss.planning_view == "tests" else "secondary")
    forward.button(f"Audit Plan ({len(ss.selected_tests)})", on_click=_change_view, args=(ss, "plan"), width="stretch",
                   type="primary" if ss.planning_view == "plan" else "secondary")
    if ss.planning_action != "browse":
        _procedure_form(ss, tests, manual, sources, save_procedure)
        return
    if ss.planning_view == "tests":
        st.subheader("Select & Edit Tests")
        st.write("Browse the TCPA library, edit a suggested test, or add a custom test.")
        st.caption(f"{len(ss.selected_tests)} tests in your plan · Selections save automatically.")
        st.button("＋ Add a custom test", on_click=_editor, args=(ss, "add"), type="primary")
        a, b = st.columns([2, 1])
        search = a.text_input("Find a test", placeholder="Search consent, opt-outs, vendors…", key="catalog_search")
        areas = sorted({test.get("area", "custom") for test in tests.values()})
        area = b.selectbox("Topic", ["All topics"] + areas,
                           format_func=lambda value: value.replace("_", " ").capitalize())
        filtered = [key for key, test in tests.items()
                    if (not search or search.lower() in f"{key} {test['title']} {test['objective']}".lower())
                    and (area == "All topics" or test.get("area") == area)]
        st.caption(f"Showing {len(filtered)} of {len(tests)} procedures · Inclusion is an auditor scoping decision, not a compliance conclusion.")
        if not filtered:
            st.info("No matching procedures. Try another topic or search term, or add a custom test.")
        for key in filtered:
            test = tests[key]
            with st.container(border=True):
                content, actions = st.columns([4, 1.2])
                with content:
                    st.markdown(f'<span class="test-tag">{html.escape(key)}</span>', unsafe_allow_html=True)
                    st.markdown(f"**{test['title']}**")
                    st.caption(test["objective"])
                    status = "Edited" if key in ss.test_overrides else "Custom" if key in ss.custom_tests else method_label(test)
                    st.caption(status)
                with actions:
                    st.checkbox("Include", value=key in ss.selected_tests, key=f"include_{key}",
                                on_change=_toggle_test, args=(ss, key))
                    st.button("Edit test", key=f"edit_{key}", on_click=_editor, args=(ss, "edit", key), width="stretch")
                with st.expander("View test design & evidence"):
                    render_test_design(test)
    if ss.planning_view == "plan":
        st.subheader("Audit Plan")
        a, b, c = st.columns(3)
        a.metric("Tests selected", len(ss.selected_tests))
        b.metric("Awaiting review", sum(test_status(k) == "Awaiting review" for k in ss.selected_tests))
        c.metric("Reviews recorded", sum(k in ss.conclusions for k in ss.selected_tests))
        st.caption("Progress is retained as you work. A review note does not establish that every step has been completed.")
        if not ss.selected_tests:
            st.info("Your plan is empty. Include a suggested test or add a custom one to begin.")
        for key in ss.selected_tests:
            test = tests[key]
            with st.container(border=True):
                left, right = st.columns([4, 1.2])
                left.markdown(f"**{key} · {test['title']}**")
                left.caption(test["objective"])
                left.caption(f"{method_label(test)} · Applies to: {test.get('applicability', 'Auditor-defined scope')}")
                left.caption(f"{test_status(key)} · version {ss.test_versions.get(key, 1)}")
                right.button("Open test", key=f"open_{key}", width="stretch", on_click=navigate,
                             args=("Fieldwork", key, "Understand"))
                right.button("Edit test", key=f"plan_edit_{key}", width="stretch", on_click=_editor,
                             args=(ss, "edit", key))
                with st.expander("View test design & evidence"):
                    render_test_design(test)
        if ss.selected_tests:
            st.button("Continue to Fieldwork →", type="primary", on_click=navigate,
                      args=("Fieldwork", ss.selected_tests[0], "Understand"))
    if ss.planning_view == "tests":
        st.button("Continue to Audit Plan →", on_click=_change_view, args=(ss, "plan"), type="primary")
    st.caption("The catalog is a proposed starting point. Keep professional judgments and unperformed audit steps in view during Fieldwork.")


def _procedure_form(ss, tests, manual, sources, save_procedure):
    adding = ss.planning_action == "add"
    st.button("← Back to test selection", on_click=_change_view, args=(ss, "tests"))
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
                    ss.custom_tests[key] = {"id": key, "title": title.strip(), "objective": objective.strip(),
                        "applicability": applicability.strip() or "Defined by the auditor for this engagement.",
                        "steps": step_list,
                        "required_data": [s.strip() for s in required_data.splitlines() if s.strip()],
                        "evidence_requests": [s.strip() for s in required.splitlines() if s.strip()],
                        "provision": basis.strip() or "Auditor-defined procedure", "source_ids": [], "area": "custom",
                        "automation": "manual", "method": "Manual", "implementation": "procedure_only", "executor": None,
                        "limitation": boundary.strip() or "Auditor-defined manual procedure. No automated assessment is provided."}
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
        required = st.text_area("Evidence to request · one per line", value="\n".join(sources(test)))
        boundary = st.text_area("Automation boundary", value=test["limitation"])
        basis = st.text_input("Regulatory or audit basis", value=test["provision"])
        reason = st.text_input("Reason for the change", placeholder="Explain how you are tailoring the procedure")
        st.caption("A saved change creates a new version. Existing results move to history for a fresh review.")
        if st.form_submit_button("Save procedure changes", type="primary"):
            step_list = [s.strip() for s in steps.splitlines() if s.strip()]
            if not title.strip() or not objective.strip() or not step_list or not reason.strip():
                st.error("Enter a title, objective, at least one step, and a reason for the change.")
            else:
                updated = {**test, "title": title.strip(), "objective": objective.strip(),
                           "applicability": applicability.strip(), "steps": step_list,
                           "required_data": [s.strip() for s in required_data.splitlines() if s.strip()],
                           "evidence_requests": [s.strip() for s in required.splitlines() if s.strip()],
                           "limitation": boundary.strip(), "provision": basis.strip(), "edit_reason": reason.strip()}
                save_procedure(key, updated)
                ss.planning_action = "browse"
                ss.notice = f"{key} updated for this engagement."
                rerun()
