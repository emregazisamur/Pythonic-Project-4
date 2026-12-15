# Module: cleaning.py
# Purpose: 15-step vectorized pandas cleaning & strict quality-filtering pipeline
#          for FronkonGames/steam-games-dataset (154,221 raw rows -> ~22k-24k complete, measured games).
# Constraint: Zero Python row loops; uses vectorized pandas/numpy operations only.

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd

CUSTOM_NA_VALUES = ["", "null", "NULL", "None", "N/A", "n/a", "TBD", "tbd", "-"]


@dataclass
class CleaningAuditLog:
    """Records row counts, quarantined frames, and step-by-step fix metrics for CLEANING_REPORT.md and the web UI."""
    raw_row_count: int = 0
    exact_replay_count: int = 0
    quarantined_frames: list[pd.DataFrame] = field(default_factory=list)
    step_summaries: list[dict[str, object]] = field(default_factory=list)

    def log_step(
        self,
        step_num: int,
        title: str,
        problem: str,
        impact: str,
        fix_summary: str,
        pandas_api: str,
        rows_before: int,
        rows_after: int,
        affected_rows: int,
    ) -> None:
        self.step_summaries.append({
            "step": step_num,
            "title": title,
            "problem": problem,
            "impact": impact,
            "fix": fix_summary,
            "pandas_api": pandas_api,
            "rows_before": int(rows_before),
            "rows_after": int(rows_after),
            "affected_rows": int(affected_rows),
        })

    @property
    def total_quarantined(self) -> int:
        return sum(len(frame) for frame in self.quarantined_frames)


