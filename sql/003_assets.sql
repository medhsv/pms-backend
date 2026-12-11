CREATE TABLE IF NOT EXISTS assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    isin TEXT UNIQUE,
    amfi_code TEXT UNIQUE,
    ticker TEXT,
    name TEXT NOT NULL,
    asset_type TEXT NOT NULL CHECK (asset_type IN ('MUTUAL_FUND', 'EQUITY', 'ETF')),
    sebi_category TEXT,
    market_cap_tier TEXT CHECK (market_cap_tier IN ('LARGE_CAP', 'MID_CAP', 'SMALL_CAP')),
    sector TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Global shared table, no user_id, no RLS.
