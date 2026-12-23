"""Guided engagement setup, TCPA-01 scoping, and an editable, phased audit plan."""

import html
from copy import deepcopy
from datetime import date

import streamlit as st

from thirdcheck.app.audit_period_view import engagement_period, future_notice
from thirdcheck.app.engagement_ui import persist_engagement, rerun
from thirdcheck.app.scoping import (
    BUSINESS_UNIT_OPTIONS,
    CHANNEL_OPTIONS,
    PURPOSE_OPTIONS,
    TECHNOLOGY_OPTIONS,
    TRI_STATE_OPTIONS,
    default_scope_assessment,
    demo_scope_answers,
    procedure_phase,
    recommend_tests,
    validate_scope_answers,
)
from thirdcheck.app.test_design_view import render_test_design
from thirdcheck.app.workflow_state import ordered_test_ids, utc_now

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
@media(max-width:700px) {.planning-steps{gap:6px;display:grid;grid-template-columns:1fr 1fr}.planning-step{padding:10px}.planning-step small{font-size:.72rem}.planning-banner{padding:18px}}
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


STATUS_LABELS = {"Include": "Included", "Review needed": "Review needed", "Exclude": "Excluded"}


def _set_visible_tests(ss, keys, checked, archive_work):
    changed = [key for key in keys if (key in ss.selected_tests) != checked]
    for key in changed:
        ss[f"include_{key}"] = checked
        _toggle_test(ss, key, archive_work)
    action = "Selected" if checked else "Deselected"
    ss.notice = f"{action} {len(changed)} visible test(s). {len(ss.selected_tests)} in the plan."


