"""Equity/ETF EOD prices (Phase 3 scope item 1).

Upstox's batch LTP endpoint (the master plan's preferred source) needs a
long-lived Analytics Token the user registers themselves — deferred for the
same reason as Phase 2's broker API sync (see this phase's plan file's
Status note). `yfinance` is free and keyless, so it's the sole equity/ETF
price source for now; swapping in Upstox as the primary source later is
additive (try Upstox first, fall back to this module), not a rewrite.

Batches the request, then retries any symbol missing from the batch result
individually — resolved Open Question 3 calls for a per-symbol fallback, not
just a whole-batch one, since a provider can return partial results.
"""

from decimal import Decimal

import yfinance as yf


def _to_yf_symbol(ticker: str, exchange: str | None) -> str:
    suffix = ".BO" if (exchange or "").upper() == "BSE" else ".NS"
    return f"{ticker.upper()}{suffix}"


def fetch_prices(assets: list[tuple[str, str, str | None]]) -> dict[str, Decimal]:
    """`assets` is a list of (asset_id, ticker, exchange). Returns
    {asset_id: close_price} for whatever could be priced — missing entries
    mean neither the batch call nor the individual retry found a price."""
    if not assets:
        return {}

    symbol_to_asset = {_to_yf_symbol(ticker, exchange): asset_id for asset_id, ticker, exchange in assets}
    symbols = list(symbol_to_asset.keys())
    prices: dict[str, Decimal] = {}

    try:
        data = yf.download(tickers=" ".join(symbols), period="1d", group_by="ticker", progress=False, threads=True)
    except Exception:
        data = None

    missing: list[str] = []
    for symbol in symbols:
        price = None
        if data is not None:
            try:
                col = data[symbol]["Close"] if len(symbols) > 1 else data["Close"]
                non_null = col.dropna()
                if len(non_null) > 0:
                    price = Decimal(str(non_null.iloc[-1]))
            except (KeyError, IndexError):
                price = None
        if price is None:
            missing.append(symbol)
        else:
            prices[symbol_to_asset[symbol]] = price

    for symbol in missing:
        try:
            last = yf.Ticker(symbol).fast_info.last_price
            if last:
                prices[symbol_to_asset[symbol]] = Decimal(str(last))
        except Exception:
            continue  # genuinely unpriceable this run — skipped, not fatal to the job

    return prices
