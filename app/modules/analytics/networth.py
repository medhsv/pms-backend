from decimal import Decimal

import asyncpg
from fastapi import HTTPException

VALID_ASSET_CLASSES = ("FD", "EPF", "PPF", "INSURANCE", "OTHER")


async def create_net_worth_asset(conn: asyncpg.Connection, user_id: str, asset_class: str, institution_name, current_value, interest_rate, maturity_date) -> asyncpg.Record:
    if asset_class not in VALID_ASSET_CLASSES:
        raise HTTPException(status_code=400, detail=f"asset_class must be one of {VALID_ASSET_CLASSES}")
    return await conn.fetchrow(
        """
        INSERT INTO net_worth_assets (user_id, asset_class, institution_name, current_value, interest_rate, maturity_date)
        VALUES ($1, $2, $3, $4, $5, $6)
        RETURNING *
        """,
        user_id,
        asset_class,
        institution_name,
        current_value,
        interest_rate,
        maturity_date,
    )


async def list_net_worth_assets(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    return await conn.fetch("SELECT * FROM net_worth_assets ORDER BY created_at DESC")


async def update_net_worth_asset(conn: asyncpg.Connection, item_id: str, institution_name, current_value, interest_rate, maturity_date) -> asyncpg.Record:
    existing = await conn.fetchrow("SELECT * FROM net_worth_assets WHERE id = $1", item_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Not found")
    row = await conn.fetchrow(
        """
        UPDATE net_worth_assets SET
            institution_name = $2,
            current_value = $3,
            interest_rate = $4,
            maturity_date = $5,
            last_updated_at = now()
        WHERE id = $1
        RETURNING *
        """,
        item_id,
        institution_name if institution_name is not None else existing["institution_name"],
        current_value if current_value is not None else existing["current_value"],
        interest_rate if interest_rate is not None else existing["interest_rate"],
        maturity_date if maturity_date is not None else existing["maturity_date"],
    )
    if row is None:
        raise HTTPException(status_code=403, detail="Not permitted to update this entry")
    return row


async def delete_net_worth_asset(conn: asyncpg.Connection, item_id: str) -> None:
    result = await conn.execute("DELETE FROM net_worth_assets WHERE id = $1", item_id)
    if result == "DELETE 0":
        raise HTTPException(status_code=404, detail="Not found or not permitted")


async def compute_net_worth(conn: asyncpg.Connection, market_portfolio_value: Decimal) -> dict:
    rows = await list_net_worth_assets(conn)
    by_class: dict[str, Decimal] = {}
    total = Decimal("0")
    for r in rows:
        by_class[r["asset_class"]] = by_class.get(r["asset_class"], Decimal("0")) + r["current_value"]
        total += r["current_value"]
    return {
        "market_portfolio_value": market_portfolio_value,
        "net_worth_assets_total": total,
        "total_net_worth": market_portfolio_value + total,
        "by_asset_class": by_class,
    }
