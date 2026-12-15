ALTER TABLE transactions ADD COLUMN IF NOT EXISTS is_approximate BOOLEAN NOT NULL DEFAULT FALSE;

COMMENT ON COLUMN transactions.is_approximate IS
    'True for a synthetic transaction derived from a point-in-time holdings snapshot (NSDL/CDSL demat CAS equities/MFs, or a future broker-API holdings sync) rather than a dated buy/sell record — see Plan/phase-2-multi-mode-ingestion.md open question 2.';
