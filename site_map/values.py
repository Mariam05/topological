"""Small helpers for cell values coming out of pandas (None / NaN / str)."""
import pandas as pd


def is_missing(v):
    """True for None and NaN."""
    return v is None or (isinstance(v, float) and pd.isna(v))


def text(v):
    """Value as a trimmed string; '' when missing."""
    return "" if is_missing(v) else str(v).strip()


def is_truthy(v):
    """Boolean value of a cell, treating None / NaN as False."""
    return not is_missing(v) and bool(v)
