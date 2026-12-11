CREATE TABLE IF NOT EXISTS transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    asset_id UUID NOT NULL REFERENCES assets(id) ON DELETE RESTRICT,
    sip_schedule_id UUID REFERENCES sip_schedules(id) ON DELETE SET NULL,
    txn_date DATE NOT NULL,
    txn_type TEXT NOT NULL CHECK (txn_type IN ('BUY', 'SELL')),
    source TEXT NOT NULL CHECK (source IN ('BROKER_API', 'ECAS_PDF', 'MANUAL', 'AUTO_SIP')),
    units NUMERIC(18, 4) NOT NULL,
    price NUMERIC(18, 4) NOT NULL,
    amount NUMERIC(18, 2) NOT NULL,
    fees NUMERIC(18, 2) NOT NULL DEFAULT 0,
    fingerprint TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, fingerprint)
);

CREATE INDEX IF NOT EXISTS idx_transactions_account_id ON transactions (account_id, txn_date);
CREATE INDEX IF NOT EXISTS idx_transactions_asset_id ON transactions (asset_id);

ALTER TABLE transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE transactions FORCE ROW LEVEL SECURITY;

CREATE POLICY transactions_select ON transactions FOR SELECT
    USING (
        user_id = current_setting('app.current_user_id', true)::uuid
        OR account_id IN (
            SELECT account_id FROM portfolio_access
            WHERE granted_to_user_id = current_setting('app.current_user_id', true)::uuid
        )
    );

CREATE POLICY transactions_insert ON transactions FOR INSERT
    WITH CHECK (
        user_id = current_setting('app.current_user_id', true)::uuid
        OR account_id IN (
            SELECT account_id FROM portfolio_access
            WHERE granted_to_user_id = current_setting('app.current_user_id', true)::uuid
            AND permission_level = 'EDITOR'
        )
    );

CREATE POLICY transactions_delete ON transactions FOR DELETE
    USING (user_id = current_setting('app.current_user_id', true)::uuid);

-- No UPDATE policy: the ledger is treated as append-only (exact decimal
-- ledger principle) — corrections go in as new transactions, not edits.
