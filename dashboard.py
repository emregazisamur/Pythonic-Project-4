# Module: dashboard.py
# Run command: .venv\Scripts\streamlit.exe run dashboard.py
# Purpose: Graphical web interface fulfilling the Project 4 GUI requirement, Bonus Pipeline Web Page,
#          and live GameSalesHunter wishlist/alert integration from Project 3.

from __future__ import annotations

import os
from pathlib import Path
import time
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

import charts
from cleaning import CleaningAuditLog, run_cleaning_pipeline

RAW_CSV_PATH = Path("data/raw/games.csv")
PROCESSED_DIR = Path("data/processed")
PARQUET_PATH = PROCESSED_DIR / "cleaned_games.parquet"
QUARANTINE_CSV_PATH = PROCESSED_DIR / "quarantined_games.csv"
REPORT_PATH = Path("CLEANING_REPORT.md")


@st.cache_data(show_spinner="Running 15-step vectorized cleaning pipeline...")
def get_cleaned_catalog_and_audit() -> tuple[pd.DataFrame, pd.DataFrame, CleaningAuditLog]:
    """Runs the cleaning pipeline once and caches the result for fast interactive filtering."""
    return run_cleaning_pipeline(RAW_CSV_PATH, PROCESSED_DIR, REPORT_PATH)


def _load_filtered_slice(
    parquet_path: Path,
    columns: list[str],
    selected_genres: list[str] | None,
    max_price: float,
    exclude_playtests: bool,
) -> pd.DataFrame:
    """Uses parquet_loader if implemented, falling back to PyArrow column projection."""
    try:
        import parquet_loader  # type: ignore[import-not-found]
        if hasattr(parquet_loader, "load_parquet_slice"):
            df = parquet_loader.load_parquet_slice(
                parquet_path=parquet_path,
                columns=columns,
                genres=selected_genres or None,
                max_price_usd=max_price,
            )
            if isinstance(df, pd.DataFrame):
                if exclude_playtests and "is_playtest_or_demo" in df.columns:
                    df = df[~df["is_playtest_or_demo"]]
                return df
    except Exception:
        pass

    filters: list[tuple] = [("price_usd", "<=", max_price)]
    if selected_genres:
        filters.append(("primary_genre", "in", selected_genres))
    df = pd.read_parquet(parquet_path, columns=columns, filters=filters)
    if exclude_playtests and "is_playtest_or_demo" in df.columns:
        df = df[~df["is_playtest_or_demo"]]
    return df


