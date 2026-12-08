"""Topological - site map of a terminal's piping configuration, with what-if editing (MVP)."""
import os
import re
import uuid
from collections import Counter

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Topological", layout="wide")

# ---------------------------------------------------------------- config
SCHEMA = os.getenv("FLOWMAP_SCHEMA", "").strip()
SITE = os.getenv("FLOWMAP_SITE", "").strip()
WAREHOUSE_ID = os.getenv("DATABRICKS_WAREHOUSE_ID", "").strip()


def validate_config():
    errors = []
    if not re.fullmatch(r"[A-Za-z0-9_]+\.[A-Za-z0-9_]+", SCHEMA):
        errors.append("FLOWMAP_SCHEMA must look like <catalog>.<schema> (letters, digits, underscore).")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", SITE):
        errors.append("FLOWMAP_SITE must be 1-32 letters, digits, '_' or '-'.")
    if not re.fullmatch(r"[A-Za-z0-9]+", WAREHOUSE_ID):
        errors.append("DATABRICKS_WAREHOUSE_ID is missing - add the 'sql-warehouse' app resource.")
    return errors


def fq(view):
    """Fully qualified, back-quoted view name (schema is validated above)."""
    cat, sch = SCHEMA.split(".")
    return f"`{cat}`.`{sch}`.`{view}`"


# ---------------------------------------------------------------- data access
def _connect():
    from databricks import sql
    from databricks.sdk.core import Config

    cfg = Config()  # app service principal OAuth from the Apps environment
    return sql.connect(
        server_hostname=cfg.host,
        http_path=f"/sql/1.0/warehouses/{WAREHOUSE_ID}",
        credentials_provider=lambda: cfg.authenticate,
    )


@st.cache_data(ttl=300, show_spinner="Querying warehouse...")
def run_query(query, params=None):
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(query, params or {})
        return cur.fetchall_arrow().to_pandas()


def execute(statement, params=None):
    """Run a write statement (not cached)."""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(statement, params or {})


def current_user():
    """Email of the signed-in app user (Databricks Apps forwards it in a request header)."""
    try:
        headers = st.context.headers
    except Exception:  # noqa: BLE001 - older Streamlit or no request context
        return None
    return headers.get("X-Forwarded-Email") or headers.get("X-Forwarded-Preferred-Username")


def try_query(query, params=None):
    """Return (df, error_message)."""
    try:
        return run_query(query, params), None
    except Exception as exc:  # noqa: BLE001 - surface any error in the UI
        return None, str(exc).splitlines()[0][:400]


# ---------------------------------------------------------------- configuration tables
CONFIG_TABLES = [
    "site_config_tank", "site_config_meter", "site_config_interconnect", "site_config_equipment",
    "site_config_header", "site_config_header_valve", "site_config_parallel_path",
    "site_config_route", "site_config_route_step",
]
# editor label -> (table, columns shown in the editor, columns that must be filled in)
EDITABLE = {
    "Route steps (valves along a route)": ("site_config_route_step", ["step_no", "item_name"], ["step_no", "item_name"]),
    "Routes": ("site_config_route", ["route_name", "direction", "meter_name", "element_name"],
               ["route_name", "direction", "meter_name", "element_name"]),
    "Header valves": ("site_config_header_valve", ["header_name", "valve_name"], ["header_name", "valve_name"]),
    "Headers": ("site_config_header", ["header_name", "description"], ["header_name"]),
    "Equipment (valves, boosters)": ("site_config_equipment", ["equipment_name", "equipment_type", "scada_tag", "area"],
                                     ["equipment_name", "equipment_type"]),
    "Tanks": ("site_config_tank", ["tank_name", "service", "volume_tag"], ["tank_name"]),
    "Meters": ("site_config_meter", ["meter_name", "resettable", "volume_tag"], ["meter_name"]),
    "Interconnects": ("site_config_interconnect", ["interconnect_name", "description"], ["interconnect_name"]),
    "Parallel paths": ("site_config_parallel_path", ["parallel_name", "path_no", "step_no", "valve_name"],
                       ["parallel_name", "path_no", "valve_name"]),
}
INT_COLS = {"step_no", "path_no"}
PROPOSAL_TABLE = "site_config_proposal"
# columns compared when describing a proposal's row changes
DIFF_COLS = {t: cols for t, cols, _ in EDITABLE.values()}
DIFF_COLS["site_config_route_step"] = ["route_name", "step_no", "item_name"]


