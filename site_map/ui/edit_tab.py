"""Edit configuration tab: what-if editing of one table at a time, preview, and 'Save as proposal'."""
import pandas as pd
import streamlit as st

from site_map import db
from site_map.derive import changed_routes, flow_summary, route_pairs
from site_map.dot import build_dot, merge_edges
from site_map.proposals import build_proposal, save_proposal
from site_map.site_config import clean_rows
from site_map.tables import EDITABLE
from site_map.ui import state

ROUTE_STEP_TABLE = "site_config_route_step"
INTRO = ("What-if editing: change a configuration table, apply, and the flow below (and the Map tab) "
         "is rebuilt from your edits. Edits live only in this browser session until you save them as a "
         "proposal; the live configuration only changes once a reviewer approves.")


def render(cfg, base, cur):
    """cfg: saved tables; base / cur: SiteGraph of the saved / edited configuration."""
    state.show_flash()
    st.caption(INTRO)

    selection = _pick_table(state.effective_config(cfg))
    if selection is None:
        return
    label, table, required, current, route_filter, view = selection

    key = f"ed_{table}_{route_filter}_{state.editor_version()}"
    edited = st.data_editor(view.reset_index(drop=True), key=key, column_order=EDITABLE[label][1],
                            column_config=_column_config(cur.nodes), num_rows="dynamic",
                            use_container_width=True, hide_index=True)
    _action_buttons(key, label, table, required, current, route_filter, edited)

    if state.has_draft():
        _show_changes(base, cur)
        _proposal_form(cfg, base, cur)
    _warn_undefined(cur)
    _preview(base, cur, route_filter)


# ---------------------------------------------------------------- table picker and editor
def _pick_table(eff):
    """Table selector (plus route selector for route steps).
    Returns (label, table, required, current_df, route_filter, rows_to_show) or None."""
    c1, c2 = st.columns(2)
    label = c1.selectbox("Configuration to edit", list(EDITABLE))
    table, _, required = EDITABLE[label]
    current = eff[table]
    if table != ROUTE_STEP_TABLE:
        return label, table, required, current, None, current

    routes = sorted(eff["site_config_route"]["route_name"].dropna().unique())
    if not routes:
        st.info("Define a route under 'Routes' first.")
        return None
    route_filter = c2.selectbox("Route", routes)
    view = current[current["route_name"] == route_filter].sort_values("step_no")
    return label, table, required, current, route_filter, view


def _column_config(nodes):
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


def _action_buttons(key, label, table, required, current, route_filter, edited):
    editor_state = st.session_state.get(key) or {}
    pending = any(editor_state.get(k) for k in ("edited_rows", "added_rows", "deleted_rows"))

    b1, b2, b3 = st.columns([1, 1, 3])
    if b1.button("Apply to map", type="primary", disabled=not pending, use_container_width=True):
        _apply_edits(label, table, required, current, route_filter, edited)
    if b2.button("Discard all edits", disabled=not state.has_draft(), use_container_width=True):
        state.discard_edits()
        st.rerun()
    if pending:
        b3.info("You have unapplied edits in this table.")


def _apply_edits(label, table, required, current, route_filter, edited):
    """Store the edited rows in the session draft and rerun so the map is rebuilt."""
    if route_filter is not None:
        edited = edited.assign(route_name=route_filter)
    clean, dropped = clean_rows(edited, required)
    if route_filter is not None:  # the editor only showed one route: keep the other routes' steps
        clean = pd.concat([current[current["route_name"] != route_filter], clean], ignore_index=True)
    state.set_draft_table(table, clean)
    state.set_flash(f"Applied changes to {label}." + (f" Ignored {dropped} incomplete row(s)." if dropped else ""))
    st.rerun()


# ---------------------------------------------------------------- change summary and proposal
def _show_changes(base, cur):
    bpairs, cpairs = merge_edges(base.edges), merge_edges(cur.edges)
    changed, bflow, cflow = changed_routes(base.path, cur.path)
    st.markdown(f"**Changes vs saved configuration:** {len(cpairs.keys() - bpairs.keys())} line(s) added, "
                f"{len(bpairs.keys() - cpairs.keys())} removed, {len(changed)} route(s) changed.")
    if changed:
        st.dataframe(pd.DataFrame([{"route": r, "before": bflow.get(r, "(new route)"), "after": cflow.get(r, "(removed)")}
                                   for r in changed]), use_container_width=True, hide_index=True)


def _proposal_form(cfg, base, cur):
    user = state.current_user()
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
    records = build_proposal(cfg, state.draft(), base.path, cur.path)
    if not records:
        st.warning("Your edits match the saved configuration - nothing to propose.")
        return
    try:
        pid = save_proposal(records, comment.strip(), user)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not save the proposal: {db.short_error(exc)}")
        return
    state.discard_edits()
    db.clear_cache()
    state.set_flash(f"Proposal {pid[:8]} saved for review ({len(records)} table(s)). See the Proposals tab.")
    st.rerun()


# ---------------------------------------------------------------- preview
def _warn_undefined(cur):
    undefined = sorted(set(cur.path["node_id"]) - set(cur.nodes["node_id"]))
    if undefined:
        st.warning("Used in a route but not defined in any configuration table (dashed red outline): "
                   + ", ".join(undefined))


def _preview(base, cur, route_filter):
    st.subheader("Updated flow" if state.has_draft() else "Current flow")
    pairs = None
    if route_filter is not None:
        pairs = route_pairs(cur.path, route_filter)
        st.caption(f"Highlighting **{route_filter}**: " + flow_summary(cur.path).get(route_filter, "(no path)"))
    st.graphviz_chart(build_dot(cur.nodes, cur.edges, cur.node_routes, pairs,
                                state.baseline_edges(base), name="preview"),
                      use_container_width=True)
    st.caption("Green = new line, dashed red = removed line, red line = highlighted route.")
