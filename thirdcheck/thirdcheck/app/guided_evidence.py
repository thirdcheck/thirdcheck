"""Shared evidence instructions and file review for analytical procedures."""
import csv
import html
from io import StringIO
from pathlib import Path

import streamlit as st

from thirdcheck.app.databricks_source import ICON as DATABRICKS_ICON
from thirdcheck.app.plain_text import html_text, plain
from thirdcheck.app.procedure_runner import sample_csv_downloads
from thirdcheck.app.snowflake_source import ICON as SNOWFLAKE_ICON
from thirdcheck.app.workflow_state import evidence_roles


def historical_hours_sample():
    """Reuse the practice file schema and distribute synthetic calls across 2025."""
    import csv
    import io
    from datetime import date, timedelta
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "examples" / "tcpa-13-communications.csv"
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
    st.markdown("#### Data this test needs")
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
        st.caption("Choose a source for each dataset. Check the row count and preview before continuing.")
    else:
        st.caption("Choose one source and check the row count and preview.")


def confirm_completeness(test_id):
    """Ask whether the files are complete. Returns (answered, confirmed, reference)."""
    checked, not_checked = "Yes, I checked", "Not yet"
    answer = st.radio(
        "Did you check that these files include every record for the audit period?", [checked, not_checked],
        index=None, horizontal=True, key=f"completeness_{test_id}",
        help="Compare record counts or totals with a report from the source system. Matching column names do not show that a file is complete.")
    if answer == checked:
        reference = st.text_input("Where did you record that check?", key=f"coverage_ref_{test_id}",
                                  placeholder="For example: dialer control totals, WP-13").strip()
        return bool(reference), True, reference
    if answer == not_checked:
        st.warning("You can still run the check. The workpaper will say that completeness was not confirmed, and results "
                   "that depend on it will show missing evidence.")
        return True, False, ""
    return False, False, ""


SOURCE_STYLES = {
    "snowflake": (SNOWFLAKE_ICON, "Table obtained from Snowflake", "imported"),
    "databricks": (DATABRICKS_ICON, "Table obtained from Databricks", "imported"),
    "csv": (":material/csv:", "CSV uploaded", "uploaded"),
    "xlsx": (":material/table_view:", "Excel workbook uploaded", "uploaded"),
}


def evidence_role_name(table):
    if table == "campaigns":
        return "Campaign records"
    if table == "communications":
        return "Communication records"
    return table.replace("_", " ").capitalize()


def show_evidence_source(name, *, source, count=None, role=None):
    """Render the same source card for uploaded files and connected tables."""
    icon, title, action = SOURCE_STYLES.get(source, (":material/description:", "Evidence added", "available"))
    with st.container(border=True):
        if role:
            st.markdown(f"**{html.escape(role)}**")
        st.markdown(f"{icon} **{title}**")
        st.markdown(
            f'<div style="font-family:monospace;font-weight:650;overflow-wrap:anywhere">'
            f'{html_text(name)}</div>',
            unsafe_allow_html=True,
        )
        if count is not None:
            st.caption(f"{count:,} records {action}")


def show_attached_evidence(attached, table, remove_key, on_remove, *, restored):
    """Show the evidence role, provider, source name and record count together."""
    if not attached:
        return
    file_type = Path(attached.parser_filename).suffix.lower().lstrip(".")
    provider = attached.metadata.get("source")
    source = file_type if provider in (None, "uploaded") else provider
    count = None
    if file_type == "csv":
        try:
            rows = csv.reader(StringIO(attached.getvalue().decode("utf-8-sig"), newline=""))
            next(rows, None)
            count = sum(1 for row in rows if any(row))
        except (UnicodeError, csv.Error):
            pass  # Validation below reports unreadable files.
    show_evidence_source(attached.name, source=source, count=count, role=evidence_role_name(table))
    if provider in {"snowflake", "databricks"} or restored:
        st.button(f"Remove {evidence_role_name(table).lower()}", key=remove_key, on_click=on_remove)


def review_columns(headers, fields, name, count, prefix, *, table):
    role = evidence_role_name(table)
    missing = [label for key, label, required in fields if required and key not in headers]
    mapping = {}
    with st.expander(f"Column mapping · {role}", expanded=bool(missing)):
        st.caption(f"Source · {plain(name)} · {count:,} records")
        if missing:
            st.warning("Choose the columns for " + ", ".join(missing))
        else:
            st.caption("All required column names matched. Check the preview to verify the values.")
        cols = st.columns(2)
        for index, (key, label, required) in enumerate(fields):
            options = ["— Select column —" if required else "— Not used —", *headers]
            choice = cols[index % 2].selectbox(label, options, index=options.index(key) if key in headers else 0,
                                               key=f"{prefix}_{key}")
            mapping[key] = "" if choice == options[0] else choice
    return mapping
