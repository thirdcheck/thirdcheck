"""Versioned local engagement snapshots; no executable serialization."""

import base64
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

# The folder that holds the package: the project folder in a source checkout.
PROJECT = Path(__file__).resolve().parents[2]

STATE_KEYS = (
    "nav", "selected_tests", "active_test", "stage", "engagement", "library",
    "testing_methods", "skip_reasons", "prepared", "runs", "conclusions", "result_reviews", "test_notes", "manual_evidence",
    "custom_tests", "test_overrides", "test_versions", "procedure_history", "archived_work",
    "procedure_uploads",
    "slm_reviews", "slm_task_id", "slm_analysis", "slm_analyzed_text", "slm_batch_results",
    "planning_view", "engagement_step", "engagement_saved", "engagement_draft", "planning_action",
    "scope_assessment",
)


class SaveConflict(ValueError):
    pass


def user_data_directory(environ=os.environ, platform=sys.platform, home=None):
    """The usual per-user application folder on this operating system."""
    home = Path(home or Path.home())
    if platform == "darwin":
        return home / "Library" / "Application Support" / "ThirdCheck"
    if platform == "win32":
        return Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "ThirdCheck"
    return Path(environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "thirdcheck"


def data_directory(project=PROJECT, environ=os.environ):
    """Choose where engagements are saved.

    An installed copy uses the user's own folder, so upgrading or removing the
    package leaves saved work alone. A source checkout keeps using its local
    folder, including one created before the rename to ThirdCheck.
    """
    configured = environ.get("THIRDCHECK_DATA_DIR") or environ.get("REGAUDIT_DATA_DIR")
    if configured:
        return Path(configured)
    project = Path(project)
    if not (project / "pyproject.toml").is_file():
        return user_data_directory(environ)
    current = project / "audit-data"
    previous = project.parent / "tcpa-audit" / "audit-data"
    if not (current / "engagements.sqlite").exists() and (previous / "engagements.sqlite").exists():
        return previous
    return current


TYPE_KEY = "__thirdcheck_type__"
# Engagements saved before the rename to ThirdCheck use the older key.
TYPE_KEYS = (TYPE_KEY, "__regaudit_type__")


def _encode(value):
    if isinstance(value, datetime):
        return {TYPE_KEY: "datetime", "value": value.isoformat()}
    if isinstance(value, date):
        return {TYPE_KEY: "date", "value": value.isoformat()}
    if isinstance(value, bytes):
        return {TYPE_KEY: "bytes", "value": base64.b64encode(value).decode("ascii")}
    if isinstance(value, dict):
        return {str(k): _encode(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_encode(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError(f"Unsupported saved value: {type(value).__name__}")


def _decode(value):
    if isinstance(value, list):
        return [_decode(v) for v in value]
    if isinstance(value, dict):
        type_key = next((key for key in TYPE_KEYS if set(value) == {key, "value"}), None)
        if type_key:
            kind, text = value[type_key], value["value"]
            if kind == "date":
                return date.fromisoformat(text)
            if kind == "datetime":
                return datetime.fromisoformat(text)
            if kind == "bytes":
                return base64.b64decode(text, validate=True)
        return {k: _decode(v) for k, v in value.items()}
    return value


def snapshot(state):
    return {key: state[key] for key in STATE_KEYS if key in state}


def recovery_json(state):
    """Readable recovery export; deliberately separate from a supported import format."""
    return json.dumps(_encode(snapshot(state)), indent=2)


def state_digest(state, context):
    content = json.dumps(_encode({"state": snapshot(state), "context": context}), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode()).hexdigest()


class EngagementStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "engagements.sqlite"
        with self._connect() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS engagements (
                id TEXT PRIMARY KEY, revision INTEGER NOT NULL, name TEXT NOT NULL,
                organization TEXT NOT NULL, updated_at TEXT NOT NULL, payload TEXT NOT NULL)""")

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.db, timeout=10)
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def list(self):
        with self._connect() as connection:
            rows = connection.execute("SELECT id, revision, name, organization, updated_at FROM engagements ORDER BY updated_at DESC").fetchall()
        return [dict(zip(("id", "revision", "name", "organization", "updated_at"), row)) for row in rows]

    def delete(self, engagement_id, expected_revision):
        if str(uuid.UUID(engagement_id)) != engagement_id:
            raise ValueError("Invalid engagement identifier")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            removed = connection.execute("DELETE FROM engagements WHERE id=? AND revision=?",
                                         (engagement_id, expected_revision)).rowcount
            if removed != 1:
                raise SaveConflict("This engagement changed or was already deleted. Refresh the list before deleting it.")
        directory = self.root / "evidence" / engagement_id
        if directory.exists():
            for path in directory.iterdir():
                if path.is_file():
                    path.unlink()
            directory.rmdir()

    def save(self, state, context, engagement_id=None, expected_revision=0):
        engagement_id = engagement_id or str(uuid.uuid4())
        if str(uuid.UUID(engagement_id)) != engagement_id:
            raise ValueError("Invalid engagement identifier")
        data = snapshot(state)
        # Uploaded file bytes live in an engagement-specific, content-addressed folder.
        library = {}
        for key, item in data.get("library", {}).items():
            payload = item.get("bytes")
            if not isinstance(payload, bytes):
                raise ValueError("Uploaded evidence bytes are missing")
            digest = hashlib.sha256(payload).hexdigest()
            directory = self.root / "evidence" / engagement_id
            directory.mkdir(parents=True, exist_ok=True)
            destination = directory / digest
            if not destination.exists():
                fd, temp = tempfile.mkstemp(dir=directory)
                try:
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(payload)
                    os.replace(temp, destination)
                finally:
                    if os.path.exists(temp):
                        os.unlink(temp)
            library[key] = {k: v for k, v in item.items() if k != "bytes"}
            library[key]["stored_sha256"] = digest
        data["library"] = library
        envelope = {"schema_version": 1, "state": data, "context": context}
        encoded = json.dumps(_encode(envelope), sort_keys=True)
        now = datetime.now(timezone.utc).isoformat()
        engagement = data.get("engagement", {})
        draft = data.get("engagement_draft", engagement)
        display = engagement if data.get("engagement_saved") else draft
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT revision FROM engagements WHERE id=?", (engagement_id,)).fetchone()
            actual = row[0] if row else 0
            if actual != expected_revision:
                raise SaveConflict("This engagement was saved in another session. Reopen its latest version before making further changes.")
            revision = actual + 1
            connection.execute("INSERT OR REPLACE INTO engagements VALUES (?, ?, ?, ?, ?, ?)",
                               (engagement_id, revision, display.get("name") or "Untitled engagement",
                                display.get("organization", ""), now, encoded))
        # A removed upload is no longer part of this engagement's saved evidence.
        directory = self.root / "evidence" / engagement_id
        if directory.exists():
            retained = {item["stored_sha256"] for item in library.values()}
            for path in directory.iterdir():
                if path.is_file() and path.name not in retained:
                    path.unlink()
        return {"id": engagement_id, "revision": revision, "updated_at": now}

    def load(self, engagement_id):
        if str(uuid.UUID(engagement_id)) != engagement_id:
            raise ValueError("Invalid engagement identifier")
        with self._connect() as connection:
            row = connection.execute("SELECT revision, updated_at, payload FROM engagements WHERE id=?", (engagement_id,)).fetchone()
        if row is None:
            raise ValueError("Saved engagement not found")
        envelope = _decode(json.loads(row[2]))
        if envelope.get("schema_version") != 1:
            raise ValueError("This saved engagement requires a compatible application version")
        state = envelope["state"]
        for item in state.get("library", {}).values():
            digest = item.pop("stored_sha256", "")
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("Invalid evidence checksum")
            payload = (self.root / "evidence" / engagement_id / digest).read_bytes()
            if hashlib.sha256(payload).hexdigest() != digest:
                raise ValueError("An evidence file failed its integrity check")
            item["bytes"] = payload
        return {"id": engagement_id, "revision": row[0], "updated_at": row[1],
                "state": state, "context": envelope.get("context", {})}
