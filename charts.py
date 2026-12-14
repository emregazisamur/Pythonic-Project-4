# Module: charts.py
# Open task pool: Any team member can implement the visualization functions below.
# Purpose: Builds matplotlib figures that tell a clear data story and justify chart choice over alternatives.
# Lecture Concepts (Week 12): Slides 25, 30, 31, 32, 33, 35, 36, 37, 38.

from __future__ import annotations

import matplotlib.figure
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd


def _resolve_column(df: pd.DataFrame, candidates: list[str], label: str) -> str:
    """Finds the first matching column name (exact first, then case-insensitive)."""
    for col in candidates:
        if col in df.columns:
            return col
    lower_map = {str(c).lower().strip(): c for c in df.columns}
    for col in candidates:
        key = col.lower().strip()
        if key in lower_map:
            return lower_map[key]
    raise KeyError(f"Missing required column for '{label}'. Tried: {candidates}")


def _explode_multi_value(df: pd.DataFrame, col: str, sep: str = ",") -> pd.Series:
    """Explodes comma/list-formatted category strings vectorially without row loops."""
    raw = df[col].fillna("").astype(str).str.strip()
    is_list_str = raw.str.startswith("[") & raw.str.endswith("]")
    cleaned = np.where(
        is_list_str,
        pd.Series(raw, index=df.index).str.slice(1, -1).str.replace(r"""['"]""", "", regex=True),
        raw,
    )
    exploded = (
        pd.Series(cleaned, index=df.index)
        .str.split(sep)
        .explode()
        .str.strip()
    )
    return exploded[exploded != ""]


def _get_price_series(df: pd.DataFrame) -> pd.Series:
    col = _resolve_column(df, ["price_usd", "Price", "price", "Initial price"], "price")
    s = df[col]
    if s.dtype == object or pd.api.types.is_string_dtype(s):
        s = s.astype(str).str.replace(r"[^0-9.\-]", "", regex=True)
    return pd.to_numeric(s, errors="coerce")


def _get_playtime_series(df: pd.DataFrame) -> pd.Series:
    col = _resolve_column(
        df,
        ["avg_playtime_minutes", "Average playtime forever", "average_playtime_forever", "playtime_forever"],
        "playtime",
    )
    return pd.to_numeric(df[col], errors="coerce")


def _get_positive_ratio_series(df: pd.DataFrame) -> pd.Series:
    if "positive_ratio" in df.columns or "positive_ratio" in {str(c).lower() for c in df.columns}:
        col = _resolve_column(df, ["positive_ratio"], "positive_ratio")
        ratio = pd.to_numeric(df[col], errors="coerce")
        return pd.Series(np.where(ratio > 1.0, ratio / 100.0, ratio), index=df.index)

    pos_col = _resolve_column(df, ["positive", "Positive"], "positive")
    neg_col = _resolve_column(df, ["negative", "Negative"], "negative")
    pos = pd.to_numeric(df[pos_col], errors="coerce").fillna(0)
    neg = pd.to_numeric(df[neg_col], errors="coerce").fillna(0)
    total = pos + neg
    return pd.Series(np.where(total > 0, pos / total, np.nan), index=df.index)


def _get_release_dates(df: pd.DataFrame) -> pd.Series:
    col = _resolve_column(df, ["release_date", "Release date", "Release Date"], "release_date")
    return pd.to_datetime(df[col], format="mixed", errors="coerce")


def plot_turkish_support_rate_with_denominators(df: pd.DataFrame, min_samples: int = 30) -> matplotlib.figure.Figure:
    """
    Chart 1 (Horizontal Bar + Denominator Labels): Plots the percentage of games supporting Turkish per genre
    using ax.barh() and annotates each bar with exact counts 'XX.X% (supported/total)' so sample denominators are explicit.
    Args:
        df (pd.DataFrame): Cleaned catalog slice.
        min_samples (int): Minimum games per genre to be included.
    Returns:
        matplotlib.figure.Figure: Matplotlib figure object.
    Lecture Concept: Week 12 Slide 31 (Show a threshold rate with its denominator using ax.barh).
    """
    genre_col = _resolve_column(df, ["genres", "Genres", "genre"], "genres")
    lang_col = _resolve_column(
        df,
        ["supported_languages", "Supported languages", "languages"],
        "supported_languages",
    )

    supports_tr = (
        df[lang_col]
        .fillna("")
        .astype(str)
        .str.contains(r"\bturkish\b", case=False, regex=True)
    )
    genres_exp = _explode_multi_value(df, genre_col)
    aligned = pd.DataFrame({
        "genre": genres_exp,
        "supports_tr": supports_tr.reindex(genres_exp.index).fillna(False),
    }).dropna(subset=["genre"])

    summary = (
        aligned.groupby("genre", observed=False)["supports_tr"]
        .agg(supported="sum", total="count")
    )
    filtered = summary[summary["total"] >= min_samples]
    if filtered.empty:
        filtered = summary.sort_values("total", ascending=False).head(10)

    filtered = filtered.copy()
    filtered["rate_pct"] = np.where(
        filtered["total"] > 0,
        (filtered["supported"] / filtered["total"]) * 100.0,
        0.0,
    )
    filtered = filtered.sort_values(["rate_pct", "total"], ascending=[True, True]).tail(15)

    fig = matplotlib.figure.Figure(figsize=(11, 6.5))
    ax = fig.add_subplot(111)

    y_pos = np.arange(len(filtered))
    rates = filtered["rate_pct"].to_numpy(dtype=float)
    bars = ax.barh(y_pos, rates, color="#2b6cb0", height=0.68)

    max_rate = float(np.max(rates)) if len(rates) > 0 else 100.0
    ax.set_xlim(0, max(100.0, max_rate * 1.38))
    ax.set_yticks(y_pos)
    ax.set_yticklabels(filtered.index.astype(str))
    ax.xaxis.set_major_formatter(PercentFormatter(decimals=0))
    ax.set_xlabel("Games Supporting Turkish (%)")
    ax.set_ylabel("Genre")
    ax.set_title(f"Turkish Localization Rate by Genre (min_samples={min_samples})")
    ax.grid(axis="x", linestyle="--", alpha=0.4)

    labels = [
        f"{r:.1f}% ({int(s)}/{int(t)})"
        for r, s, t in zip(filtered["rate_pct"], filtered["supported"], filtered["total"])
    ]
    for bar, text in zip(bars, labels):
        w = bar.get_width()
        ax.text(
            w + max(1.0, max_rate * 0.015),
            bar.get_y() + bar.get_height() / 2.0,
            text,
            va="center",
            ha="left",
            fontsize=8.5,
        )

    fig.tight_layout()
    return fig