def load_config():
    """Read every configuration table for the site. Returns ({table: df}, [errors])."""
    cfg, errors = {}, []
    for t in CONFIG_TABLES:
        df, err = try_query(f"SELECT * EXCEPT (site) FROM {fq(t)} WHERE site = :site", {"site": SITE})
        if err:
            errors.append(f"`{SCHEMA}.{t}`: {err}")
        else:
            cfg[t] = df.copy()
    return cfg, errors


def _s(v):
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


def _truthy(v):
    return v is not None and not (isinstance(v, float) and pd.isna(v)) and bool(v)


# The three derive_* functions are pandas ports of the site_map_route_path, site_map_nodes and
# site_map_edges views, so an edited (unsaved) configuration renders exactly like the saved one.
def derive_route_path(cfg):
    routes = cfg["site_config_route"]
    all_steps = cfg["site_config_route_step"].copy()
    all_steps["step_no"] = pd.to_numeric(all_steps["step_no"], errors="coerce")
    last_no = all_steps.groupby("route_name")["step_no"].max().to_dict()
    steps = all_steps[all_steps["item_name"].map(_s).ne("") & all_steps["item_name"].ne("OPEN")
                      & all_steps["step_no"].notna()]
    direction = dict(zip(routes["route_name"], routes["direction"]))
    element = dict(zip(routes["route_name"], routes["element_name"]))
    # the valve next to each tank/interconnect: last step of In routes (listed in flow order)
    element_valve = {(element[r.route_name], r.item_name) for r in steps.itertuples(index=False)
                     if direction.get(r.route_name) == "In" and r.step_no == last_no.get(r.route_name)}
    valve_headers = cfg["site_config_header_valve"].groupby("valve_name")["header_name"].apply(set).to_dict()
    rows = []
    for rt in routes.itertuples(index=False):
        if not _s(rt.route_name):
            continue
        d = rt.direction
        start, end = (rt.meter_name, rt.element_name) if d == "In" else (rt.element_name, rt.meter_name)
        seq = [(0.0, start)]
        for s in steps[steps["route_name"] == rt.route_name].itertuples(index=False):
            # Out routes can list the element's own valve last; move it next to the element
            pos = 0.5 if d == "Out" and (rt.element_name, s.item_name) in element_valve else float(s.step_no)
            seq.append((pos, s.item_name))
        seq.append((1e6, end))
        seq = [n for _, n in sorted(seq, key=lambda x: x[0])]
        combined = []
        for i, n in enumerate(seq):
            combined.append((n, False))
            if i + 1 < len(seq):
                common = valve_headers.get(n, set()) & valve_headers.get(seq[i + 1], set())
                if common:  # two consecutive valves on the same header -> the header sits between them
                    combined.append((min(common), True))
        for i, (n, is_h) in enumerate(combined):
            rows.append(dict(route_name=rt.route_name, direction=d, position=i, node_id=n, is_header=is_h,
                             next_node_id=combined[i + 1][0] if i + 1 < len(combined) else None))
    return pd.DataFrame(rows, columns=["route_name", "direction", "position", "node_id", "is_header", "next_node_id"])


def derive_nodes(cfg):
    parts = []
    t = cfg["site_config_tank"]
    parts.append(pd.DataFrame(dict(node_id=t["tank_name"], node_type="tank", detail=t["service"], tag=t["volume_tag"], area=None)))
    m = cfg["site_config_meter"]
    parts.append(pd.DataFrame(dict(node_id=m["meter_name"], node_type="meter",
                                   detail=m["resettable"].map(lambda v: "resettable" if _truthy(v) else "not resettable"),
                                   tag=m["volume_tag"], area=None)))
    i = cfg["site_config_interconnect"]
    parts.append(pd.DataFrame(dict(node_id=i["interconnect_name"], node_type="interconnect",
                                   detail=i["description"], tag=None, area=None)))
    e = cfg["site_config_equipment"]
    parts.append(pd.DataFrame(dict(node_id=e["equipment_name"], node_type=e["equipment_type"], detail=None,
                                   tag=e["scada_tag"], area=e["area"])))
    p = cfg["site_config_parallel_path"]
    if len(p):
        g = p.groupby("parallel_name")["path_no"].nunique().reset_index()
        parts.append(pd.DataFrame(dict(node_id=g["parallel_name"], node_type="parallel",
                                       detail=g["path_no"].astype(str) + " alternative paths", tag=None, area=None)))
    h = cfg["site_config_header"]
    parts.append(pd.DataFrame(dict(node_id=h["header_name"], node_type="header", detail=h["description"], tag=None, area=None)))
    nodes = pd.concat(parts, ignore_index=True).astype(object)
    nodes = nodes.where(nodes.notna(), None)
    nodes = nodes[nodes["node_id"].map(_s).ne("")]
    return nodes.sort_values("node_id").reset_index(drop=True)


