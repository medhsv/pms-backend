"""AUTO_SIP execution (Phase 3 scope item 3) — completes Phase 1's SIP Manager.

`sip_schedules` is tenant-isolated via RLS, so listing every user's due SIPs
in one query needs the `app_worker` BYPASSRLS role (see
app/core/db.py's `worker_connection()`). Each actual write then goes through
a normal per-user `tenant_connection`, not through app_worker — defense in
depth, same "RLS as a backstop, not the only check" philosophy as every other
write path in this backend.
"""

from decimal import Decimal

import asyncpg

from app.core.db import tenant_connection, worker_connection
from app.modules.ledger.service import compute_fingerprint, compute_next_run_date, insert_transaction_row


async def list_due_sips() -> list[asyncpg.Record]:
    async with worker_connection() as conn:
        return await conn.fetch(
            """
            SELECT s.*, a.account_identifier
            FROM sip_schedules s
            JOIN accounts a ON a.id = s.account_id
            WHERE s.status = 'ACTIVE' AND s.next_run_date <= CURRENT_DATE
            """
        )


async def execute_due_sips() -> dict:
    """Returns a summary: {"processed": n, "executed": n, "skipped_no_price": n}."""
    due = await list_due_sips()
    executed = 0
    skipped_no_price = 0

    for sip in due:
        async with tenant_connection(str(sip["user_id"])) as conn:
            # "Roll next_run_date forward to the next trading day if it falls
            # on a weekend/holiday" (this phase's plan file, scope item 3) —
            # implemented as "the first daily_prices row on/after the
            # scheduled date", not a weekday calendar guess. This needs no
            # holiday list at all: a day with no published price is, by
            # definition, not a trading day, and the SIP simply waits for the
            # next EOD run once one exists.
            price_row = await conn.fetchrow(
                "SELECT close_price, price_date FROM daily_prices WHERE asset_id = $1 AND price_date >= $2 ORDER BY price_date ASC LIMIT 1",
                sip["asset_id"],
                sip["next_run_date"],
            )
            if price_row is None:
                skipped_no_price += 1
                continue

            run_date = price_row["price_date"]
            eod_price = price_row["close_price"]
            if sip["sip_mode"] == "AMOUNT":
                amount = sip["amount"]
                units = (amount / eod_price).quantize(Decimal("0.0001"))
            else:
                units = sip["quantity"]
                amount = (units * eod_price).quantize(Decimal("0.01"))

            asset = await conn.fetchrow("SELECT isin, amfi_code FROM assets WHERE id = $1", sip["asset_id"])
            identifier = (asset["isin"] or asset["amfi_code"] or str(sip["asset_id"])) if asset else str(sip["asset_id"])
            fingerprint = compute_fingerprint(
                str(sip["user_id"]), sip["account_identifier"], identifier, run_date, "BUY", units, amount
            )
            await insert_transaction_row(
                conn,
                str(sip["user_id"]),
                str(sip["account_id"]),
                str(sip["asset_id"]),
                run_date,
                "BUY",
                "AUTO_SIP",
                units,
                eod_price,
                amount,
                Decimal("0"),
                fingerprint,
                is_approximate=False,
                sip_schedule_id=str(sip["id"]),
            )
            next_run = compute_next_run_date(sip["frequency"], sip["execution_day"], run_date)
            await conn.execute("UPDATE sip_schedules SET next_run_date = $2 WHERE id = $1", sip["id"], next_run)
            executed += 1

    return {"processed": len(due), "executed": executed, "skipped_no_price": skipped_no_price}
