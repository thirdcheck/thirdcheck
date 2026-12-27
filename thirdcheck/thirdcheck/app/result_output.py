"""Plain analytical result exports and a review-page destination picker."""
import json
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import streamlit as st

from thirdcheck.app.databricks_source import quote as databricks_qualified_name
from thirdcheck.app.databricks_source import table_names as databricks_table_names
from thirdcheck.app.engagement_ui import rerun
from thirdcheck.app.guided_evidence import SOURCE_STYLES
from thirdcheck.app.snowflake_source import qualified_name, table_names
from thirdcheck.workspace import csv_bytes

FIELDS = (
    "test_id", "subject_type", "subject_id", "outcome", "reason", "evidence_refs",
    "rule_version", "event_date", "run_at_local", "potential_exception",
)

INPUT_VALUES = {
    "subject_id": "Record or group ID",
    "evidence_refs": "Source evidence references",
    "event_date": "Source event date",
}

ADDED_COLUMNS = {
    "test_id": "Procedure ID",
    "subject_type": "Result unit",
    "outcome": "Check status",
    "reason": "Outcome explanation",
    "rule_version": "Applied rule version",
    "run_at_local": "Local run time",
    "potential_exception": "Y/N flag",
}


def _local_time(value=None, zone_name=None):
    instant = datetime.fromisoformat(value) if value else datetime.now(timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    try:
        return instant.astimezone(ZoneInfo(zone_name)) if zone_name else instant.astimezone()
    except (ValueError, ZoneInfoNotFoundError):
        return instant.astimezone()


def result_rows(test_id, run, zone_name=None):
    """Preserve rule outcomes independently from the potential-exception flag."""
    run_at = _local_time(run["run_at"], zone_name).isoformat() if run.get("run_at") else None
    return [
        {
            **{field: row.get(field) for field in FIELDS},
            "test_id": test_id,
            "potential_exception": "Y" if row["status"] == "POTENTIAL_EXCEPTION" else "N",
            "outcome": row["status"],
            "run_at_local": run_at,
        }
        for row in run["report"]["results"]
    ]


def _destination_name(test_id):
    return re.sub(r"[^A-Z0-9_]", "_", test_id.upper()) + "_RESULTS"


def _table_values(row):
    return tuple(json.dumps(row[field], ensure_ascii=False)
                 if isinstance(row[field], (dict, list)) else row[field] for field in FIELDS)


def write_snowflake(connection, database, schema, name, rows, *, overwrite=False):
    """Populate a temporary table first, then publish the complete results atomically."""
    target = qualified_name(database, schema, name)
    temporary = qualified_name(database, schema, f"THIRDCHECK_STAGE_{uuid4().hex.upper()}")
    columns = ", ".join(f"{field.upper()} VARCHAR" for field in FIELDS)
    placeholders = ", ".join(["%s"] * len(FIELDS))
    with connection.cursor() as cursor:
        cursor.execute(f"CREATE TEMPORARY TABLE IDENTIFIER(%s) ({columns})", (temporary,))
        try:
            for first in range(0, len(rows), 500):
                values = [_table_values(row) for row in rows[first:first + 500]]
                value_slots = ", ".join(f"({placeholders})" for _ in values)
                cursor.execute(f"INSERT INTO IDENTIFIER(%s) VALUES {value_slots}",
                               (temporary, *(cell for row in values for cell in row)))
            create = "CREATE OR REPLACE TABLE" if overwrite else "CREATE TABLE"
            grants = " COPY GRANTS" if overwrite else ""
            cursor.execute(f"{create} IDENTIFIER(%s){grants} AS SELECT * FROM IDENTIFIER(%s)",
                           (target, temporary))
            return cursor.sfqid
        finally:
            try:
                cursor.execute("DROP TABLE IF EXISTS IDENTIFIER(%s)", (temporary,))
            except Exception:
                # If disconnected, Snowflake drops the temporary table with its session.
                pass


def write_databricks(connection, catalog, schema, name, rows, *, overwrite=False):
    """Stage results in the warehouse session and publish them in one Delta operation."""
    target = databricks_qualified_name(catalog, schema, name)
    temporary = databricks_qualified_name(f"thirdcheck_stage_{uuid4().hex}")
    columns = ", ".join(f"{field} STRING" for field in FIELDS)
    row_schema = ", ".join(f"{field}:STRING" for field in FIELDS)
    insert = (f"INSERT INTO {temporary} SELECT export_row.* FROM "
              f"explode(from_json(?, 'ARRAY<STRUCT<{row_schema}>>', "
              "map('mode', 'FAILFAST'))) AS records(export_row)")
    with connection.cursor() as cursor:
        cursor.execute(f"CREATE TEMPORARY TABLE {temporary} ({columns})")
        try:
            for first in range(0, len(rows), 500):
                batch = [
                    {field: str(value) if value is not None else None
                     for field, value in zip(FIELDS, _table_values(row))}
                    for row in rows[first:first + 500]
                ]
                cursor.execute(insert, (json.dumps(batch, ensure_ascii=False),))
            create = "CREATE OR REPLACE TABLE" if overwrite else "CREATE TABLE"
            cursor.execute(f"{create} {target} USING DELTA AS SELECT * FROM {temporary}")
            return cursor.query_id
        finally:
            try:
                cursor.execute(f"DROP TABLE IF EXISTS {temporary}")
            except Exception:
                # The warehouse drops session-local staging when the connection ends.
                pass


def _edit_table_name(suggested, key, *, uppercase=False):
    value = st.text_input(
        "Table name", value=suggested, key=key, max_chars=255,
        help="Enter the table name only. Start with a letter or underscore, then use letters, numbers or underscores.",
    ).strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,254}", value):
        st.warning("**Enter a valid table name.** Use letters, numbers and underscores, starting with a letter or underscore.")
        return None
    return value.upper() if uppercase else value


