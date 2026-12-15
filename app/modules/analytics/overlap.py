"""Portfolio overlap checker (Phase 3 scope item 5).

No free bulk source exists for monthly AMC portfolio disclosures (the master
plan always flagged this look-through as "optional"), so `fund_holdings_snapshot`
is seeded via a SUPER_ADMIN upload endpoint rather than an automated scraper —
see this phase's plan file. The overlap math itself is deterministic Python
only, consistent with the project's core design principle.
"""

from datetime import date
from decimal import Decimal

import asyncpg

from app.modules.analytics.schemas import FundHoldingsSnapshotRow


async def seed_fund_holdings(conn: asyncpg.Connection, as_of_month: date, rows: list[FundHoldingsSnapshotRow]) -> int:
    count = 0
    for row in rows:
        asset = await conn.fetchrow("SELECT id FROM assets WHERE amfi_code = $1", row.broker_scheme_amfi_code)
        if asset is None:
            continue
        await conn.execute(
            """
            INSERT INTO fund_holdings_snapshot (asset_id, holding_stock_isin, holding_stock_name, weight_pct, as_of_month)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (asset_id, holding_stock_isin, as_of_month)
            DO UPDATE SET weight_pct = EXCLUDED.weight_pct, holding_stock_name = EXCLUDED.holding_stock_name
            """,
            asset["id"],
            row.holding_stock_isin,
            row.holding_stock_name,
            row.weight_pct,
            as_of_month,
        )
        count += 1
    return count


async def compute_overlap(conn: asyncpg.Connection) -> list[dict]:
    """`conn` must be tenant-scoped — RLS restricts the `transactions` join to
    the connected user's held funds automatically."""
    held = await conn.fetch(
        "SELECT DISTINCT a.id, a.name FROM transactions t JOIN assets a ON a.id = t.asset_id WHERE a.asset_type = 'MUTUAL_FUND'"
    )
    if len(held) < 2:
        return []

    asset_ids = [r["id"] for r in held]
    names = {str(r["id"]): r["name"] for r in held}
    snap_rows = await conn.fetch(
        """
        SELECT DISTINCT ON (asset_id, holding_stock_isin) asset_id, holding_stock_isin, holding_stock_name, weight_pct
        FROM fund_holdings_snapshot
        WHERE asset_id = ANY($1::uuid[])
        ORDER BY asset_id, holding_stock_isin, as_of_month DESC
        """,
        asset_ids,
    )
    by_fund: dict[str, dict[str, tuple[Decimal, str]]] = {}
    for r in snap_rows:
        by_fund.setdefault(str(r["asset_id"]), {})[r["holding_stock_isin"]] = (r["weight_pct"], r["holding_stock_name"])

    results = []
    fund_ids = list(by_fund.keys())
    for i in range(len(fund_ids)):
        for j in range(i + 1, len(fund_ids)):
            a, b = fund_ids[i], fund_ids[j]
            holdings_a, holdings_b = by_fund[a], by_fund[b]
            shared = set(holdings_a) & set(holdings_b)
            if not shared:
                continue
            overlap_pct = sum((min(holdings_a[isin][0], holdings_b[isin][0]) for isin in shared), Decimal("0"))
            top_shared = sorted(shared, key=lambda isin: min(holdings_a[isin][0], holdings_b[isin][0]), reverse=True)[:3]
            results.append(
                {
                    "fund_a_asset_id": a,
                    "fund_a_name": names.get(a, "Unknown"),
                    "fund_b_asset_id": b,
                    "fund_b_name": names.get(b, "Unknown"),
                    "overlap_pct": overlap_pct,
                    "top_shared_stocks": [holdings_a[isin][1] for isin in top_shared],
                }
            )
    results.sort(key=lambda r: r["overlap_pct"], reverse=True)
    return results