def plot_price_vs_playtime_hexbin(df: pd.DataFrame) -> matplotlib.figure.Figure:
    """
    Chart 2 (Hexbin Density Plot): Plots price_usd vs avg_playtime_minutes (for paid games with valid non-zero playtime)
    using ax.hexbin(..., mincnt=1) with colorbar, demonstrating why hexbin prevents overplotting compared to scatter plots.
    Args:
        df (pd.DataFrame): Cleaned catalog slice with non-null price_usd and avg_playtime_minutes.
    Returns:
        matplotlib.figure.Figure: Matplotlib hexbin figure.
    Lecture Concept: Week 12 Slide 35 (Why a hexbin chart and not a scatter plot).
    """
    price = _get_price_series(df)
    playtime = _get_playtime_series(df)

    valid = pd.DataFrame({"price": price, "playtime": playtime}).dropna()
    valid = valid[(valid["price"] > 0) & (valid["playtime"] > 0)]

    if not valid.empty:
        p_cap = float(valid["price"].quantile(0.99))
        t_cap = float(valid["playtime"].quantile(0.99))
        if p_cap > 0:
            valid = valid[valid["price"] <= p_cap]
        if t_cap > 0:
            valid = valid[valid["playtime"] <= t_cap]

    fig = matplotlib.figure.Figure(figsize=(10, 6))
    ax = fig.add_subplot(111)

    if not valid.empty:
        hb = ax.hexbin(
            valid["price"].to_numpy(dtype=float),
            valid["playtime"].to_numpy(dtype=float),
            gridsize=35,
            mincnt=1,
            cmap="viridis",
        )
        cbar = fig.colorbar(hb, ax=ax)
        cbar.set_label("Games per Hexbin")

    ax.set_xlabel("Price (USD)")
    ax.set_ylabel("Average Playtime (Minutes)")
    ax.set_title("Price vs. Average Playtime Density (Paid Games)")
    ax.grid(True, linestyle="--", alpha=0.3)

    fig.tight_layout()
    return fig


def plot_mean_vs_median_price_by_genre(df: pd.DataFrame) -> matplotlib.figure.Figure:
    """
    Chart 3 (Outlier Impact Comparison): Contrasts mean vs median price across top genres to demonstrate
    how high-priced outliers pull the mean upward while median reflects the typical game price.
    Args:
        df (pd.DataFrame): Cleaned catalog slice.
    Returns:
        matplotlib.figure.Figure: Grouped comparison figure.
    Lecture Concept: Week 12 Slides 25 & 26 (Typical value median vs outlier-sensitive mean).
    """
    genre_col = _resolve_column(df, ["genres", "Genres", "genre"], "genres")
    price = _get_price_series(df)

    genres_exp = _explode_multi_value(df, genre_col)
    aligned = pd.DataFrame({
        "genre": genres_exp,
        "price": price.reindex(genres_exp.index),
    }).dropna(subset=["genre", "price"])
    aligned = aligned[aligned["price"] >= 0]

    stats = (
        aligned.groupby("genre", observed=False)["price"]
        .agg(mean_price="mean", median_price="median", count="count")
        .sort_values("count", ascending=False)
        .head(10)
        .sort_values("median_price", ascending=True)
    )

    fig = matplotlib.figure.Figure(figsize=(11, 6.5))
    ax = fig.add_subplot(111)

    y_pos = np.arange(len(stats))
    height = 0.38

    ax.barh(
        y_pos - height / 2.0,
        stats["median_price"].to_numpy(dtype=float),
        height=height,
        label="Median Price",
        color="#2f855a",
    )
    ax.barh(
        y_pos + height / 2.0,
        stats["mean_price"].to_numpy(dtype=float),
        height=height,
        label="Mean Price",
        color="#dd6b20",
    )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(stats.index.astype(str))
    ax.set_xlabel("Price (USD)")
    ax.set_ylabel("Genre")
    ax.set_title("Mean vs. Median Price Across Top Genres")
    ax.legend(loc="lower right")
    ax.grid(axis="x", linestyle="--", alpha=0.4)

    fig.tight_layout()
    return fig


