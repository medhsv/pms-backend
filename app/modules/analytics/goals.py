"""Deterministic goal-gap math (Phase 4 scope item 3, step 1) — current
mix/drift/projected gap/SIP shortfall, all pure Python on top of Phase 3's
portfolio analytics. No LLM involvement here; `app/modules/intelligence/
goal_narrative.py` only narrates this module's output, never recomputes it.
"""

import calendar
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import asyncpg
from fastapi import HTTPException

from app.modules.analytics import portfolio

VALID_REVIEW_FREQUENCIES = ("DAILY", "WEEKLY", "MONTHLY", "MANUAL")

_FREQ_MONTHLY_MULTIPLIER = {"DAILY": Decimal("30"), "WEEKLY": Decimal("4.345"), "MONTHLY": Decimal("1")}


# ---- user_goals CRUD --------------------------------------------------------


async def create_goal(conn: asyncpg.Connection, user_id: str, name, target_amount, target_date, target_allocation, monthly_sip) -> asyncpg.Record:
    return await conn.fetchrow(
        """
        INSERT INTO user_goals (user_id, name, target_amount, target_date, target_allocation, monthly_sip)
        VALUES ($1, $2, $3, $4, $5, $6)
        RETURNING *
        """,
        user_id,
        name,
        target_amount,
        target_date,
        json.dumps(target_allocation, default=str),
        monthly_sip,
    )


async def list_goals(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    return await conn.fetch("SELECT * FROM user_goals ORDER BY created_at DESC")


async def get_goal(conn: asyncpg.Connection, goal_id: str) -> asyncpg.Record:
    row = await conn.fetchrow("SELECT * FROM user_goals WHERE id = $1", goal_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Goal not found")
    return row


async def update_goal(conn: asyncpg.Connection, goal_id: str, name, target_amount, target_date, target_allocation, monthly_sip) -> asyncpg.Record:
    existing = await get_goal(conn, goal_id)
    row = await conn.fetchrow(
        """
        UPDATE user_goals SET
            name = $2, target_amount = $3, target_date = $4, target_allocation = $5, monthly_sip = $6
        WHERE id = $1
        RETURNING *
        """,
        goal_id,
        name if name is not None else existing["name"],
        target_amount if target_amount is not None else existing["target_amount"],
        target_date if target_date is not None else existing["target_date"],
        json.dumps(target_allocation, default=str) if target_allocation is not None else existing["target_allocation"],
        monthly_sip if monthly_sip is not None else existing["monthly_sip"],
    )
    if row is None:
        raise HTTPException(status_code=403, detail="Not permitted to update this goal")
    return row


async def delete_goal(conn: asyncpg.Connection, goal_id: str) -> None:
    result = await conn.execute("DELETE FROM user_goals WHERE id = $1", goal_id)
    if result == "DELETE 0":
        raise HTTPException(status_code=404, detail="Not found or not permitted")


# ---- user_ai_preferences (goal review cadence) -----------------------------


async def get_or_create_preferences(conn: asyncpg.Connection, user_id: str) -> asyncpg.Record:
    row = await conn.fetchrow("SELECT * FROM user_ai_preferences WHERE user_id = $1", user_id)
    if row is not None:
        return row
    return await conn.fetchrow(
        "INSERT INTO user_ai_preferences (user_id) VALUES ($1) RETURNING *",
        user_id,
    )


def compute_next_due_at(review_frequency: str, preferred_day: int | None, now: datetime) -> datetime | None:
    """`preferred_day` is a weekday (0=Monday) for WEEKLY or a day-of-month
    for MONTHLY; ignored for DAILY, meaningless for MANUAL (returns None —
    a MANUAL goal is only ever assessed on explicit user request)."""
    if review_frequency == "MANUAL":
        return None
    if review_frequency == "DAILY":
        return now + timedelta(days=1)
    if review_frequency == "WEEKLY":
        target_weekday = preferred_day if preferred_day is not None else now.weekday()
        days_ahead = (target_weekday - now.weekday()) % 7
        days_ahead = days_ahead or 7
        return now + timedelta(days=days_ahead)
    if review_frequency == "MONTHLY":
        day = preferred_day or now.day
        year = now.year + (1 if now.month == 12 else 0)
        month = 1 if now.month == 12 else now.month + 1
        day = min(day, calendar.monthrange(year, month)[1])
        return now.replace(year=year, month=month, day=day)
    return None


async def update_preferences(conn: asyncpg.Connection, user_id: str, review_frequency: str, preferred_day: int | None) -> asyncpg.Record:
    if review_frequency not in VALID_REVIEW_FREQUENCIES:
        raise HTTPException(status_code=400, detail=f"review_frequency must be one of {VALID_REVIEW_FREQUENCIES}")
    await get_or_create_preferences(conn, user_id)
    next_due = compute_next_due_at(review_frequency, preferred_day, datetime.now(timezone.utc))
    return await conn.fetchrow(
        """
        UPDATE user_ai_preferences SET review_frequency = $2, preferred_day = $3, next_due_at = $4
        WHERE user_id = $1
        RETURNING *
        """,
        user_id,
        review_frequency,
        preferred_day,
        next_due,
    )


# ---- deterministic gap math -------------------------------------------------


async def committed_monthly_sip(conn: asyncpg.Connection) -> Decimal:
    """Monthly-equivalent rupee value of every ACTIVE SIP, regardless of
    sip_mode/frequency. RLS already scopes `sip_schedules` to the connected
    user — same reliance as app/modules/analytics/portfolio.py."""
    rows = await conn.fetch("SELECT asset_id, sip_mode, amount, quantity, frequency FROM sip_schedules WHERE status = 'ACTIVE'")
    quantity_asset_ids = [str(r["asset_id"]) for r in rows if r["sip_mode"] == "QUANTITY"]
    prices = await portfolio.latest_prices(conn, quantity_asset_ids) if quantity_asset_ids else {}

    total = Decimal("0")
    for r in rows:
        if r["sip_mode"] == "AMOUNT":
            per_installment = r["amount"]
        else:
            price = prices.get(str(r["asset_id"]))
            if price is None:
                continue  # unpriced asset — known limitation, not a crash
            per_installment = r["quantity"] * price
        total += per_installment * _FREQ_MONTHLY_MULTIPLIER[r["frequency"]]
    return total


def compute_goal_gap(
    target_amount: Decimal,
    target_date: date,
    target_allocation: dict,
    current_value: Decimal,
    current_mix_pct: dict[str, Decimal],
    committed_sip: Decimal,
    as_of: date,
) -> dict:
    months_remaining = max(1, (target_date.year - as_of.year) * 12 + (target_date.month - as_of.month))
    gap_amount = target_amount - current_value
    required_monthly_sip = (gap_amount / months_remaining) if gap_amount > 0 else Decimal("0")
    sip_shortfall = required_monthly_sip - committed_sip

    allocation_drift: dict[str, Decimal] = {}
    for tier in set(target_allocation) | set(current_mix_pct):
        target_pct = Decimal(str(target_allocation.get(tier, 0)))
        current_pct = current_mix_pct.get(tier, Decimal("0"))
        allocation_drift[tier] = current_pct - target_pct

    return {
        "current_value": current_value,
        "target_amount": target_amount,
        "gap_amount": gap_amount,
        "months_remaining": months_remaining,
        "required_monthly_sip": required_monthly_sip,
        "committed_monthly_sip": committed_sip,
        "sip_shortfall": sip_shortfall,
        "allocation_drift_pct": allocation_drift,
    }
