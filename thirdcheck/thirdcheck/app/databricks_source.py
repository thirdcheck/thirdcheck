"""Read-only Databricks SQL warehouse evidence selection for the local workspace."""
import csv
import hashlib
import io
import re
from base64 import b64encode
from pathlib import Path

import streamlit as st

from thirdcheck.app.connector_addons import connector_installed, install_help
from thirdcheck.app.plain_text import plain

MAX_ROWS = 100_000
MAX_BYTES = 25 * 1024 * 1024
# Orange mark distributed in Databricks' official brand guidelines.
ICON_PATH = Path(__file__).resolve().parent / "assets" / "databricks-icon.png"
ICON = f"![](data:image/png;base64,{b64encode(ICON_PATH.read_bytes()).decode('ascii')})"
SESSION_KEY = "_databricks"
INSTALL_HELP = install_help("Databricks", "databricks")
# The driver keeps retrying for 15 minutes by default, even for a mistyped host.
CONNECT_LIMIT_SECONDS = 120


def quote(*parts):
    return ".".join("`" + part.replace("`", "``") + "`" for part in parts)


def clean_host(value):
    """Accept a pasted workspace URL or a bare host name."""
    host = re.sub(r"^https?://", "", value.strip()).split("/")[0]
    return host if re.fullmatch(r"[A-Za-z0-9.-]+", host) else ""


def clean_http_path(value):
    path = value.strip()
    return path if re.fullmatch(r"/[A-Za-z0-9/_.-]+", path) else ""


def _names(cursor, column):
    index = [item[0].upper() for item in cursor.description].index(column)
    return sorted({row[index] for row in cursor.fetchall()})


def catalog_names(connection):
    with connection.cursor() as cursor:
        cursor.catalogs()
        return _names(cursor, "TABLE_CAT")


def schema_names(connection, catalog):
    with connection.cursor() as cursor:
        cursor.schemas(catalog_name=catalog)
        return _names(cursor, "TABLE_SCHEM")


def table_names(connection, catalog, schema):
    with connection.cursor() as cursor:
        cursor.tables(catalog_name=catalog, schema_name=schema)
        columns = [item[0].upper() for item in cursor.description]
        rows = cursor.fetchall()
        # The driver treats "_" and "%" in schema_name as wildcards. Keep exact matches only.
        if "TABLE_SCHEM" in columns:
            position = columns.index("TABLE_SCHEM")
            rows = [row for row in rows if row[position].lower() == schema.lower()]
        position = columns.index("TABLE_NAME")
        return sorted({row[position] for row in rows})


def fetch_csv(connection, name):
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT * FROM {name} LIMIT {MAX_ROWS + 1}")
        query_id = getattr(cursor, "query_id", None)
        original = [column[0] for column in cursor.description]
        lower = [column.lower() for column in original]
        headers = lower if len(set(lower)) == len(lower) else original
        content = io.StringIO(newline="")
        writer = csv.writer(content)
        writer.writerow(headers)
        for count, row in enumerate(cursor.fetchall(), 1):
            if count > MAX_ROWS:
                raise ValueError(f"This source exceeds {MAX_ROWS:,} rows. Select a view with the complete population needed for this procedure.")
            writer.writerow(row)
            if content.tell() > MAX_BYTES:
                raise ValueError("This source exceeds the local evidence size limit. Select a view with the columns needed for the procedure.")
        data = content.getvalue().encode("utf-8")
        if len(data) > MAX_BYTES:
            raise ValueError("This source exceeds the local evidence size limit.")
        return data, query_id


def choose_context(current):
    connection = current["connection"]
    try:
        if "catalogs" not in current:
            current["catalogs"] = catalog_names(connection)
    except Exception:
        st.error("Could not list catalogs. Check your access or reconnect.")
        return
    catalog = st.selectbox("Catalog", current["catalogs"], index=None,
                           placeholder="Select a catalog", key="databricks_catalog")
    if not catalog:
        return
    schemas = current.setdefault("schema_options", {})
    if catalog not in schemas:
        try:
            schemas[catalog] = schema_names(connection, catalog)
        except Exception:
            st.error("Could not list schemas in this catalog. Check your access.")
            return
    schema = st.selectbox("Schema", schemas[catalog], index=None,
                          placeholder="Select a schema", key=f"databricks_schema_{catalog}")
    if st.button("Use selected sources", key="databricks_use", disabled=schema is None):
        try:
            names = table_names(connection, catalog, schema)
        except Exception:
            st.error("Could not read this schema. Check your access.")
            return
        current.update(catalog=catalog, schema=schema, names=names, editing=False)
        st.rerun()