def render_analytics_tab(parquet_path: Path) -> None:
    """Tab 1: Interactive Visual Analytics & Storytelling Charts."""
    st.header("Steam Catalog Market & Localization Analytics")

    meta_df = pd.read_parquet(parquet_path, columns=["primary_genre", "price_usd"])
    top_genres = meta_df["primary_genre"].value_counts().head(20).index.tolist()

    with st.sidebar:
        st.subheader("Catalog Filters")
        selected_genres = st.multiselect(
            "Filter by Primary Genre (leave empty for all)",
            options=top_genres,
            default=[],
        )
        max_price = st.slider("Max Price (USD)", min_value=0.0, max_value=200.0, value=100.0, step=5.0)
        exclude_playtests = st.checkbox("Exclude Playtests / Demos / SDKs", value=True)
        min_samples = st.slider("Minimum Sample Size per Genre", min_value=10, max_value=500, value=50, step=10)

    needed_cols = [
        "steam_app_id",
        "title",
        "release_date",
        "price_usd",
        "is_free_to_play",
        "positive_ratio",
        "avg_playtime_minutes",
        "primary_genre",
        "genres_normalized",
        "has_turkish_support",
        "is_playtest_or_demo",
    ]
    df = _load_filtered_slice(parquet_path, needed_cols, selected_genres, max_price, exclude_playtests)

    paid = df[df["price_usd"] > 0]["price_usd"]
    valid_playtime = df["avg_playtime_minutes"].dropna()
    coverage_pct = (len(valid_playtime) / len(df) * 100.0) if len(df) > 0 else 0.0
    tr_pct = (df["has_turkish_support"].mean() * 100.0) if len(df) > 0 else 0.0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Filtered Games", f"{len(df):,}")
    c2.metric("Paid Median vs Mean", f"${paid.median():.2f}" if not paid.empty else "$0.00", f"Mean: ${paid.mean():.2f}" if not paid.empty else None)
    c3.metric("Playtime Telemetry Coverage", f"{coverage_pct:.1f}%", f"{len(valid_playtime):,} measured")
    c4.metric("Turkish Support Rate", f"{tr_pct:.1f}%")

    st.divider()

    # Prepare column aliases expected by charts.py
    chart_df = df.rename(columns={"genres_normalized": "genres"}).copy()
    chart_df["supported_languages"] = chart_df["has_turkish_support"].map({True: "Turkish", False: "English"})

    col_left, col_right = st.columns(2)
    with col_left:
        st.subheader("1. Turkish Localization Rate (With Sample Denominators)")
        st.pyplot(charts.plot_turkish_support_rate_with_denominators(chart_df, min_samples=min_samples))
        st.caption("Horizontal bars display both percentage and exact (supported/total) counts so small genres do not mislead.")

    with col_right:
        st.subheader("2. Mean vs. Median Price (Outlier Sensitivity)")
        st.pyplot(charts.plot_mean_vs_median_price_by_genre(chart_df))
        st.caption("High-priced outliers pull the mean upward while the median reflects typical retail pricing.")

    col_left2, col_right2 = st.columns(2)
    with col_left2:
        st.subheader("3. Price vs. Playtime Density (Hexbin)")
        st.pyplot(charts.plot_price_vs_playtime_hexbin(chart_df))
        st.caption("Hexbin density prevents overplotting across tens of thousands of games compared to raw scatter plots.")

    with col_right2:
        st.subheader("4. Monthly Releases (With Explicit Coverage Gaps)")
        st.pyplot(charts.plot_monthly_releases_with_coverage_gap(chart_df))
        st.caption("Empty calendar windows are preserved as pd.NA to show honest gaps rather than false drops to zero.")

    st.subheader("5. Count vs. Rate Ranking Reversal (Denominator Choice)")
    st.pyplot(charts.plot_count_vs_rate_ranking_reversal(chart_df))
    st.caption("High-volume genres dominate absolute counts, while niche genres lead when normalized per 100 games.")


def render_pipeline_bonus_tab(
    raw_csv_path: Path,
    parquet_path: Path,
    clean_df: pd.DataFrame,
    quarantine_df: pd.DataFrame,
    audit: CleaningAuditLog,
) -> None:
    """Tab 2 (Bonus): End-to-End Pipeline Explorer Web Page."""
    st.header("End-to-End Data Cleaning & Storage Pipeline (Bonus Explorer)")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Raw CSV Rows", f"{audit.raw_row_count:,}")
    m2.metric("Exact Replays Removed", f"{audit.exact_replay_count:,}")
    m3.metric("Quarantined Rows", f"{len(quarantine_df):,}")
    m4.metric("Clean Parquet Rows", f"{len(clean_df):,}")

    st.subheader("1. CSV vs. Parquet Storage & Read Benchmark")
    if raw_csv_path.is_file() and parquet_path.is_file():
        csv_mb = raw_csv_path.stat().st_size / (1024 * 1024)
        pq_mb = parquet_path.stat().st_size / (1024 * 1024)
        t0 = time.perf_counter()
        _ = pd.read_parquet(parquet_path, columns=["steam_app_id", "primary_genre", "price_usd"])
        pq_ms = (time.perf_counter() - t0) * 1000.0
        st.info(
            f"**Raw CSV Size:** {csv_mb:.1f} MB  |  **Cleaned Parquet Size:** {pq_mb:.1f} MB "
            f"({csv_mb / max(pq_mb, 0.1):.1f}x smaller)  |  **3-Column Parquet Slice Read Time:** {pq_ms:.1f} ms"
        )

    st.subheader("2. All 15 Vectorized Cleaning Steps (Audit Log)")
    steps_df = pd.DataFrame(audit.step_summaries)
    st.dataframe(steps_df, use_container_width=True, hide_index=True)

    st.subheader("3. Quarantined Dirty Records (Saved Instead of Silent Deletion)")
    if not quarantine_df.empty:
        if "quarantine_reason" in quarantine_df.columns:
            st.markdown("**Quarantine Reason Breakdown:**")
            reason_counts = (
                quarantine_df["quarantine_reason"]
                .value_counts()
                .rename_axis("Quarantine Reason")
                .reset_index(name="Record Count")
            )
            st.dataframe(reason_counts, use_container_width=True, hide_index=True)

        st.caption(f"Showing first 100 sample rows out of {len(quarantine_df):,} quarantined records (full dataset saved in data/processed/quarantined_games.csv).")
        preview_cols = [c for c in ["raw_row_index", "steam_app_id", "AppID", "Name", "Price", "quarantine_reason"] if c in quarantine_df.columns]
        st.dataframe(quarantine_df[preview_cols].head(100), use_container_width=True, hide_index=True)
    else:
        st.write("No quarantined rows.")

    st.subheader("4. Sample Cleaned Catalog Output")
    st.dataframe(clean_df.head(25), use_container_width=True, hide_index=True)