def _last_export(run, destination=None):
    return next(
        (item for item in reversed(run.get("result_exports", []))
         if destination is None or item.get("destination") == destination),
        None,
    )


def _write_to_warehouse(test_id, run, rows, base, zone, destination):
    state = st.session_state
    run_at = run.get("run_at")
    provider = destination.lower()
    form_key = f"{provider}_export_again_{test_id}_{run_at}"
    last_write = _last_export(run, destination)
    if last_write and not state.get(form_key):
        st.success(f"Results saved to {destination}")
        st.code(last_write["table"], language=None)
        count = last_write["rows"]
        st.caption(f"{count:,} {'row' if count == 1 else 'rows'} written")
        st.button("Export again", key=f"{form_key}_open", type="tertiary",
                  on_click=state.__setitem__, args=(form_key, True))
        return

    snowflake = destination == "Snowflake"
    namespace_key = "database" if snowflake else "catalog"
    location = "a warehouse, database and schema" if snowflake else "a catalog and schema"
    required = ("connection", namespace_key, "schema", "warehouse") if snowflake else (
        "connection", namespace_key, "schema")
    current = state.get(f"_{provider}") or {}
    if not all(current.get(field) for field in required):
        st.info(f"**Connect to {destination} first.** In the left sidebar, open "
                f"Data Connectors → {destination} and choose {location}.")
        return
    namespace, schema = current[namespace_key], current["schema"]
    list_tables = table_names if snowflake else databricks_table_names
    qualify = qualified_name if snowflake else databricks_qualified_name
    write = write_snowflake if snowflake else write_databricks
    base = base if snowflake else base.lower()
    export_number = len(run.get("result_exports", [])) + 1
    key = f"write_{provider}_{test_id}_{current.get('account', '')}_{namespace}_{schema}_{run_at}_{export_number}"
    try:
        names = list_tables(current["connection"], namespace, schema)
        existing = set(names) if snowflake else {name.lower() for name in names}
    except Exception:
        st.error(f"**Destination unavailable.** Verify access to the schema or reconnect to {destination}.")
        return
    versions = sorted(
        (name for name in existing
         if re.fullmatch(re.escape(base) + r"_\d{8}_(?:\d{4}(?:_\d{2,})?|\d{6}(?:_\d{6})?)", name)),
        reverse=True,
    )
    selection_key = f"{key}_version"
    suggestion_key = f"{key}_suggestion"

    def clear_suggestion():
        previous = state.pop(suggestion_key, None)
        if previous:
            state.pop(f"{key}_name_{previous}", None)

    def choose_starting_name():
        if state.get(selection_key) is None:
            clear_suggestion()

    def suggest_new_name():
        state[selection_key] = None
        clear_suggestion()

    choice = None
    if versions:
        choice = st.selectbox(
            "Start with", [None, *versions], key=selection_key,
            format_func=lambda item: "Suggested new table name" if item is None else item,
            on_change=choose_starting_name,
        )
    st.button("Suggest new table", key=f"{key}_suggest", on_click=suggest_new_name)
    default = choice or state.get(suggestion_key)
    if default is None:
        local = _local_time(zone_name=zone)
        candidate = local.astimezone(timezone.utc)
        while True:
            stamp = candidate.astimezone(local.tzinfo).strftime("%Y%m%d_%H%M")
            default = f"{base}_{stamp}"
            if default not in existing:
                break
            candidate += timedelta(minutes=1)
        state[suggestion_key] = default
    name = _edit_table_name(default, f"{key}_name_{default}", uppercase=snowflake)
    if name is None:
        return
    if not snowflake:
        name = name.lower()
    replace = name in existing
    target = qualify(namespace, schema, name)
    st.code(target, language=None)
    if replace:
        st.warning(f"**This {destination} table already exists.** "
                   "Choose a different name to keep both tables, or confirm replacement below.")
    authorized = not replace or st.checkbox(
        "Replace the existing table with these results",
        key=f"{key}_{name}_confirm",
    )
    if st.button(f"Write results to {destination}", key=f"{key}_write_{name}",
                 type="primary", disabled=not authorized):
        try:
            with st.spinner("Writing results…"):
                query_id = write(current["connection"], namespace, schema, name, rows, overwrite=replace)
        except Exception:
            st.error(f"**Could not confirm the write to {destination}.** Check the destination before retrying. "
                     "Your role needs permission to create tables in the schema and replace the existing table if selected.")
            return
        run.setdefault("result_exports", []).append({"destination": destination, "table": target,
                                                      "account": current.get("account"),
                                                      "rows": len(rows), "query_id": query_id,
                                                      "at": datetime.now(timezone.utc).isoformat()})
        state.pop(form_key, None)
        rerun()


