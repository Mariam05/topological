"""Topological site map.

Package layout (data flows top to bottom):

    settings.py     environment variables (schema, site, warehouse) and fq() table naming
    tables.py       configuration table names and which columns the editor exposes
    db.py           SQL warehouse connection, cached reads, writes
    site_config.py  load the site's configuration tables / issue views, clean edited rows
    derive.py       configuration tables -> route paths, nodes, edges (pandas port of the site_map_* views)
    proposals.py    turn session edits into proposal records and store / read them
    dot.py          nodes + edges -> Graphviz DOT text
    ui/             Streamlit pieces: session state, sidebar and one module per tab
"""
