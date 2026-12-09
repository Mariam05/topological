"""Route details tab: every route's path, or the node-by-node detail of the selected route."""
import streamlit as st

from site_map.ui.sidebar import ALL_ROUTES


def render(graph, route):
    if route == ALL_ROUTES:
        _all_routes(graph.path)
    else:
        _one_route(graph, route)


def _all_routes(path):
    summary = (path.groupby(["route_name", "direction"])
               .apply(lambda g: " > ".join(g.sort_values("position")["node_id"]))
               .reset_index(name="path"))
    st.info("Pick a route in the sidebar to see its ordered path.")
    st.dataframe(summary, use_container_width=True, hide_index=True)


def _one_route(graph, route):
    rp = graph.path[graph.path["route_name"] == route].sort_values("position")
    st.subheader(route)
    st.markdown(f"Direction: **{rp['direction'].iloc[0]}**  \n" + " > ".join(rp["node_id"]))
    detail = rp.merge(graph.nodes, on="node_id", how="left")[
        ["position", "node_id", "node_type", "is_header", "tag", "area", "detail"]]
    st.dataframe(detail, use_container_width=True, hide_index=True)
