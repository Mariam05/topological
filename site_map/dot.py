"""Build Graphviz DOT text for the site map."""
from site_map.values import is_missing

# ---------------------------------------------------------------- styles
NODE_STYLES = {
    "tank": dict(shape="cylinder", style="filled", fillcolor="#8B5A2B", fontcolor="white", width="1.3", height="1.0"),
    "meter": dict(shape="box", style="filled", fillcolor="#2E8B57", fontcolor="white"),
    "interconnect": dict(shape="box", style="filled", fillcolor="#6A3D9A", fontcolor="white"),
    "header": dict(shape="box", style="rounded,filled", fillcolor="#9E9E9E", fontcolor="white", width="2.2"),
    "parallel": dict(shape="trapezium", style="filled", fillcolor="#F28C28", fontcolor="black"),
    "valve": dict(shape="hexagon", style="filled", fillcolor="#FFD92F", fontsize="9", height="0.3", margin="0.02"),
    "checkvalve": dict(shape="hexagon", style="filled,dashed", fillcolor="#FFD92F", fontsize="9", height="0.3", margin="0.02"),
    "booster": dict(shape="circle", style="filled", fillcolor="#80B1D3", fontsize="9"),
}
DEFAULT_NODE_STYLE = NODE_STYLES["valve"]
UNDEFINED_NODE_STYLE = dict(shape="hexagon", style="filled,dashed", fillcolor="#FFFFFF", color="#D62728",
                            fontcolor="#D62728", fontsize="9", height="0.3", margin="0.02")
FADED_NODE = dict(fillcolor="#EEEEEE", fontcolor="#AAAAAA", color="#CCCCCC")

HIGHLIGHT_EDGE = 'color="#D62728" penwidth=3'
FADED_EDGE = 'color="#DDDDDD"'
ADDED_EDGE = 'color="#2CA02C" penwidth=3'
REMOVED_EDGE = 'style=dashed color="#D62728" penwidth=2'

GRAPH_HEADER = [
    '  graph [rankdir=LR splines=true nodesep=0.35 ranksep=0.6 fontname="Helvetica" bgcolor="white"];',
    '  node [fontname="Helvetica" fontsize=10 penwidth=1];',
    '  edge [arrowsize=0.6 color="#555555"];',
]


# ---------------------------------------------------------------- helpers
def q(value):
    """Quote a value for DOT."""
    s = "" if is_missing(value) else str(value)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def _attrs(style):
    return " ".join(f"{k}={q(v)}" for k, v in style.items())


def merge_edges(edges):
    """One entry per unordered node pair: (a, b) -> {dir, two_way, routes}."""
    pairs = {}
    for r in edges.itertuples(index=False):
        key = tuple(sorted((r.from_node, r.to_node)))
        routes = set(r.routes) if r.routes is not None else set()
        if key in pairs:
            p = pairs[key]
            p["routes"] |= routes
            if (r.from_node, r.to_node) != p["dir"]:
                p["two_way"] = True
        else:
            pairs[key] = {"dir": (r.from_node, r.to_node), "two_way": False, "routes": routes}
    return pairs


def _routes_text(node_routes, node_id, with_count):
    rts = node_routes.get(node_id, [])
    if not rts:
        return "routes: none"
    return (f"routes ({len(rts)}): " if with_count else "routes: ") + "; ".join(rts)


# ---------------------------------------------------------------- DOT sections
def _node_lines(nodes, node_routes, route_nodes):
    """Nodes defined in the configuration tables."""
    lines = []
    for n in nodes.itertuples(index=False):
        style = dict(NODE_STYLES.get(n.node_type, DEFAULT_NODE_STYLE))
        label = f"{n.node_id}\n{n.detail}" if n.node_type == "tank" and n.detail else n.node_id
        tip = [f"{n.node_id} ({n.node_type})"]
        if n.tag:
            tip.append(f"tag: {n.tag}")
        if n.area:
            tip.append(f"area: {n.area}")
        if n.detail and n.node_type != "tank":
            tip.append(str(n.detail))
        tip.append(_routes_text(node_routes, n.node_id, with_count=True))
        if route_nodes is not None and n.node_id not in route_nodes:
            style.update(FADED_NODE)
        lines.append(f"  {q(n.node_id)} [label={q(label)} tooltip={q(chr(10).join(tip))} {_attrs(style)}];")
    return lines


def _undefined_node_lines(nodes, pairs, removed, node_routes, route_nodes):
    """Nodes used by a route (or a removed line) that no configuration table defines."""
    known = set(nodes["node_id"])
    used = {x for key in list(pairs) + list(removed) for x in key}
    lines = []
    for nid in sorted(used - known):
        style = dict(UNDEFINED_NODE_STYLE)
        if route_nodes is not None and nid not in route_nodes:
            style.update(FADED_NODE)
        tip = f"{nid}\nnot defined in any configuration table\n" + _routes_text(node_routes, nid, with_count=False)
        lines.append(f"  {q(nid)} [label={q(nid)} tooltip={q(tip)} {_attrs(style)}];")
    return lines


def _edge_lines(pairs, added, route_pairs):
    """Current lines: highlighted (selected route), green (new), faded (other routes) or default."""
    lines = []
    for key, p in pairs.items():
        a, b = p["dir"]
        tip = a + (" <-> " if p["two_way"] else " -> ") + b + (" (new)" if key in added else "")
        attrs = [f"tooltip={q(tip + chr(10) + chr(10).join(sorted(p['routes'])))}"]
        if p["two_way"]:
            attrs.append("dir=both")
        if route_pairs is not None and key in route_pairs:
            attrs.append(HIGHLIGHT_EDGE)
        elif key in added:
            attrs.append(ADDED_EDGE)
        elif route_pairs is not None:
            attrs.append(FADED_EDGE)
        lines.append(f"  {q(a)} -> {q(b)} [{' '.join(attrs)}];")
    return lines


def _removed_edge_lines(removed):
    """Lines in the saved configuration that the edits removed (dashed red)."""
    lines = []
    for p in removed.values():
        a, b = p["dir"]
        lines.append(f"  {q(a)} -> {q(b)} [tooltip={q('removed: ' + a + ' - ' + b)} {REMOVED_EDGE}];")
    return lines


# ---------------------------------------------------------------- public
def build_dot(nodes, edges, node_routes, route_pairs=None, base_edges=None, name="site"):
    """DOT text for the site map.

    route_pairs: unordered node pairs (sorted tuples) of the selected route, or None for all routes.
    base_edges: edges of the saved configuration; when given, new lines are green and removed lines dashed red.
    """
    route_nodes = {n for pair in route_pairs for n in pair} if route_pairs else None
    pairs = merge_edges(edges)
    base_pairs = merge_edges(base_edges) if base_edges is not None else pairs
    added = set(pairs) - set(base_pairs)
    removed = {k: p for k, p in base_pairs.items() if k not in pairs}

    lines = [f"digraph {name} {{", *GRAPH_HEADER]
    lines += _node_lines(nodes, node_routes, route_nodes)
    lines += _undefined_node_lines(nodes, pairs, removed, node_routes, route_nodes)
    lines += _edge_lines(pairs, added, route_pairs)
    lines += _removed_edge_lines(removed)
    lines.append("}")
    return "\n".join(lines)
