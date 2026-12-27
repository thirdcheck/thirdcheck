"""Local saving and engagement selection for the Streamlit workspace."""

from datetime import datetime, timezone

import streamlit as st

from thirdcheck.app.engagement_store import (
    STATE_KEYS,
    EngagementStore,
    recovery_json,
    state_digest,
)
from thirdcheck.app.plain_text import plain


def configure_storage(root, context):
    st.session_state._engagement_store = EngagementStore(root)
    st.session_state._source_context = context


def _apply_last_save(last_save):
    ss = st.session_state
    if last_save and last_save["revision"] > ss.get("save_revision", 0):
        ss.engagement_id = last_save["id"]
        ss.saved_at = last_save["updated_at"]
        ss._saved_digest = last_save["digest"]
        ss.save_revision = last_save["revision"]


def persist_engagement():
    ss = st.session_state
    if not ss.get("engagement_started") and not ss.get("engagement_saved"):
        return True
    if "_engagement_store" not in ss:
        return True
    # Any session_state access can be cut short by the auditor's next click. A plain
    # dictionary cannot, so it always knows about a save that reached the database.
    if "_last_save" not in ss:
        ss._last_save = {}
    last_save = ss._last_save
    _apply_last_save(last_save)
    digest = state_digest(ss, ss._source_context)
    if digest == ss.get("_saved_digest"):
        return True
    try:
        store, context = ss._engagement_store, ss._source_context
        engagement_id, revision = ss.get("engagement_id"), ss.get("save_revision", 0)
        last_save.update(store.save(ss, context, engagement_id, revision), digest=digest)
        _apply_last_save(last_save)
        ss.pop("save_error", None)
        return True
    except (OSError, ValueError) as exc:
        ss.save_error = str(exc)
        return False


def rerun():
    persist_engagement()
    st.rerun()


def _reset_state():
    ss = st.session_state
    for key in list(ss):
        if key not in {"_engagement_store", "_source_context"}:
            del ss[key]


def _new_engagement():
    _reset_state()
    st.session_state.engagement_started = True
    st.session_state.engagement_home = False


def _open_engagement(engagement_id):
    ss = st.session_state
    try:
        saved = ss._engagement_store.load(engagement_id)
        state = saved["state"]
        changed = saved["context"] != ss._source_context
        if changed:
            archive = state.setdefault("archived_work", [])
            for key in set(state.get("runs", {})) | set(state.get("conclusions", {})):
                archive.append({"test_id": key, "reason": "Application rules or source pack changed",
                                "run": state.get("runs", {}).get(key),
                                "conclusion": state.get("conclusions", {}).get(key),
                                "reviews": state.get("result_reviews", {}).get(key, {})})
            for key in ("runs", "conclusions", "result_reviews"):
                state[key] = {}
            state["stage"] = "Execute Test"
        _reset_state()
        ss.update({key: value for key, value in state.items() if key in STATE_KEYS})
        ss.engagement_id = saved["id"]
        ss.save_revision = saved["revision"]
        ss.saved_at = saved["updated_at"]
        ss.engagement_started = True
        ss.engagement_home = False
        if ss.get("planning_action") in {"edit", "add"}:
            ss.planning_action = "browse"
        if changed:
            ss.notice = "Engagement restored. Rules or source versions changed; earlier results were retained in history and need a fresh assessment."
        else:
            ss.notice = "Engagement restored. Continue where you left off."
        ss._saved_digest = state_digest(ss, ss._source_context) if not changed else ""
    except (OSError, ValueError, KeyError) as exc:
        ss.home_error = f"Could not open this engagement: {exc}"


def _show_home():
    persist_engagement()
    st.session_state.engagement_home = True


def _delete_engagement(engagement_id, revision):
    ss = st.session_state
    try:
        ss._engagement_store.delete(engagement_id, revision)
        if ss.get("engagement_id") == engagement_id:
            _reset_state()
            ss.engagement_home = True
        ss.pop("pending_delete", None)
        ss.home_notice = "Engagement deleted."
    except (OSError, ValueError) as exc:
        ss.home_error = f"Could not delete this engagement: {exc}"


def home_required():
    ss = st.session_state
    return ss.get("engagement_home", False) or not (ss.get("engagement_started") or ss.get("engagement_saved"))


def render_engagement_home():
    ss = st.session_state
    st.markdown('<div class="eyebrow">YOUR ENGAGEMENTS</div>', unsafe_allow_html=True)
    st.title("Pick up where you left off.")
    st.write("Continue saved audit work or create a new engagement. Your work is saved locally on this computer.")
    st.caption("Early version · Use fictional data only. There is no login, and saved work is not encrypted.")
    if ss.get("save_error"):
        st.error("Your current session has unsaved changes: " + ss.save_error)
        st.download_button("Download unsaved session for recovery", recovery_json(ss),
            "unsaved-engagement-recovery.json", "application/json")
        st.caption("Opening an engagement below replaces the unsaved session. Download the recovery file first if you need it. This is a recovery export, not an importable backup.")
    st.button("＋ Start a new engagement", type="primary", on_click=_new_engagement)
    if ss.get("home_error"):
        st.error(plain(ss.home_error))
    if ss.get("home_notice"):
        st.success(ss.home_notice)
    saved = ss._engagement_store.list()
    if not saved:
        st.info("No saved engagements yet. Start one to set the scope and build your audit plan.")
        return
    st.subheader("Continue an engagement")
    for item in saved:
        with st.container(border=True):
            left, right = st.columns([4, 1.2])
            left.markdown(f"**{plain(item['name'])}**")
            left.caption(plain(item["organization"]) or "Setup in progress")
            stamp = datetime.fromisoformat(item["updated_at"]).astimezone(timezone.utc)
            left.caption(f"Last saved {stamp:%b %d, %Y at %H:%M} UTC · {item['id'][:8]}")
            right.button("Continue", key=f"resume_{item['id']}", width="stretch",
                         on_click=_open_engagement, args=(item["id"],))
            right.button("Delete…", key=f"delete_{item['id']}", width="stretch",
                         on_click=lambda key=item["id"]: setattr(ss, "pending_delete", key))
            if ss.get("pending_delete") == item["id"]:
                st.warning(f"Delete **{plain(item['name'])}** and its saved evidence and results from this computer?")
                cancel, confirm = st.columns([1, 1])
                cancel.button("Cancel", key=f"cancel_delete_{item['id']}",
                              on_click=lambda: setattr(ss, "pending_delete", None))
                confirm.button("Delete engagement", key=f"confirm_delete_{item['id']}", type="primary",
                               on_click=_delete_engagement, args=(item["id"], item["revision"]))
    st.caption("Engagement backups/import remain separate follow-up work. The workpaper download is not a complete engagement backup.")


def render_storage_sidebar():
    ss = st.session_state
    if ss.get("save_error"):
        st.error("Local save needs attention: " + ss.save_error)
    elif ss.get("saved_at"):
        stamp = datetime.fromisoformat(ss.saved_at)
        st.caption(f"✓ Saved locally · {stamp:%H:%M:%S} UTC")
    st.button("Saved engagements", on_click=_show_home, width="stretch")


def render_save_status():
    if st.session_state.get("save_error"):
        st.error("Your latest changes have not been saved: " + st.session_state.save_error)