def result_csv_bytes(test_id, run, zone=None):
    return csv_bytes(result_rows(test_id, run, zone), list(FIELDS))


def show_output_columns(*, uppercase=False):
    def descriptions(group):
        return "  \n".join(
            f"`{field.upper() if uppercase else field}` — {group[field]}"
            for field in FIELDS if field in group
        )

    with st.expander("Output columns"):
        st.markdown("**Values retained or derived from inputs**")
        st.caption("Included when available. Names match the export. Other input columns are omitted.")
        st.markdown(descriptions(INPUT_VALUES))
        st.markdown("**Columns added by ThirdCheck**")
        st.markdown(descriptions(ADDED_COLUMNS))


def render_result_output(test_id, run):
    zone = st.context.timezone
    rows = result_rows(test_id, run, zone)
    if not rows:
        return
    icons = {name: SOURCE_STYLES[key][0]
             for name, key in (("CSV", "csv"), ("Snowflake", "snowflake"), ("Databricks", "databricks"))}
    practice = "PRACTICE_" if run.get("sample") else ""
    base = practice + _destination_name(test_id)
    with st.container(key="results_export"), st.expander("Write test results"):
        st.caption(f"{len(rows):,} results · Potential exception is Y when flagged, otherwise N. "
                   "The Outcome column shows missing evidence and items still needing review.")
        st.caption("See Output columns for the values kept from your inputs and the columns ThirdCheck adds.")
        destinations = list(icons)
        last_write = _last_export(run)
        initial = last_write["destination"] if last_write and last_write.get("destination") in destinations else "CSV"
        destination = st.radio("Destination", destinations, index=destinations.index(initial),
                               horizontal=True, key=f"result_output_{test_id}",
                               format_func=lambda name: f"{icons[name]} {name}")
        show_output_columns(uppercase=destination == "Snowflake")
        if destination != "CSV":
            _write_to_warehouse(test_id, run, rows, base, zone, destination)
            return
        key = f"output_minute_{test_id}"
        context = (run.get("run_at"), zone)
        saved = st.session_state.get(key)
        if not saved or saved[0] != context:
            saved = (context, _local_time(zone_name=zone).strftime("%Y%m%d_%H%M"))
            st.session_state[key] = saved
        stamp = saved[1]
        name = f"{practice}{test_id}_results_{stamp}.csv"
        st.code(name, language=None)
        st.download_button("Download results CSV", result_csv_bytes(test_id, run, zone), name, "text/csv",
                           key=f"download_results_{test_id}", on_click="ignore")