def _reset_scope(ss, archive_work):
    _invalidate_scope(ss, archive_work, "Scope questionnaire reset")
    prior = ss.scope_assessment
    ss.scope_assessment = {
        **default_scope_assessment(),
        "version": prior.get("version", 0),
        "plan_created": prior.get("plan_created", False),
        "history": prior.get("history", []),
    }
    # A new form identity also clears edits the browser has not submitted.
    ss.scope_form_version = ss.get("scope_form_version", 0) + 1
    ss.notice = "Scope cleared. Your current plan stays in place until you generate new recommendations."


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
        original = recommend_tests(scope["answers"])[key]
        if checked == (original["status"] != "Exclude"):
            rec = original
            overrides.pop(key, None)
        else:
            action = "Include" if checked else "Exclude"
            overrides[key] = {"action": action, "reason": ""}
            rec["status"] = action
            rec["reason"] = f"Auditor override ({STATUS_LABELS[action].lower()} manually). {original['reason']}"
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
    st.write("Describe the audit, review recommended tests and choose what to include in fieldwork.")
    setup = ss.planning_view == "engagement"
    order = {"engagement": 1, "scope": 2, "tests": 3, "plan": 4}
    current = order.get(ss.planning_view, 1)

    def _cls(idx):
        return "active" if current == idx else "done" if current > idx else ""

    st.markdown(
        f'<div class="planning-steps">'
        f'<div class="planning-step {_cls(1)}"><strong>1 · Engagement Details</strong>'
        '<small>Audit name, business unit, period, reviewer</small></div>'
        f'<div class="planning-step {_cls(2)}"><strong>2 · Determine Audit Scope</strong>'
        '<small>Describe the bank’s activities</small></div>'
        f'<div class="planning-step {_cls(3)}"><strong>3 · Select &amp; Edit Tests</strong><small>Review recommendations and add tests</small></div>'
        f'<div class="planning-step {_cls(4)}"><strong>4 · Audit Plan</strong>'
        '<small>Review your plan and begin fieldwork</small></div></div>',
        unsafe_allow_html=True,
    )
    if setup:
        with st.container(key="next_setup"):
            _setup(ss, archive_work)
        _scroll_hint("setup")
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
            with st.form("setup_period"):
                start = st.date_input("Period from", value=draft["start"], min_value=date(1900, 1, 1), max_value=date(2100, 12, 31))
                end = st.date_input("Period through", value=draft["end"], min_value=date(1900, 1, 1), max_value=date(2100, 12, 31))
                st.caption("The example dates are editable. This is the audit coverage period, not the dates you perform fieldwork.")
                if st.form_submit_button("Continue to audit owner →", type="primary"):
                    if start > end:
                        st.error("The end of the period must be on or after its start.")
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
                if st.form_submit_button("Save engagement & determine scope →", type="primary"):
                    if not reviewer.strip():
                        st.error("Enter the lead auditor or reviewer before continuing.")
                    else:
                        updated = {**draft, "reviewer": reviewer.strip()}
                        if updated != ss.engagement:
                            for key in set(ss.runs) | set(ss.conclusions) | set(ss.manual_evidence):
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
        st.button("Continue to Determine Audit Scope →", on_click=_change_view, args=(ss, "scope"))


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
            **ss.scope_assessment,
            "answers": demo,
            "recommendations": recs,
            "approved": False,
        }
        _select_recommendations(ss, open_tests=False)
        ss.scroll_to_scope_end = True
        ss.notice = "Sample scope loaded. Review the filled-in scope before continuing."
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
        doc = (scope.get("answers") or {}).get("supporting_doc", "").strip()
        doc_part = f" · Supporting doc: {doc}" if doc else ""
        st.success(
            f"Scope confirmed by {scope.get('confirmed_by') or ss.engagement.get('reviewer', 'auditor')}{doc_part}. "
            "Subsequent communication checks can inherit this scope for blank rows while preserving explicit row-level decisions."
        )
    elif scope.get("recommendations"):
        st.info("Use Recommend applicable tests to update your selection after editing the answers.")

    st.button("Clear all scope answers", key="clear_scope", on_click=_reset_scope, args=(ss, archive_work),
              help="Clear answers, notes, recommendations and overrides. Any confirmed scope moves to history. Your test selections stay until you generate new recommendations.")
    with st.form(f"tcpa01_scoping_form_{ss.get('scope_form_version', 0)}"):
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
            _select_recommendations(ss)
            ss.notice = "Recommended audit program generated. Review the suggested tests, then confirm scope."
            rerun()


    with st.container(key="next_scope_end"):
        if scope.get("recommendations"):
            st.caption("Check the scope above before reviewing the recommended procedures.")
            st.button("Review existing recommendations →", on_click=_change_view, args=(ss, "tests"), type="primary")
        st.caption("You can also select procedures manually from Select & Edit Audit Procedures.")
    _scroll_hint("scope_end" if scope.get("recommendations") else "scope",
                 jump=ss.pop("scroll_to_scope_end", False))


def _select_recommendations(ss, *, open_tests=True):
    scope = ss.scope_assessment
    recs = scope["recommendations"]
    for key, override in scope.get("manual_overrides", {}).items():
        if key in recs:
            recs[key]["status"] = override["action"]
            recs[key]["reason"] = "Auditor override: " + (override.get("reason") or "Manual selection")
    custom = [k for k in ss.selected_tests if k in ss.custom_tests]
    ss.selected_tests = [k for k, r in recs.items() if k != "TCPA-01" and r["status"] != "Exclude"] + custom
    if open_tests:
        ss.planning_view = "tests"


