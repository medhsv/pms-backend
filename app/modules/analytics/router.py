import datetime
import json
import uuid

import asyncpg
from fastapi import APIRouter, Depends

from app.core.deps import CurrentUser, get_current_user, get_tenant_conn, require_roles
from app.modules.analytics import goals, networth, overlap, portfolio
from app.modules.analytics.schemas import (
    AiPreferencesOut,
    AiPreferencesUpdate,
    FundHoldingsSnapshotUpload,
    GoalCreate,
    GoalOut,
    GoalUpdate,
    NetWorthAssetCreate,
    NetWorthAssetOut,
    NetWorthAssetUpdate,
    NetWorthOut,
    OverlapPairOut,
    PortfolioAnalyticsOut,
)

router = APIRouter(tags=["analytics"])
can_write = require_roles("STANDARD_USER", "SUPER_ADMIN")


def _record_to_dict(row: asyncpg.Record) -> dict:
    return {
        k: (str(v) if isinstance(v, (uuid.UUID, datetime.datetime)) else v)
        for k, v in dict(row).items()
    }


def _goal_out(row: asyncpg.Record) -> GoalOut:
    data = _record_to_dict(row)
    data["target_allocation"] = json.loads(data["target_allocation"])
    return GoalOut(**data)


@router.get("/v1/analytics/portfolio", response_model=PortfolioAnalyticsOut)
async def get_portfolio_analytics(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    result = await portfolio.compute_portfolio(conn)
    return PortfolioAnalyticsOut(
        holdings=[h.__dict__ for h in result["holdings"]],
        total_cost_basis=result["total_cost_basis"],
        total_current_value=result["total_current_value"],
        portfolio_xirr=result["portfolio_xirr"],
        market_cap_mix=result["market_cap_mix"],
        category_mix=result["category_mix"],
        unpriced_asset_ids=result["unpriced_asset_ids"],
    )


@router.get("/v1/analytics/overlap", response_model=list[OverlapPairOut])
async def get_overlap(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    rows = await overlap.compute_overlap(conn)
    return [OverlapPairOut(**r) for r in rows]


@router.post("/v1/analytics/fund-holdings-snapshot", status_code=201)
async def upload_fund_holdings_snapshot(
    body: FundHoldingsSnapshotUpload,
    current_user: CurrentUser = Depends(require_roles("SUPER_ADMIN")),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    count = await overlap.seed_fund_holdings(conn, body.as_of_month, body.rows)
    return {"rows_upserted": count}


@router.get("/v1/analytics/net-worth", response_model=NetWorthOut)
async def get_net_worth(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    port = await portfolio.compute_portfolio(conn)
    result = await networth.compute_net_worth(conn, port["total_current_value"])
    return NetWorthOut(**result)


@router.post("/v1/net-worth-assets", response_model=NetWorthAssetOut)
async def create_net_worth_asset(
    body: NetWorthAssetCreate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await networth.create_net_worth_asset(
        conn, current_user.user_id, body.asset_class, body.institution_name, body.current_value, body.interest_rate, body.maturity_date
    )
    return NetWorthAssetOut(**_record_to_dict(row))


@router.get("/v1/net-worth-assets", response_model=list[NetWorthAssetOut])
async def list_net_worth_assets(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    rows = await networth.list_net_worth_assets(conn)
    return [NetWorthAssetOut(**_record_to_dict(r)) for r in rows]


@router.patch("/v1/net-worth-assets/{item_id}", response_model=NetWorthAssetOut)
async def update_net_worth_asset(
    item_id: str,
    body: NetWorthAssetUpdate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await networth.update_net_worth_asset(conn, item_id, body.institution_name, body.current_value, body.interest_rate, body.maturity_date)
    return NetWorthAssetOut(**_record_to_dict(row))


@router.delete("/v1/net-worth-assets/{item_id}", status_code=204)
async def delete_net_worth_asset(
    item_id: str,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    await networth.delete_net_worth_asset(conn, item_id)


# ---- goals (Phase 4 scope item 3) ------------------------------------------


@router.post("/v1/goals", response_model=GoalOut)
async def create_goal(
    body: GoalCreate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await goals.create_goal(conn, current_user.user_id, body.name, body.target_amount, body.target_date, body.target_allocation, body.monthly_sip)
    return _goal_out(row)


@router.get("/v1/goals", response_model=list[GoalOut])
async def list_goals(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    rows = await goals.list_goals(conn)
    return [_goal_out(r) for r in rows]


@router.patch("/v1/goals/{goal_id}", response_model=GoalOut)
async def update_goal(
    goal_id: str,
    body: GoalUpdate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await goals.update_goal(conn, goal_id, body.name, body.target_amount, body.target_date, body.target_allocation, body.monthly_sip)
    return _goal_out(row)


@router.delete("/v1/goals/{goal_id}", status_code=204)
async def delete_goal(
    goal_id: str,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    await goals.delete_goal(conn, goal_id)


@router.get("/v1/ai-preferences", response_model=AiPreferencesOut)
async def get_ai_preferences(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await goals.get_or_create_preferences(conn, current_user.user_id)
    return AiPreferencesOut(**_record_to_dict(row))


@router.put("/v1/ai-preferences", response_model=AiPreferencesOut)
async def update_ai_preferences(
    body: AiPreferencesUpdate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await goals.update_preferences(conn, current_user.user_id, body.review_frequency, body.preferred_day)
    return AiPreferencesOut(**_record_to_dict(row))
