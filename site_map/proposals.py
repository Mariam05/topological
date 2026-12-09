"""Configuration change proposals: build them from session edits, store them, read them back."""
import uuid
from collections import Counter

from site_map import db, settings
from site_map.derive import changed_routes
from site_map.tables import DIFF_COLS, PROPOSAL_TABLE
from site_map.values import text


def row_diff(before, after, cols):
    """(removed, added) rows as readable strings, comparing only `cols`."""
    def as_lines(df):
        present = [c for c in cols if c in df.columns]
        return Counter(" | ".join(f"{c}={text(v)}" for c, v in zip(present, row))
                       for row in df[present].itertuples(index=False))
    b, a = as_lines(before), as_lines(after)
    return sorted((b - a).elements()), sorted((a - b).elements())


def build_proposal(cfg, draft, base_path, cur_path):
    """One record per edited table that really differs from the saved configuration."""
    changed, _, _ = changed_routes(base_path, cur_path)
    records = []
    for table, df in sorted(draft.items()):
        removed, added = row_diff(cfg[table], df, DIFF_COLS[table])
        if not removed and not added:
            continue
        records.append(dict(
            table_name=table,
            change_summary=(f"{len(added)} row(s) added, {len(removed)} removed in {table}. "
                            f"Routes whose flow changed: {', '.join(changed) or 'none'}"),
            row_diff="\n".join(["- " + x for x in removed] + ["+ " + x for x in added]),
            proposed_rows=df.to_json(orient="records", date_format="iso"),
        ))
    return records


def save_proposal(records, comment, user):
    """Insert all records of one proposal in a single statement. Returns the proposal id."""
    pid = str(uuid.uuid4())
    params = {"pid": pid, "site": settings.SITE, "user": user, "comment": comment}
    values = []
    for i, r in enumerate(records):
        values.append(f"(:pid, :site, :t{i}, 'pending', :user, current_timestamp(), :comment, :s{i}, :d{i}, :r{i})")
        params.update({f"t{i}": r["table_name"], f"s{i}": r["change_summary"],
                       f"d{i}": r["row_diff"], f"r{i}": r["proposed_rows"]})
    db.execute(f"INSERT INTO {settings.fq(PROPOSAL_TABLE)} (proposal_id, site, table_name, status, proposed_by, "
               f"proposed_at, comment, change_summary, row_diff, proposed_rows) VALUES " + ", ".join(values), params)
    return pid


def load_proposals():
    """All proposal rows for the site, newest first. Returns (df, error_message)."""
    return db.try_query(
        f"SELECT proposal_id, status, proposed_by, proposed_at, comment, table_name, change_summary, row_diff, "
        f"reviewed_by, reviewed_at FROM {settings.fq(PROPOSAL_TABLE)} WHERE site = :site "
        f"ORDER BY proposed_at DESC, table_name",
        settings.site_params())
