"""Stock market-cap tier + sector classification (Phase 3 scope item 2).

NSE Indices' own constituent CSVs (free, no key) directly give the
Nifty 100 / Midcap 150 / Smallcap 250 membership lists the master plan calls
for, each row already carrying the NSE "Industry" field used as `sector`.
Also doubles as a ticker backfill: eCAS-imported demat equities only carry an
ISIN, no trading symbol, so matching against these lists fills in `ticker`
for any large/mid/small-cap stock (outside the top ~500, ticker stays unset
and the asset is skipped by the equity price job — a known limitation, not a
bug: see this phase's plan file).
"""

import csv
import io

import httpx

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
_INDEX_URLS = {
    "LARGE_CAP": "https://niftyindices.com/IndexConstituent/ind_nifty100list.csv",
    "MID_CAP": "https://niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv",
    "SMALL_CAP": "https://niftyindices.com/IndexConstituent/ind_niftysmallcap250list.csv",
}


class IndexConstituent:
    __slots__ = ("isin", "symbol", "sector", "market_cap_tier", "name")

    def __init__(self, isin: str, symbol: str, sector: str, market_cap_tier: str, name: str):
        self.isin = isin
        self.symbol = symbol
        self.sector = sector
        self.market_cap_tier = market_cap_tier
        self.name = name


async def fetch_index_constituents() -> list[IndexConstituent]:
    """Fetches all three lists. Larger-cap membership wins if a stock somehow
    appears in more than one list (shouldn't happen, but index reconstitution
    can have brief overlap during a rebalance)."""
    by_isin: dict[str, IndexConstituent] = {}
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": _UA}) as client:
        for tier in ("SMALL_CAP", "MID_CAP", "LARGE_CAP"):  # weakest first, LARGE_CAP overwrites last
            resp = await client.get(_INDEX_URLS[tier])
            resp.raise_for_status()
            reader = csv.DictReader(io.StringIO(resp.text))
            for row in reader:
                isin = (row.get("ISIN Code") or "").strip()
                symbol = (row.get("Symbol") or "").strip()
                if not isin or not symbol:
                    continue
                by_isin[isin] = IndexConstituent(
                    isin=isin,
                    symbol=symbol,
                    sector=(row.get("Industry") or "").strip(),
                    market_cap_tier=tier,
                    name=(row.get("Company Name") or "").strip(),
                )
    return list(by_isin.values())
