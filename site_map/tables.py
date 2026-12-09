"""Names of the Unity Catalog tables the app reads and writes, and how the editor shows them."""

# Configuration tables read for the site (all have a `site` column).
CONFIG_TABLES = [
    "site_config_tank", "site_config_meter", "site_config_interconnect", "site_config_equipment",
    "site_config_header", "site_config_header_valve", "site_config_parallel_path",
    "site_config_route", "site_config_route_step",
]

# Validation views shown on the "Config issues" tab: (view, title).
ISSUE_VIEWS = [
    ("site_config_issues", "Configuration issues"),
    ("site_config_header_issues", "Header issues"),
]

# Where "Save as proposal" writes.
PROPOSAL_TABLE = "site_config_proposal"

# Editor label -> (table, columns shown in the editor, columns that must be filled in).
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

# Columns stored as integers.
INT_COLS = {"step_no", "path_no"}

# Columns compared when describing a proposal's row changes. Route steps are edited one route at a
# time, so route_name is added to tell steps of different routes apart.
DIFF_COLS = {table: cols for table, cols, _ in EDITABLE.values()}
DIFF_COLS["site_config_route_step"] = ["route_name", "step_no", "item_name"]
