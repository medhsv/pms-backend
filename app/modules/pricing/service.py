"""Nightly EOD job orchestration (Phase 3 scope item 1).

Order matters: price sync → classification → SIP execution, since SIP unit
calculation needs that day's EOD price already written to `daily_prices`
(see this phase's plan file, scope item 1). Runs against `assets`/
`daily_prices` — both global, no RLS — via the plain app_user connection
pool; only the SIP step needs the app_worker cross-user read.
"""

from app.core.db import service_connection
from app.modules.pricing import amfi, equity_prices, nse_index, sip_runner


async def sync_mutual_fund_prices() -> dict:
    """Only prices/classifies mutual fund schemes this system already knows
    about (held via manual entry, SIP, or eCAS import) — AMFI's file lists
    every scheme in India (~14k), and this system has no "peer fund"
    discovery yet (that's Phase 4), so there's nothing useful to gain from
    inserting rows for schemes nobody holds."""
    text = await amfi.fetch_navall_text()
    rows = amfi.parse_navall(text)
    by_code = {r.scheme_code: r for r in rows}

    async with service_connection() as conn:
        known = await conn.fetch(
            "SELECT id, amfi_code FROM assets WHERE asset_type = 'MUTUAL_FUND' AND amfi_code IS NOT NULL"
        )
        priced = 0
        for asset in known:
            row = by_code.get(asset["amfi_code"])
            if row is None:
                continue
            await conn.execute(
                "UPDATE assets SET sebi_category = $2, market_cap_tier = COALESCE(market_cap_tier, $3) WHERE id = $1",
                asset["id"],
                row.sebi_category,
                row.market_cap_tier,
            )
            await conn.execute(
                """
                INSERT INTO daily_prices (asset_id, price_date, close_price, source)
                VALUES ($1, $2, $3, 'AMFI')
                ON CONFLICT (asset_id, price_date) DO UPDATE SET close_price = EXCLUDED.close_price, source = EXCLUDED.source
                """,
                asset["id"],
                row.price_date,
                row.nav,
            )
            priced += 1
    return {"schemes_in_navall": len(rows), "held_mf_schemes_priced": priced}


async def sync_stock_classification() -> dict:
    """Updates market_cap_tier/sector/ticker for every EQUITY/ETF asset whose
    ISIN appears in the Nifty 100/Midcap 150/Smallcap 250 lists — cheap
    enough (~500 rows total) to run for all assets, not just held ones,
    unlike the mutual fund price sync above."""
    constituents = await nse_index.fetch_index_constituents()
    async with service_connection() as conn:
        matched = 0
        for c in constituents:
            result = await conn.execute(
                """
                UPDATE assets
                SET market_cap_tier = $2, sector = $3, ticker = COALESCE(ticker, $4)
                WHERE isin = $1 AND asset_type IN ('EQUITY', 'ETF')
                """,
                c.isin,
                c.market_cap_tier,
                c.sector,
                c.symbol,
            )
            if result != "UPDATE 0":
                matched += 1
    return {"index_constituents_fetched": len(constituents), "assets_matched": matched}


async def sync_equity_prices() -> dict:
    """Prices every EQUITY/ETF asset that has a ticker (from manual entry or
    backfilled by sync_stock_classification above). Assets without a ticker
    (an eCAS-imported stock outside the top ~500) are skipped — a known
    limitation, not a crash."""
    async with service_connection() as conn:
        rows = await conn.fetch(
            "SELECT id, ticker, sector FROM assets WHERE asset_type IN ('EQUITY', 'ETF') AND ticker IS NOT NULL"
        )
        assets = [(str(r["id"]), r["ticker"], None) for r in rows]
        prices = equity_prices.fetch_prices(assets)
        for asset_id, price in prices.items():
            await conn.execute(
                """
                INSERT INTO daily_prices (asset_id, price_date, close_price, source)
                VALUES ($1, CURRENT_DATE, $2, 'YFINANCE')
                ON CONFLICT (asset_id, price_date) DO UPDATE SET close_price = EXCLUDED.close_price, source = EXCLUDED.source
                """,
                asset_id,
                price,
            )
    return {"priceable_assets": len(assets), "priced": len(prices)}


async def run_eod_job() -> dict:
    mf_result = await sync_mutual_fund_prices()
    classification_result = await sync_stock_classification()
    equity_result = await sync_equity_prices()
    sip_result = await sip_runner.execute_due_sips()
    return {
        "mutual_funds": mf_result,
        "stock_classification": classification_result,
        "equity_prices": equity_result,
        "sip_execution": sip_result,
    }
