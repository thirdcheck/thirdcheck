"""Engagement-specific choices. Catalog capabilities never change."""
from copy import deepcopy
import streamlit as st
from procedure_runner import PROCEDURE_SPECS
from workflow_state import utc_now

CONTROL = "Control testing"
DATA = "Analytics"
BOTH = "Both"


def available(key):
    spec = PROCEDURE_SPECS.get(key, {})
    return bool(spec.get("primary_fields") and spec.get("runner") != "manual")


def chosen(ss, key):
    if not available(key):
        return CONTROL
    return ss.get("testing_methods", {}).get(key, DATA)


def coverage(ss, key):
    method = chosen(ss, key)
    if key == "TCPA-01":
        return {"method": "Scope assessment", "analytics": "No automated check available",
                "control": "Scope confirmed" if ss.scope_assessment.get("approved") else "Scope pending"}
    run = ss.runs.get(key)
    return {
        "method": method,
        "analytics": ("No automated check available" if not available(key) else
                      "Analytics not performed" if method == CONTROL else
                      "Pending" if not run else "Practice run" if run.get("sample") else "Run recorded"),
        "control": ("Not selected" if method == DATA else
                    "Evidence recorded" if ss.manual_evidence.get(key) else "Pending"),
        "skip_reason": ss.skip_reasons.get(key, ""),
        "control_evidence": ss.manual_evidence.get(key, ""),
    }


def change_method(ss, key, new):
    old = chosen(ss, key)
    if new == old:
        return
    if not available(key) or new not in (CONTROL, DATA, BOTH):
        raise ValueError("Unsupported testing method")
    now = utc_now()
    reason = f"Testing method changed from {old} to {new}"
    ss.procedure_history.append({"test_id": key, "at": now, "reason": reason})
    if key in ss.conclusions or key in ss.runs or key in ss.manual_evidence:
        ss.archived_work.append({"test_id": key, "archived_at": now, "reason": reason,
                                 "coverage": coverage(ss, key), "run": deepcopy(ss.runs.get(key)),
                                 "reviews": deepcopy(ss.result_reviews.get(key, {})),
                                 "conclusion": ss.conclusions.pop(key, None)})
    if new == CONTROL:
        ss.runs.pop(key, None)
        ss.result_reviews.pop(key, None)
    if new == DATA:
        ss.manual_evidence.pop(key, None)
    ss.skip_reasons.pop(key, None)
    ss.prepared.pop(key, None)
    ss.testing_methods[key] = new


def method_picker(ss, key, place):
    if not available(key):
        st.caption("Control testing only · No automated check available for this procedure.")
        return
    current = chosen(ss, key)
    options = [CONTROL, DATA, BOTH]
    widget = f"method_{place}_{key}"
    has_work = any(key in collection for collection in (ss.conclusions, ss.runs, ss.manual_evidence))
    def apply():
        change_method(ss, key, ss[widget])
    st.selectbox("Testing method", options, index=options.index(current), key=widget,
                 on_change=None if has_work else apply,
                 help="Control testing records evidence you reviewed. Analytics runs the data check. Both requires both steps.")
    if has_work and ss[widget] != current:
        st.warning(f"{current} is still active. Changing methods archives the prior review and removes excluded work from current results. Work still in scope is retained.")
        st.button("Apply method change", key=f"apply_{place}_{key}", on_click=apply)
    elif current == CONTROL:
        st.caption("Review evidence manually. Analytics will be marked as not performed.")
    elif current == BOTH:
        st.caption("Record control evidence and run the data check before concluding.")
    else:
        st.caption("Run the data check and review the results.")
