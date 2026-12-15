from datetime import date
from decimal import Decimal

import asyncpg

from app.modules.analytics import engine


async def latest_prices(conn: asyncpg.Connection, asset_ids: list[str]) -> dict[str, Decimal]:
    if not asset_ids:
        return {}
    rows = await conn.fetch(
        """
        SELECT DISTINCT ON (asset_id) asset_id, close_price
        FROM daily_prices
        WHERE asset_id = ANY($1::uuid[])
        ORDER BY asset_id, price_date DESC
        """,
        asset_ids,
    )
    return {str(r["asset_id"]): r["close_price"] for r in rows}


async def compute_portfolio(conn: asyncpg.Connection) -> dict:
    """`conn` must already be a tenant-scoped connection (RLS restricts
    `transactions` to the connected user automatically)."""
    txns = await conn.fetch(
        """
        SELECT t.asset_id, t.txn_date, t.txn_type, t.units, t.amount,
               a.name AS asset_name, a.asset_type, a.market_cap_tier, a.sebi_category
        FROM transactions t
        JOIN assets a ON a.id = t.asset_id
        ORDER BY t.txn_date
        """
    )
    by_asset: dict[str, list[dict]] = {}
    meta: dict[str, dict] = {}
    for r in txns:
        asset_id = str(r["asset_id"])
        by_asset.setdefault(asset_id, []).append({"txn_date": r["txn_date"], "txn_type": r["txn_type"], "units": r["units"], "amount": r["amount"]})
        meta[asset_id] = {"name": r["asset_name"], "asset_type": r["asset_type"], "market_cap_tier": r["market_cap_tier"], "sebi_category": r["sebi_category"]}

    prices = await latest_prices(conn, list(by_asset.keys()))
    holdings = engine.compute_holdings(by_asset, meta, prices, date.today())
    holdings = [h for h in holdings if h.units > 0]

    total_cost = sum((h.cost_basis for h in holdings), Decimal("0"))
    total_value = sum((h.current_value for h in holdings if h.current_value is not None), Decimal("0"))
    unpriced = [h.asset_id for h in holdings if h.current_value is None]

    return {
        "holdings": holdings,
        "total_cost_basis": total_cost,
        "total_current_value": total_value,
        "portfolio_xirr": engine.portfolio_xirr(holdings),
        "market_cap_mix": engine.market_cap_mix(holdings),
        "category_mix": engine.category_mix(holdings),
        "unpriced_asset_ids": unpriced,
    }
