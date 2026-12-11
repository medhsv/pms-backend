CREATE TABLE IF NOT EXISTS asset_news (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    asset_id UUID NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    published_at TIMESTAMPTZ NOT NULL,
    content_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (asset_id, content_hash)
);

CREATE INDEX IF NOT EXISTS idx_asset_news_asset_id ON asset_news (asset_id);

-- Global shared table, no user_id, no RLS. content_hash dedups headlines
-- fetched for the same asset across repeated nightly RSS/announcement pulls.