def _scroll_hint(step, *, show_intro=False, jump=False):
    """Guide the auditor to the next action on the current screen."""
    label = {
        "tests": "Scroll down to confirm procedures and view your audit plan",
        "plan": "Scroll down to continue to Fieldwork",
        "setup": "Scroll down to continue",
        "scope": "Scroll down to finish audit scope",
        "scope_end": "Scroll down to review recommendations",
        "edit": "Scroll down to save the procedure",
        "overview": "Scroll down to execute the test",
        "execute": "Scroll down to continue testing",
        "review": "Scroll down to record your review",
        "report": "Scroll down to download workpapers",
    }[step]
    state = st.session_state
    # Reloads from inputs and filters keep the current scroll position.
    view = (
        state.get("nav"), step,
        state.get("active_test") if state.get("nav") == "Fieldwork" else None,
        state.get("engagement_step") if step == "setup" else None,
        state.get("planning_action") if step == "edit" else None,
    )
    reset = state.get("_scroll_hint_view") != view
    state["_scroll_hint_view"] = view
    # Only fixed UI copy is passed to this script. No engagement data is interpolated.
    st.html("""
    <style>
    .planning-jump {
        position:fixed; right:1rem; bottom:max(1rem,env(safe-area-inset-bottom));
        z-index:20; display:flex; align-items:center; gap:.65rem; max-width:16rem;
        color:#104f54; background:rgba(240,251,250,.93); backdrop-filter:blur(10px);
        border:1px solid #a6cecb; border-radius:1.4rem; padding:.6rem 1rem;
        font:600 .84rem/1.35 system-ui,sans-serif; text-align:left; cursor:pointer;
        box-shadow:0 3px 14px #1138471a;
    }
    .planning-jump[hidden] {display:none}
    .planning-jump:hover {background:#ddf5f2}
    .planning-jump:focus-visible {outline:3px solid #176d73; outline-offset:3px}
    .planning-jump span {font-size:1.25rem}
    @media (prefers-reduced-motion:no-preference) {
        .planning-jump span {animation:planning-down 1.5s ease-in-out 3}
        @keyframes planning-down {50% {transform:translateY(4px)}}
    }
    @media(max-width:640px) {
        .planning-jump {right:.5rem;bottom:.5rem;max-width:min(15rem,94vw);font-size:.78rem}
    }
    </style>
    <span id="end-STEP" aria-hidden="true" style="display:block;height:1px"></span>
    <button type="button" class="planning-jump" id="jump-STEP" hidden>
        LABEL <span aria-hidden="true">↓</span>
    </button>
    <script>
    (() => {
        const cue = document.getElementById("jump-STEP");
        const end = document.getElementById("end-STEP");
        const main = document.getElementById("stMain") || document.querySelector('[data-testid="stMain"]');
        if (!cue || !end) return;
        cue.disposeScrollHint?.();

        let target = null;
        let frame = null;
        const observer = new IntersectionObserver(entries => {
            const entry = entries.find(entry => entry.target === target);
            if (entry) {
                cue.hidden = entry.isIntersecting ||
                    entry.boundingClientRect.top < (entry.rootBounds?.top ?? 0);
            }
        }, {root:main});
        const refresh = () => {
            frame = null;
            if (!cue.isConnected) {
                dispose();
                return;
            }
            const actions = [...document.querySelectorAll(".st-key-next_STEP button[kind]")]
                .filter(button => ["primary", "primaryFormSubmit", "primaryDownload"]
                    .includes(button.getAttribute("kind")) &&
                    button.getClientRects().length && !button.closest("details:not([open])"));
            const next = actions.at(-1) || end;
            if (target !== next) {
                observer.disconnect();
                target = next;
                observer.observe(target);
            }
        };
        const changes = new MutationObserver(() => {
            if (frame === null) frame = requestAnimationFrame(refresh);
        });
        const initialScroll = requestAnimationFrame(() => {
            if (!cue.isConnected) return;
            if (SHOW_INTRO) {
                const intro = document.getElementById("plan-review");
                intro?.focus({preventScroll:true});
                intro?.scrollIntoView({block:"center", behavior:"instant"});
            } else if (AUTO_JUMP) {
                if (!target.disabled) target.focus({preventScroll:true});
                target.scrollIntoView({block:"end", behavior:"instant"});
            } else if (RESET_SCROLL) {
                main?.scrollTo({top:0, behavior:"instant"});
                window.scrollTo({top:0, behavior:"instant"});
            }
        });
        const dispose = () => {
            observer.disconnect();
            changes.disconnect();
            if (frame !== null) cancelAnimationFrame(frame);
            cancelAnimationFrame(initialScroll);
        };
        cue.disposeScrollHint = dispose;
        changes.observe(main || document.body, {
            subtree:true, childList:true, attributes:true, attributeFilter:["open"]
        });
        refresh();
        cue.onclick = () => {
            if (!target || !target.isConnected) return;
            const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
            if (!target.disabled) target.focus({preventScroll:true});
            target.scrollIntoView({block:"center", behavior:reduced ? "instant" : "smooth"});
        };
    })();
    </script>
    """.replace("STEP", step).replace("LABEL", label).replace("SHOW_INTRO", "true" if show_intro else "false")
       .replace("AUTO_JUMP", "true" if jump else "false")
       .replace("RESET_SCROLL", "true" if reset else "false"),
            unsafe_allow_javascript=True)


