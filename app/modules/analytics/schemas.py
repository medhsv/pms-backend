from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class HoldingOut(BaseModel):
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


class PortfolioAnalyticsOut(BaseModel):
    holdings: list[HoldingOut]
    total_cost_basis: Decimal
    total_current_value: Decimal
    portfolio_xirr: float | None
    market_cap_mix: dict[str, Decimal]
    category_mix: dict[str, Decimal]
    unpriced_asset_ids: list[str]


class NetWorthAssetCreate(BaseModel):
    asset_class: str
    institution_name: str | None = None
    current_value: Decimal
    interest_rate: Decimal | None = None
    maturity_date: date | None = None


class NetWorthAssetUpdate(BaseModel):
    institution_name: str | None = None
    current_value: Decimal | None = None
    interest_rate: Decimal | None = None
    maturity_date: date | None = None


class NetWorthAssetOut(BaseModel):
    id: str
    asset_class: str
    institution_name: str | None
    current_value: Decimal
    interest_rate: Decimal | None
    maturity_date: date | None
    last_updated_at: str


class NetWorthOut(BaseModel):
    market_portfolio_value: Decimal
    net_worth_assets_total: Decimal
    total_net_worth: Decimal
    by_asset_class: dict[str, Decimal]


class OverlapPairOut(BaseModel):
    fund_a_asset_id: str
    fund_a_name: str
    fund_b_asset_id: str
    fund_b_name: str
    overlap_pct: Decimal
    top_shared_stocks: list[str]


class FundHoldingsSnapshotRow(BaseModel):
    broker_scheme_amfi_code: str
    holding_stock_isin: str
    holding_stock_name: str
    weight_pct: Decimal


class FundHoldingsSnapshotUpload(BaseModel):
    as_of_month: date
    rows: list[FundHoldingsSnapshotRow]


class GoalCreate(BaseModel):
    name: str
    target_amount: Decimal
    target_date: date
    target_allocation: dict[str, Decimal]
    monthly_sip: Decimal | None = None


class GoalUpdate(BaseModel):
    name: str | None = None
    target_amount: Decimal | None = None
    target_date: date | None = None
    target_allocation: dict[str, Decimal] | None = None
    monthly_sip: Decimal | None = None


class GoalOut(BaseModel):
    id: str
    name: str
    target_amount: Decimal
    target_date: date
    target_allocation: dict[str, Decimal]
    monthly_sip: Decimal | None
    created_at: str


class AiPreferencesUpdate(BaseModel):
    review_frequency: str
    preferred_day: int | None = None


class AiPreferencesOut(BaseModel):
    review_frequency: str
    preferred_day: int | None
    last_evaluated_at: str | None
    next_due_at: str | None
