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

-- accounts_select/accounts_update (below) query portfolio_access, and
-- portfolio_access's own policies need to check account ownership — a raw
-- subquery into `accounts` here would re-trigger accounts' RLS policies,
-- which query portfolio_access again: infinite recursion. A SECURITY
-- DEFINER function owned by a BYPASSRLS role breaks the cycle by checking
-- ownership without going through RLS at all.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rls_helper') THEN
        CREATE ROLE rls_helper NOLOGIN NOSUPERUSER BYPASSRLS;
    END IF;
END $$;

CREATE OR REPLACE FUNCTION current_user_owns_account(p_account_id UUID) RETURNS boolean
    LANGUAGE sql SECURITY DEFINER STABLE AS $$
        SELECT EXISTS (
            SELECT 1 FROM accounts
            WHERE id = p_account_id
              AND user_id = current_setting('app.current_user_id', true)::uuid
        );
    $$;

ALTER FUNCTION current_user_owns_account(UUID) OWNER TO rls_helper;

-- BYPASSRLS skips row-security policies but is not a substitute for an
-- ordinary table-level GRANT — rls_helper still needs explicit SELECT to
-- run the query inside the function above.
GRANT SELECT ON accounts TO rls_helper;

CREATE POLICY portfolio_access_select ON portfolio_access FOR SELECT
    USING (
        granted_to_user_id = current_setting('app.current_user_id', true)::uuid
        OR current_user_owns_account(account_id)
    );

CREATE POLICY portfolio_access_insert ON portfolio_access FOR INSERT
    WITH CHECK (current_user_owns_account(account_id));

CREATE POLICY portfolio_access_delete ON portfolio_access FOR DELETE
    USING (current_user_owns_account(account_id));

-- Deferred from 007_accounts.sql: shared-access SELECT/UPDATE policies on
-- `accounts`, now that portfolio_access exists to query against. These
-- query portfolio_access, not the reverse, so no recursion risk here.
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
