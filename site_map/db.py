"""SQL warehouse access, authenticated as the app's service principal."""
import streamlit as st

from site_map import settings


def _connect():
    from databricks import sql
    from databricks.sdk.core import Config

    cfg = Config()  # app service principal OAuth from the Apps environment
    return sql.connect(
        server_hostname=cfg.host,
        http_path=f"/sql/1.0/warehouses/{settings.WAREHOUSE_ID}",
        credentials_provider=lambda: cfg.authenticate,
    )


@st.cache_data(ttl=300, show_spinner="Querying warehouse...")
def run_query(query, params=None):
    """Run a read query and return a pandas DataFrame (cached for 5 minutes)."""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(query, params or {})
        return cur.fetchall_arrow().to_pandas()


def try_query(query, params=None):
    """Like run_query, but returns (df, error_message) instead of raising."""
    try:
        return run_query(query, params), None
    except Exception as exc:  # noqa: BLE001 - surface any error in the UI
        return None, short_error(exc)


def execute(statement, params=None):
    """Run a write statement (not cached)."""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(statement, params or {})


def clear_cache():
    """Forget cached query results so the next read goes to the warehouse."""
    st.cache_data.clear()


def short_error(exc):
    """First line of an exception message, trimmed for display."""
    return str(exc).splitlines()[0][:400]
