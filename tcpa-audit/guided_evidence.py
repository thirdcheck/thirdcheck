"""Shared evidence instructions and file review for analytical procedures."""
import html

import streamlit as st

from procedure_runner import sample_csv_downloads
from snowflake_source import ICON
from workflow_state import evidence_roles


def historical_hours_sample():
    """Reuse the practice file schema and distribute synthetic calls across 2025."""
    import csv
    import io
    from datetime import date, timedelta
    from pathlib import Path
    path = Path(__file__).parent / "examples" / "tcpa-13-communications.csv"
    out = io.StringIO()
    with path.open(newline="") as handle:
        rows = csv.DictReader(handle)
        writer = csv.DictWriter(out, fieldnames=rows.fieldnames)
        writer.writeheader()
        for i, row in enumerate(rows):
            if row["occurred_at"].startswith("2026-"):
                day = date(2025, 1, 1) + timedelta(days=i % 365)
                row["occurred_at"] = day.isoformat() + row["occurred_at"][10:]
            writer.writerow(row)
    return out.getvalue().encode()


def evidence_guide(test_id, spec):
    downloads = sample_csv_downloads(test_id)
    period = st.session_state.get("engagement", {})
    if test_id == "TCPA-13" and period.get("start") and period["start"].year == 2025:
        downloads = [("Download 2025 communication records", "tcpa-13-2025-practice.csv", historical_hours_sample())]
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
        required = "Optional" if role.get("optional") or (test_id == "TCPA-03" and i == 1) else "Required"
        fields = [name for _, name, needed in role["fields"] if needed]
        examples = ", ".join(fields[:3])
        st.markdown(f'<div class="evidence-card"><strong>{html.escape(label)} · {required}</strong>'
                    f'<small>{detail} · {html.escape(examples or "Review the sample file for the expected fields")}</small></div>',
                    unsafe_allow_html=True)
    if len(roles) > 1:
        st.caption("Upload each file in its named space. Check the row count and preview for each file before continuing.")
    else:
        st.caption("Only one file is needed. Check the row count and preview after upload.")


def show_snowflake_source(name, count=None):
    """Give the qualified table name its own line and room to wrap."""
    with st.container(border=True):
        st.markdown(f"{ICON} **Table obtained from Snowflake**")
        st.markdown(
            f'<div style="font-family:monospace;font-weight:650;overflow-wrap:anywhere">'
            f'{html.escape(name)}</div>',
            unsafe_allow_html=True,
        )
        if count is not None:
            st.caption(f"{count:,} records imported")


def review_columns(headers, fields, name, count, prefix, *, from_snowflake=False):
    if from_snowflake:
        show_snowflake_source(name, count)
        st.caption("Check the sample below for correct dates, identifiers and values.")
    else:
        st.markdown(f"**Review your data** · `{name}`")
        st.caption(f"{count:,} records · Check the sample below for correct dates, identifiers and values.")
    missing = [label for key, label, required in fields if required and key not in headers]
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
