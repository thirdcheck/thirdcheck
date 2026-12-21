"""Shared evidence instructions and file review for analytical procedures."""
import html

import streamlit as st

from procedure_runner import sample_csv_downloads
from workflow_state import evidence_roles


def evidence_guide(test_id, spec):
    downloads = sample_csv_downloads(test_id)
    if downloads:
        with st.expander("Practice with fictional data · Download CSV files"):
            st.caption("Download the example files, then upload them below using the same steps as a real audit.")
            for col, (label, name, data) in zip(st.columns(len(downloads)), downloads):
                col.download_button(label, data, name, "text/csv", width="stretch", key=f"practice_{test_id}_{name}")
    roles = evidence_roles(spec)
    st.markdown("#### Files this test needs")
    for i, role in enumerate(roles):
        label = role["table"].replace("_", " ").capitalize()
        detail = "Records to test" if not i else "Supporting records for comparison"
        required = "Optional" if test_id == "TCPA-03" and i == 1 else "Required"
        fields = [name for _, name, needed in role["fields"] if needed]
        examples = ", ".join(fields[:3])
        st.markdown(f'<div class="evidence-card"><strong>{html.escape(label)} · {required}</strong>'
                    f'<small>{detail} · {html.escape(examples or "Review the sample file for the expected fields")}</small></div>',
                    unsafe_allow_html=True)
    if len(roles) > 1:
        st.caption("Upload each file in its named space. Check the row count and preview for each file before continuing.")
    else:
        st.caption("Only one file is needed. Check the row count and preview after upload.")


def review_columns(headers, fields, name, count, prefix):
    st.markdown(f"**Review your data · {name}**")
    missing = [label for key, label, required in fields if required and key not in headers]
    st.caption(f"{count:,} records · Check the sample below for correct dates, identifiers and values.")
    if missing:
        st.warning("Choose the columns that contain " + ", ".join(missing))
    else:
        st.success("All required column names matched. Check that the values look right.")
    mapping = {}
    with st.expander("Choose or correct the columns used for this file", expanded=bool(missing)):
        st.caption("For each item the test needs, select its column in your file. For example, Contact time might be called Call Date.")
        cols = st.columns(2)
        for index, (key, label, required) in enumerate(fields):
            options = ["— Select column —" if required else "— Not used —", *headers]
            choice = cols[index % 2].selectbox(label, options, index=options.index(key) if key in headers else 0,
                                               key=f"{prefix}_{key}")
            mapping[key] = "" if choice == options[0] else choice
    return mapping
