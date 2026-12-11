CREATE TABLE IF NOT EXISTS accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    broker_or_amc TEXT,
    account_identifier TEXT,
    primary_source TEXT NOT NULL
        CHECK (primary_source IN ('BROKER_API', 'ECAS_PDF', 'MANUAL', 'AUTO_SIP')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_accounts_user_id ON accounts (user_id);

ALTER TABLE accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounts FORCE ROW LEVEL SECURITY;

-- Only the owning user can create or delete an account.
CREATE POLICY accounts_insert ON accounts FOR INSERT
    WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);

CREATE POLICY accounts_delete ON accounts FOR DELETE
    USING (user_id = current_setting('app.current_user_id', true)::uuid);

-- SELECT/UPDATE policies for shared access live in 008_portfolio_access.sql,
-- since they need to query portfolio_access, which doesn't exist yet here.
