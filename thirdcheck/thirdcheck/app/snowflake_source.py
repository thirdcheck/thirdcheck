"""Read-only Snowflake evidence selection for the local workspace."""
import csv
import hashlib
import io
import re
from base64 import b64encode
from html import escape
from importlib.util import find_spec
from pathlib import Path

import streamlit as st

MAX_ROWS = 100_000
MAX_BYTES = 25 * 1024 * 1024
# Snowflake's blue symbol from its official Newsroom logo kit.
ICON_PATH = Path(__file__).resolve().parent / "assets" / "snowflake-icon.png"
ICON = f"![](data:image/png;base64,{b64encode(ICON_PATH.read_bytes()).decode('ascii')})"



def qualified_name(*parts):
    return ".".join('"' + part.replace('"', '""') + '"' for part in parts)


def table_names(connection, database, schema):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT TABLE_NAME FROM IDENTIFIER(%s) WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME",
            (qualified_name(database, "INFORMATION_SCHEMA", "TABLES"), schema),
        )
        return [row[0] for row in cursor]


def fetch_csv(connection, name):
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT * FROM IDENTIFIER(%s) LIMIT {MAX_ROWS + 1}", (name,))
        query_id = cursor.sfqid
        original = [column[0] for column in cursor.description]
        lower = [column.lower() for column in original]
        headers = lower if len(set(lower)) == len(lower) else original
        content = io.StringIO(newline="")
        writer = csv.writer(content)
        writer.writerow(headers)
        for count, row in enumerate(cursor, 1):
            if count > MAX_ROWS:
                raise ValueError(f"This source exceeds {MAX_ROWS:,} rows. Select a view with the complete population needed for this procedure.")
            writer.writerow(row)
            if content.tell() > MAX_BYTES:
                raise ValueError("This source exceeds the local evidence size limit. Select a view with the columns needed for the procedure.")
        data = content.getvalue().encode("utf-8")
        if len(data) > MAX_BYTES:
            raise ValueError("This source exceeds the local evidence size limit.")
        return data, query_id


def visible_names(connection, statement, params=None):
    with connection.cursor() as cursor:
        cursor.execute(statement, params)
        index = [column[0].lower() for column in cursor.description].index("name")
        return sorted({row[index] for row in cursor})


def choose_context(current):
    connection = current["connection"]
    try:
        if "warehouses" not in current:
            current["warehouses"] = visible_names(connection, "SHOW WAREHOUSES")
            current["databases"] = visible_names(connection, "SHOW DATABASES")
    except Exception:
        st.error("Could not list available warehouses and databases. Check your role or sign in again.")
        return
    warehouse = st.selectbox("Warehouse", current["warehouses"], index=None,
                             placeholder="Select a warehouse")
    database = st.selectbox("Database", current["databases"], index=None,
                            placeholder="Select a database")
    if not warehouse or not database:
        return
    schemas = current.setdefault("schema_options", {})
    if database not in schemas:
        try:
            schemas[database] = visible_names(
                connection, "SHOW SCHEMAS IN DATABASE IDENTIFIER(%s)", (qualified_name(database),)
            )
        except Exception:
            st.error("Could not list schemas in this database. Check your role's access.")
            return
    schema = st.selectbox("Schema", schemas[database], index=None,
                          placeholder="Select a schema", key=f"snowflake_schema_{database}")
    if st.button("Use selected sources", disabled=schema is None):
        try:
            with connection.cursor() as cursor:
                cursor.execute("USE WAREHOUSE IDENTIFIER(%s)", (qualified_name(warehouse),))
            names = table_names(connection, database, schema)
        except Exception:
            st.error("Could not use this warehouse or schema. Check your role's access.")
            return
        current.update(warehouse=warehouse, database=database, schema=schema, names=names, editing=False)
        st.rerun()


INSTALL_HELP = (
    "**The Snowflake add-on is not installed.** You only need it to read data from Snowflake. "
    "CSV and Excel uploads work without it.\n\nTo add it, stop ThirdCheck, run "
    "`python -m pip install --pre \"thirdcheck[app,snowflake]\"`, then start it again."
)


def connector_installed():
    try:
        return find_spec("snowflake.connector") is not None
    except ModuleNotFoundError:
        return False


