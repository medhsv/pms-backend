"""Asset-level AI insight generation (Phase 4 scope item 2).

Runs intraday (every `settings.news_job_interval_hours`, see app/scheduler.py
— resolved while answering Phase 5's open question 2) rather than once a
night, plus on-demand via a user-triggered refresh. Either way, OpenRouter is
only called for assets that got fresh headlines since the last check (via how
many `asset_news` rows were newly inserted this run) — this is what avoids
firing a call for every held/watchlisted asset on every run. Peer suggestions
come from `peers.py`'s deterministic SQL query, not the model; only the
sentiment/impact summary is model-generated.

`ai_asset_insights`/`asset_news` are global, no-RLS tables, so these writes
go through a normal `tenant_connection` — but since one insight serves every
user holding or watching the asset, its AI cost isn't any single user's to
pay. It's attributed to the `SYSTEM_USER_ID` sentinel account (see
sql/021_system_user.sql) instead of a real end user. Listing every user's
held/watchlisted asset ids (the batch job's universe) is a cross-tenant read,
so that one step uses the `app_worker` role via `worker_connection()` — same
narrow, read-only pattern as Phase 3's SIP runner. The on-demand refresh
(`refresh_user_news`) instead scopes to just the requesting user's own
tracked assets via a normal per-user `tenant_connection`, since no cross-user
read is needed there.
"""

import json
import logging

from app.core import ai_client
from app.core.db import tenant_connection, worker_connection
from app.modules.intelligence import news, peers

logger = logging.getLogger("pms.intelligence")

SYSTEM_USER_ID = "00000000-0000-0000-0000-000000000001"

SYSTEM_PROMPT = (
    "You are a financial news summarizer for an Indian retail investor's "
    "portfolio. Given an asset name and recent headlines, respond with ONLY "
    'a JSON object: {"summary": "one or two sentence impact summary", '
    '"sentiment_tag": one of "BULLISH_CATALYST", "EARNINGS_WATCH", '
    '"RISK_ALERT", "NOISE"}. No prose, no markdown fences.'
)


def _parse_json_response(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


_TRACKED_ASSET_IDS_SQL = """
    SELECT DISTINCT asset_id FROM transactions
    UNION
    SELECT DISTINCT asset_id FROM watchlist_items
"""


async def list_tracked_asset_ids() -> list[str]:
    """Every asset id held (via transactions) or watchlisted by any user —
    the universe the intraday batch job considers. Cross-tenant, so this
    needs the app_worker role."""
    async with worker_connection() as conn:
        rows = await conn.fetch(_TRACKED_ASSET_IDS_SQL)
    return [str(r["asset_id"]) for r in rows]


async def list_tracked_asset_ids_for_user(user_id: str) -> list[str]:
    """Same universe, scoped to one user's own held/watchlisted assets —
    used by the on-demand refresh endpoint, via a normal per-user
    `tenant_connection` (RLS already restricts the subqueries)."""
    async with tenant_connection(user_id) as conn:
        rows = await conn.fetch(_TRACKED_ASSET_IDS_SQL)
    return [str(r["asset_id"]) for r in rows]


async def refresh_and_generate(asset_id: str) -> dict | None:
    """Fetches headlines for one asset, dedups into `asset_news`, and — only
    if there's at least one genuinely new headline — generates a fresh
    insight. Returns None when there's nothing new to say."""
    async with tenant_connection(SYSTEM_USER_ID) as conn:
        asset = await conn.fetchrow("SELECT name FROM assets WHERE id = $1", asset_id)
        if asset is None:
            return None

        items = await news.fetch_headlines(asset["name"])
        new_count = 0
        for it in items:
            result = await conn.execute(
                """
                INSERT INTO asset_news (asset_id, title, url, published_at, content_hash)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (asset_id, content_hash) DO NOTHING
                """,
                asset_id,
                it.title,
                it.url,
                it.published_at,
                it.content_hash,
            )
            if result == "INSERT 0 1":
                new_count += 1

        if new_count == 0:
            return None

        headlines = await conn.fetch(
            "SELECT title FROM asset_news WHERE asset_id = $1 ORDER BY published_at DESC LIMIT 10",
            asset_id,
        )
        headline_text = "\n".join(f"- {h['title']}" for h in headlines)
        user_content = f"Asset: {asset['name']}\n\nRecent headlines:\n{headline_text}"
        raw = await ai_client.complete_json(conn, SYSTEM_USER_ID, "NEWS_IMPACT", SYSTEM_PROMPT, user_content)
        parsed = _parse_json_response(raw)

        similar = await peers.find_peers(conn, asset_id)
        await conn.execute(
            """
            INSERT INTO ai_asset_insights (asset_id, summary, sentiment_tag, similar_assets_json)
            VALUES ($1, $2, $3, $4)
            """,
            asset_id,
            parsed.get("summary", ""),
            parsed.get("sentiment_tag"),
            json.dumps(similar),
        )
        return {"asset_id": asset_id, "new_headlines": new_count}


async def _refresh_many(asset_ids: list[str]) -> int:
    generated = 0
    for asset_id in asset_ids:
        try:
            result = await refresh_and_generate(asset_id)
        except Exception:
            logger.exception("Insight generation failed for asset %s", asset_id)
            continue  # one asset's fetch/parse failure shouldn't block the rest
        if result is not None:
            generated += 1
    return generated


async def run_batch_insights() -> dict:
    """The intraday scheduled job's entry point — every tracked asset,
    across every user."""
    asset_ids = await list_tracked_asset_ids()
    generated = await _refresh_many(asset_ids)
    return {"assets_considered": len(asset_ids), "insights_generated": generated}


async def refresh_user_news(user_id: str) -> dict:
    """The on-demand "refresh now" endpoint's entry point — only this user's
    own held/watchlisted assets, not a global cross-user batch."""
    asset_ids = await list_tracked_asset_ids_for_user(user_id)
    generated = await _refresh_many(asset_ids)
    return {"assets_considered": len(asset_ids), "insights_generated": generated}


async def purge_old_asset_news(retention_days: int) -> int:
    async with tenant_connection(SYSTEM_USER_ID) as conn:
        result = await conn.execute(
            "DELETE FROM asset_news WHERE published_at < now() - make_interval(days => $1)",
            retention_days,
        )
    return int(result.split()[-1])
