"""Sidebar: refresh, discard edits, route highlight and 'routes through node' lookup."""
import streamlit as st

from site_map import db
from site_map.ui import state

ALL_ROUTES = "All routes"
NO_NODE = "(none)"


def render(graph, routes):
    """Draw the sidebar. Returns the selected route name, or ALL_ROUTES."""
    with st.sidebar:
        st.header("Controls")
        if st.button("Refresh data", use_container_width=True):
            db.clear_cache()
            st.rerun()
        if state.has_draft():
            st.warning("Viewing edited configuration (not saved).")
            if st.button("Discard edits", use_container_width=True):
                state.discard_edits()
                st.rerun()
        route = st.selectbox("Highlight route", [ALL_ROUTES] + routes)
        _routes_through_node(graph)
    return route


def _routes_through_node(graph):
    node = st.selectbox("Routes through node", [NO_NODE] + list(graph.nodes["node_id"]))
    if node == NO_NODE:
        return
    rts = graph.node_routes.get(node, [])
    st.markdown(f"**{len(rts)} route(s) through {node}:**")
    for r in rts:
        st.markdown(f"* {r}")
