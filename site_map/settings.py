"""App settings read from environment variables (set in app.yaml)."""
import os
import re

SCHEMA = os.getenv("FLOWMAP_SCHEMA", "").strip()
SITE = os.getenv("FLOWMAP_SITE", "").strip()
WAREHOUSE_ID = os.getenv("DATABRICKS_WAREHOUSE_ID", "").strip()


def validate():
    """Return a list of problems with the settings (empty when everything is fine)."""
    errors = []
    if not re.fullmatch(r"[A-Za-z0-9_]+\.[A-Za-z0-9_]+", SCHEMA):
        errors.append("FLOWMAP_SCHEMA must look like <catalog>.<schema> (letters, digits, underscore).")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", SITE):
        errors.append("FLOWMAP_SITE must be 1-32 letters, digits, '_' or '-'.")
    if not re.fullmatch(r"[A-Za-z0-9]+", WAREHOUSE_ID):
        errors.append("DATABRICKS_WAREHOUSE_ID is missing - add the 'sql-warehouse' app resource.")
    return errors


def fq(table):
    """Fully qualified, back-quoted table/view name (SCHEMA is checked by validate())."""
    cat, sch = SCHEMA.split(".")
    return f"`{cat}`.`{sch}`.`{table}`"


def site_params():
    """Query parameters shared by every site-scoped query."""
    return {"site": SITE}