def derive_edges(path):
    p = path[path["next_node_id"].notna()]
    if p.empty:
        return pd.DataFrame(columns=["from_node", "to_node", "routes", "route_count"])
    g = p.groupby(["node_id", "next_node_id"])["route_name"].agg(lambda s: sorted(s)).reset_index()
    g.columns = ["from_node", "to_node", "routes"]
    g["route_count"] = g["routes"].map(len)
    return g


def derive_all(cfg):
    """(nodes, edges, path, node_routes) for a configuration."""
    path = derive_route_path(cfg)
    node_routes = {}
    for nid, rname in path[["node_id", "route_name"]].drop_duplicates().itertuples(index=False):
        node_routes.setdefault(nid, []).append(rname)
    node_routes = {k: sorted(v) for k, v in node_routes.items()}
    return derive_nodes(cfg), derive_edges(path), path, node_routes


def clean_rows(df, required):
    """Trim text, coerce integer columns, drop rows missing a required value. Returns (df, dropped)."""
    df = df.copy()
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].map(lambda v: (v.strip() or None) if isinstance(v, str) else v)
    for c in INT_COLS & set(df.columns):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    ok = df[required].notna().all(axis=1)
    df = df[ok].copy()
    for c in INT_COLS & set(df.columns):
        if df[c].notna().all():
            df[c] = df[c].astype(int)
    return df.reset_index(drop=True), int((~ok).sum())


def flow_summary(path):
    """route_name -> 'A > B > C'."""
    return {r: " > ".join(g.sort_values("position")["node_id"].astype(str)) for r, g in path.groupby("route_name")}


# ---------------------------------------------------------------- proposals
def row_diff(before, after, cols):
    """(removed, added) rows as readable strings, comparing only `cols`."""
    def fmt(df):
        cols_ = [c for c in cols if c in df.columns]
        return Counter(" | ".join(f"{c}={_s(v)}" for c, v in zip(cols_, row))
                       for row in df[cols_].itertuples(index=False))
    b, a = fmt(before), fmt(after)
    return sorted((b - a).elements()), sorted((a - b).elements())


def build_proposal(cfg, draft, base_path, cur_path):
    """One record per edited table that really differs from the saved configuration."""
    bflow, cflow = flow_summary(base_path), flow_summary(cur_path)
    changed = sorted(r for r in set(bflow) | set(cflow) if bflow.get(r) != cflow.get(r))
    records = []
    for t, df in sorted(draft.items()):
        removed, added = row_diff(cfg[t], df, DIFF_COLS[t])
        if not removed and not added:
            continue
        records.append(dict(
            table_name=t,
            change_summary=(f"{len(added)} row(s) added, {len(removed)} removed in {t}. "
                            f"Routes whose flow changed: {', '.join(changed) or 'none'}"),
            row_diff="\n".join(["- " + x for x in removed] + ["+ " + x for x in added]),
            proposed_rows=df.to_json(orient="records", date_format="iso"),
        ))
    return records


def save_proposal(records, comment, user):
    """Insert all records of one proposal in a single statement. Returns the proposal id."""
    pid = str(uuid.uuid4())
    params = {"pid": pid, "site": SITE, "user": user, "comment": comment}
    values = []
    for i, r in enumerate(records):
        values.append(f"(:pid, :site, :t{i}, 'pending', :user, current_timestamp(), :comment, :s{i}, :d{i}, :r{i})")
        params.update({f"t{i}": r["table_name"], f"s{i}": r["change_summary"],
                       f"d{i}": r["row_diff"], f"r{i}": r["proposed_rows"]})
    execute(f"INSERT INTO {fq(PROPOSAL_TABLE)} (proposal_id, site, table_name, status, proposed_by, proposed_at, "
            f"comment, change_summary, row_diff, proposed_rows) VALUES " + ", ".join(values), params)
    return pid


