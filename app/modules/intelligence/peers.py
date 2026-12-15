"""Peer/similar-asset discovery (Phase 4 resolved open question 6).

Computed live via a plain SQL query against Phase 3's classification columns
(`sebi_category` for mutual funds, `sector` for equities/ETFs) rather than
cached into a derived table — staleness is naturally bounded by Phase 3's
monthly reclassification job, with no extra propagation code needed.
"""

import asyncpg


async def find_peers(conn: asyncpg.Connection, asset_id: str, limit: int = 3) -> list[dict]:
    asset = await conn.fetchrow("SELECT asset_type, sebi_category, sector FROM assets WHERE id = $1", asset_id)
    if asset is None:
        return []

    if asset["asset_type"] == "MUTUAL_FUND" and asset["sebi_category"]:
        rows = await conn.fetch(
            "SELECT id, name FROM assets WHERE asset_type = 'MUTUAL_FUND' AND sebi_category = $1 AND id != $2 LIMIT $3",
            asset["sebi_category"],
            asset_id,
            limit,
        )
    elif asset["asset_type"] in ("EQUITY", "ETF") and asset["sector"]:
        rows = await conn.fetch(
            "SELECT id, name FROM assets WHERE asset_type IN ('EQUITY', 'ETF') AND sector = $1 AND id != $2 LIMIT $3",
            asset["sector"],
            asset_id,
            limit,
        )
    else:
        return []

    return [{"asset_id": str(r["id"]), "name": r["name"]} for r in rows]
