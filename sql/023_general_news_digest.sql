CREATE TABLE IF NOT EXISTS general_news_digest (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    summary TEXT NOT NULL,
    headline_count INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_general_news_digest_generated_at ON general_news_digest (generated_at DESC);

-- Global, no RLS: one shared AI-written "market today" narrative per
-- generation, not per-user and not per-headline — keeps AI cost bounded
-- regardless of how many general headlines come in between runs.
