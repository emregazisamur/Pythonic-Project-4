# Data Cleaning Report — Game Sales Hunter (Project 4)

## Dataset Overview
- **Source:** `FronkonGames/steam-games-dataset` (`data/raw/games.csv`)
- **Raw Rows Loaded:** 154,221
- **Exact Replays Removed:** 0
- **Quarantined Records (Incomplete / Unmeasured / Outliers):** 130,872
- **Final Complete Clean Catalog Rows:** 23,349

## Step-by-Step Cleaning Pipeline (15 Vectorized Fixes)

| Step | Fix Title | Rows Before | Rows After | Affected | Vectorized Pandas API |
|---:|---|---:|---:|---:|---|
| 1 | Boundary Type Enforcement & Custom NA Tokens | 154,221 | 154,221 | 1,761,960 | `pd.read_csv(dtype={'AppID': 'string'}, na_values=CUSTOM_NA_VALUES)` |
| 2 | Remove Exact Full-Row Replays | 154,221 | 154,221 | 0 | `df.duplicated(subset=data_cols, keep='first')` |
| 3 | Quarantine Unidentifiable Rows (Missing AppID or Name) | 154,221 | 154,218 | 3 | `df.isna() | str.strip().eq('') -> quarantine log` |
| 4 | Resolve Conflicting Duplicate AppID Revisions | 154,218 | 154,218 | 0 | `df['steam_app_id'].duplicated(keep=False) + sort_values()` |
| 5 | Propagate & Strip Embedded Section Headings | 154,218 | 154,218 | 0 | `Series.where(heading).str.removesuffix('[edit]').ffill()` |
| 6 | Quarantine Incomplete Metadata (Missing Genres/Developers) & Normalize Text | 154,218 | 145,617 | 8,601 | `Series.isna() quarantine + Series.str.strip().str.casefold().str.split(',').str[0]` |
| 7 | Parse Mixed Release Dates & Quarantine Unparseable Dates | 145,617 | 145,617 | 0 | `pd.to_datetime(col, format='mixed', errors='coerce')` |
| 8 | Standardize Storefront Timestamps to UTC | 145,617 | 145,617 | 145,617 | `dt.tz_localize('America/Los_Angeles').dt.tz_convert('UTC')` |
| 9 | Regex Unit Extraction & Free-to-Play Classification | 145,617 | 145,617 | 21,476 | `Series.str.extract() + Series.map(fx_to_usd)` |
| 10 | Filter Unrecorded Telemetry (Zero Playtime & Zero Reviews) to Quarantine | 145,617 | 23,360 | 122,257 | `Boolean telemetry completeness filter (playtime > 0 & total_reviews > 0)` |
| 11 | Parse Embedded Python List Strings in Supported Languages | 23,360 | 23,359 | 1 | `Series.str.strip('[]').str.count(',') + Series.str.contains(r'\bturkish\b')` |
| 12 | Quarantine Non-Game Entries (Playtest/Demo/SDK) & Normalize OS Flags | 23,359 | 23,349 | 10 | `Series.str.contains(r'\b(playtest|demo|...)\b') + np.where() assembly` |
| 13 | Reference Directory Lookup with Many-to-One Merge Contract | 23,349 | 23,349 | 1 | `df.merge(directory, on='platform_summary', how='left', validate='many_to_one', indicator=True)` |
| 14 | Quarantine Impossible Values & Placeholder Price Outliers (>$500) | 23,349 | 23,349 | 0 | `Boolean domain bounds mask -> quarantine_frames` |
| 15 | Row Reconciliation Assertion, Zero-NA Check & Parquet Export | 23,349 | 23,349 | 23,349 | `assert kept + removed == raw; df.to_parquet(engine='pyarrow')` |

### Step 1: Boundary Type Enforcement & Custom NA Tokens
- **Problem:** AppID read as int64 drops string semantics; placeholders like 'null', 'TBD', '-' masquerade as valid text.
- **Impact:** Silent ID corruption and false non-null counts during grouping.
- **Fix:** Read AppID with dtype='string' and pass explicit CUSTOM_NA_VALUES at pd.read_csv() boundary.
- **Function / API:** `pd.read_csv(dtype={'AppID': 'string'}, na_values=CUSTOM_NA_VALUES)`
- **Row Accounting:** 154,221 -> 154,221 (affected: 1,761,960)

