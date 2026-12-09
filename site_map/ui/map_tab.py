"""Map tab: the whole site graph, optionally highlighting one route."""
import streamlit as st

from site_map.dot import build_dot, merge_edges
from site_map.ui import state

LEGEND = ("Legend: brown cylinder = tank, green box = meter bank, purple box = interconnect, "
          "grey rounded box = header (inferred), orange trapezium = pig trap / parallel, "
          "yellow hexagon = valve (dashed = check valve).")


def render(graph, base, routes, route, route_pairs):
    pairs = merge_edges(graph.edges)
    if state.has_draft():
        st.warning("Showing the **edited configuration** (not saved to Unity Catalog). "
                   "Green lines are new, dashed red lines were removed.")
    two_way = sum(p["two_way"] for p in pairs.values())
    st.caption(f"{len(graph.nodes)} nodes, {len(pairs)} lines ({two_way} two-way), "
               f"{len(routes)} routes. Hover a node or line for tags and routes."
               + (f" Highlighting: **{route}**" if route_pairs else ""))
    st.graphviz_chart(build_dot(graph.nodes, graph.edges, graph.node_routes, route_pairs,
                                state.baseline_edges(base), name="site"),
                      use_container_width=True)
    st.caption(LEGEND)
