CREATE TABLE IF NOT EXISTS daily_prices (
    asset_id UUID NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    price_date DATE NOT NULL,
    close_price NUMERIC(18, 4) NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('AMFI', 'UPSTOX', 'YFINANCE')),
    PRIMARY KEY (asset_id, price_date)
);

CREATE INDEX IF NOT EXISTS idx_daily_prices_date ON daily_prices (price_date);

-- Global shared table, no user_id, no RLS. Composite PK doubles as the
-- upsert target for the nightly EOD sync (ON CONFLICT (asset_id, price_date)).
