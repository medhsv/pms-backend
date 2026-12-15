CREATE TABLE IF NOT EXISTS general_news (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scope TEXT NOT NULL CHECK (scope IN ('INDIA', 'GLOBAL')),
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    published_at TIMESTAMPTZ NOT NULL,
    content_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (content_hash)
);

CREATE INDEX IF NOT EXISTS idx_general_news_published_at ON general_news (published_at DESC);

-- Global shared table, no user_id, no RLS — same shape/purpose as
-- asset_news, but for market-wide (not asset-specific) headlines. Purged
-- after settings.news_retention_days by the intraday news job.
