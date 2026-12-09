"""Proposals tab: read-only list of submitted configuration proposals."""
import streamlit as st

from site_map import settings
from site_map.proposals import load_proposals
from site_map.tables import PROPOSAL_TABLE


def render():
    df, err = load_proposals()
    if err:
        st.warning(f"Could not read `{settings.SCHEMA}.{PROPOSAL_TABLE}`: {err}")
        return
    if df.empty:
        st.info("No proposals yet. Edit the configuration, then use 'Save as proposal'.")
        return
    st.caption(f"{df['proposal_id'].nunique()} proposal(s), "
               f"{df.loc[df['status'] == 'pending', 'proposal_id'].nunique()} pending.")
    for pid, rows in df.groupby("proposal_id", sort=False):
        _proposal(pid, rows)


def _proposal(pid, rows):
    """One expander per proposal; `rows` has one row per edited table."""
    first = rows.iloc[0]
    title = (f"{str(first['status']).upper()} - {first['proposed_at']:%Y-%m-%d %H:%M} UTC - "
             f"{first['proposed_by'] or 'unknown'} - {', '.join(rows['table_name'])}")
    with st.expander(title):
        st.markdown(f"**Proposal** `{pid}`  \n**Reason:** {first['comment']}")
        if first["reviewed_by"]:
            st.markdown(f"Reviewed by {first['reviewed_by']} at {first['reviewed_at']}")
        for r in rows.itertuples(index=False):
            st.markdown(f"`{r.table_name}`: {r.change_summary}")
            st.code(r.row_diff or "(no row changes)", language="diff")
