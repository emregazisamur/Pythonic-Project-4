from pathlib import Path
from time import perf_counter
import pandas as pd


def load_parquet_slice(
    parquet_path: Path,
    columns: list[str],
    genres: list[str] | None = None,
    max_price_usd: float | None = None,
) -> pd.DataFrame:

    if not parquet_path.exists():
        raise FileNotFoundError(parquet_path)

    filters = []

    if genres is not None:
        filters.append(("primary_genre", "in", genres))

    if max_price_usd is not None:
        filters.append(("price_usd", "<=", max_price_usd))

    return pd.read_parquet(
        parquet_path,
        engine="pyarrow",
        columns=columns,
        filters=filters or None
    )


def compute_genre_coverage_stats(
    parquet_path: Path,
    min_measured_samples: int = 20,
) -> pd.DataFrame:

    df = load_parquet_slice(parquet_path, [
        "primary_genre",
        "avg_playtime_minutes",
        "price_usd"
    ])

    stats = df.groupby("primary_genre", dropna=False).agg(
        total_size=("avg_playtime_minutes", "size"),
        valid_count=("avg_playtime_minutes", "count"),
        median_playtime=("avg_playtime_minutes", "median"),
        mean_playtime=("avg_playtime_minutes", "mean")
    )

    stats["coverage_pct"] = (
        stats["valid_count"] / stats["total_size"] * 100
    )

    stats["eligible"] = (
        stats["valid_count"] >= min_measured_samples
    )

    return stats.reset_index()


def benchmark_csv_vs_parquet(
    raw_csv_path: Path,
    parquet_path: Path,
    columns: list[str],
) -> dict[str, float]:

    start = perf_counter()
    pd.read_csv(raw_csv_path, low_memory=False)
    csv_ms = (perf_counter() - start) * 1000

    start = perf_counter()
    load_parquet_slice(parquet_path, columns)
    parquet_ms = (perf_counter() - start) * 1000

    return {
        "csv_size_mb": raw_csv_path.stat().st_size / 1e6,
        "parquet_size_mb": parquet_path.stat().st_size / 1e6,
        "csv_read_ms": csv_ms,
        "parquet_read_ms": parquet_ms,
        "speedup_ratio": csv_ms / parquet_ms if parquet_ms else float("inf")
    }