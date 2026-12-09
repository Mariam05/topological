"""Turn configuration tables into the site graph.

The derive_* functions are pandas ports of the site_map_route_path, site_map_nodes and site_map_edges
views, so an edited (unsaved) configuration renders exactly like the saved one.
"""
from typing import NamedTuple

import pandas as pd

from site_map.values import is_truthy, text

PATH_COLUMNS = ["route_name", "direction", "position", "node_id", "is_header", "next_node_id"]
EDGE_COLUMNS = ["from_node", "to_node", "routes", "route_count"]

# sort keys that put a route's start before, and its end after, every step
START_POS, END_POS = 0.0, 1e6
# where an Out route's element valve is moved to: right after the element (the start)
ELEMENT_VALVE_POS = 0.5


class SiteGraph(NamedTuple):
    nodes: pd.DataFrame        # node_id, node_type, detail, tag, area
    edges: pd.DataFrame        # from_node, to_node, routes, route_count
    path: pd.DataFrame         # one row per (route, position) - see PATH_COLUMNS
    node_routes: dict          # node_id -> sorted list of route names through it


def derive_all(cfg):
    """SiteGraph for a configuration ({table: df})."""
    path = derive_route_path(cfg)
    return SiteGraph(derive_nodes(cfg), derive_edges(path), path, routes_by_node(path))


# ---------------------------------------------------------------- route path
def derive_route_path(cfg):
    """Ordered nodes of every route, with headers inferred between consecutive valves."""
    routes = cfg["site_config_route"]
    steps, last_step_no = _usable_steps(cfg["site_config_route_step"])
    element_valves = _element_valves(routes, steps, last_step_no)
    valve_headers = cfg["site_config_header_valve"].groupby("valve_name")["header_name"].apply(set).to_dict()

    rows = []
    for rt in routes.itertuples(index=False):
        if not text(rt.route_name):
            continue
        route_steps = steps[steps["route_name"] == rt.route_name]
        sequence = _with_headers(_ordered_nodes(rt, route_steps, element_valves), valve_headers)
        for i, (node, is_header) in enumerate(sequence):
            rows.append(dict(route_name=rt.route_name, direction=rt.direction, position=i, node_id=node,
                             is_header=is_header,
                             next_node_id=sequence[i + 1][0] if i + 1 < len(sequence) else None))
    return pd.DataFrame(rows, columns=PATH_COLUMNS)


def _usable_steps(all_steps):
    """Steps with a numeric step_no and a real item (not blank / 'OPEN'), plus each route's last step_no."""
    all_steps = all_steps.copy()
    all_steps["step_no"] = pd.to_numeric(all_steps["step_no"], errors="coerce")
    last_step_no = all_steps.groupby("route_name")["step_no"].max().to_dict()
    steps = all_steps[all_steps["item_name"].map(text).ne("") & all_steps["item_name"].ne("OPEN")
                      & all_steps["step_no"].notna()]
    return steps, last_step_no


def _element_valves(routes, steps, last_step_no):
    """{(element, valve)}: the valve next to each tank/interconnect, i.e. the last step of In routes
    (In routes are listed in flow order)."""
    direction = dict(zip(routes["route_name"], routes["direction"]))
    element = dict(zip(routes["route_name"], routes["element_name"]))
    return {(element[s.route_name], s.item_name) for s in steps.itertuples(index=False)
            if direction.get(s.route_name) == "In" and s.step_no == last_step_no.get(s.route_name)}


def _ordered_nodes(rt, route_steps, element_valves):
    """Node names of one route from start to end (meter -> element for In, element -> meter for Out)."""
    is_in = rt.direction == "In"
    start, end = (rt.meter_name, rt.element_name) if is_in else (rt.element_name, rt.meter_name)
    keyed = [(START_POS, start)]
    for s in route_steps.itertuples(index=False):
        # Out routes can list the element's own valve last; move it next to the element
        moves = rt.direction == "Out" and (rt.element_name, s.item_name) in element_valves
        keyed.append((ELEMENT_VALVE_POS if moves else float(s.step_no), s.item_name))
    keyed.append((END_POS, end))
    return [name for _, name in sorted(keyed, key=lambda x: x[0])]