def connect_sidebar():
    st.markdown("**Data Connectors**")
    current = st.session_state.get("_snowflake")
    ready = bool(current and current.get("schema"))
    status = "Connected" if ready else "Choose workspace" if current else "Connect"
    with st.expander(f"{ICON} Snowflake · {status}", expanded=bool(current and (not ready or current.get("editing")))):
        if current:
            if st.button("Disconnect Snowflake"):
                st.session_state.pop("_snowflake")
                try:
                    current["connection"].close()
                finally:
                    st.rerun()
            if ready:
                st.caption(f"{current['database']}.{current['schema']} · {current.get('warehouse', '')}")
                if not current.get("editing") and st.button("Change warehouse or schema"):
                    current["editing"] = True
                    st.rerun()
            if not ready or current.get("editing"):
                choose_context(current)
            return
        if not connector_installed():
            st.info(INSTALL_HELP)
            return
        auth = st.radio("Sign-in method", ["Username and password", "Single sign-on"],
                        horizontal=True, key="snowflake_auth_method")
        with st.form("snowflake_login", clear_on_submit=True):
            account = st.text_input("Account identifier", placeholder="organization-account",
                                    help="Find this in your Snowflake account details.")
            user = st.text_input("Username")
            password = st.text_input("Password", type="password") if auth == "Username and password" else None
            submitted = st.form_submit_button(
                "Sign in" if auth == "Username and password" else "Open browser to sign in"
            )
        if not submitted:
            return
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", account.strip()) or not user.strip():
            st.error("Enter your Snowflake account identifier and username.")
            return
        if auth == "Username and password" and not password:
            st.error("Enter your Snowflake password or choose browser sign-in.")
            return
        connection = None
        try:
            import snowflake.connector
            options = dict(account=account.strip(), user=user.strip(), login_timeout=20,
                           network_timeout=45, client_session_keep_alive=False,
                           session_parameters={"STATEMENT_TIMEOUT_IN_SECONDS": 60})
            if auth == "Single sign-on":
                options["authenticator"] = "externalbrowser"
            else:
                options["password"] = password
            connection = snowflake.connector.connect(**options)
            st.session_state["_snowflake"] = dict(connection=connection, account=account.strip())
            st.rerun()
        except ImportError:
            st.error(INSTALL_HELP)
        except Exception:
            if connection:
                connection.close()
            st.error("Could not connect. Check your sign-in, account identifier and authentication settings.")


def choose_snowflake_file(test_id, table):
    current = st.session_state.get("_snowflake")
    if not current:
        st.info("In the left sidebar, open **Data Connectors → Snowflake** and sign in. "
                "Then choose a warehouse, database and schema. Return here to select your table.")
        return None
    if not all(current.get(field) for field in ("warehouse", "database", "schema")):
        st.info("In the left sidebar, open **Data Connectors → Snowflake**. Choose a warehouse, "
                "database and schema, then click **Use selected sources**. Return here to select your table.")
        return None
    key = f"snowflake_{test_id}_{table}"
    if st.button("Refresh Snowflake tables", key=f"{key}_refresh"):
        try:
            current["names"] = table_names(current["connection"], current["database"], current["schema"])
        except Exception:
            st.error("Could not list tables. Check your role or reconnect.")
    names = current["names"]
    if not names:
        st.caption("No tables or views are visible in the selected schema. Check your selection under Data Connectors.")
        return None
    suggested = f"{test_id.replace('-', '_')}_{table}".upper()
    name = st.selectbox("Snowflake table or view", [None, *names],
                        index=names.index(suggested) + 1 if suggested in names else 0,
                        format_func=lambda value: value or "Choose a table or view…", key=key)
    if not name or not st.button("Bring in data", key=f"{key}_import"):
        return None
    full_name = qualified_name(current["database"], current["schema"], name)
    try:
        with st.spinner("Reading Snowflake records…"):
            data, query_id = fetch_csv(current["connection"], full_name)
    except ValueError as exc:
        st.error(str(exc))
        return None
    except Exception:
        st.error("Could not read this table. Check SELECT privileges, warehouse access or reconnect.")
        return None
    source = f"Snowflake · {current['account']} · {full_name}"
    return hashlib.sha256(source.encode() + b"\0" + data).hexdigest(), {
        "name": f"{current['database']}.{current['schema']}.{name}.csv",
        "bytes": data, "source": "snowflake", "source_table": full_name,
        "source_account": current["account"], "query_id": query_id,
    }


def evidence_input(test_id, slot, table, label, *, key):
    """Feed either source into the existing upload, mapping and review workflow."""
    from thirdcheck.app.upload_state import AttachedFile, upload_changed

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
    source = st.radio(role_label, ["Upload CSV or Excel", "Snowflake"],
                      index=int(saved.get("source") == "snowflake"),
                      horizontal=True, key=f"{key}_source", label_visibility="collapsed",
                      format_func=lambda value: f"{ICON} Snowflake" if value == "Snowflake" else value)
    if source == "Snowflake":
        imported = choose_snowflake_file(test_id, table)
        if imported:
            _, item = imported
            metadata = {field: item[field] for field in ("source", "source_table", "source_account", "query_id")}
            return AttachedFile(item["name"], item["bytes"], metadata)
        return None
    return st.file_uploader(f"Upload {role_label[0].lower() + role_label[1:]}", type=["csv", "xlsx"], key=key,
                            label_visibility="collapsed",
                            on_change=upload_changed, args=(state, test_id, slot, key))
