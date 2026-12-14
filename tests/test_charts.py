import matplotlib.figure
import pandas as pd
import pytest

import charts


@pytest.fixture
def sample_df() -> pd.DataFrame:
    return pd.DataFrame({
        "name": ["Game 1", "Game 2", "Game 3", "Game 4", "Game 5", "Game 6"],
        "genres": [
            "Action, Indie",
            "Action, RPG",
            "Indie, Strategy",
            "RPG",
            "Simulation, Indie",
            "Action",
        ],
        "supported_languages": [
            "English, Turkish",
            "English",
            "English, Turkish, German",
            "English",
            "English, Turkish",
            "English",
        ],
        "price_usd": [0.0, 19.99, 9.99, 59.99, 14.99, 29.99],
        "avg_playtime_minutes": [120.0, 450.0, 80.0, 1200.0, 210.0, 35.0],
        "positive_ratio": [0.95, 0.88, 0.92, 0.75, 0.93, 0.60],
        "release_date": [
            "2023-01-15",
            "2023-02-20",
            "2023-03-10",
            "2023-06-01",
            "2023-07-18",
            "2023-08-25",
        ],
    })


def test_all_five_chart_functions_return_figure(sample_df: pd.DataFrame) -> None:
    figs = [
        charts.plot_turkish_support_rate_with_denominators(sample_df, min_samples=1),
        charts.plot_price_vs_playtime_hexbin(sample_df),
        charts.plot_mean_vs_median_price_by_genre(sample_df),
        charts.plot_monthly_releases_with_coverage_gap(sample_df),
        charts.plot_count_vs_rate_ranking_reversal(sample_df),
    ]
    assert len(figs) == 5
    for fig in figs:
        assert isinstance(fig, matplotlib.figure.Figure)
        assert len(fig.axes) >= 1


def test_charts_handle_empty_dataframe() -> None:
    empty_df = pd.DataFrame(columns=[
        "genres",
        "supported_languages",
        "price_usd",
        "avg_playtime_minutes",
        "positive_ratio",
        "release_date",
    ])
    figs = [
        charts.plot_turkish_support_rate_with_denominators(empty_df, min_samples=1),
        charts.plot_price_vs_playtime_hexbin(empty_df),
        charts.plot_mean_vs_median_price_by_genre(empty_df),
        charts.plot_monthly_releases_with_coverage_gap(empty_df),
        charts.plot_count_vs_rate_ranking_reversal(empty_df),
    ]
    assert all(isinstance(fig, matplotlib.figure.Figure) for fig in figs)
