import calendar
import hashlib
from datetime import date, timedelta
from decimal import Decimal

import asyncpg
from fastapi import HTTPException

VALID_PERMISSION_LEVELS = ("OWNER", "EDITOR", "VIEWER")
VALID_FREQUENCIES = ("DAILY", "WEEKLY", "MONTHLY")
VALID_SIP_MODES = ("AMOUNT", "QUANTITY")


# ---- accounts -------------------------------------------------------------


async def create_account(conn: asyncpg.Connection, user_id: str, name: str, broker_or_amc: str | None, account_identifier: str | None) -> asyncpg.Record:
    return await conn.fetchrow(
        """
        INSERT INTO accounts (user_id, name, broker_or_amc, account_identifier, primary_source)
        VALUES ($1, $2, $3, $4, 'MANUAL')
        RETURNING *
        """,
        user_id,
        name,
        broker_or_amc,
        account_identifier,
    )


async def list_accounts(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    return await conn.fetch("SELECT * FROM accounts ORDER BY created_at DESC")


async def get_account_or_404(conn: asyncpg.Connection, account_id: str) -> asyncpg.Record:
    row = await conn.fetchrow("SELECT * FROM accounts WHERE id = $1", account_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return row


async def update_account(conn: asyncpg.Connection, account_id: str, name: str | None, broker_or_amc: str | None, account_identifier: str | None) -> asyncpg.Record:
    existing = await get_account_or_404(conn, account_id)
    row = await conn.fetchrow(
        """
        UPDATE accounts SET
            name = $2,
            broker_or_amc = $3,
            account_identifier = $4
        WHERE id = $1
        RETURNING *
        """,
        account_id,
        name if name is not None else existing["name"],
        broker_or_amc if broker_or_amc is not None else existing["broker_or_amc"],
        account_identifier if account_identifier is not None else existing["account_identifier"],
    )
    if row is None:
        raise HTTPException(status_code=403, detail="Not permitted to update this account")
    return row


async def delete_account(conn: asyncpg.Connection, account_id: str) -> None:
    result = await conn.execute("DELETE FROM accounts WHERE id = $1", account_id)
    if result == "DELETE 0":
        raise HTTPException(status_code=404, detail="Account not found or not permitted")


# ---- portfolio_access (sharing) ------------------------------------------


async def create_share(conn: asyncpg.Connection, account_id: str, email: str, permission_level: str, granted_by_user_id: str) -> asyncpg.Record:
    if permission_level not in VALID_PERMISSION_LEVELS:
        raise HTTPException(status_code=400, detail=f"permission_level must be one of {VALID_PERMISSION_LEVELS}")

    target_user = await conn.fetchrow("SELECT id FROM users WHERE email = $1", email)
    if target_user is None:
        raise HTTPException(status_code=404, detail="No user found with that email")

    row = await conn.fetchrow(
        """
        INSERT INTO portfolio_access (account_id, granted_to_user_id, permission_level, granted_by_user_id)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (account_id, granted_to_user_id)
        DO UPDATE SET permission_level = EXCLUDED.permission_level
        RETURNING *
        """,
        account_id,
        target_user["id"],
        permission_level,
        granted_by_user_id,
    )
    if row is None:
        raise HTTPException(status_code=403, detail="Not permitted to share this account")
    return row


async def list_shares(conn: asyncpg.Connection, account_id: str) -> list[asyncpg.Record]:
    return await conn.fetch("SELECT * FROM portfolio_access WHERE account_id = $1", account_id)


async def delete_share(conn: asyncpg.Connection, share_id: str) -> None:
    result = await conn.execute("DELETE FROM portfolio_access WHERE id = $1", share_id)
    if result == "DELETE 0":
        raise HTTPException(status_code=404, detail="Share not found or not permitted")


# ---- sip_schedules ---------------------------------------------------------


def compute_next_run_date(frequency: str, execution_day: int, reference_date: date) -> date:
    if frequency == "DAILY":
        return reference_date + timedelta(days=1)
    if frequency == "WEEKLY":
        days_ahead = (execution_day - reference_date.weekday()) % 7
        days_ahead = days_ahead or 7
        return reference_date + timedelta(days=days_ahead)
    if frequency == "MONTHLY":
        year, month = reference_date.year, reference_date.month
        day = min(execution_day, calendar.monthrange(year, month)[1])
        candidate = date(year, month, day)
        if candidate <= reference_date:
            month += 1
            if month > 12:
                month, year = 1, year + 1
            day = min(execution_day, calendar.monthrange(year, month)[1])
            candidate = date(year, month, day)
        return candidate
    raise HTTPException(status_code=400, detail=f"frequency must be one of {VALID_FREQUENCIES}")


async def create_sip_schedule(
    conn: asyncpg.Connection,
    user_id: str,
    account_id: str,
    asset_id: str,
    sip_mode: str,
    amount: Decimal | None,
    quantity: Decimal | None,
    frequency: str,
    execution_day: int,
    start_date: date,
) -> asyncpg.Record:
    if sip_mode not in VALID_SIP_MODES:
        raise HTTPException(status_code=400, detail=f"sip_mode must be one of {VALID_SIP_MODES}")
    if sip_mode == "AMOUNT" and (amount is None or quantity is not None):
        raise HTTPException(status_code=400, detail="AMOUNT mode requires amount and no quantity")
    if sip_mode == "QUANTITY" and (quantity is None or amount is not None):
        raise HTTPException(status_code=400, detail="QUANTITY mode requires quantity and no amount")
    if frequency not in VALID_FREQUENCIES:
        raise HTTPException(status_code=400, detail=f"frequency must be one of {VALID_FREQUENCIES}")

    row = await conn.fetchrow(
        """
        INSERT INTO sip_schedules
            (user_id, account_id, asset_id, sip_mode, amount, quantity, frequency, execution_day, start_date, next_run_date)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $9)
        RETURNING *
        """,
        user_id,
        account_id,
        asset_id,
        sip_mode,
        amount,
        quantity,
        frequency,
        execution_day,
        start_date,
    )
    return row


async def list_sip_schedules(conn: asyncpg.Connection, account_id: str | None) -> list[asyncpg.Record]:
    if account_id:
        return await conn.fetch("SELECT * FROM sip_schedules WHERE account_id = $1 ORDER BY created_at DESC", account_id)
    return await conn.fetch("SELECT * FROM sip_schedules ORDER BY created_at DESC")


async def _get_sip_or_404(conn: asyncpg.Connection, sip_id: str) -> asyncpg.Record:
    row = await conn.fetchrow("SELECT * FROM sip_schedules WHERE id = $1", sip_id)
    if row is None:
        raise HTTPException(status_code=404, detail="SIP schedule not found")
    return row


async def pause_sip(conn: asyncpg.Connection, sip_id: str) -> asyncpg.Record:
    sip = await _get_sip_or_404(conn, sip_id)
    if sip["status"] != "ACTIVE":
        raise HTTPException(status_code=400, detail="Only an ACTIVE schedule can be paused")
    row = await conn.fetchrow(
        "UPDATE sip_schedules SET status = 'PAUSED', paused_at = now() WHERE id = $1 RETURNING *",
        sip_id,
    )
    if row is None:
        raise HTTPException(status_code=403, detail="Not permitted to modify this schedule")
    return row


async def resume_sip(conn: asyncpg.Connection, sip_id: str) -> asyncpg.Record:
    sip = await _get_sip_or_404(conn, sip_id)
    if sip["status"] != "PAUSED":
        raise HTTPException(status_code=400, detail="Only a PAUSED schedule can be resumed")
    next_run = compute_next_run_date(sip["frequency"], sip["execution_day"], date.today())
    row = await conn.fetchrow(
        "UPDATE sip_schedules SET status = 'ACTIVE', paused_at = NULL, next_run_date = $2 WHERE id = $1 RETURNING *",
        sip_id,
        next_run,
    )
    if row is None:
        raise HTTPException(status_code=403, detail="Not permitted to modify this schedule")
    return row


async def stop_sip(conn: asyncpg.Connection, sip_id: str) -> asyncpg.Record:
    sip = await _get_sip_or_404(conn, sip_id)
    if sip["status"] == "STOPPED":
        raise HTTPException(status_code=400, detail="Schedule is already stopped")
    row = await conn.fetchrow(
        "UPDATE sip_schedules SET status = 'STOPPED', stopped_at = now() WHERE id = $1 RETURNING *",
        sip_id,
    )
    if row is None:
        raise HTTPException(status_code=403, detail="Not permitted to modify this schedule")
    return row


# ---- assets (minimal, ad hoc upsert for manual MF entry) -----------------


async def upsert_mf_asset(conn: asyncpg.Connection, scheme_code: str, scheme_name: str) -> asyncpg.Record:
    row = await conn.fetchrow("SELECT * FROM assets WHERE amfi_code = $1", scheme_code)
    if row is not None:
        return row
    return await conn.fetchrow(
        """
        INSERT INTO assets (amfi_code, name, asset_type)
        VALUES ($1, $2, 'MUTUAL_FUND')
        RETURNING *
        """,
        scheme_code,
        scheme_name,
    )


async def upsert_equity_asset(conn: asyncpg.Connection, ticker: str, name: str, isin: str | None, asset_type: str = "EQUITY") -> asyncpg.Record:
    if asset_type not in ("EQUITY", "ETF"):
        raise HTTPException(status_code=400, detail="asset_type must be EQUITY or ETF")
    if isin:
        row = await conn.fetchrow("SELECT * FROM assets WHERE isin = $1", isin)
        if row is not None:
            return row
    row = await conn.fetchrow("SELECT * FROM assets WHERE ticker = $1 AND asset_type = $2", ticker, asset_type)
    if row is not None:
        return row
    return await conn.fetchrow(
        """
        INSERT INTO assets (isin, ticker, name, asset_type)
        VALUES ($1, $2, $3, $4)
        RETURNING *
        """,
        isin,
        ticker,
        name,
        asset_type,
    )


# ---- transactions (manual entry) ------------------------------------------


def compute_fingerprint(user_id: str, account_identifier: str | None, isin_or_fallback: str, txn_date: date, txn_type: str, units: Decimal, total_amount: Decimal) -> str:
    raw = "|".join([
        user_id,
        account_identifier or "",
        isin_or_fallback,
        txn_date.isoformat(),
        txn_type,
        str(round(units, 4)),
        str(round(total_amount, 2)),
    ])
    return hashlib.sha256(raw.encode()).hexdigest()


async def insert_transaction_row(
    conn: asyncpg.Connection,
    user_id: str,
    account_id: str,
    asset_id: str,
    txn_date: date,
    txn_type: str,
    source: str,
    units: Decimal,
    price: Decimal,
    amount: Decimal,
    fees: Decimal,
    fingerprint: str,
    is_approximate: bool = False,
    sip_schedule_id: str | None = None,
) -> tuple[asyncpg.Record, bool]:
    """Canonical Normalizer insert point (Phase 2) — every ingestion adapter
    (manual entry, eCAS, CSV, broker API, SIP) funnels through this one
    dedup-via-fingerprint insert rather than duplicating the SQL."""
    row = await conn.fetchrow(
        """
        INSERT INTO transactions (user_id, account_id, asset_id, txn_date, txn_type, source, units, price, amount, fees, fingerprint, is_approximate, sip_schedule_id)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
        ON CONFLICT (user_id, fingerprint) DO NOTHING
        RETURNING *
        """,
        user_id,
        account_id,
        asset_id,
        txn_date,
        txn_type,
        source,
        units,
        price,
        amount,
        fees,
        fingerprint,
        is_approximate,
        sip_schedule_id,
    )
    if row is not None:
        return row, False

    existing = await conn.fetchrow(
        "SELECT * FROM transactions WHERE user_id = $1 AND fingerprint = $2", user_id, fingerprint
    )
    return existing, True


async def create_manual_transaction(
    conn: asyncpg.Connection,
    user_id: str,
    account_id: str,
    asset_id: str,
    txn_date: date,
    txn_type: str,
    units: Decimal,
    price: Decimal,
    amount: Decimal,
    fees: Decimal,
) -> tuple[asyncpg.Record, bool]:
    if txn_type not in ("BUY", "SELL"):
        raise HTTPException(status_code=400, detail="txn_type must be BUY or SELL")

    account = await get_account_or_404(conn, account_id)
    asset = await conn.fetchrow("SELECT isin, amfi_code FROM assets WHERE id = $1", asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")

    identifier = asset["isin"] or asset["amfi_code"] or asset_id
    fingerprint = compute_fingerprint(user_id, account["account_identifier"], identifier, txn_date, txn_type, units, amount)
    return await insert_transaction_row(conn, user_id, account_id, asset_id, txn_date, txn_type, "MANUAL", units, price, amount, fees, fingerprint)


async def list_transactions(conn: asyncpg.Connection, account_id: str | None) -> list[asyncpg.Record]:
    query = """
        SELECT t.*, a.name AS asset_name, a.asset_type AS asset_type, a.isin AS isin, a.amfi_code AS amfi_code
        FROM transactions t
        JOIN assets a ON a.id = t.asset_id
    """
    if account_id:
        return await conn.fetch(query + " WHERE t.account_id = $1 ORDER BY t.txn_date DESC", account_id)
    return await conn.fetch(query + " ORDER BY t.txn_date DESC")
