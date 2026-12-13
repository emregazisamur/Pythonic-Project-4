from unittest.mock import patch
import pandas as pd
import pytest
from parquet_loader import (
    load_parquet_slice, compute_genre_coverage_stats, benchmark_csv_vs_parquet,
)

def test_missing_path(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_parquet_slice(tmp_path / "missing.parquet", ["price_usd"])

def test_pushdown_arguments(tmp_path):
    path = tmp_path / "games.parquet"
    path.touch()
    with patch("parquet_loader.pd.read_parquet") as read:
        load_parquet_slice(path, ["price_usd"], ["action"], 0)
        read.assert_called_once_with(path, engine="pyarrow", columns=["price_usd"],
                                     filters=[("primary_genre", "in", ["action"]), ("price_usd", "<=", 0)])

def test_coverage(tmp_path):
    frame = pd.DataFrame({"primary_genre": ["action"]*3+["rpg"],
                          "avg_playtime_minutes": [10., 30., None, None],
                          "price_usd": [0., 10., 20., 30.]})
    with patch("parquet_loader.load_parquet_slice", return_value=frame):
        stats = compute_genre_coverage_stats(tmp_path / "games.parquet", 2).set_index("primary_genre")
    a = stats.loc["action"]
    assert a.total_size == 3 and a.valid_count == 2
    assert a.coverage_pct == pytest.approx(200/3)
    assert a.mean_playtime == a.median_playtime == 20
    assert a.eligible and not stats.loc["rpg", "eligible"]
    assert pd.isna(stats.loc["rpg", "mean_playtime"])

def test_benchmark(tmp_path):
    csv = tmp_path / "games.csv"
    pq = tmp_path / "games.parquet"
    csv.write_text("price_usd\n1\n2\n")
    pq.write_bytes(b"fixture")
    with patch("parquet_loader.load_parquet_slice") as read:
        result = benchmark_csv_vs_parquet(csv, pq, ["price_usd"])
        read.assert_called_once_with(pq, ["price_usd"])
    assert result["csv_size_mb"] == csv.stat().st_size / 1_000_000
    assert result["parquet_size_mb"] == pq.stat().st_size / 1_000_000
    assert result["csv_read_ms"] >= 0 and result["parquet_read_ms"] >= 0

def test_real_parquet(tmp_path):
    pytest.importorskip("pyarrow")
    path = tmp_path / "games.parquet"
    pd.DataFrame({"primary_genre": ["action", "action", "rpg"],
                  "price_usd": [0, 20, 5], "avg_playtime_minutes": [10, 30, 50]}).to_parquet(path, index=False)
    result = load_parquet_slice(path, ["avg_playtime_minutes"], ["action"], 10)
    assert list(result.columns) == ["avg_playtime_minutes"]
    assert result["avg_playtime_minutes"].tolist() == [10]
