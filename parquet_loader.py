# Module: parquet_loader.py
# Purpose: Selective column-pruned and row-filtered Parquet loading utilities via PyArrow.

from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow.parquet as pq


def load_parquet_slice(
    parquet_path: Path | str,
    columns: list[str] | None = None,
    genres: list[str] | None = None,
    max_price_usd: float | None = None,
    min_positive_ratio: float | None = None,
    exclude_playtests: bool = False,
) -> pd.DataFrame:
    """
    Loads only requested columns and matching rows directly from a Parquet file
    using PyArrow column projection and row-group predicate pushdown.
    """
    path = Path(parquet_path)
    if not path.exists():
        raise FileNotFoundError(f"Parquet dataset not found: {path}")

    schema_names = set(pq.read_schema(path).names)

    # Ensure filter columns are available if post-filtering is needed
    requested_cols: list[str] | None = None
    extra_cols: list[str] = []
    if columns is not None:
        requested_cols = [c for c in columns if c in schema_names]
        if exclude_playtests and "is_playtest_or_demo" in schema_names and "is_playtest_or_demo" not in requested_cols:
            extra_cols.append("is_playtest_or_demo")

    filters: list[tuple[str, str, Any]] = []
    if max_price_usd is not None and "price_usd" in schema_names:
        filters.append(("price_usd", "<=", float(max_price_usd)))
    if min_positive_ratio is not None and "positive_ratio" in schema_names:
        filters.append(("positive_ratio", ">=", float(min_positive_ratio)))
    if genres and "primary_genre" in schema_names:
        filters.append(("primary_genre", "in", list(genres)))

    read_cols = (requested_cols + extra_cols) if requested_cols is not None else None
    df = pd.read_parquet(
        path,
        columns=read_cols,
        filters=filters if filters else None,
        engine="pyarrow",
    )

    if exclude_playtests and "is_playtest_or_demo" in df.columns:
        df = df[~df["is_playtest_or_demo"]].copy()

    if requested_cols is not None:
        df = df[requested_cols]

    return df


def get_parquet_metadata(parquet_path: Path | str) -> dict[str, Any]:
    """Reads row count, row-group count, and schema metadata without loading the dataset into RAM."""
    path = Path(parquet_path)
    if not path.exists():
        raise FileNotFoundError(f"Parquet dataset not found: {path}")

    meta = pq.read_metadata(path)
    return {
        "num_rows": meta.num_rows,
        "num_columns": meta.num_columns,
        "num_row_groups": meta.num_row_groups,
        "file_size_mb": round(path.stat().st_size / (1024 * 1024), 2),
        "columns": list(pq.read_schema(path).names),
    }