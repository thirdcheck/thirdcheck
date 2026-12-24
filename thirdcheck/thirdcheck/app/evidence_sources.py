"""Evidence source picker offering uploads, Snowflake and Databricks."""
import re
from html import escape

import streamlit as st

from thirdcheck.app.databricks_source import ICON as DATABRICKS_ICON
from thirdcheck.app.databricks_source import choose_databricks_file
from thirdcheck.app.snowflake_source import ICON as SNOWFLAKE_ICON
from thirdcheck.app.snowflake_source import choose_snowflake_file
from thirdcheck.app.upload_state import AttachedFile, upload_changed

CONNECTOR_LABELS = {"snowflake": "Snowflake", "databricks": "Databricks"}
CONNECTOR_ICONS = {"Snowflake": SNOWFLAKE_ICON, "Databricks": DATABRICKS_ICON}


def choose_source(label, upload_label, saved_source, *, key, label_visibility="visible"):
    """Ask where evidence comes from. Returns a connector id, or None for an upload."""
    connectors = list(CONNECTOR_LABELS)
    choice = st.radio(label, [upload_label, *CONNECTOR_LABELS.values()],
                      index=connectors.index(saved_source) + 1 if saved_source in connectors else 0,
                      horizontal=True, key=key, label_visibility=label_visibility,
                      format_func=lambda value: f"{CONNECTOR_ICONS[value]} {value}"
                      if value in CONNECTOR_ICONS else value)
    return next((name for name, title in CONNECTOR_LABELS.items() if title == choice), None)


def choose_connector_file(connector, test_id, table):
    choose = choose_snowflake_file if connector == "snowflake" else choose_databricks_file
    return choose(test_id, table)


def evidence_input(test_id, slot, table, label, *, key):
    """Feed any source into the existing upload, mapping and review workflow."""
    state = st.session_state
    saved = state.get("procedure_uploads", {}).get(test_id, {}).get(slot, {})
    role_label = re.sub(r"\b(?:CSV|Excel)\b", "", label, flags=re.IGNORECASE)
    role_label = " ".join(role_label.removeprefix("Upload ").split())
    heading, separator, suffix = role_label.rpartition(" (")
    status = suffix[:-1] if separator and suffix in {"required)", "optional)"} else ""
    title = heading if status else role_label
    badge = (f'<span class="evidence-input-status {status}">{status.title()}</span>'
             if status else "")
    st.html(f'<h4 class="evidence-input-title">{escape(title[:1].upper() + title[1:])}{badge}</h4>')
    connector = choose_source(role_label, "Upload CSV or Excel", saved.get("source"),
                              key=f"{key}_source", label_visibility="collapsed")
    if connector:
        imported = choose_connector_file(connector, test_id, table)
        if imported:
            _, item = imported
            metadata = {field: item[field] for field in ("source", "source_table", "source_account", "query_id")}
            return AttachedFile(item["name"], item["bytes"], metadata)
        return None
    return st.file_uploader(f"Upload {role_label[0].lower() + role_label[1:]}", type=["csv", "xlsx"], key=key,
                            label_visibility="collapsed",
                            on_change=upload_changed, args=(state, test_id, slot, key))
