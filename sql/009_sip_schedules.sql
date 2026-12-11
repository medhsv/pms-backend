CREATE TABLE IF NOT EXISTS sip_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    asset_id UUID NOT NULL REFERENCES assets(id) ON DELETE RESTRICT,
    sip_mode TEXT NOT NULL CHECK (sip_mode IN ('AMOUNT', 'QUANTITY')),
    amount NUMERIC(18, 2),
    quantity NUMERIC(18, 4),
    frequency TEXT NOT NULL CHECK (frequency IN ('DAILY', 'WEEKLY', 'MONTHLY')),
    execution_day INTEGER NOT NULL,
    start_date DATE NOT NULL,
    next_run_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'PAUSED', 'STOPPED')),
    paused_at TIMESTAMPTZ,
    stopped_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        (sip_mode = 'AMOUNT' AND amount IS NOT NULL AND quantity IS NULL)
        OR (sip_mode = 'QUANTITY' AND quantity IS NOT NULL AND amount IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_sip_schedules_due ON sip_schedules (status, next_run_date);
CREATE INDEX IF NOT EXISTS idx_sip_schedules_account_id ON sip_schedules (account_id);

ALTER TABLE sip_schedules ENABLE ROW LEVEL SECURITY;
ALTER TABLE sip_schedules FORCE ROW LEVEL SECURITY;

CREATE POLICY sip_schedules_select ON sip_schedules FOR SELECT
    USING (
        user_id = current_setting('app.current_user_id', true)::uuid
        OR account_id IN (
            SELECT account_id FROM portfolio_access
            WHERE granted_to_user_id = current_setting('app.current_user_id', true)::uuid
        )
    );

CREATE POLICY sip_schedules_insert ON sip_schedules FOR INSERT
    WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);

CREATE POLICY sip_schedules_update ON sip_schedules FOR UPDATE
    USING (
        user_id = current_setting('app.current_user_id', true)::uuid
        OR account_id IN (
            SELECT account_id FROM portfolio_access
            WHERE granted_to_user_id = current_setting('app.current_user_id', true)::uuid
            AND permission_level = 'EDITOR'
        )
    );

CREATE POLICY sip_schedules_delete ON sip_schedules FOR DELETE
    USING (user_id = current_setting('app.current_user_id', true)::uuid);

-- The nightly worker scans ACTIVE schedules across ALL users, so it must
-- connect using a role that bypasses RLS (e.g. BYPASSRLS) rather than a
-- per-request role scoped to app.current_user_id.
