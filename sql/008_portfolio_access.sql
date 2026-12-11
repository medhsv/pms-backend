CREATE TABLE IF NOT EXISTS portfolio_access (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    granted_to_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    permission_level TEXT NOT NULL CHECK (permission_level IN ('OWNER', 'EDITOR', 'VIEWER')),
    granted_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (account_id, granted_to_user_id)
);

CREATE INDEX IF NOT EXISTS idx_portfolio_access_granted_to
    ON portfolio_access (granted_to_user_id);

ALTER TABLE portfolio_access ENABLE ROW LEVEL SECURITY;
ALTER TABLE portfolio_access FORCE ROW LEVEL SECURITY;

CREATE POLICY portfolio_access_select ON portfolio_access FOR SELECT
    USING (
        granted_to_user_id = current_setting('app.current_user_id', true)::uuid
        OR account_id IN (
            SELECT id FROM accounts
            WHERE user_id = current_setting('app.current_user_id', true)::uuid
        )
    );

CREATE POLICY portfolio_access_insert ON portfolio_access FOR INSERT
    WITH CHECK (
        account_id IN (
            SELECT id FROM accounts
            WHERE user_id = current_setting('app.current_user_id', true)::uuid
        )
    );

CREATE POLICY portfolio_access_delete ON portfolio_access FOR DELETE
    USING (
        account_id IN (
            SELECT id FROM accounts
            WHERE user_id = current_setting('app.current_user_id', true)::uuid
        )
    );

-- Deferred from 007_accounts.sql: shared-access SELECT/UPDATE policies on
-- `accounts`, now that portfolio_access exists to query against.
CREATE POLICY accounts_select ON accounts FOR SELECT
    USING (
        user_id = current_setting('app.current_user_id', true)::uuid
        OR id IN (
            SELECT account_id FROM portfolio_access
            WHERE granted_to_user_id = current_setting('app.current_user_id', true)::uuid
        )
    );

CREATE POLICY accounts_update ON accounts FOR UPDATE
    USING (
        user_id = current_setting('app.current_user_id', true)::uuid
        OR id IN (
            SELECT account_id FROM portfolio_access
            WHERE granted_to_user_id = current_setting('app.current_user_id', true)::uuid
            AND permission_level = 'EDITOR'
        )
    );
