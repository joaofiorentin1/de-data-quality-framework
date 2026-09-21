"""Thin wrapper around reading source data into pandas DataFrames.

Kept as its own module so swapping the storage format (CSV -> Parquet -> a
warehouse query) later only touches one place.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def load_csv(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Data source not found: {path}")
    return pd.read_csv(path)