# ---------------------------------------------------------------- DOT builder
STYLES = {
    "tank": dict(shape="cylinder", style="filled", fillcolor="#8B5A2B", fontcolor="white", width="1.3", height="1.0"),
    "meter": dict(shape="box", style="filled", fillcolor="#2E8B57", fontcolor="white"),
    "interconnect": dict(shape="box", style="filled", fillcolor="#6A3D9A", fontcolor="white"),
    "header": dict(shape="box", style="rounded,filled", fillcolor="#9E9E9E", fontcolor="white", width="2.2"),
    "parallel": dict(shape="trapezium", style="filled", fillcolor="#F28C28", fontcolor="black"),
    "valve": dict(shape="hexagon", style="filled", fillcolor="#FFD92F", fontsize="9", height="0.3", margin="0.02"),
    "checkvalve": dict(shape="hexagon", style="filled,dashed", fillcolor="#FFD92F", fontsize="9", height="0.3", margin="0.02"),
    "booster": dict(shape="circle", style="filled", fillcolor="#80B1D3", fontsize="9"),
}
FADED = dict(fillcolor="#EEEEEE", fontcolor="#AAAAAA", color="#CCCCCC")
HIGHLIGHT_EDGE = 'color="#D62728" penwidth=3'
FADED_EDGE = 'color="#DDDDDD"'
ADDED_EDGE = 'color="#2CA02C" penwidth=3'
REMOVED_EDGE = 'style=dashed color="#D62728" penwidth=2'
UNDEFINED = dict(shape="hexagon", style="filled,dashed", fillcolor="#FFFFFF", color="#D62728", fontcolor="#D62728",
                 fontsize="9", height="0.3", margin="0.02")


def q(text):
    """Quote a string for DOT."""
    s = "" if text is None or (isinstance(text, float) and pd.isna(text)) else str(text)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def merge_edges(edges):
    """One entry per unordered node pair: (a, b) -> {two_way, routes}."""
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


def build_dot(nodes, edges, node_routes, route_pairs=None, base_edges=None, name="site"):
    """route_pairs: set of unordered pairs (sorted tuples) for the selected route, or None for all.
    base_edges: edges of the saved configuration; when given, new lines are green and removed lines dashed red."""
    route_nodes = {n for pair in route_pairs for n in pair} if route_pairs else None
    pairs = merge_edges(edges)
    base_pairs = merge_edges(base_edges) if base_edges is not None else pairs
    added = set(pairs) - set(base_pairs)
    removed = {k: p for k, p in base_pairs.items() if k not in pairs}
    lines = [
        f"digraph {name} {{",
        '  graph [rankdir=LR splines=true nodesep=0.35 ranksep=0.6 fontname="Helvetica" bgcolor="white"];',
        '  node [fontname="Helvetica" fontsize=10 penwidth=1];',
        '  edge [arrowsize=0.6 color="#555555"];',
    ]
    for n in nodes.itertuples(index=False):
        style = dict(STYLES.get(n.node_type, STYLES["valve"]))
        label = n.node_id
        if n.node_type == "tank" and n.detail:
            label = f"{n.node_id}\n{n.detail}"
        tip = [f"{n.node_id} ({n.node_type})"]
        if n.tag:
            tip.append(f"tag: {n.tag}")
        if n.area:
            tip.append(f"area: {n.area}")
        if n.detail and n.node_type != "tank":
            tip.append(str(n.detail))
        rts = node_routes.get(n.node_id, [])
        tip.append(f"routes ({len(rts)}): " + "; ".join(rts) if rts else "routes: none")
        if route_nodes is not None and n.node_id not in route_nodes:
            style.update(FADED)
        attrs = " ".join(f"{k}={q(v)}" for k, v in style.items())
        lines.append(f"  {q(n.node_id)} [label={q(label)} tooltip={q(chr(10).join(tip))} {attrs}];")

    # nodes used by a route (or a removed line) that no configuration table defines
    known = set(nodes["node_id"])
    for nid in sorted({x for k in list(pairs) + list(removed) for x in k} - known):
        style = dict(UNDEFINED)
        if route_nodes is not None and nid not in route_nodes:
            style.update(FADED)
        rts = node_routes.get(nid, [])
        tip = f"{nid}\nnot defined in any configuration table\nroutes: " + ("; ".join(rts) if rts else "none")
        attrs = " ".join(f"{k}={q(v)}" for k, v in style.items())
        lines.append(f"  {q(nid)} [label={q(nid)} tooltip={q(tip)} {attrs}];")

    for key, p in pairs.items():
        a, b = p["dir"]
        tip = a + (' <-> ' if p['two_way'] else ' -> ') + b + (" (new)" if key in added else "")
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
    for key, p in removed.items():
        a, b = p["dir"]
        lines.append(f"  {q(a)} -> {q(b)} [tooltip={q('removed: ' + a + ' - ' + b)} {REMOVED_EDGE}];")
    lines.append("}")
    return "\n".join(lines)


