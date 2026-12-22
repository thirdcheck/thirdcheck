"""One auditor-facing presentation of the approved test design."""

import streamlit as st

from regaudit.planning import citations, potential_sources


def method_label(test):
    """Use the reviewed catalog label, with a fallback for custom tests."""
    return test.get("method") or {
        "manual": "Manual",
        "deterministic": "Analytics",
        "hybrid": "Analytics",
    }.get(test.get("automation"), "Manual")


def evidence_sources(test):
    return test.get("evidence_requests") if "evidence_requests" in test else potential_sources(test)


def render_test_design(test):
    """Show the same scope, procedure, evidence, and authority throughout the app."""
    st.markdown("**Objective**")
    st.write(test["objective"])
    method, scope = st.columns([1, 2])
    with method:
        st.markdown("**Catalog method**")
        st.write(method_label(test))
    with scope:
        st.markdown("**Applies to**")
        st.write(test.get("applicability", "Defined by the auditor for this engagement."))
    st.markdown("**Audit test steps**")
    for index, step in enumerate(test["steps"], 1):
        st.write(f"{index}. {step}")
    if method_label(test) == "AI-assisted analytics":
        st.caption("Model-suggested labels need auditor approval before an analytical rule uses them.")
    st.markdown("**Automation boundary**")
    st.write(test["limitation"])
    st.markdown("**Data listed in the catalog**")
    required_data = test.get("required_data", [])
    if required_data:
        for item in required_data:
            st.write("• " + item.replace("_", " ").capitalize())
    else:
        st.write("No structured data fields specified for this test.")
    evidence, mapping = st.columns([1.2, 1])
    with evidence:
        st.markdown("**Evidence to request**")
        for item in evidence_sources(test):
            st.write("• " + item)
    with mapping:
        st.markdown("**Source mapping**")
        st.write(test.get("provision", "Auditor-defined basis"))
        for label, url in citations(test):
            st.markdown(f"[{label}]({url})")
