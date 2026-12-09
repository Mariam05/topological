"""Topological - site map of a terminal's piping configuration, with what-if editing (MVP).

Entry point only. The logic lives in the site_map package (see site_map/__init__.py for the layout).
"""
import streamlit as st

from site_map import settings
from site_map.derive import derive_all, route_pairs
from site_map.site_config import load_config
from site_map.ui import edit_tab, issues_tab, map_tab, proposals_tab, route_tab, sidebar, state

st.set_page_config(page_title="Topological", layout="wide")

TABS = ["Map", "Edit configuration", "Proposals", "Route details", "Config issues"]


def check_settings():
    """Stop with an error message when app.yaml settings are missing or malformed."""
    errors = settings.validate()
    for e in errors:
        st.error(e)
    if errors:
        st.stop()


def load_graphs():
    """Returns (saved tables, graph of the saved config, graph to show - the edited one if there are edits)."""
    cfg, load_errors = load_config()
    for err in load_errors:
        st.error(f"Query failed: {err}")
    if load_errors:
        st.stop()
    base = derive_all(cfg)
    cur = derive_all(state.effective_config(cfg)) if state.has_draft() else base
    return cfg, base, cur


def main():
    st.title("Topological")
    check_settings()
    st.caption(f"Site **{settings.SITE}** - site map built from `{settings.SCHEMA}` configuration tables "
               "(proof of concept)")
    state.init_state()

    cfg, base, cur = load_graphs()
    routes = sorted(cur.path["route_name"].unique())
    route = sidebar.render(cur, routes)
    highlighted = None if route == sidebar.ALL_ROUTES else route_pairs(cur.path, route)

    tab_map, tab_edit, tab_props, tab_route, tab_issues = st.tabs(TABS)
    with tab_map:
        map_tab.render(cur, base, routes, route, highlighted)
    with tab_edit:
        edit_tab.render(cfg, base, cur)
    with tab_props:
        proposals_tab.render()
    with tab_route:
        route_tab.render(cur, route)
    with tab_issues:
        issues_tab.render()


if __name__ == "__main__":
    main()
