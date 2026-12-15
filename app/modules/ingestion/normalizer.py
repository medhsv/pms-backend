"""Canonical Normalizer (Phase 2 scope item 4) — every ingestion adapter
(eCAS, CSV import, and later broker API sync) funnels through
`get_or_create_account` / `get_or_create_asset` here, and
`app.modules.ledger.service.insert_transaction_row` for the actual insert,
so matching/dedup logic is defined once rather than per adapter."""

import asyncpg


async def get_or_create_account(
    conn: asyncpg.Connection,
    user_id: str,
    name: str,
    broker_or_amc: str | None,
    account_identifier: str | None,
    primary_source: str,
) -> asyncpg.Record:
    if account_identifier:
        existing = await conn.fetchrow(
            "SELECT * FROM accounts WHERE user_id = $1 AND account_identifier = $2",
            user_id,
            account_identifier,
        )
        if existing is not None:
            return existing
    return await conn.fetchrow(
        """
        INSERT INTO accounts (user_id, name, broker_or_amc, account_identifier, primary_source)
        VALUES ($1, $2, $3, $4, $5)
        RETURNING *
        """,
        user_id,
        name,
        broker_or_amc,
        account_identifier,
        primary_source,
    )


async def get_or_create_asset(
    conn: asyncpg.Connection,
    asset_type: str,
    isin: str | None,
    amfi_code: str | None,
    name: str,
) -> asyncpg.Record:
    if isin:
        row = await conn.fetchrow("SELECT * FROM assets WHERE isin = $1", isin)
        if row is not None:
            return row
    if amfi_code:
        row = await conn.fetchrow("SELECT * FROM assets WHERE amfi_code = $1", amfi_code)
        if row is not None:
            return row
    return await conn.fetchrow(
        "INSERT INTO assets (isin, amfi_code, name, asset_type) VALUES ($1, $2, $3, $4) RETURNING *",
        isin,
        amfi_code,
        name,
        asset_type,
    )


async def check_duplicates(conn: asyncpg.Connection, user_id: str, fingerprints: list[str]) -> set[str]:
    if not fingerprints:
        return set()
    rows = await conn.fetch(
        "SELECT fingerprint FROM transactions WHERE user_id = $1 AND fingerprint = ANY($2::text[])",
        user_id,
        fingerprints,
    )
    return {r["fingerprint"] for r in rows}
