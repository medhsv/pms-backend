"""Deterministic portfolio analytics (Phase 3 scope item 4) — FIFO cost
basis, XIRR, market-cap/category mix. Pure Python on top of already-priced
holdings; no LLM involvement anywhere in this module, per the project's core
design principle.
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from pyxirr import xirr


@dataclass
class HoldingResult:
    asset_id: str
    asset_name: str
    asset_type: str
    market_cap_tier: str | None
    sebi_category: str | None
    units: Decimal
    cost_basis: Decimal
    current_price: Decimal | None
    current_value: Decimal | None
    xirr: float | None
    cashflows: list[tuple[date, float]] = field(default_factory=list)


def fifo_remaining(transactions: list[dict]) -> tuple[Decimal, Decimal]:
    """`transactions` ordered by txn_date ascending, each a dict with
    txn_type/units/amount. Returns (remaining_units, remaining_cost_basis)
    after matching every SELL against the oldest remaining BUY lots."""
    lots: deque[list[Decimal]] = deque()  # each item: [units, amount] for one BUY
    for t in transactions:
        units, amount = Decimal(t["units"]), Decimal(t["amount"])
        if t["txn_type"] == "BUY":
            lots.append([units, amount])
        else:  # SELL — consume oldest lots first
            to_sell = units
            while to_sell > 0 and lots:
                lot_units, lot_amount = lots[0]
                unit_cost = lot_amount / lot_units if lot_units else Decimal("0")
                if lot_units <= to_sell:
                    to_sell -= lot_units
                    lots.popleft()
                else:
                    lots[0][0] -= to_sell
                    lots[0][1] -= to_sell * unit_cost
                    to_sell = Decimal("0")
    remaining_units = sum((lot[0] for lot in lots), Decimal("0"))
    remaining_cost = sum((lot[1] for lot in lots), Decimal("0"))
    return remaining_units, remaining_cost


def _safe_xirr(cashflows: list[tuple[date, float]]) -> float | None:
    if len(cashflows) < 2:
        return None
    try:
        return xirr(cashflows)
    except Exception:
        return None


def compute_holdings(
    transactions_by_asset: dict[str, list[dict]],
    asset_meta: dict[str, dict],
    latest_prices: dict[str, Decimal],
    as_of: date,
) -> list[HoldingResult]:
    results: list[HoldingResult] = []
    for asset_id, txns in transactions_by_asset.items():
        meta = asset_meta.get(asset_id, {})
        txns_sorted = sorted(txns, key=lambda t: t["txn_date"])
        units, cost_basis = fifo_remaining(txns_sorted)

        cashflows = [
            (t["txn_date"], -float(t["amount"]) if t["txn_type"] == "BUY" else float(t["amount"])) for t in txns_sorted
        ]
        price = latest_prices.get(asset_id)
        current_value = (units * price) if price is not None and units > 0 else None
        if current_value is not None:
            cashflows = cashflows + [(as_of, float(current_value))]

        results.append(
            HoldingResult(
                asset_id=asset_id,
                asset_name=meta.get("name", "Unknown"),
                asset_type=meta.get("asset_type", "UNKNOWN"),
                market_cap_tier=meta.get("market_cap_tier"),
                sebi_category=meta.get("sebi_category"),
                units=units,
                cost_basis=cost_basis,
                current_price=price,
                current_value=current_value,
                xirr=_safe_xirr(cashflows),
                cashflows=cashflows,
            )
        )
    return results


def portfolio_xirr(holdings: list[HoldingResult]) -> float | None:
    all_cashflows = [cf for h in holdings for cf in h.cashflows]
    return _safe_xirr(all_cashflows)


def market_cap_mix(holdings: list[HoldingResult]) -> dict[str, Decimal]:
    mix: dict[str, Decimal] = {}
    for h in holdings:
        if h.current_value is None:
            continue
        key = h.market_cap_tier or "UNCLASSIFIED"
        mix[key] = mix.get(key, Decimal("0")) + h.current_value
    return mix


def category_mix(holdings: list[HoldingResult]) -> dict[str, Decimal]:
    mix: dict[str, Decimal] = {}
    for h in holdings:
        if h.current_value is None:
            continue
        key = h.sebi_category or "UNCLASSIFIED"
        mix[key] = mix.get(key, Decimal("0")) + h.current_value
    return mix
