CREATE TABLE IF NOT EXISTS ai_goal_assessments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    goal_id UUID NOT NULL REFERENCES user_goals(id) ON DELETE CASCADE,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    metrics_snapshot JSONB NOT NULL,
    ai_narrative JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_goal_assessments_goal_id
    ON ai_goal_assessments (goal_id, generated_at DESC);

ALTER TABLE ai_goal_assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_goal_assessments FORCE ROW LEVEL SECURITY;

CREATE POLICY ai_goal_assessments_all ON ai_goal_assessments
    USING (user_id = current_setting('app.current_user_id', true)::uuid)
    WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);
