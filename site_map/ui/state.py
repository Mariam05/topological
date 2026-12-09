"""Per-browser-session state: unsaved edits (the "draft"), editor resets and one-shot messages."""
import streamlit as st


def init_state():
    st.session_state.setdefault("draft", {})        # table -> edited (unsaved) dataframe
    st.session_state.setdefault("editor_ver", 0)     # bump to reset every data editor
    st.session_state.setdefault("flash", None)       # message shown once after a rerun


# ---------------------------------------------------------------- draft (unsaved edits)
def draft():
    return st.session_state.draft


def has_draft():
    return bool(st.session_state.draft)


def set_draft_table(table, df):
    st.session_state.draft[table] = df
    reset_editors()


def discard_edits():
    st.session_state.draft = {}
    reset_editors()


def effective_config(cfg):
    """Saved configuration with any edited tables swapped in."""
    return {t: st.session_state.draft.get(t, df) for t, df in cfg.items()}


def baseline_edges(base):
    """Saved edges to diff the map against, or None when there are no edits."""
    return base.edges if has_draft() else None


# ---------------------------------------------------------------- editors and messages
def editor_version():
    return st.session_state.editor_ver


def reset_editors():
    st.session_state.editor_ver += 1


def set_flash(message):
    st.session_state.flash = message


def show_flash():
    """Show (and clear) the message left by the previous run, if any."""
    if st.session_state.flash:
        st.success(st.session_state.flash)
        st.session_state.flash = None


# ---------------------------------------------------------------- request
def current_user():
    """Email of the signed-in app user (Databricks Apps forwards it in a request header)."""
    try:
        headers = st.context.headers
    except Exception:  # noqa: BLE001 - older Streamlit or no request context
        return None
    return headers.get("X-Forwarded-Email") or headers.get("X-Forwarded-Preferred-Username")