### Step 2: Remove Exact Full-Row Replays
- **Problem:** Export pipelines can re-emit identical rows across overlapping scrape windows.
- **Impact:** Inflates total game counts and biases genre aggregations.
- **Fix:** Identify full-row copies via df.duplicated(keep='first') and retain only the first occurrence.
- **Function / API:** `df.duplicated(subset=data_cols, keep='first')`
- **Row Accounting:** 154,221 -> 154,221 (affected: 0)

### Step 3: Quarantine Unidentifiable Rows (Missing AppID or Name)
- **Problem:** Records in the raw export lack game titles or AppIDs.
- **Impact:** Primary key violation in PostgreSQL and broken labels in dashboard charts.
- **Fix:** Isolate missing-ID and missing-Name rows into quarantined_frames with explicit failure reasons.
- **Function / API:** `df.isna() | str.strip().eq('') -> quarantine log`
- **Row Accounting:** 154,221 -> 154,218 (affected: 3)

### Step 4: Resolve Conflicting Duplicate AppID Revisions
- **Problem:** Multiple export snapshots for the same AppID can carry conflicting prices or metadata.
- **Impact:** Violates one-row-per-game grain and causes primary key conflicts on database upsert.
- **Fix:** Flag repeated IDs with duplicated(keep=False), keep the highest-completeness row, and quarantine superseded copies.
- **Function / API:** `df['steam_app_id'].duplicated(keep=False) + sort_values()`
- **Row Accounting:** 154,218 -> 154,218 (affected: 0)

### Step 5: Propagate & Strip Embedded Section Headings
- **Problem:** Scraped exports occasionally interleave category heading rows (e.g., 'Action[edit]') among data rows.
- **Impact:** Treats section headers as playable games with missing prices.
- **Fix:** Carry heading labels forward with .where(heading).ffill() and quarantine header-only rows.
- **Function / API:** `Series.where(heading).str.removesuffix('[edit]').ffill()`
- **Row Accounting:** 154,218 -> 154,218 (affected: 0)

### Step 6: Quarantine Incomplete Metadata (Missing Genres/Developers) & Normalize Text
- **Problem:** 8,438+ rows lack Genres or Developers, and multi-genre strings have inconsistent casing/whitespace.
- **Impact:** Incomplete records pollute genre/studio analytics and create 'unknown' buckets.
- **Fix:** Quarantine rows missing Genres or Developers; normalize remaining text via .str.strip().str.casefold().
- **Function / API:** `Series.isna() quarantine + Series.str.strip().str.casefold().str.split(',').str[0]`
- **Row Accounting:** 154,218 -> 145,617 (affected: 8,601)

### Step 7: Parse Mixed Release Dates & Quarantine Unparseable Dates
- **Problem:** Release dates appear as mixed strings ('Oct 21, 2008') or unparseable/missing placeholders.
- **Impact:** Prevents chronological resampling and cohort grouping.
- **Fix:** Parse with pd.to_datetime(..., format='mixed', errors='coerce') and quarantine NaT rows.
- **Function / API:** `pd.to_datetime(col, format='mixed', errors='coerce')`
- **Row Accounting:** 145,617 -> 145,617 (affected: 0)

### Step 8: Standardize Storefront Timestamps to UTC
- **Problem:** Steam release timestamps originate in Pacific Time while database/alert clocks operate in UTC.
- **Impact:** Cross-midnight releases shift calendar dates by one day during daily/monthly aggregation.
- **Fix:** Localize timestamps to 'America/Los_Angeles' and convert to 'UTC' via tz_convert('UTC').
- **Function / API:** `dt.tz_localize('America/Los_Angeles').dt.tz_convert('UTC')`
- **Row Accounting:** 145,617 -> 145,617 (affected: 145,617)

