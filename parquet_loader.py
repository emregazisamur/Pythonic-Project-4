# Module: parquet_loader.py
# Open task pool: Any team member can implement this bonus module.
# Purpose: Reads ONLY the required columns and filtered rows from the large cleaned Parquet dataset
#          without loading the full 154k+ row dataset into memory.
# Lecture Concepts (Week 12): Slides 21 & 22 (Selective Parquet column projection and predicate pushdown).

from pathlib import Path
import pandas as pd


def load_parquet_slice(
    parquet_path: Path,
    columns: list[str],
    genres: list[str] | None = None,
    max_price_usd: float | None = None,
) -> pd.DataFrame:
    """
    Purpose: Loads only the specified columns and matching rows from cleaned_games.parquet using PyArrow filters.
    Args:
        parquet_path (Path): Path to data/processed/cleaned_games.parquet.
        columns (list[str]): Exact subset of columns required by the caller.
        genres (list[str] | None): Optional list of primary_genre values for row-level pushdown filtering.
        max_price_usd (float | None): Optional upper bound on price_usd.
    Returns:
        pd.DataFrame: Projected and filtered DataFrame slice.
    Raises:
        FileNotFoundError: If parquet_path does not exist.
    Lecture Concept: Week 12 Slide 21 (pd.read_parquet(path, columns=[...], filters=[...])).
    """
    ...


def compute_genre_coverage_stats(parquet_path: Path, min_measured_samples: int = 20) -> pd.DataFrame:
    """
    Purpose: Reads only ['primary_genre', 'avg_playtime_minutes', 'price_usd'] from Parquet and computes
    total size, valid count, coverage percentage (count / size), median, mean, and eligibility flag.
    Args:
        parquet_path (Path): Path to cleaned_games.parquet.
        min_measured_samples (int): Minimum non-null playtime readings required for reliable mean/median display.
    Returns:
        pd.DataFrame: Per-genre summary table with sample coverage and eligibility status.
    Lecture Concept: Week 12 Slides 23, 24 & 29 (size vs count coverage & minimum sample reporting rule).
    """
    ...


def benchmark_csv_vs_parquet(raw_csv_path: Path, parquet_path: Path, columns: list[str]) -> dict[str, float]:
    """
    Purpose: Compares file size (MB) and read time (ms) between full raw CSV ingestion and selective Parquet reading.
    Args:
        raw_csv_path (Path): Path to data/raw/games.csv.
        parquet_path (Path): Path to data/processed/cleaned_games.parquet.
        columns (list[str]): Columns to read during the Parquet benchmark.
    Returns:
        dict[str, float]: Dictionary with csv_size_mb, parquet_size_mb, csv_read_ms, parquet_read_ms, and speedup_ratio.
    """
    ...