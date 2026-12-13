-- schema.sql: safe to run multiple times (init-db can be called repeatedly)

CREATE TABLE IF NOT EXISTS users (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                 TEXT          NOT NULL UNIQUE,
    telegram_chat_id     BIGINT        NOT NULL UNIQUE,
    monthly_budget_try   NUMERIC(12,2) NOT NULL CHECK (monthly_budget_try > 0),
    spent_this_month_try NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (spent_this_month_try >= 0)
);

CREATE TABLE IF NOT EXISTS stores (
    id        INTEGER PRIMARY KEY,          -- CheapShark storeID, not auto-generated
    name      TEXT    NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS games (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cheapshark_game_id  TEXT NOT NULL UNIQUE,
    title               TEXT NOT NULL,
    steam_app_id        INTEGER,
    cheapest_price_ever NUMERIC(10,2),
    cheapest_ever_date  TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS wishlist (
    user_id          BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    game_id          BIGINT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    target_price_usd NUMERIC(10,2) CHECK (target_price_usd IS NULL OR target_price_usd > 0),
    added_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, game_id)
);
-- Reverse direction lookup (get_users_wanting_game / group_deal rule)
CREATE INDEX IF NOT EXISTS idx_wishlist_game ON wishlist (game_id);

CREATE TABLE IF NOT EXISTS price_snapshots (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    game_id      BIGINT        NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    store_id     INTEGER       NOT NULL REFERENCES stores(id),
    sale_price   NUMERIC(10,2) NOT NULL CHECK (sale_price >= 0),
    normal_price NUMERIC(10,2) NOT NULL CHECK (normal_price >= 0),
    savings_pct  NUMERIC(5,2)  NOT NULL,
    source       TEXT          NOT NULL,
    fetched_at   TIMESTAMPTZ   NOT NULL,
    raw_payload  JSONB         NOT NULL DEFAULT '{}'::jsonb
);
-- 30-day AVG window
CREATE INDEX IF NOT EXISTS idx_snapshots_game_time
    ON price_snapshots (game_id, fetched_at DESC);
-- Latest price per store
CREATE INDEX IF NOT EXISTS idx_snapshots_game_store_time
    ON price_snapshots (game_id, store_id, fetched_at DESC);

CREATE TABLE IF NOT EXISTS fx_rates (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    currency_code TEXT          NOT NULL,
    buying        NUMERIC(12,4) NOT NULL CHECK (buying > 0),
    selling       NUMERIC(12,4) NOT NULL CHECK (selling > 0),
    source        TEXT          NOT NULL,
    fetched_at    TIMESTAMPTZ   NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fx_code_time ON fx_rates (currency_code, fetched_at DESC);

CREATE TABLE IF NOT EXISTS sale_events (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       TEXT NOT NULL,
    start_date DATE NOT NULL,
    end_date   DATE NOT NULL,
    source_url TEXT NOT NULL,
    CHECK (end_date >= start_date),
    UNIQUE (name, start_date)               -- needed by upsert_sale_events
);

CREATE TABLE IF NOT EXISTS alerts (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     BIGINT NOT NULL REFERENCES users(id)           ON DELETE CASCADE,
    game_id     BIGINT NOT NULL REFERENCES games(id)           ON DELETE CASCADE,
    snapshot_id BIGINT NOT NULL REFERENCES price_snapshots(id) ON DELETE CASCADE,
    rule_type   TEXT   NOT NULL,
    message     TEXT   NOT NULL,
    sent_at     TIMESTAMPTZ,
    UNIQUE (user_id, rule_type, snapshot_id)  -- record_alert_if_new relies on this
);

-- Most recent snapshot per (game, store); used by get_latest_snapshots_by_store
CREATE OR REPLACE VIEW latest_store_prices AS
SELECT DISTINCT ON (game_id, store_id) *
FROM price_snapshots
ORDER BY game_id, store_id, fetched_at DESC;

-- Project 4 additions: cleaned catalog analytics & quarantined dirty rows

CREATE TABLE IF NOT EXISTS cleaned_game_catalog (
    steam_app_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    release_date DATE,
    needs_date_review BOOLEAN NOT NULL DEFAULT FALSE,
    price_usd NUMERIC(10, 2) CHECK (price_usd IS NULL OR price_usd >= 0),
    is_free_to_play BOOLEAN NOT NULL DEFAULT FALSE,
    positive_reviews INTEGER CHECK (positive_reviews IS NULL OR positive_reviews >= 0),
    negative_reviews INTEGER CHECK (negative_reviews IS NULL OR negative_reviews >= 0),
    positive_ratio NUMERIC(5, 4) CHECK (positive_ratio IS NULL OR (positive_ratio >= 0 AND positive_ratio <= 1)),
    avg_playtime_minutes NUMERIC(10, 2) CHECK (avg_playtime_minutes IS NULL OR avg_playtime_minutes >= 0),
    primary_genre TEXT NOT NULL,
    language_count INTEGER NOT NULL DEFAULT 0 CHECK (language_count >= 0),
    has_turkish_support BOOLEAN NOT NULL DEFAULT FALSE,
    platform_summary TEXT NOT NULL,
    developer_name TEXT,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS quarantined_records (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    raw_row_index INTEGER NOT NULL,
    steam_app_id TEXT,
    quarantine_reason TEXT NOT NULL,
    raw_payload JSONB NOT NULL,
    quarantined_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_cleaned_catalog_genre
    ON cleaned_game_catalog (primary_genre);

CREATE INDEX IF NOT EXISTS idx_cleaned_catalog_release_date
    ON cleaned_game_catalog (release_date);