# ---------------------------------------------------------------- UI
def init_state():
    st.session_state.setdefault("draft", {})        # table -> edited (unsaved) dataframe
    st.session_state.setdefault("editor_ver", 0)     # bump to reset every data editor
    st.session_state.setdefault("flash", None)


def effective_config(cfg):
    return {t: st.session_state.draft.get(t, df) for t, df in cfg.items()}


def discard_edits():
    st.session_state.draft = {}
    st.session_state.editor_ver += 1


def column_config(nodes):
    fixed = {"tank", "meter", "interconnect", "header", "parallel"}
    eq_types = sorted({"valve", "checkvalve", "booster"}
                      | {t for t in nodes["node_type"].dropna() if t not in fixed})
    return {
        "step_no": st.column_config.NumberColumn("step_no", min_value=0, step=1, required=True),
        "path_no": st.column_config.NumberColumn("path_no", min_value=0, step=1),
        "item_name": st.column_config.TextColumn("item_name (valve / node)", required=True),
        "direction": st.column_config.SelectboxColumn("direction", options=["In", "Out"], required=True),
        "equipment_type": st.column_config.SelectboxColumn("equipment_type", options=eq_types),
        "resettable": st.column_config.CheckboxColumn("resettable"),
    }


def show_changes(base, cur):
    bpairs, cpairs = merge_edges(base[1]), merge_edges(cur[1])
    bflow, cflow = flow_summary(base[2]), flow_summary(cur[2])
    changed = sorted(r for r in set(bflow) | set(cflow) if bflow.get(r) != cflow.get(r))
    st.markdown(f"**Changes vs saved configuration:** {len(cpairs.keys() - bpairs.keys())} line(s) added, "
                f"{len(bpairs.keys() - cpairs.keys())} removed, {len(changed)} route(s) changed.")
    if changed:
        st.dataframe(pd.DataFrame([{"route": r, "before": bflow.get(r, "(new route)"), "after": cflow.get(r, "(removed)")}
                                   for r in changed]), use_container_width=True, hide_index=True)


