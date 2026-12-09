"""Read the site's configuration tables and validation views; clean rows typed into the editor."""
import pandas as pd

from site_map import db, settings
from site_map.tables import CONFIG_TABLES, INT_COLS


def load_config():
    """Read every configuration table for the site. Returns ({table: df}, [errors])."""
    cfg, errors = {}, []
    for table in CONFIG_TABLES:
        df, err = db.try_query(f"SELECT * EXCEPT (site) FROM {settings.fq(table)} WHERE site = :site",
                               settings.site_params())
        if err:
            errors.append(f"`{settings.SCHEMA}.{table}`: {err}")
        else:
            cfg[table] = df.copy()
    return cfg, errors


def load_issues(view):
    """Rows of a validation view for the site, errors first. Returns (df, error_message)."""
    return db.try_query(
        f"SELECT severity, issue, site, item, detail FROM {settings.fq(view)} "
        f"WHERE site = :site OR site IS NULL "
        f"ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, issue, item",
        settings.site_params())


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
