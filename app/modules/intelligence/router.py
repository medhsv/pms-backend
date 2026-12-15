import datetime
import json
import uuid
from decimal import Decimal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException

from app.core.ai_client import AIClientError
from app.core.deps import CurrentUser, get_current_user, get_tenant_conn, require_roles
from app.modules.analytics.goals import get_goal
from app.modules.intelligence import general_news, goal_narrative, insights, watchlist
from app.modules.intelligence.schemas import (
    AssetInsightOut,
    GeneralNewsDigestOut,
    GeneralNewsItemOut,
    GeneralNewsOut,
    GoalAssessmentOut,
    NewsFeedItemOut,
    WatchlistItemCreate,
    WatchlistItemOut,
)
from app.modules.intelligence.service import run_goal_assessments_job, run_news_job

router = APIRouter(tags=["intelligence"])
can_write = require_roles("STANDARD_USER", "SUPER_ADMIN")


def _record_to_dict(row: asyncpg.Record) -> dict:
    return {
        k: (str(v) if isinstance(v, (uuid.UUID, datetime.datetime, Decimal)) else v)
        for k, v in dict(row).items()
    }


def _assessment_out(row: asyncpg.Record) -> GoalAssessmentOut:
    data = _record_to_dict(row)
    data["metrics_snapshot"] = json.loads(data["metrics_snapshot"])
    data["ai_narrative"] = json.loads(data["ai_narrative"])
    return GoalAssessmentOut(**data)


# ---- watchlist (Phase 4 scope item 5) --------------------------------------