def edit_tab(cfg, base, cur):
    nodes, edges, path, node_routes = cur
    eff = effective_config(cfg)
    if st.session_state.flash:
        st.success(st.session_state.flash)
        st.session_state.flash = None
    st.caption("What-if editing: change a configuration table, apply, and the flow below (and the Map tab) "
               "is rebuilt from your edits. Edits live only in this browser session until you save them as a "
               "proposal; the live configuration only changes once a reviewer approves.")

    c1, c2 = st.columns(2)
    label = c1.selectbox("Configuration to edit", list(EDITABLE))
    table, show_cols, required = EDITABLE[label]
    current = eff[table]
    route_filter = None
    if table == "site_config_route_step":
        rts = sorted(eff["site_config_route"]["route_name"].dropna().unique())
        if not rts:
            st.info("Define a route under 'Routes' first.")
            return
        route_filter = c2.selectbox("Route", rts)
        view = current[current["route_name"] == route_filter].sort_values("step_no")
    else:
        view = current

    key = f"ed_{table}_{route_filter}_{st.session_state.editor_ver}"
    edited = st.data_editor(view.reset_index(drop=True), key=key, column_order=show_cols,
                            column_config=column_config(nodes), num_rows="dynamic",
                            use_container_width=True, hide_index=True)
    state = st.session_state.get(key) or {}
    pending = any(state.get(k) for k in ("edited_rows", "added_rows", "deleted_rows"))

    b1, b2, b3 = st.columns([1, 1, 3])
    if b1.button("Apply to map", type="primary", disabled=not pending, use_container_width=True):
        if route_filter is not None:
            edited = edited.assign(route_name=route_filter)
        clean, dropped = clean_rows(edited, required)
        if route_filter is not None:
            clean = pd.concat([current[current["route_name"] != route_filter], clean], ignore_index=True)
        st.session_state.draft[table] = clean
        st.session_state.editor_ver += 1
        st.session_state.flash = (f"Applied changes to {label}."
                                  + (f" Ignored {dropped} incomplete row(s)." if dropped else ""))
        st.rerun()
    if b2.button("Discard all edits", disabled=not st.session_state.draft, use_container_width=True):
        discard_edits()
        st.rerun()
    if pending:
        b3.info("You have unapplied edits in this table.")

    if st.session_state.draft:
        show_changes(base, cur)
        proposal_form(cfg, base, cur)
    undefined = sorted(set(path["node_id"]) - set(nodes["node_id"]))
    if undefined:
        st.warning("Used in a route but not defined in any configuration table (dashed red outline): "
                   + ", ".join(undefined))

    st.subheader("Updated flow" if st.session_state.draft else "Current flow")
    route_pairs = None
    if route_filter is not None:
        rp = path[(path["route_name"] == route_filter) & path["next_node_id"].notna()]
        route_pairs = {tuple(sorted((a, b))) for a, b in zip(rp["node_id"], rp["next_node_id"])}
        st.caption(f"Highlighting **{route_filter}**: " + flow_summary(path).get(route_filter, "(no path)"))
    st.graphviz_chart(build_dot(nodes, edges, node_routes, route_pairs,
                                base[1] if st.session_state.draft else None, name="preview"),
                      use_container_width=True)
    st.caption("Green = new line, dashed red = removed line, red line = highlighted route.")


def proposal_form(cfg, base, cur):
    user = current_user()
    with st.form("proposal", clear_on_submit=False):
        st.markdown("**Submit these edits for review.** A reviewer approves them before the live configuration changes.")
        comment = st.text_area("Reason for the change (required)", max_chars=2000)
        st.caption(f"Submitting as {user or 'unknown user'}.")
        submitted = st.form_submit_button("Save as proposal", type="primary")
    if not submitted:
        return
    if not comment.strip():
        st.error("Please give a reason for the change.")
        return
    records = build_proposal(cfg, st.session_state.draft, base[2], cur[2])
    if not records:
        st.warning("Your edits match the saved configuration - nothing to propose.")
        return
    try:
        pid = save_proposal(records, comment.strip(), user)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not save the proposal: {str(exc).splitlines()[0][:400]}")
        return
    discard_edits()
    st.cache_data.clear()
    st.session_state.flash = (f"Proposal {pid[:8]} saved for review ({len(records)} table(s)). "
                              "See the Proposals tab.")
    st.rerun()


def proposals_tab(params):
    df, err = try_query(
        f"SELECT proposal_id, status, proposed_by, proposed_at, comment, table_name, change_summary, row_diff, "
        f"reviewed_by, reviewed_at FROM {fq(PROPOSAL_TABLE)} WHERE site = :site ORDER BY proposed_at DESC, table_name",
        params)
    if err:
        st.warning(f"Could not read `{SCHEMA}.{PROPOSAL_TABLE}`: {err}")
        return
    if df.empty:
        st.info("No proposals yet. Edit the configuration, then use 'Save as proposal'.")
        return
    st.caption(f"{df['proposal_id'].nunique()} proposal(s), "
               f"{df.loc[df['status'] == 'pending', 'proposal_id'].nunique()} pending.")
    for pid, g in df.groupby("proposal_id", sort=False):
        first = g.iloc[0]
        title = (f"{str(first['status']).upper()} - {first['proposed_at']:%Y-%m-%d %H:%M} UTC - "
                 f"{first['proposed_by'] or 'unknown'} - {', '.join(g['table_name'])}")
        with st.expander(title):
            st.markdown(f"**Proposal** `{pid}`  \n**Reason:** {first['comment']}")
            if first["reviewed_by"]:
                st.markdown(f"Reviewed by {first['reviewed_by']} at {first['reviewed_at']}")
            for r in g.itertuples(index=False):
                st.markdown(f"`{r.table_name}`: {r.change_summary}")
                st.code(r.row_diff or "(no row changes)", language="diff")


