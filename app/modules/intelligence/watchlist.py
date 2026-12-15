"""Watchlist CRUD (Phase 4 scope item 5). Adding an item reuses the asset
search/upsert endpoints already built for SIPs/manual entry (Phase 1/2) —
the frontend resolves an asset_id first, then just POSTs it here. No
`accounts`/`transactions` row is created since the user doesn't own the
asset.
"""

import asyncpg
from fastapi import HTTPException


async def add_watchlist_item(conn: asyncpg.Connection, user_id: str, asset_id: str, notes: str | None) -> asyncpg.Record:
    row = await conn.fetchrow(
        """
        INSERT INTO watchlist_items (user_id, asset_id, notes)
        VALUES ($1, $2, $3)
        ON CONFLICT (user_id, asset_id) DO UPDATE SET notes = EXCLUDED.notes
        RETURNING *
        """,
        user_id,
        asset_id,
        notes,
    )
    return row


_SELECT_WITH_PRICE = """
    SELECT w.id, w.asset_id, w.notes, w.created_at,
           a.name AS asset_name, a.asset_type,
           (SELECT close_price FROM daily_prices dp WHERE dp.asset_id = w.asset_id ORDER BY dp.price_date DESC LIMIT 1) AS current_price
    FROM watchlist_items w
    JOIN assets a ON a.id = w.asset_id
"""


async def list_watchlist_items(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    return await conn.fetch(_SELECT_WITH_PRICE + " ORDER BY w.created_at DESC")


async def get_watchlist_item(conn: asyncpg.Connection, item_id: str) -> asyncpg.Record:
    return await conn.fetchrow(_SELECT_WITH_PRICE + " WHERE w.id = $1", item_id)


async def remove_watchlist_item(conn: asyncpg.Connection, item_id: str) -> None:
    result = await conn.execute("DELETE FROM watchlist_items WHERE id = $1", item_id)
    if result == "DELETE 0":
        raise HTTPException(status_code=404, detail="Not found or not permitted")
