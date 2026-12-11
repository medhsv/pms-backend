CREATE TABLE IF NOT EXISTS ai_asset_insights (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    asset_id UUID NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    summary TEXT NOT NULL,
    sentiment_tag TEXT CHECK (
        sentiment_tag IN ('BULLISH_CATALYST', 'EARNINGS_WATCH', 'RISK_ALERT', 'NOISE')
    ),
    similar_assets_json JSONB
);

CREATE INDEX IF NOT EXISTS idx_ai_asset_insights_asset_id
    ON ai_asset_insights (asset_id, generated_at DESC);

-- Global shared table, no user_id, no RLS: one insight serves every user
-- holding that asset.