def main():
    st.title("Topological")
    errors = validate_config()
    if errors:
        for e in errors:
            st.error(e)
        st.stop()
    st.caption(f"Site **{SITE}** - site map built from `{SCHEMA}` configuration tables (proof of concept)")
    init_state()

    params = {"site": SITE}
    cfg, load_errors = load_config()
    for err in load_errors:
        st.error(f"Query failed: {err}")
    if load_errors:
        st.stop()

    base = derive_all(cfg)
    cur = derive_all(effective_config(cfg)) if st.session_state.draft else base
    nodes, edges, path, node_routes = cur
    routes = sorted(path["route_name"].unique())

    # ---- sidebar
    with st.sidebar:
        st.header("Controls")
        if st.button("Refresh data", use_container_width=True):
            st.cache_data.clear()
            st.rerun()
        if st.session_state.draft:
            st.warning("Viewing edited configuration (not saved).")
            if st.button("Discard edits", use_container_width=True):
                discard_edits()
                st.rerun()
        route = st.selectbox("Highlight route", ["All routes"] + routes)
        node = st.selectbox("Routes through node", ["(none)"] + list(nodes["node_id"]))
        if node != "(none)":
            rts = node_routes.get(node, [])
            st.markdown(f"**{len(rts)} route(s) through {node}:**")
            for r in rts:
                st.markdown(f"* {r}")

    route_pairs = None
    if route != "All routes":
        rp = path[(path["route_name"] == route) & path["next_node_id"].notna()]
        route_pairs = {tuple(sorted((a, b))) for a, b in zip(rp["node_id"], rp["next_node_id"])}

    tab_map, tab_edit, tab_props, tab_route, tab_issues = st.tabs(
        ["Map", "Edit configuration", "Proposals", "Route details", "Config issues"])

    with tab_map:
        pairs = merge_edges(edges)
        if st.session_state.draft:
            st.warning("Showing the **edited configuration** (not saved to Unity Catalog). "
                       "Green lines are new, dashed red lines were removed.")
        st.caption(f"{len(nodes)} nodes, {len(pairs)} lines ({sum(p['two_way'] for p in pairs.values())} two-way), "
                   f"{len(routes)} routes. Hover a node or line for tags and routes."
                   + (f" Highlighting: **{route}**" if route_pairs else ""))
        st.graphviz_chart(build_dot(nodes, edges, node_routes, route_pairs,
                                    base[1] if st.session_state.draft else None, name="site"),
                          use_container_width=True)
        st.caption("Legend: brown cylinder = tank, green box = meter bank, purple box = interconnect, "
                   "grey rounded box = header (inferred), orange trapezium = pig trap / parallel, "
                   "yellow hexagon = valve (dashed = check valve).")

    with tab_edit:
        edit_tab(cfg, base, cur)

    with tab_props:
        proposals_tab(params)

    with tab_route:
        if route == "All routes":
            summary = (path.groupby(["route_name", "direction"])
                       .apply(lambda g: " > ".join(g.sort_values("position")["node_id"]))
                       .reset_index(name="path"))
            st.info("Pick a route in the sidebar to see its ordered path.")
            st.dataframe(summary, use_container_width=True, hide_index=True)
        else:
            rp = path[path["route_name"] == route].sort_values("position")
            st.subheader(route)
            st.markdown(f"Direction: **{rp['direction'].iloc[0]}**  \n" + " > ".join(rp["node_id"]))
            detail = rp.merge(nodes, on="node_id", how="left")[
                ["position", "node_id", "node_type", "is_header", "tag", "area", "detail"]]
            st.dataframe(detail, use_container_width=True, hide_index=True)

    with tab_issues:
        for view, title in [("site_config_issues", "Configuration issues"),
                            ("site_config_header_issues", "Header issues")]:
            st.subheader(title)
            df, err = try_query(
                f"SELECT severity, issue, site, item, detail FROM {fq(view)} "
                f"WHERE site = :site OR site IS NULL "
                f"ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, issue, item", params)
            if err:
                st.warning(f"Could not read `{SCHEMA}.{view}`: {err}")
            elif df.empty:
                st.success("No issues.")
            else:
                st.dataframe(df, use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
