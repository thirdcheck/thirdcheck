"""Keep procedure CSV uploads when the auditor leaves the Execute Test stage."""

from __future__ import annotations

CONNECTORS = frozenset({"snowflake", "databricks"})


def _invalidate_upload(state, proc_id):
    """A result or model decision must never follow a different source file."""
    from thirdcheck.app.workflow_state import supersede_test, utc_now

    supersede_test(proc_id, state, "Source files changed")
    for name in ("prepared", "combined_pipeline",
                 "combined_extraction", "proc_batch_results"):
        state.get(name, {}).pop(proc_id, None)
    # Keep the audit trail without presenting prior AI decisions for reused record IDs.
    previous = [r for r in state.get("slm_reviews", []) if r.get("tcpa_test_id") == proc_id]
    if previous:
        state.setdefault("archived_work", []).append({
            "test_id": proc_id, "archived_at": utc_now(), "reason": "Source files changed",
            "slm_reviews": previous,
        })
        state["slm_reviews"] = [r for r in state["slm_reviews"] if r.get("tcpa_test_id") != proc_id]
    state.pop(f"focus_{proc_id}", None)
    state.pop(f"completeness_{proc_id}", None)
    state.pop(f"coverage_ref_{proc_id}", None)


def upload_changed(state, proc_id, slot, widget):
    # Called on an explicit clear in the browser, never just because a
    # file uploader was unmounted while moving between fieldwork steps.
    if state.get(widget) is None:
        clear_upload(state, proc_id, slot)


class AttachedFile:
    """Minimal stand-in for a Streamlit upload after the widget is unmounted."""

    def __init__(self, name: str, data: bytes, metadata=None):
        self.parser_filename = name
        self._data = data
        self.metadata = metadata or {}

    @property
    def from_connector(self):
        return self.metadata.get("source") in CONNECTORS

    @property
    def reference_scheme(self):
        """Prefix for evidence references, such as databricks://catalog.schema.table."""
        return self.metadata["source"] if self.from_connector else "upload"

    @property
    def name(self):
        return self.parser_filename.removesuffix(".csv") if self.from_connector else self.parser_filename

    def getvalue(self) -> bytes:
        return self._data


def remember_upload(state, proc_id: str, slot: str, uploaded):
    """Save a new upload, or return the previously saved file for this slot."""
    store = state.setdefault("procedure_uploads", {})
    slots = store.setdefault(proc_id, {})
    if uploaded is not None:
        data = uploaded.getvalue()
        filename = getattr(uploaded, "parser_filename", uploaded.name)
        incoming = {"name": filename, "bytes": data, **getattr(uploaded, "metadata", {})}
        if slots.get(slot) != incoming:
            _invalidate_upload(state, proc_id)
        slots[slot] = incoming
        return AttachedFile(filename, data, getattr(uploaded, "metadata", {}))
    saved = slots.get(slot)
    if saved:
        return AttachedFile(saved["name"], saved["bytes"],
                            {key: value for key, value in saved.items() if key not in {"name", "bytes"}})
    return None


def clear_upload(state, proc_id: str, slot: str) -> None:
    slots = (state.get("procedure_uploads") or {}).get(proc_id) or {}
    if slots.pop(slot, None) is not None:
        _invalidate_upload(state, proc_id)
