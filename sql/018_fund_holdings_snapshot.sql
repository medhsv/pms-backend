CREATE TABLE IF NOT EXISTS fund_holdings_snapshot (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    asset_id UUID NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    holding_stock_isin TEXT NOT NULL,
    holding_stock_name TEXT NOT NULL,
    weight_pct NUMERIC(5, 2) NOT NULL,
    as_of_month DATE NOT NULL,
    UNIQUE (asset_id, holding_stock_isin, as_of_month)
);

CREATE INDEX IF NOT EXISTS idx_fund_holdings_snapshot_asset_id ON fund_holdings_snapshot (asset_id, as_of_month);

-- Global reference data, no RLS — see Plan/phase-3-eod-pricing-analytics.md
-- scope item 5. Populated via a SUPER_ADMIN-only upload endpoint (no free
-- bulk AMC portfolio-disclosure API exists), not scraped automatically.