def load_raw_games_csv(csv_path: Path, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 1: Read raw CSV at the file boundary preserving AppID as string and recognizing custom NA tokens."""
    if not csv_path.is_file():
        raise FileNotFoundError(
            f"Raw dataset not found at {csv_path}. Download games.csv into data/raw/games.csv first."
        )
    df = pd.read_csv(
        csv_path,
        dtype={"AppID": "string"},
        na_values=CUSTOM_NA_VALUES,
        keep_default_na=True,
        low_memory=False,
    )
    df["raw_row_index"] = np.arange(len(df), dtype=np.int64)
    audit.raw_row_count = len(df)
    audit.log_step(
        step_num=1,
        title="Boundary Type Enforcement & Custom NA Tokens",
        problem="AppID read as int64 drops string semantics; placeholders like 'null', 'TBD', '-' masquerade as valid text.",
        impact="Silent ID corruption and false non-null counts during grouping.",
        fix_summary="Read AppID with dtype='string' and pass explicit CUSTOM_NA_VALUES at pd.read_csv() boundary.",
        pandas_api="pd.read_csv(dtype={'AppID': 'string'}, na_values=CUSTOM_NA_VALUES)",
        rows_before=len(df),
        rows_after=len(df),
        affected_rows=int(df.isna().sum().sum()),
    )
    return df


def remove_exact_replays(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 2: Detect and drop identical full-row export replays using df.duplicated()."""
    before = len(df)
    data_cols = [c for c in df.columns if c != "raw_row_index"]
    replay_mask = df.duplicated(subset=data_cols, keep="first")
    replay_count = int(replay_mask.sum())
    audit.exact_replay_count = replay_count
    cleaned = df.loc[~replay_mask].copy()
    audit.log_step(
        step_num=2,
        title="Remove Exact Full-Row Replays",
        problem="Export pipelines can re-emit identical rows across overlapping scrape windows.",
        impact="Inflates total game counts and biases genre aggregations.",
        fix_summary="Identify full-row copies via df.duplicated(keep='first') and retain only the first occurrence.",
        pandas_api="df.duplicated(subset=data_cols, keep='first')",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=replay_count,
    )
    return cleaned


def quarantine_missing_ids_and_names(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 3: Quarantine rows missing AppID or Name instead of silently dropping them."""
    before = len(df)
    id_missing = df["AppID"].isna() | (df["AppID"].astype(str).str.strip() == "")
    name_col = "Name" if "Name" in df.columns else "title"
    name_missing = df[name_col].isna() | (df[name_col].astype(str).str.strip() == "")
    bad_mask = id_missing | name_missing

    if bad_mask.any():
        bad_rows = df.loc[bad_mask].copy()
        bad_rows["quarantine_reason"] = np.where(
            id_missing.loc[bad_mask],
            "missing_app_id",
            "missing_game_name",
        )
        audit.quarantined_frames.append(bad_rows)

    cleaned = df.loc[~bad_mask].copy()
    audit.log_step(
        step_num=3,
        title="Quarantine Unidentifiable Rows (Missing AppID or Name)",
        problem="Records in the raw export lack game titles or AppIDs.",
        impact="Primary key violation in PostgreSQL and broken labels in dashboard charts.",
        fix_summary="Isolate missing-ID and missing-Name rows into quarantined_frames with explicit failure reasons.",
        pandas_api="df.isna() | str.strip().eq('') -> quarantine log",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=int(bad_mask.sum()),
    )
    return cleaned


def resolve_duplicate_appid_revisions(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 4: Flag repeated AppIDs via duplicated(keep=False) and keep the most complete record."""
    before = len(df)
    df["steam_app_id"] = df["AppID"].astype(str).str.strip()
    dup_mask = df["steam_app_id"].duplicated(keep=False)
    dup_group_rows = int(dup_mask.sum())

    if dup_group_rows > 0:
        df["_completeness"] = df.notna().sum(axis=1)
        df = df.sort_values(["steam_app_id", "_completeness", "raw_row_index"], ascending=[True, False, False])
        superseded = df["steam_app_id"].duplicated(keep="first")
        if superseded.any():
            q_rows = df.loc[superseded].drop(columns=["_completeness"]).copy()
            q_rows["quarantine_reason"] = "superseded_duplicate_appid"
            audit.quarantined_frames.append(q_rows)
        df = df.loc[~superseded].drop(columns=["_completeness"]).copy()

    audit.log_step(
        step_num=4,
        title="Resolve Conflicting Duplicate AppID Revisions",
        problem="Multiple export snapshots for the same AppID can carry conflicting prices or metadata.",
        impact="Violates one-row-per-game grain and causes primary key conflicts on database upsert.",
        fix_summary="Flag repeated IDs with duplicated(keep=False), keep the highest-completeness row, and quarantine superseded copies.",
        pandas_api="df['steam_app_id'].duplicated(keep=False) + sort_values()",
        rows_before=before,
        rows_after=len(df),
        affected_rows=before - len(df),
    )
    return df


def propagate_embedded_section_headings(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 5: Forward-fill any embedded section heading rows via .where(...).ffill() and quarantine heading rows."""
    before = len(df)
    name_col = "Name" if "Name" in df.columns else "title"
    df["title"] = df[name_col].astype(str).str.strip().str.replace(r"\s+", " ", regex=True)

    heading_mask = df["title"].str.endswith("[edit]") | df["title"].str.match(r"^===.*===$")
    heading_count = int(heading_mask.sum())
    df["catalog_section"] = (
        df["title"]
        .where(heading_mask)
        .str.removesuffix("[edit]")
        .str.strip("= ")
        .ffill()
        .fillna("standard_catalog")
    )
    if heading_count > 0:
        q_rows = df.loc[heading_mask].copy()
        q_rows["quarantine_reason"] = "embedded_section_heading"
        audit.quarantined_frames.append(q_rows)
    cleaned = df.loc[~heading_mask].copy()

    audit.log_step(
        step_num=5,
        title="Propagate & Strip Embedded Section Headings",
        problem="Scraped exports occasionally interleave category heading rows (e.g., 'Action[edit]') among data rows.",
        impact="Treats section headers as playable games with missing prices.",
        fix_summary="Carry heading labels forward with .where(heading).ffill() and quarantine header-only rows.",
        pandas_api="Series.where(heading).str.removesuffix('[edit]').ffill()",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=heading_count,
    )
    return cleaned


def quarantine_missing_core_metadata(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 6: Quarantine rows missing essential catalog metadata (Genres or Developers) and normalize text casing."""
    before = len(df)
    genres_raw = df["Genres"] if "Genres" in df.columns else pd.Series(pd.NA, index=df.index, dtype="string")
    dev_raw = df["Developers"] if "Developers" in df.columns else pd.Series(pd.NA, index=df.index, dtype="string")

    missing_genre = genres_raw.isna() | (genres_raw.astype(str).str.strip() == "")
    missing_dev = dev_raw.isna() | (dev_raw.astype(str).str.strip() == "")
    incomplete_meta = missing_genre | missing_dev

    if incomplete_meta.any():
        q_rows = df.loc[incomplete_meta].copy()
        q_rows["quarantine_reason"] = np.where(
            missing_genre.loc[incomplete_meta],
            "missing_genres",
            "missing_developer",
        )
        audit.quarantined_frames.append(q_rows)

    cleaned = df.loc[~incomplete_meta].copy()
    cleaned_genres = cleaned["Genres"].astype(str).str.strip().str.casefold()
    cleaned["genres_normalized"] = cleaned_genres
    cleaned["primary_genre"] = cleaned_genres.str.split(",").str[0].str.strip()
    cleaned["developer_name"] = (
        cleaned["Developers"].astype(str).str.strip().str.replace(r"\s+", " ", regex=True)
    )

    audit.log_step(
        step_num=6,
        title="Quarantine Incomplete Metadata (Missing Genres/Developers) & Normalize Text",
        problem="8,438+ rows lack Genres or Developers, and multi-genre strings have inconsistent casing/whitespace.",
        impact="Incomplete records pollute genre/studio analytics and create 'unknown' buckets.",
        fix_summary="Quarantine rows missing Genres or Developers; normalize remaining text via .str.strip().str.casefold().",
        pandas_api="Series.isna() quarantine + Series.str.strip().str.casefold().str.split(',').str[0]",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=int(incomplete_meta.sum()),
    )
    return cleaned


def parse_and_quarantine_invalid_dates(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 7: Parse 'Release date' with errors='coerce' and quarantine rows with invalid/missing release dates."""
    before = len(df)
    raw_dates = df["Release date"] if "Release date" in df.columns else pd.Series(pd.NA, index=df.index)
    parsed = pd.to_datetime(raw_dates, format="mixed", errors="coerce")
    invalid_mask = parsed.isna()

    if invalid_mask.any():
        q_rows = df.loc[invalid_mask].copy()
        q_rows["quarantine_reason"] = "invalid_or_missing_release_date"
        audit.quarantined_frames.append(q_rows)

    cleaned = df.loc[~invalid_mask].copy()
    cleaned["release_date"] = parsed.loc[~invalid_mask]
    cleaned["needs_date_review"] = False

    audit.log_step(
        step_num=7,
        title="Parse Mixed Release Dates & Quarantine Unparseable Dates",
        problem="Release dates appear as mixed strings ('Oct 21, 2008') or unparseable/missing placeholders.",
        impact="Prevents chronological resampling and cohort grouping.",
        fix_summary="Parse with pd.to_datetime(..., format='mixed', errors='coerce') and quarantine NaT rows.",
        pandas_api="pd.to_datetime(col, format='mixed', errors='coerce')",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=int(invalid_mask.sum()),
    )
    return cleaned


def standardize_release_timestamps_utc(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 8: Localize parsed release timestamps to Steam's Pacific timezone and convert to UTC."""
    before = len(df)
    localized = df["release_date"].dt.tz_localize("America/Los_Angeles", ambiguous="NaT", nonexistent="shift_forward")
    df["release_timestamp_utc"] = localized.dt.tz_convert("UTC")
    df["release_date"] = df["release_timestamp_utc"].dt.date

    audit.log_step(
        step_num=8,
        title="Standardize Storefront Timestamps to UTC",
        problem="Steam release timestamps originate in Pacific Time while database/alert clocks operate in UTC.",
        impact="Cross-midnight releases shift calendar dates by one day during daily/monthly aggregation.",
        fix_summary="Localize timestamps to 'America/Los_Angeles' and convert to 'UTC' via tz_convert('UTC').",
        pandas_api="dt.tz_localize('America/Los_Angeles').dt.tz_convert('UTC')",
        rows_before=before,
        rows_after=len(df),
        affected_rows=len(df),
    )
    return df


def clean_prices_and_flag_free_games(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 9: Extract numeric price and currency unit with regex + map, quarantine unconvertible prices, and flag F2P."""
    before = len(df)
    raw_price = df["Price"].astype("string").str.strip()
    is_free_text = raw_price.str.casefold().isin(["free", "free to play", "f2p"])

    extracted = raw_price.str.extract(r"^\s*([$€£₺]|USD|EUR|TRY)?\s*([0-9]+(?:\.[0-9]+)?)\s*(USD|EUR|TRY)?\s*$")
    unit_token = extracted[0].fillna(extracted[2]).fillna("USD").str.upper()
    fx_to_usd = unit_token.map({"$": 1.0, "USD": 1.0, "€": 1.08, "EUR": 1.08, "£": 1.27, "₺": 0.029, "TRY": 0.029})

    numeric_amount = pd.to_numeric(extracted[1], errors="coerce")
    price_usd = (numeric_amount * fx_to_usd).where(~is_free_text, 0.0)
    invalid_price = price_usd.isna()

    if invalid_price.any():
        q_rows = df.loc[invalid_price].copy()
        q_rows["quarantine_reason"] = "missing_or_unconvertible_price"
        audit.quarantined_frames.append(q_rows)

    cleaned = df.loc[~invalid_price].copy()
    cleaned["price_usd"] = price_usd.loc[~invalid_price]
    cleaned["is_free_to_play"] = cleaned["price_usd"].eq(0.0)

    audit.log_step(
        step_num=9,
        title="Regex Unit Extraction & Free-to-Play Classification",
        problem="Price column mixes floats, currency symbols, 'Free' text, and missing/unconvertible tokens.",
        impact="String-typed prices block numeric aggregation and confuse true $0 F2P games with missing prices.",
        fix_summary="Extract magnitude & unit via str.extract() + .map(), keep valid $0 F2P games, quarantine unconvertible prices.",
        pandas_api="Series.str.extract() + Series.map(fx_to_usd)",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=int(cleaned["is_free_to_play"].sum() + invalid_price.sum()),
    )
    return cleaned


def filter_unplayed_and_unreviewed_games(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """
    Step 10: Separate unrecorded/unplayed games (Average playtime forever == 0, 128,607 rows in raw data)
    and unreviewed games (Positive + Negative == 0) into quarantine so the final catalog contains only
    complete, actively played and reviewed games (~22k-24k rows).
    """
    before = len(df)
    raw_playtime = pd.to_numeric(df["Average playtime forever"], errors="coerce")
    pos = pd.to_numeric(df["Positive"], errors="coerce")
    neg = pd.to_numeric(df["Negative"], errors="coerce")
    total_reviews = pos + neg

    no_playtime = raw_playtime.isna() | (raw_playtime <= 0)
    no_reviews = total_reviews.isna() | (total_reviews <= 0)
    unmeasured_mask = no_playtime | no_reviews

    if unmeasured_mask.any():
        q_rows = df.loc[unmeasured_mask].copy()
        q_rows["quarantine_reason"] = np.where(
            no_playtime.loc[unmeasured_mask],
            "unrecorded_zero_playtime",
            "zero_user_reviews",
        )
        audit.quarantined_frames.append(q_rows)

    cleaned = df.loc[~unmeasured_mask].copy()
    cleaned["avg_playtime_minutes"] = raw_playtime.loc[~unmeasured_mask]
    cleaned["positive_reviews"] = pos.loc[~unmeasured_mask].astype("Int64")
    cleaned["negative_reviews"] = neg.loc[~unmeasured_mask].astype("Int64")
    cleaned["positive_ratio"] = cleaned["positive_reviews"] / (cleaned["positive_reviews"] + cleaned["negative_reviews"])

    audit.log_step(
        step_num=10,
        title="Filter Unrecorded Telemetry (Zero Playtime & Zero Reviews) to Quarantine",
        problem="128,607 games have 0 recorded playtime and 71,004 have 0 user reviews (missing telemetry, not true 0).",
        impact="Keeping unmeasured zeros distorts mean playtime downward by >80% and creates 0/0 review ratios.",
        fix_summary="Quarantine unplayed/unreviewed records so the clean Parquet retains only complete, measured games.",
        pandas_api="Boolean telemetry completeness filter (playtime > 0 & total_reviews > 0)",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=int(unmeasured_mask.sum()),
    )
    return cleaned


def parse_supported_languages_list_strings(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 11: Parse embedded Python list strings in 'Supported languages' vectorially and quarantine empty language lists."""
    before = len(df)
    raw_lang = df["Supported languages"].fillna("[]").astype(str).str.strip()
    inner = raw_lang.str.strip("[]").str.strip()
    empty_lang = inner == ""

    if empty_lang.any():
        q_rows = df.loc[empty_lang].copy()
        q_rows["quarantine_reason"] = "empty_supported_languages"
        audit.quarantined_frames.append(q_rows)

    cleaned = df.loc[~empty_lang].copy()
    clean_inner = inner.loc[~empty_lang]
    cleaned["language_count"] = (clean_inner.str.count(",") + 1).astype(int)
    cleaned["has_turkish_support"] = raw_lang.loc[~empty_lang].str.contains(r"\bturkish\b", case=False, regex=True)

    audit.log_step(
        step_num=11,
        title="Parse Embedded Python List Strings in Supported Languages",
        problem="Supported languages are stored as serialized list text (\"['English', 'Turkish']\", '[]').",
        impact="Cannot filter localization support or count supported languages natively.",
        fix_summary="Strip brackets, quarantine empty '[]' lists, and compute language_count & has_turkish_support vectorially.",
        pandas_api="Series.str.strip('[]').str.count(',') + Series.str.contains(r'\\bturkish\\b')",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=int(empty_lang.sum()),
    )
    return cleaned


def filter_non_games_and_build_platform_summary(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 12: Normalize boolean OS flags into platform_summary and quarantine Playtest/Demo/SDK entries."""
    before = len(df)
    non_game_mask = df["title"].str.contains(r"\b(?:playtest|demo|sdk|server|soundtrack)\b", case=False, regex=True)

    if non_game_mask.any():
        q_rows = df.loc[non_game_mask].copy()
        q_rows["quarantine_reason"] = "non_game_playtest_demo_or_sdk"
        audit.quarantined_frames.append(q_rows)

    cleaned = df.loc[~non_game_mask].copy()
    win = cleaned["Windows"].astype("boolean").fillna(False) if "Windows" in cleaned.columns else pd.Series(False, index=cleaned.index)
    mac = cleaned["Mac"].astype("boolean").fillna(False) if "Mac" in cleaned.columns else pd.Series(False, index=cleaned.index)
    lin = cleaned["Linux"].astype("boolean").fillna(False) if "Linux" in cleaned.columns else pd.Series(False, index=cleaned.index)

    parts = (
        np.where(win, "win+", "")
        + np.where(mac, "mac+", "")
        + np.where(lin, "linux+", "")
    )
    summary = pd.Series(parts, index=cleaned.index).str.rstrip("+")
    cleaned["platform_summary"] = summary.where(summary != "", "unknown")
    cleaned["is_playtest_or_demo"] = False

    audit.log_step(
        step_num=12,
        title="Quarantine Non-Game Entries (Playtest/Demo/SDK) & Normalize OS Flags",
        problem="Playtest, Demo, SDK, and Soundtrack entries mix with full retail games; OS flags span 3 columns.",
        impact="Skews pricing and playtime comparisons when non-game utilities are included.",
        fix_summary="Quarantine non-game entries via regex and combine Windows/Mac/Linux into 'platform_summary'.",
        pandas_api="Series.str.contains(r'\\b(playtest|demo|...)\\b') + np.where() assembly",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=int(non_game_mask.sum()),
    )
    return cleaned


def enrich_with_platform_tier_directory(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 13: Left-merge with a validated reference platform directory using validate='many_to_one' and indicator=True."""
    before = len(df)
    directory = pd.DataFrame({
        "platform_summary": ["win", "win+mac", "win+linux", "win+mac+linux", "mac", "linux", "unknown"],
        "platform_tier": [
            "Windows Exclusive",
            "Desktop Dual (Win/Mac)",
            "PC Open (Win/Linux)",
            "Cross-Platform Full",
            "macOS Exclusive",
            "Linux Exclusive",
            "Unlisted OS",
        ],
    })
    assert directory["platform_summary"].is_unique, "Reference directory keys must be unique"
    merged = df.merge(
        directory,
        on="platform_summary",
        how="left",
        validate="many_to_one",
        indicator="_merge_status",
    )
    unmatched = int((merged["_merge_status"] == "left_only").sum())
    merged["platform_tier"] = merged["platform_tier"].fillna("Other Combination")
    merged = merged.drop(columns=["_merge_status"])

    audit.log_step(
        step_num=13,
        title="Reference Directory Lookup with Many-to-One Merge Contract",
        problem="Platform codes require human-readable tier labels without risking row multiplication from duplicate lookup keys.",
        impact="Silent row duplication if lookup table has repeated keys, or silent drops on unmatched codes.",
        fix_summary="Left-merge platform directory with validate='many_to_one' and indicator=True.",
        pandas_api="df.merge(directory, on='platform_summary', how='left', validate='many_to_one', indicator=True)",
        rows_before=before,
        rows_after=len(merged),
        affected_rows=unmatched,
    )
    return merged


def quarantine_impossible_numeric_outliers(df: pd.DataFrame, audit: CleaningAuditLog) -> pd.DataFrame:
    """Step 14: Quarantine rows with negative values or extreme placeholder prices > $500."""
    before = len(df)
    neg_price = df["price_usd"] < 0
    extreme_price = df["price_usd"] > 500.0
    neg_reviews = (df["positive_reviews"] < 0) | (df["negative_reviews"] < 0)
    outlier_mask = neg_price | extreme_price | neg_reviews

    if outlier_mask.any():
        q_rows = df.loc[outlier_mask].copy()
        q_rows["quarantine_reason"] = np.where(
            extreme_price.loc[outlier_mask],
            "placeholder_price_above_500_usd",
            "negative_numeric_value",
        )
        audit.quarantined_frames.append(q_rows)

    cleaned = df.loc[~outlier_mask].copy()
    audit.log_step(
        step_num=14,
        title="Quarantine Impossible Values & Placeholder Price Outliers (>$500)",
        problem="Test/placeholder listings priced up to $999.99 and potential negative numbers distort mean statistics.",
        impact="Pulls genre mean prices far above typical retail prices ($10-$60).",
        fix_summary="Quarantine negative values and placeholder listings > $500 while preserving legitimate indie/AAA prices.",
        pandas_api="Boolean domain bounds mask -> quarantine_frames",
        rows_before=before,
        rows_after=len(cleaned),
        affected_rows=int(outlier_mask.sum()),
    )
    return cleaned


def reconcile_and_export_parquet(
    clean_df: pd.DataFrame,
    audit: CleaningAuditLog,
    parquet_path: Path,
    quarantine_csv_path: Path,
) -> pd.DataFrame:
    """Step 15: Verify strict row accounting assertions and export cleaned Parquet + quarantine CSV."""
    before = len(clean_df)
    export_cols = [
        "steam_app_id",
        "title",
        "release_date",
        "needs_date_review",
        "price_usd",
        "is_free_to_play",
        "positive_reviews",
        "negative_reviews",
        "positive_ratio",
        "avg_playtime_minutes",
        "primary_genre",
        "genres_normalized",
        "language_count",
        "has_turkish_support",
        "platform_summary",
        "platform_tier",
        "is_playtest_or_demo",
        "developer_name",
    ]
    available_cols = [c for c in export_cols if c in clean_df.columns]

    # Catch any residual NA in exported columns and move those rows to quarantine
    residual_na_mask = clean_df[available_cols].isna().any(axis=1)
    if residual_na_mask.any():
        q_rows = clean_df.loc[residual_na_mask].copy()
        q_rows["quarantine_reason"] = "residual_missing_field"
        audit.quarantined_frames.append(q_rows)
        clean_df = clean_df.loc[~residual_na_mask].copy()

    quarantine_df = (
        pd.concat(audit.quarantined_frames, ignore_index=True)
        if audit.quarantined_frames
        else pd.DataFrame(columns=["raw_row_index", "steam_app_id", "quarantine_reason"])
    )

    kept = len(clean_df)
    removed = audit.exact_replay_count + len(quarantine_df)
    assert kept + removed == audit.raw_row_count, (
        f"Row reconciliation failed: kept({kept}) + removed({removed}) != raw({audit.raw_row_count})"
    )
    assert clean_df["steam_app_id"].is_unique, "Final cleaned steam_app_id must be strictly unique"
    final_df = clean_df[available_cols].copy()
    assert final_df.isna().sum().sum() == 0, "Final cleaned catalog must have zero missing values"

    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    quarantine_csv_path.parent.mkdir(parents=True, exist_ok=True)

    final_df.to_parquet(parquet_path, index=False, engine="pyarrow")
    quarantine_df.to_csv(quarantine_csv_path, index=False)

    audit.log_step(
        step_num=15,
        title="Row Reconciliation Assertion, Zero-NA Check & Parquet Export",
        problem="Pipeline must prove zero silent row loss, zero remaining nulls, and store cleaned data in Parquet.",
        impact="Guarantees auditability and enables fast selective column/row loading in the dashboard.",
        fix_summary="Assert kept + replays + quarantined == raw_row_count, is_unique, and 0 nulls; write PyArrow Parquet.",
        pandas_api="assert kept + removed == raw; df.to_parquet(engine='pyarrow')",
        rows_before=before,
        rows_after=len(final_df),
        affected_rows=len(final_df),
    )
    return final_df


def write_cleaning_report_markdown(audit: CleaningAuditLog, report_path: Path) -> None:
    """Generates CLEANING_REPORT.md documenting every problem, impact, fix, and row count."""
    lines = [
        "# Data Cleaning Report — Game Sales Hunter (Project 4)",
        "",
        "## Dataset Overview",
        "- **Source:** `FronkonGames/steam-games-dataset` (`data/raw/games.csv`)",
        f"- **Raw Rows Loaded:** {audit.raw_row_count:,}",
        f"- **Exact Replays Removed:** {audit.exact_replay_count:,}",
        f"- **Quarantined Records (Incomplete / Unmeasured / Outliers):** {audit.total_quarantined:,}",
        f"- **Final Complete Clean Catalog Rows:** {audit.raw_row_count - audit.exact_replay_count - audit.total_quarantined:,}",
        "",
        "## Step-by-Step Cleaning Pipeline (15 Vectorized Fixes)",
        "",
        "| Step | Fix Title | Rows Before | Rows After | Affected | Vectorized Pandas API |",
        "|---:|---|---:|---:|---:|---|",
    ]
    for s in audit.step_summaries:
        lines.append(
            f"| {s['step']} | {s['title']} | {s['rows_before']:,} | {s['rows_after']:,} | "
            f"{s['affected_rows']:,} | `{s['pandas_api']}` |"
        )
    lines.append("")
    for s in audit.step_summaries:
        lines.extend([
            f"### Step {s['step']}: {s['title']}",
            f"- **Problem:** {s['problem']}",
            f"- **Impact:** {s['impact']}",
            f"- **Fix:** {s['fix']}",
            f"- **Function / API:** `{s['pandas_api']}`",
            f"- **Row Accounting:** {s['rows_before']:,} -> {s['rows_after']:,} (affected: {s['affected_rows']:,})",
            "",
        ])
    report_path.write_text("\n".join(lines), encoding="utf-8")


def run_cleaning_pipeline(
    raw_csv_path: Path = Path("data/raw/games.csv"),
    output_dir: Path = Path("data/processed"),
    report_path: Path = Path("CLEANING_REPORT.md"),
) -> tuple[pd.DataFrame, pd.DataFrame, CleaningAuditLog]:
    """Orchestrates all 15 vectorized cleaning steps end-to-end and generates Parquet, quarantine CSV, and report."""
    audit = CleaningAuditLog()
    df = load_raw_games_csv(raw_csv_path, audit)
    df = remove_exact_replays(df, audit)
    df = quarantine_missing_ids_and_names(df, audit)
    df = resolve_duplicate_appid_revisions(df, audit)
    df = propagate_embedded_section_headings(df, audit)
    df = quarantine_missing_core_metadata(df, audit)
    df = parse_and_quarantine_invalid_dates(df, audit)
    df = standardize_release_timestamps_utc(df, audit)
    df = clean_prices_and_flag_free_games(df, audit)
    df = filter_unplayed_and_unreviewed_games(df, audit)
    df = parse_supported_languages_list_strings(df, audit)
    df = filter_non_games_and_build_platform_summary(df, audit)
    df = enrich_with_platform_tier_directory(df, audit)
    df = quarantine_impossible_numeric_outliers(df, audit)

    parquet_path = output_dir / "cleaned_games.parquet"
    quarantine_csv_path = output_dir / "quarantined_games.csv"
    clean_df = reconcile_and_export_parquet(df, audit, parquet_path, quarantine_csv_path)
    quarantine_df = (
        pd.concat(audit.quarantined_frames, ignore_index=True)
        if audit.quarantined_frames
        else pd.DataFrame()
    )
    write_cleaning_report_markdown(audit, report_path)
    return clean_df, quarantine_df, audit


if __name__ == "__main__":
    clean, quar, log = run_cleaning_pipeline()
    print(f"Pipeline complete! Raw: {log.raw_row_count:,} | Clean: {len(clean):,} | Quarantined: {len(quar):,}")
    print("Generated: data/processed/cleaned_games.parquet, data/processed/quarantined_games.csv, CLEANING_REPORT.md")