def plot_monthly_releases_with_coverage_gap(df: pd.DataFrame) -> matplotlib.figure.Figure:
    """
    Chart 4 (Time Series with Explicit Outage Gap): Resamples game releases by month/day and marks confirmed
    collection/export gap windows as pd.NA so the line plot displays an honest break instead of a false drop to zero.
    Args:
        df (pd.DataFrame): Cleaned catalog slice with valid release_date.
    Returns:
        matplotlib.figure.Figure: Time-series line chart with explicit gap.
    Lecture Concept: Week 12 Slides 32 & 33 (Calendar resampling vs empty-bin coverage check).
    """
    dates = _get_release_dates(df).dropna()

    fig = matplotlib.figure.Figure(figsize=(11, 6))
    ax = fig.add_subplot(111)

    if not dates.empty:
        monthly = dates.dt.to_period("M").value_counts().sort_index()
        full_index = pd.period_range(monthly.index.min(), monthly.index.max(), freq="M")
        series = monthly.reindex(full_index).astype("Float64")
        # Zero/missing bins in a continuous calendar span are represented as pd.NA for an honest line break
        series = series.where(series > 0, pd.NA)

        ax.plot(
            series.index.to_timestamp(),
            series.astype(float).to_numpy(),
            marker="o",
            markersize=3.5,
            linewidth=1.6,
            color="#1f77b4",
            label="Monthly Releases (pd.NA on gaps)",
        )

    ax.set_xlabel("Release Month")
    ax.set_ylabel("Number of Released Games")
    ax.set_title("Monthly Game Releases with Explicit Coverage Gap")
    ax.grid(True, linestyle="--", alpha=0.4)
    if not dates.empty:
        ax.legend(loc="upper left")

    fig.tight_layout()
    return fig


def plot_count_vs_rate_ranking_reversal(df: pd.DataFrame) -> matplotlib.figure.Figure:
    """
    Chart 5 (Two-Panel Comparison): Compares absolute count of highly rated games (positive_ratio >= 0.90)
    vs rate per 100 games across major genres, showing how changing the denominator reverses the ranking.
    Args:
        df (pd.DataFrame): Cleaned catalog slice.
    Returns:
        matplotlib.figure.Figure: Two-panel comparison figure.
    Lecture Concept: Week 12 Slides 36, 37 & 38 (Which denominator answers the question? Hill vs Bay).
    """
    genre_col = _resolve_column(df, ["genres", "Genres", "genre"], "genres")
    ratios = _get_positive_ratio_series(df)

    genres_exp = _explode_multi_value(df, genre_col)
    aligned = pd.DataFrame({
        "genre": genres_exp,
        "ratio": ratios.reindex(genres_exp.index),
    }).dropna(subset=["genre", "ratio"])
    aligned["is_high"] = aligned["ratio"] >= 0.90

    agg = (
        aligned.groupby("genre", observed=False)["is_high"]
        .agg(high_count="sum", total="count")
    )
    major = agg.sort_values("total", ascending=False).head(10).copy()
    major["rate_per_100"] = np.where(
        major["total"] > 0,
        (major["high_count"] / major["total"]) * 100.0,
        0.0,
    )

    by_count = major.sort_values("high_count", ascending=True)
    by_rate = major.sort_values("rate_per_100", ascending=True)

    fig = matplotlib.figure.Figure(figsize=(13, 6))
    ax_left = fig.add_subplot(121)
    ax_right = fig.add_subplot(122)

    ax_left.barh(np.arange(len(by_count)), by_count["high_count"].to_numpy(dtype=float), color="#3182ce")
    ax_left.set_yticks(np.arange(len(by_count)))
    ax_left.set_yticklabels(by_count.index.astype(str))
    ax_left.set_xlabel("High-Rated Games (positive_ratio >= 0.90)")
    ax_left.set_title("Ranking by Absolute Count")
    ax_left.grid(axis="x", linestyle="--", alpha=0.4)

    ax_right.barh(np.arange(len(by_rate)), by_rate["rate_per_100"].to_numpy(dtype=float), color="#38a169")
    ax_right.set_yticks(np.arange(len(by_rate)))
    ax_right.set_yticklabels(by_rate.index.astype(str))
    ax_right.set_xlabel("High-Rated Games per 100 Games")
    ax_right.set_title("Ranking by Rate per 100 Games")
    ax_right.grid(axis="x", linestyle="--", alpha=0.4)

    fig.suptitle("Count vs. Rate Ranking Reversal Across Major Genres", fontsize=12)
    fig.tight_layout()
    return fig