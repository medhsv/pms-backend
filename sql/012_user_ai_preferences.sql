CREATE TABLE IF NOT EXISTS user_ai_preferences (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    review_frequency TEXT NOT NULL DEFAULT 'MONTHLY'
        CHECK (review_frequency IN ('DAILY', 'WEEKLY', 'MONTHLY', 'MANUAL')),
    preferred_day INTEGER,
    last_evaluated_at TIMESTAMPTZ,
    next_due_at TIMESTAMPTZ
);

ALTER TABLE user_ai_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_ai_preferences FORCE ROW LEVEL SECURITY;

CREATE POLICY user_ai_preferences_all ON user_ai_preferences
    USING (user_id = current_setting('app.current_user_id', true)::uuid)
    WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);
