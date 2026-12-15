CREATE TABLE IF NOT EXISTS net_worth_assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    asset_class TEXT NOT NULL CHECK (asset_class IN ('FD', 'EPF', 'PPF', 'INSURANCE', 'OTHER')),
    institution_name TEXT,
    current_value NUMERIC(18, 2) NOT NULL,
    interest_rate NUMERIC(5, 2),
    maturity_date DATE,
    last_updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_net_worth_assets_user_id ON net_worth_assets (user_id);

ALTER TABLE net_worth_assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE net_worth_assets FORCE ROW LEVEL SECURITY;

-- Private to the owning user, not shareable via portfolio_access — same as
-- user_goals. These are manual balances, never traded/priced.
CREATE POLICY net_worth_assets_select ON net_worth_assets FOR SELECT
    USING (user_id = current_setting('app.current_user_id', true)::uuid);
CREATE POLICY net_worth_assets_insert ON net_worth_assets FOR INSERT
    WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);
CREATE POLICY net_worth_assets_update ON net_worth_assets FOR UPDATE
    USING (user_id = current_setting('app.current_user_id', true)::uuid);
CREATE POLICY net_worth_assets_delete ON net_worth_assets FOR DELETE
    USING (user_id = current_setting('app.current_user_id', true)::uuid);