def connect_sidebar():
    current = st.session_state.get(SESSION_KEY)
    ready = bool(current and current.get("schema"))
    status = "Connected" if ready else "Choose workspace" if current else "Connect"
    with st.expander(f"{ICON} Databricks · {status}", expanded=bool(current and (not ready or current.get("editing")))):
        if current:
            if st.button("Disconnect Databricks"):
                st.session_state.pop(SESSION_KEY)
                try:
                    current["connection"].close()
                finally:
                    st.rerun()
            if ready:
                st.caption(plain(f"{current['catalog']}.{current['schema']}"))
                if not current.get("editing") and st.button("Change catalog or schema", key="databricks_edit"):
                    current["editing"] = True
                    st.rerun()
            if not ready or current.get("editing"):
                choose_context(current)
            return
        if not connector_installed("databricks.sql"):
            st.info(INSTALL_HELP)
            return
        with st.form("databricks_login", clear_on_submit=True):
            host = st.text_input("Workspace host", placeholder="dbc-xxxx.cloud.databricks.com",
                                 help="Find this in your Databricks workspace URL.")
            http_path = st.text_input("SQL warehouse HTTP path", placeholder="/sql/1.0/warehouses/…",
                                      help="Open the SQL warehouse in Databricks → Connection details.")
            token = st.text_input("Access token", type="password",
                                  help="Use a personal access token. To save results, your account needs permission to create tables in the selected schema. The token stays in this session only.")
            submitted = st.form_submit_button("Connect")
        if not submitted:
            return
        host, http_path = clean_host(host), clean_http_path(http_path)
        if not host or not http_path or not token.strip():
            st.error("Enter your workspace host, SQL warehouse HTTP path and access token.")
            return
        connection = None
        try:
            from databricks import sql
            with st.spinner("Connecting… A stopped warehouse can take a few minutes to start."):
                # The driver sends usage telemetry unless told not to.
                connection = sql.connect(server_hostname=host, http_path=http_path,
                                         access_token=token.strip(), enable_telemetry=False,
                                         _retry_stop_after_attempts_duration=CONNECT_LIMIT_SECONDS)
            st.session_state[SESSION_KEY] = dict(connection=connection, account=host)
            st.rerun()
        except ImportError:
            st.error(INSTALL_HELP)
        except Exception:
            if connection:
                connection.close()
            st.error("Could not connect. Check the host, HTTP path and token. If the warehouse was stopped, it may still be starting. Wait a few minutes, then try again.")


def choose_databricks_file(test_id, table):
    current = st.session_state.get(SESSION_KEY)
    if not current:
        st.info("In the left sidebar, open **Data Connectors → Databricks** and connect. "
                "Then choose a catalog and schema. Return here to select your table.")
        return None
    if not all(current.get(field) for field in ("catalog", "schema")):
        st.info("In the left sidebar, open **Data Connectors → Databricks**. Choose a catalog and "
                "schema, then click **Use selected sources**. Return here to select your table.")
        return None
    key = f"databricks_{test_id}_{table}"
    if st.button("Refresh Databricks tables", key=f"{key}_refresh"):
        try:
            current["names"] = table_names(current["connection"], current["catalog"], current["schema"])
        except Exception:
            st.error("Could not list tables. Check your access or reconnect.")
    names = current["names"]
    if not names:
        st.caption("No tables or views are visible in the selected schema. Check your selection under Data Connectors.")
        return None
    suggested = f"{test_id.replace('-', '_')}_{table}".lower()
    lowered = [name.lower() for name in names]
    name = st.selectbox("Databricks table or view", [None, *names],
                        index=lowered.index(suggested) + 1 if suggested in lowered else 0,
                        format_func=lambda value: value or "Choose a table or view…", key=key)
    if not name or not st.button("Bring in data", key=f"{key}_import"):
        return None
    full_name = quote(current["catalog"], current["schema"], name)
    try:
        with st.spinner("Reading Databricks records…"):
            data, query_id = fetch_csv(current["connection"], full_name)
    except ValueError as exc:
        st.error(plain(exc))
        return None
    except Exception:
        st.error("Could not read this table. Check SELECT privileges, warehouse status or reconnect.")
        return None
    source = f"Databricks · {current['account']} · {full_name}"
    return hashlib.sha256(source.encode() + b"\0" + data).hexdigest(), {
        "name": f"{current['catalog']}.{current['schema']}.{name}.csv",
        "bytes": data, "source": "databricks", "source_table": full_name,
        "source_account": current["account"], "query_id": query_id or "",
    }