def render_live_hunter_tab() -> None:
    """Tab 3: Project 3 Live Wishlist & PostgreSQL Integration."""
    st.header("Game Sales Hunter — Live Wishlist & Price Alerts (Project 3 Integration)")
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if not db_url:
        st.warning("DATABASE_URL is not configured in .env. Set DATABASE_URL to inspect live PostgreSQL tables.")
        return

    try:
        from database import PostgresRepository, get_db_connection
        with get_db_connection(db_url) as conn:
            repo = PostgresRepository(conn)
            metrics = repo.get_pipeline_db_metrics()
            cols = st.columns(len(metrics))
            for col, (table_name, count) in zip(cols, metrics.items()):
                col.metric(table_name, f"{count:,}")

            users = repo.get_all_users()
            if users:
                selected_name = st.selectbox("Select Registered User", [u.name for u in users])
                user = repo.get_user_by_name(selected_name)
                if user and user.id is not None:
                    wishlist = repo.get_wishlist_for_user(user.id)
                    rows = [
                        {
                            "Game": g.title,
                            "Steam AppID": g.steam_app_id or "-",
                            "Cheapest Ever (USD)": float(g.cheapest_price_ever) if g.cheapest_price_ever else None,
                            "Target Price (USD)": float(w.target_price_usd) if w.target_price_usd else None,
                        }
                        for g, w in wishlist
                    ]
                    st.subheader(f"{user.name}'s Tracked Wishlist")
                    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            else:
                st.info("No users registered in PostgreSQL yet. Run 'python cli.py register' to add a profile.")
    except Exception as exc:
        st.error(f"Could not connect to PostgreSQL: {exc}")


def main() -> None:
    load_dotenv()
    st.set_page_config(page_title="Game Sales Hunter — Data Pipeline & Analytics", layout="wide")
    st.title("Game Sales Hunter — Steam Data Pipeline & Analytics Dashboard")

    clean_df, quarantine_df, audit = get_cleaned_catalog_and_audit()

    tab1, tab2, tab3 = st.tabs([
        "Visual Analytics & Charts",
        "End-to-End Cleaning Pipeline (Bonus)",
        "Live Wishlist & PostgreSQL (Project 3)",
    ])

    with tab1:
        render_analytics_tab(PARQUET_PATH)
    with tab2:
        render_pipeline_bonus_tab(RAW_CSV_PATH, PARQUET_PATH, clean_df, quarantine_df, audit)
    with tab3:
        render_live_hunter_tab()


if __name__ == "__main__":
    main()