def _confirm_program(ss):
    scope = ss.scope_assessment
    recs = scope["recommendations"]
    chosen = ordered_test_ids(key for key in ss.selected_tests if key != "TCPA-01")
    count = len(chosen)
    review = sum(recs.get(key, {}).get("status") == "Review needed" for key in chosen)
    updating = bool(scope.get("version") or scope.get("plan_created"))
    with st.container(border=True):
        st.subheader("Your audit plan")
        st.markdown(f"**{count} {'test' if count == 1 else 'tests'} selected** · {review} requiring scope review"
                    if recs else f"**{count} {'test' if count == 1 else 'tests'} selected** · Manual selection")
        if not count:
            st.info("Select at least one test to create your audit plan.")
        if persist_engagement() and not ss.get("save_error"):
            st.caption("✓ Changes saved automatically")
        back, confirm = st.columns(2)
        back.button("← Back to Audit Scope", on_click=_change_view, args=(ss, "scope"), width="stretch")
        clicked = confirm.button("Update Audit Plan →" if updating else "Confirm & Create Audit Plan →",
                                 type="primary", width="stretch", disabled=not count,
                                 key="tcpa01_confirm_btn")
    if not clicked:
        return
    if recs and not scope.get("approved"):
        missing = validate_scope_answers(scope["answers"])
        if missing:
            st.error("Complete the required scope fields first: " + ", ".join(missing))
            return
        merged_recs = deepcopy(recs)
        prev_version = int(scope.get("version") or 0)
        new_version = prev_version + 1
        scope_ref = f"scope://tcpa-01/v{new_version}"
        confirmed_at = utc_now()
        confirmed_by = ss.engagement.get("reviewer") or "Audit Planning"
        history = list(scope.get("history") or [])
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
                f"Confirmed TCPA-01 scope (version {new_version}) in Audit Planning. "
                f"Included: {inc_total}, Review needed: {rev_total}, Excluded: {exc_total}."
                + (f" Supporting documentation: {doc}." if doc else "")
            ),
            "at": confirmed_at,
            "evidence": doc or scope_ref,
            "procedure_notes": (scope.get("answers") or {}).get("exclusions_notes", ""),
            "sample": False,
        }
    if ss.active_test not in chosen:
        ss.active_test = chosen[0]
    ss.scope_assessment["plan_created"] = True
    ss.notice = "Audit plan updated." if updating else "Audit plan created."
    ss.planning_view = "plan"
    ss.show_plan_intro = True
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

    future_notice(e)
    fieldwork_count = sum(1 for k in ss.selected_tests if k != "TCPA-01")
    scope_badge = " ✓" if (ss.get("scope_assessment") or {}).get("approved") else ""
    back, select, forward = st.columns(3)
    select.button("Select & Edit Tests", on_click=_change_view, args=(ss, "tests"), width="stretch", type="primary" if ss.planning_view == "tests" else "secondary")
    back.button(
        f"Determine Audit Scope{scope_badge}",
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
        with st.container(key="next_edit"):
            _procedure_form(ss, tests, manual, sources, save_procedure)
        _scroll_hint("edit")
        return

    recs = (ss.get("scope_assessment") or {}).get("recommendations") or {}

    if ss.planning_view == "scope":
        with st.container(key="next_scope"):
            _render_scope_section(ss, tests, archive_work)
        return
    if ss.planning_view in ("tests", "plan"):
        by_gap = {}
        for key in ss.selected_tests:
            for gap in engagement_period(tests[key], e)["unverified_periods"]:
                by_gap.setdefault(gap, []).append(key)
        for gap, keys in by_gap.items():
            st.caption(f"🟠 Verify historical requirements · {gap} · " + ", ".join(keys))
    if ss.planning_view == "tests":
        st.subheader("Select & Edit Tests")
        status_filter = "All"
        if recs:
            st.caption("Tests marked Review needed start selected. Resolve uncertain scope before relying on results. Changing an approved selection requires a new confirmation.")
            cols = st.columns(3)
            for col, status in zip(cols, ("Include", "Review needed", "Exclude")):
                col.metric(STATUS_LABELS[status], sum(r["status"] == status for k, r in recs.items() if k != "TCPA-01"))
        else:
            st.info("Choose tests manually or use Determine Audit Scope for recommendations.")
        st.write("Include the procedures you want to perform in Fieldwork.")
        st.button("＋ Add a custom test", on_click=_editor, args=(ss, "add"), type="primary")
        if recs:
            a, b, c = st.columns([2, 1, 1])
            status_filter = c.selectbox("Show recommendations", ["All", *STATUS_LABELS],
                                        format_func=lambda value: STATUS_LABELS.get(value, "All tests"),
                                        key="scope_status_filter")
        else:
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
            if key != "TCPA-01" and (status_filter == "All" or recs.get(key, {}).get("status") == status_filter)
            and (not search or search.lower() in f"{key} {test['title']} {test['objective']}".lower())
            and (area == "All topics" or test.get("area") == area)
        ]
        filtered = ordered_test_ids(filtered)
        st.caption(f"Showing {len(filtered)} of {len(tests) - 1} fieldwork tests · Inclusion is an auditor scoping decision, not a compliance conclusion.")
        if not filtered:
            st.info("No matching procedures. Try another topic or search term, or add a custom test.")
        if filtered:
            count = sum(key in ss.selected_tests for key in filtered)
            summary, select_all, clear_all = st.columns([2, 1, 1])
            summary.markdown(f"**{count} of {len(filtered)} shown tests selected**")
            summary.caption("These buttons affect only the tests shown by your filters.")
            for col, label, checked in ((select_all, "Select all", True), (clear_all, "Deselect all", False)):
                col.button(label, key=f"bulk_{checked}", width="stretch",
                           disabled=count == (len(filtered) if checked else 0),
                           on_click=_set_visible_tests, args=(ss, tuple(filtered), checked, archive_work))
        overrides_map = (ss.get("scope_assessment") or {}).get("manual_overrides") or {}
        for key in filtered:
            test = tests[key]
            phase = procedure_phase(key)
            rec = recs.get(key)
            ov = overrides_map.get(key)
            rec_text = f" · TCPA-01: {STATUS_LABELS[rec['status']]} ({rec['reason']})" if rec else ""
            with st.container(border=True):
                content, actions = st.columns([4, 1.2])
                with content:
                    st.markdown(f'<span class="test-tag">{html.escape(key)} · {html.escape(phase)}</span>', unsafe_allow_html=True)
                    st.markdown(f"**{test['title']}**")
                    st.caption(test["objective"])
                    status = "Edited" if key in ss.test_overrides else "Custom" if key in ss.custom_tests else ""
                    if status or rec:
                        st.caption((status + rec_text).removeprefix(" · "))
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
                    if f"include_{key}" not in ss:
                        ss[f"include_{key}"] = key in ss.selected_tests
                    st.checkbox("Include", key=f"include_{key}",
                                on_change=_toggle_test, args=(ss, key, archive_work))
                    st.button("Edit test", key=f"edit_{key}", on_click=_editor, args=(ss, "edit", key), width="stretch")
                with st.expander("View test design & evidence"):
                    render_test_design(test)
        with st.container(key="next_tests"):
            _confirm_program(ss)
        if fieldwork_count:
            _scroll_hint("tests")

    if ss.planning_view == "plan":
        st.subheader("Audit Plan")
        fieldwork_keys = ordered_test_ids(k for k in ss.selected_tests if k != "TCPA-01")
        if recs and not ss.scope_assessment.get("approved"):
            st.warning("Draft plan · Scope has not been confirmed. Return to Select & Edit Tests to confirm it.")
        elif fieldwork_keys:
            st.markdown(
                '<div class="evidence-intro" id="plan-review" tabindex="-1"><strong>Review your selected tests</strong>'
                '<span>These are the tests you chose in Select &amp; Edit Tests. Check each test and its '
                'planned method below. When everything looks right, choose <b>Continue to Fieldwork</b> '
                'at the bottom of the plan.</span></div>', unsafe_allow_html=True,
            )
        a, b, c = st.columns(3)
        a.metric("Tests selected", len(fieldwork_keys))
        b.metric("Awaiting review", sum(test_status(k) == "Awaiting review" for k in fieldwork_keys))
        c.metric("Reviews recorded", sum(k in ss.conclusions for k in fieldwork_keys))
        st.caption("Progress is retained as you work. A review note does not establish that every step has been completed.")
        if not fieldwork_keys:
            st.info("Your plan is empty. Complete TCPA-01 scoping to generate recommendations, or select tests manually.")
        else:
            st.markdown("#### Scope assessment")
            scope = ss.get("scope_assessment") or {}
            with st.container(border=True):
                left, right = st.columns([4, 1.2])
                left.markdown(f"**TCPA-01 · {tests['TCPA-01']['title']}**")
                left.caption(tests["TCPA-01"]["objective"])
                if scope.get("approved"):
                    left.caption("Audit Planning · Scope approved")
                else:
                    left.caption("Audit Planning · Draft / not yet confirmed")
                right.button("Open scoping", key="plan_open_tcpa01", width="stretch", on_click=_change_view, args=(ss, "scope"))
            st.markdown("#### Selected procedures")
            for key in fieldwork_keys:
                test = tests[key]
                rec = recs.get(key)
                rec_badge = f" · Scope: {STATUS_LABELS[rec['status']]}" if rec else ""
                with st.container(border=True):
                    left, right = st.columns([4, 1.2])
                    left.markdown(f"**{key} · {test['title']}**")
                    left.caption(test["objective"])
                    left.caption(f"Applies to: {test.get('applicability', 'Auditor-defined scope')}{rec_badge}")
                    left.caption(f"{test_status(key)} · version {ss.test_versions.get(key, 1)}")
                    right.button("Open test", key=f"open_{key}", width="stretch", on_click=navigate,
                                 args=("Fieldwork", key, "Understand"))
                    right.button("Edit test", key=f"plan_edit_{key}", width="stretch", on_click=_editor,
                                 args=(ss, "edit", key))
                    with st.expander("View test design & evidence"):
                        render_test_design(test)
            with st.container(key="next_plan"):
                st.button("Continue to Fieldwork →", type="primary", on_click=navigate,
                          args=("Fieldwork", fieldwork_keys[0], "Understand"))
            if not recs or ss.scope_assessment.get("approved"):
                _scroll_hint("plan", show_intro=ss.pop("show_plan_intro", False))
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
    key = st.selectbox("Procedure to edit", ordered_test_ids(tests), format_func=lambda value: f"{value} · {tests[value]['title']}", key="editor_test")
    test = tests[key]
    with st.expander("View current test design & sources"):
        render_test_design(test)
    if key not in manual:
        st.info("Your edits tailor the audit work program. Existing analytical rules stay fixed; changed criteria require manual review.")
    with st.form(f"edit_procedure_{key}_{ss.test_versions.get(key, 1)}"):
        title = st.text_input("Procedure title", value=test["title"])
        objective = st.text_area("Audit objective", value=test["objective"])
        st.caption("Editing the procedure does not change automated rules.")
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
