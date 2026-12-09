"""Config issues tab: rows from the site_config_issues / site_config_header_issues validation views."""
import streamlit as st

from site_map import settings
from site_map.site_config import load_issues
from site_map.tables import ISSUE_VIEWS


def render():
    for view, title in ISSUE_VIEWS:
        st.subheader(title)
        df, err = load_issues(view)
        if err:
            st.warning(f"Could not read `{settings.SCHEMA}.{view}`: {err}")
        elif df.empty:
            st.success("No issues.")
        else:
            st.dataframe(df, use_container_width=True, hide_index=True)
