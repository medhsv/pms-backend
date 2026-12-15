CREATE TABLE IF NOT EXISTS ai_usage_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    feature TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    cost_usd NUMERIC(10, 6),
    latency_ms INTEGER,
    status TEXT NOT NULL CHECK (status IN ('SUCCESS', 'ERROR', 'FALLBACK_MODEL_USED')),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ai_usage_logs_user_id ON ai_usage_logs (user_id, created_at);

ALTER TABLE ai_usage_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_usage_logs FORCE ROW LEVEL SECURITY;

-- Append-only audit log, same principle as transactions (no UPDATE/DELETE
-- policy). A future SUPER_ADMIN cost dashboard reads this via a service-role
-- connection (bypassing RLS, same pattern as app/core/db.py's
-- service_connection()) rather than a broader RLS policy here.
CREATE POLICY ai_usage_logs_select ON ai_usage_logs FOR SELECT
    USING (user_id = current_setting('app.current_user_id', true)::uuid);

CREATE POLICY ai_usage_logs_insert ON ai_usage_logs FOR INSERT
    WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);