@router.post("/v1/watchlist", response_model=WatchlistItemOut)
async def add_watchlist_item(
    body: WatchlistItemCreate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    created = await watchlist.add_watchlist_item(conn, current_user.user_id, body.asset_id, body.notes)
    row = await watchlist.get_watchlist_item(conn, str(created["id"]))
    return WatchlistItemOut(**_record_to_dict(row))


@router.get("/v1/watchlist", response_model=list[WatchlistItemOut])
async def list_watchlist(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    rows = await watchlist.list_watchlist_items(conn)
    return [WatchlistItemOut(**_record_to_dict(r)) for r in rows]


@router.delete("/v1/watchlist/{item_id}", status_code=204)
async def delete_watchlist_item(
    item_id: str,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    await watchlist.remove_watchlist_item(conn, item_id)


# ---- asset insights (Phase 4 scope item 2) ---------------------------------


@router.get("/v1/intelligence/asset-insights/{asset_id}", response_model=AssetInsightOut | None)
async def get_asset_insight(
    asset_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await conn.fetchrow(
        "SELECT * FROM ai_asset_insights WHERE asset_id = $1 ORDER BY generated_at DESC LIMIT 1",
        asset_id,
    )
    if row is None:
        return None
    data = _record_to_dict(row)
    data["similar_assets"] = json.loads(data["similar_assets_json"]) if data.get("similar_assets_json") else []
    return AssetInsightOut(**data)


_TRACKED_ASSET_IDS_SQL = """
    SELECT asset_id FROM transactions
    UNION
    SELECT asset_id FROM watchlist_items
"""


@router.get("/v1/intelligence/news-feed", response_model=list[NewsFeedItemOut])
async def get_news_feed(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    """Recent headlines for every asset this user holds or watches — RLS
    scopes the `transactions`/`watchlist_items` subqueries to this user
    automatically, so this is a purely per-tenant read (no app_worker)."""
    rows = await conn.fetch(
        f"""
        SELECT n.asset_id, a.name AS asset_name, n.title, n.url, n.published_at
        FROM asset_news n
        JOIN assets a ON a.id = n.asset_id
        WHERE n.asset_id IN ({_TRACKED_ASSET_IDS_SQL})
        ORDER BY n.published_at DESC
        LIMIT 50
        """
    )
    return [NewsFeedItemOut(**_record_to_dict(r)) for r in rows]


@router.get("/v1/intelligence/insights-feed", response_model=list[AssetInsightOut])
async def get_insights_feed(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    """Latest insight per asset this user holds or watches."""
    rows = await conn.fetch(
        f"""
        SELECT DISTINCT ON (i.asset_id) i.*, a.name AS asset_name
        FROM ai_asset_insights i
        JOIN assets a ON a.id = i.asset_id
        WHERE i.asset_id IN ({_TRACKED_ASSET_IDS_SQL})
        ORDER BY i.asset_id, i.generated_at DESC
        """
    )
    out = []
    for r in rows:
        data = _record_to_dict(r)
        data["similar_assets"] = json.loads(data["similar_assets_json"]) if data.get("similar_assets_json") else []
        out.append(AssetInsightOut(**data))
    return out


@router.post("/v1/intelligence/refresh-news")
async def refresh_portfolio_news(current_user: CurrentUser = Depends(get_current_user)):
    """On-demand refresh for the News screen's "your portfolio news"
    section — only this user's own held/watchlisted assets, not the global
    batch every user's intraday job covers."""
    return await insights.refresh_user_news(current_user.user_id)


# ---- general (non-asset) news ----------------------------------------------


@router.get("/v1/intelligence/general-news", response_model=GeneralNewsOut)
async def get_general_news(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    digest_row = await conn.fetchrow("SELECT * FROM general_news_digest ORDER BY generated_at DESC LIMIT 1")
    headline_rows = await conn.fetch("SELECT * FROM general_news ORDER BY published_at DESC LIMIT 50")
    return GeneralNewsOut(
        digest=GeneralNewsDigestOut(**_record_to_dict(digest_row)) if digest_row else None,
        headlines=[GeneralNewsItemOut(**_record_to_dict(r)) for r in headline_rows],
    )


@router.post("/v1/intelligence/refresh-general-news")
async def refresh_general_news_now(current_user: CurrentUser = Depends(get_current_user)):
    """On-demand refresh for the News screen's "general financial news"
    section. Not user-scoped — this refreshes the one shared feed everyone
    sees — any authenticated user can trigger it."""
    return await general_news.refresh_general_news()


# ---- goal assessments (Phase 4 scope item 3) -------------------------------


@router.post("/v1/goals/{goal_id}/assess", response_model=GoalAssessmentOut)
async def assess_goal_now(
    goal_id: str,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    goal = await get_goal(conn, goal_id)
    try:
        row = await goal_narrative.assess_goal(conn, current_user.user_id, goal)
    except AIClientError as exc:
        raise HTTPException(status_code=503, detail=f"Could not generate an assessment right now: {exc}") from exc
    return _assessment_out(row)


@router.get("/v1/goals/{goal_id}/assessments", response_model=list[GoalAssessmentOut])
async def list_goal_assessments(
    goal_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    await get_goal(conn, goal_id)  # 404s if the goal isn't this user's (RLS)
    rows = await conn.fetch(
        "SELECT * FROM ai_goal_assessments WHERE goal_id = $1 ORDER BY generated_at DESC",
        goal_id,
    )
    return [_assessment_out(r) for r in rows]


# ---- admin -------------------------------------------------------------


@router.post("/v1/admin/run-news-job")
async def trigger_news_job(current_user: CurrentUser = Depends(require_roles("SUPER_ADMIN"))):
    """Manual trigger for the intraday asset-insights/general-news/purge
    job — same ops/testing purpose as pricing's /v1/admin/run-eod-job. The
    scheduled version runs automatically from app/scheduler.py, every
    `settings.news_job_interval_hours`."""
    return await run_news_job()


@router.post("/v1/admin/run-goal-assessments-job")
async def trigger_goal_assessments_job(current_user: CurrentUser = Depends(require_roles("SUPER_ADMIN"))):
    """Manual trigger for the once-a-day due-goal-assessments job."""
    return await run_goal_assessments_job()
