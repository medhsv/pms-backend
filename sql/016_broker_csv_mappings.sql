CREATE TABLE IF NOT EXISTS broker_csv_mappings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    broker_name TEXT NOT NULL UNIQUE,
    column_mapping JSONB NOT NULL,
    created_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Global reference data, not tenant-scoped (no RLS) — readable by any
-- authenticated user (needed to run their own CSV import), writable only via
-- a SUPER_ADMIN-gated endpoint (RBAC dependency, not RLS; see
-- app/modules/ingestion/router.py). created_by_user_id is nullable because
-- the seed rows below aren't created by a real admin action.
INSERT INTO broker_csv_mappings (broker_name, column_mapping) VALUES
    ('Zerodha', '{"columns": {"symbol": "symbol", "isin": "isin", "txn_date": "trade_date", "txn_type": "trade_type", "units": "quantity", "price": "price"}, "txn_type_map": {"buy": "BUY", "sell": "SELL", "BUY": "BUY", "SELL": "SELL"}, "date_format": "%Y-%m-%d"}'::jsonb),
    ('Generic (symbol, isin, date, type, qty, price)', '{"columns": {"symbol": "symbol", "isin": "isin", "txn_date": "date", "txn_type": "type", "units": "qty", "price": "price"}, "txn_type_map": {"buy": "BUY", "sell": "SELL", "BUY": "BUY", "SELL": "SELL"}, "date_format": "%Y-%m-%d"}'::jsonb)
ON CONFLICT (broker_name) DO NOTHING;
