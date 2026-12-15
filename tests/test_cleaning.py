# Module: tests/test_cleaning.py
# Purpose: Unit tests verifying row reconciliation, zero-null guarantee, and quarantine accounting.
# Run command: .venv\Scripts\python.exe -m pytest -v

from pathlib import Path
import pandas as pd
import pytest

from cleaning import run_cleaning_pipeline


@pytest.fixture
def messy_sample_csv(tmp_path: Path) -> Path:
    df = pd.DataFrame({
        "AppID": ["10", "10", "20", "30", "40", "50", "60", "70"],
        "Name": [
            "Counter-Strike",
            "Counter-Strike",   # exact replay -> dropped (1)
            None,               # missing Name -> quarantined
            "Half-Life",        # zero playtime -> quarantined
            "Dota 2",           # valid measured F2P game -> kept
            "Expensive App",    # >$500 outlier -> quarantined
            "Action[edit]",     # embedded heading -> quarantined
            "Portal 2",         # valid measured paid game -> kept
        ],
        "Release date": [
            "Nov 1, 2000",
            "Nov 1, 2000",
            "May 5, 2020",
            "Nov 19, 1998",
            "Jul 9, 2013",
            "Jan 1, 2024",
            "Invalid Date",
            "Apr 18, 2011",
        ],
        "Price": [9.99, 9.99, 4.99, 9.99, 0.0, 999.99, 0.0, 9.99],
        "Positive": [1000, 1000, 50, 500, 2000, 10, 0, 5000],
        "Negative": [50, 50, 5, 20, 100, 5, 0, 100],
        "Average playtime forever": [300, 300, 45, 0, 600, 15, 0, 420],
        "Supported languages": [
            "['English', 'Turkish']",
            "['English', 'Turkish']",
            "['English']",
            "['English', 'French']",
            "['English', 'Turkish']",
            "['English']",
            "[]",
            "['English', 'Turkish']",
        ],
        "Genres": ["Action", "Action", "Indie", "Action", "Action,Strategy", "Casual", None, "Action,Adventure"],
        "Developers": ["Valve", "Valve", "DevX", "Valve", "Valve", "TestDev", None, "Valve"],
        "Windows": [True, True, True, True, True, True, False, True],
        "Mac": [True, True, False, True, True, False, False, True],
        "Linux": [True, True, False, True, True, False, False, True],
    })
    csv_path = tmp_path / "messy_games.csv"
    df.to_csv(csv_path, index=False)
    return csv_path


def test_row_reconciliation_and_zero_null_catalog(messy_sample_csv: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "processed"
    report_path = tmp_path / "CLEANING_REPORT.md"

    clean_df, quarantine_df, audit = run_cleaning_pipeline(messy_sample_csv, out_dir, report_path)

    assert audit.raw_row_count == 8
    assert audit.exact_replay_count == 1
    assert len(clean_df) == 3  # Counter-Strike, Dota 2, Portal 2
    assert len(quarantine_df) == 4
    assert len(clean_df) + audit.exact_replay_count + len(quarantine_df) == audit.raw_row_count
    assert clean_df["steam_app_id"].is_unique
    assert clean_df.isna().sum().sum() == 0
    assert (out_dir / "cleaned_games.parquet").is_file()
    assert report_path.is_file()


def test_parquet_selective_column_and_row_loading(messy_sample_csv: Path, tmp_path: Path) -> None:
    parquet_loader = pytest.importorskip("parquet_loader")
    out_dir = tmp_path / "processed"
    run_cleaning_pipeline(messy_sample_csv, out_dir, tmp_path / "CLEANING_REPORT.md")
    parquet_path = out_dir / "cleaned_games.parquet"

    sliced = parquet_loader.load_parquet_slice(
        parquet_path=parquet_path,
        columns=["steam_app_id", "title", "price_usd"],
        max_price_usd=5.0,
    )
    if sliced is None:
        pytest.skip("parquet_loader.load_parquet_slice is not implemented yet")

    assert list(sliced.columns) == ["steam_app_id", "title", "price_usd"]
    assert (sliced["price_usd"] <= 5.0).all()