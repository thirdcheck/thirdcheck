"""Keep procedure CSV uploads when the auditor leaves the Execute Test stage."""

from __future__ import annotations


class AttachedFile:
    """Minimal stand-in for a Streamlit upload after the widget is unmounted."""

    def __init__(self, name: str, data: bytes):
        self.name = name
        self._data = data

    def getvalue(self) -> bytes:
        return self._data


def remember_upload(state, proc_id: str, slot: str, uploaded):
    """Save a new upload, or return the previously saved file for this slot."""
    store = state.setdefault("procedure_uploads", {})
    slots = store.setdefault(proc_id, {})
    if uploaded is not None:
        data = uploaded.getvalue()
        slots[slot] = {"name": uploaded.name, "bytes": data}
        return AttachedFile(uploaded.name, data)
    saved = slots.get(slot)
    if saved:
        return AttachedFile(saved["name"], saved["bytes"])
    return None


def clear_upload(state, proc_id: str, slot: str) -> None:
    slots = (state.get("procedure_uploads") or {}).get(proc_id) or {}
    slots.pop(slot, None)