### Step 9: Regex Unit Extraction & Free-to-Play Classification
- **Problem:** Price column mixes floats, currency symbols, 'Free' text, and missing/unconvertible tokens.
- **Impact:** String-typed prices block numeric aggregation and confuse true $0 F2P games with missing prices.
- **Fix:** Extract magnitude & unit via str.extract() + .map(), keep valid $0 F2P games, quarantine unconvertible prices.
- **Function / API:** `Series.str.extract() + Series.map(fx_to_usd)`
- **Row Accounting:** 145,617 -> 145,617 (affected: 21,476)

### Step 10: Filter Unrecorded Telemetry (Zero Playtime & Zero Reviews) to Quarantine
- **Problem:** 128,607 games have 0 recorded playtime and 71,004 have 0 user reviews (missing telemetry, not true 0).
- **Impact:** Keeping unmeasured zeros distorts mean playtime downward by >80% and creates 0/0 review ratios.
- **Fix:** Quarantine unplayed/unreviewed records so the clean Parquet retains only complete, measured games.
- **Function / API:** `Boolean telemetry completeness filter (playtime > 0 & total_reviews > 0)`
- **Row Accounting:** 145,617 -> 23,360 (affected: 122,257)

### Step 11: Parse Embedded Python List Strings in Supported Languages
- **Problem:** Supported languages are stored as serialized list text ("['English', 'Turkish']", '[]').
- **Impact:** Cannot filter localization support or count supported languages natively.
- **Fix:** Strip brackets, quarantine empty '[]' lists, and compute language_count & has_turkish_support vectorially.
- **Function / API:** `Series.str.strip('[]').str.count(',') + Series.str.contains(r'\bturkish\b')`
- **Row Accounting:** 23,360 -> 23,359 (affected: 1)

### Step 12: Quarantine Non-Game Entries (Playtest/Demo/SDK) & Normalize OS Flags
- **Problem:** Playtest, Demo, SDK, and Soundtrack entries mix with full retail games; OS flags span 3 columns.
- **Impact:** Skews pricing and playtime comparisons when non-game utilities are included.
- **Fix:** Quarantine non-game entries via regex and combine Windows/Mac/Linux into 'platform_summary'.
- **Function / API:** `Series.str.contains(r'\b(playtest|demo|...)\b') + np.where() assembly`
- **Row Accounting:** 23,359 -> 23,349 (affected: 10)

### Step 13: Reference Directory Lookup with Many-to-One Merge Contract
- **Problem:** Platform codes require human-readable tier labels without risking row multiplication from duplicate lookup keys.
- **Impact:** Silent row duplication if lookup table has repeated keys, or silent drops on unmatched codes.
- **Fix:** Left-merge platform directory with validate='many_to_one' and indicator=True.
- **Function / API:** `df.merge(directory, on='platform_summary', how='left', validate='many_to_one', indicator=True)`
- **Row Accounting:** 23,349 -> 23,349 (affected: 1)

### Step 14: Quarantine Impossible Values & Placeholder Price Outliers (>$500)
- **Problem:** Test/placeholder listings priced up to $999.99 and potential negative numbers distort mean statistics.
- **Impact:** Pulls genre mean prices far above typical retail prices ($10-$60).
- **Fix:** Quarantine negative values and placeholder listings > $500 while preserving legitimate indie/AAA prices.
- **Function / API:** `Boolean domain bounds mask -> quarantine_frames`
- **Row Accounting:** 23,349 -> 23,349 (affected: 0)

### Step 15: Row Reconciliation Assertion, Zero-NA Check & Parquet Export
- **Problem:** Pipeline must prove zero silent row loss, zero remaining nulls, and store cleaned data in Parquet.
- **Impact:** Guarantees auditability and enables fast selective column/row loading in the dashboard.
- **Fix:** Assert kept + replays + quarantined == raw_row_count, is_unique, and 0 nulls; write PyArrow Parquet.
- **Function / API:** `assert kept + removed == raw; df.to_parquet(engine='pyarrow')`
- **Row Accounting:** 23,349 -> 23,349 (affected: 23,349)
