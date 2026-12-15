"""General (non-asset) financial news — India + global markets — and its
one AI-generated daily digest.

Added as a follow-up to Phase 4's original scope (asset-level news only)
while resolving Phase 5's open question 2 — see that phase's plan file and
Phase 4's Status section. Unlike per-asset insights, this doesn't tag every
headline individually: one digest narrates the whole batch, regenerated only
when there's genuinely new general news since the last digest — same
"only call the model when something's new" guard as asset insights, which is
what keeps this bounded to roughly one AI call per intraday run instead of
one per headline.
"""

import json
import logging

from app.core import ai_client
from app.core.db import tenant_connection
from app.modules.intelligence import news
from app.modules.intelligence.insights import SYSTEM_USER_ID

logger = logging.getLogger("pms.intelligence")

GENERAL_QUERIES: dict[str, list[str]] = {
    "INDIA": ["Indian stock market", "Sensex Nifty", "RBI monetary policy", "India economy"],
    "GLOBAL": ["global stock markets", "US Federal Reserve", "global economy"],
}

DIGEST_SYSTEM_PROMPT = (
    "You are a financial news digest writer for an Indian retail investor. "
    "Given a batch of recent national and global market headlines, respond "
    'with ONLY a JSON object: {"summary": "a short 2-4 sentence digest of '
    'what mattered across these headlines"}. No prose, no markdown fences.'
)


def _parse_json_response(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


async def refresh_headlines() -> int:
    """Fetches every configured query, dedups into `general_news`. Returns
    how many rows were genuinely new this run."""
    new_count = 0
    async with tenant_connection(SYSTEM_USER_ID) as conn:
        for scope, queries in GENERAL_QUERIES.items():
            for q in queries:
                items = await news.fetch_headlines(q, limit=6)
                for it in items:
                    result = await conn.execute(
                        """
                        INSERT INTO general_news (scope, title, url, published_at, content_hash)
                        VALUES ($1, $2, $3, $4, $5)
                        ON CONFLICT (content_hash) DO NOTHING
                        """,
                        scope,
                        it.title,
                        it.url,
                        it.published_at,
                        it.content_hash,
                    )
                    if result == "INSERT 0 1":
                        new_count += 1
    return new_count


async def generate_digest() -> dict:
    async with tenant_connection(SYSTEM_USER_ID) as conn:
        rows = await conn.fetch("SELECT title FROM general_news ORDER BY published_at DESC LIMIT 30")
        headline_text = "\n".join(f"- {r['title']}" for r in rows)
        raw = await ai_client.complete_json(conn, SYSTEM_USER_ID, "GENERAL_NEWS_DIGEST", DIGEST_SYSTEM_PROMPT, headline_text)
        parsed = _parse_json_response(raw)
        row = await conn.fetchrow(
            "INSERT INTO general_news_digest (summary, headline_count) VALUES ($1, $2) RETURNING *",
            parsed.get("summary", ""),
            len(rows),
        )
        return dict(row)


async def refresh_general_news() -> dict:
    new_count = await refresh_headlines()
    digest_generated = False
    if new_count > 0:
        try:
            await generate_digest()
            digest_generated = True
        except Exception:
            logger.exception("General news digest generation failed")
    return {"new_headlines": new_count, "digest_generated": digest_generated}


async def purge_old_general_news(retention_days: int) -> int:
    async with tenant_connection(SYSTEM_USER_ID) as conn:
        result = await conn.execute(
            "DELETE FROM general_news WHERE published_at < now() - make_interval(days => $1)",
            retention_days,
        )
    return int(result.split()[-1])