def _with_headers(sequence, valve_headers):
    """[(node, is_header)]: when two consecutive valves sit on the same header, put the header between them."""
    out = []
    for i, node in enumerate(sequence):
        out.append((node, False))
        if i + 1 < len(sequence):
            common = valve_headers.get(node, set()) & valve_headers.get(sequence[i + 1], set())
            if common:
                out.append((min(common), True))
    return out


# ---------------------------------------------------------------- nodes and edges
def _node_frame(node_id, node_type, detail=None, tag=None, area=None):
    return pd.DataFrame(dict(node_id=node_id, node_type=node_type, detail=detail, tag=tag, area=area))


def derive_nodes(cfg):
    """One row per tank, meter, interconnect, equipment item, parallel path and header."""
    tanks, meters = cfg["site_config_tank"], cfg["site_config_meter"]
    interconnects, equipment = cfg["site_config_interconnect"], cfg["site_config_equipment"]
    headers, parallel = cfg["site_config_header"], cfg["site_config_parallel_path"]

    parts = [
        _node_frame(tanks["tank_name"], "tank", detail=tanks["service"], tag=tanks["volume_tag"]),
        _node_frame(meters["meter_name"], "meter",
                    detail=meters["resettable"].map(lambda v: "resettable" if is_truthy(v) else "not resettable"),
                    tag=meters["volume_tag"]),
        _node_frame(interconnects["interconnect_name"], "interconnect", detail=interconnects["description"]),
        _node_frame(equipment["equipment_name"], equipment["equipment_type"],
                    tag=equipment["scada_tag"], area=equipment["area"]),
    ]
    if len(parallel):
        paths = parallel.groupby("parallel_name")["path_no"].nunique().reset_index()
        parts.append(_node_frame(paths["parallel_name"], "parallel",
                                 detail=paths["path_no"].astype(str) + " alternative paths"))
    parts.append(_node_frame(headers["header_name"], "header", detail=headers["description"]))

    nodes = pd.concat(parts, ignore_index=True).astype(object)
    nodes = nodes.where(nodes.notna(), None)
    nodes = nodes[nodes["node_id"].map(text).ne("")]
    return nodes.sort_values("node_id").reset_index(drop=True)


def derive_edges(path):
    """One row per directed (from, to) step used by at least one route."""
    p = path[path["next_node_id"].notna()]
    if p.empty:
        return pd.DataFrame(columns=EDGE_COLUMNS)
    g = p.groupby(["node_id", "next_node_id"])["route_name"].agg(lambda s: sorted(s)).reset_index()
    g.columns = ["from_node", "to_node", "routes"]
    g["route_count"] = g["routes"].map(len)
    return g


def routes_by_node(path):
    """node_id -> sorted list of the routes that pass through it."""
    node_routes = {}
    for nid, rname in path[["node_id", "route_name"]].drop_duplicates().itertuples(index=False):
        node_routes.setdefault(nid, []).append(rname)
    return {k: sorted(v) for k, v in node_routes.items()}


# ---------------------------------------------------------------- route summaries
def flow_summary(path):
    """route_name -> 'A > B > C'."""
    return {r: " > ".join(g.sort_values("position")["node_id"].astype(str)) for r, g in path.groupby("route_name")}


def changed_routes(base_path, cur_path):
    """(changed route names, base flows, current flows) - routes whose flow differs between two paths."""
    bflow, cflow = flow_summary(base_path), flow_summary(cur_path)
    changed = sorted(r for r in set(bflow) | set(cflow) if bflow.get(r) != cflow.get(r))
    return changed, bflow, cflow


def route_pairs(path, route):
    """Unordered node pairs (sorted tuples) along one route, used to highlight it on the map."""
    rp = path[(path["route_name"] == route) & path["next_node_id"].notna()]
    return {tuple(sorted((a, b))) for a, b in zip(rp["node_id"], rp["next_node_id"])}
