"""Goal-gap AI narrative (Phase 4 scope item 3, step 2).

Step 1 (deterministic) lives in `app/modules/analytics/goals.py` — this
module only narrates its output. The payload sent to OpenRouter is built as
an `AnonymizedPayload` (resolved open question 4): percentages and ratios
only, never the raw rupee `current_value`/`target_amount`/SIP amounts, and
never the user's name/email/PAN.
"""

import json
import logging
from datetime import date, datetime, timezone
from decimal import Decimal

import asyncpg

from app.core import ai_client
from app.core.anonymization import AnonymizedPayload
from app.core.db import tenant_connection, worker_connection
from app.modules.analytics import goals, portfolio

logger = logging.getLogger("pms.intelligence")

SYSTEM_PROMPT = (
    "You are a financial health-check assistant for an Indian retail "
    "investor's portfolio. You receive only anonymized percentage/ratio "
    "metrics about one savings goal — never raw rupee amounts or personal "
    "identifiers. Given the goal's gap metrics and allocation drift, respond "
    'with ONLY a JSON object: {"headline": "...", "narrative": "...", '
    '"checklist": ["...", "..."]}. No prose, no markdown fences.'
)


class GoalGapPayload(AnonymizedPayload):
    goal_name: str
    months_remaining: int
    gap_pct_of_target: float
    required_vs_committed_sip_pct: float | None
    allocation_drift_pct: dict[str, float]


def _parse_json_response(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


async def assess_goal(conn: asyncpg.Connection, user_id: str, goal: asyncpg.Record) -> asyncpg.Record:
    """`conn` must be a tenant-scoped connection for `user_id` — reads the
    user's own holdings/SIPs and writes the assessment under RLS."""
    port = await portfolio.compute_portfolio(conn)
    total_value = port["total_current_value"]
    mix = port["market_cap_mix"]
    total_mix = sum(mix.values()) or Decimal("1")
    current_mix_pct = {k: (v / total_mix * 100) for k, v in mix.items()}

    committed_sip = await goals.committed_monthly_sip(conn)
    target_allocation = json.loads(goal["target_allocation"]) if isinstance(goal["target_allocation"], str) else goal["target_allocation"]

    metrics = goals.compute_goal_gap(
        goal["target_amount"],
        goal["target_date"],
        target_allocation,
        total_value,
        current_mix_pct,
        committed_sip,
        date.today(),
    )

    gap_pct = float(metrics["gap_amount"] / metrics["target_amount"] * 100) if metrics["target_amount"] else 0.0
    required_vs_committed = (
        float(metrics["required_monthly_sip"] / committed_sip * 100) if committed_sip > 0 else None
    )
    payload = GoalGapPayload(
        goal_name=goal["name"],
        months_remaining=metrics["months_remaining"],
        gap_pct_of_target=gap_pct,
        required_vs_committed_sip_pct=required_vs_committed,
        allocation_drift_pct={k: float(v) for k, v in metrics["allocation_drift_pct"].items()},
    )

    raw = await ai_client.complete_anonymized_json(conn, user_id, "GOAL_ASSESSMENT", SYSTEM_PROMPT, payload)
    narrative = _parse_json_response(raw)

    row = await conn.fetchrow(
        """
        INSERT INTO ai_goal_assessments (user_id, goal_id, metrics_snapshot, ai_narrative)
        VALUES ($1, $2, $3, $4)
        RETURNING *
        """,
        user_id,
        goal["id"],
        json.dumps(metrics, default=str),
        json.dumps(narrative),
    )

    pref = await goals.get_or_create_preferences(conn, user_id)
    next_due = goals.compute_next_due_at(pref["review_frequency"], pref["preferred_day"], datetime.now(timezone.utc))
    await conn.execute(
        "UPDATE user_ai_preferences SET last_evaluated_at = now(), next_due_at = $2 WHERE user_id = $1",
        user_id,
        next_due,
    )
    return row


async def list_due_users() -> list[str]:
    """Cross-tenant read via the app_worker role — same narrow pattern as
    Phase 3's SIP runner, see app/core/db.py's worker_connection()."""
    async with worker_connection() as conn:
        rows = await conn.fetch(
            "SELECT user_id FROM user_ai_preferences WHERE review_frequency != 'MANUAL' AND next_due_at <= now()"
        )
    return [str(r["user_id"]) for r in rows]


async def run_due_assessments() -> dict:
    """Each goal gets its own `tenant_connection`/transaction — a failed
    assessment (AI error, bad JSON) must not abort the transaction and take
    down every other goal for the same user."""
    user_ids = await list_due_users()
    assessed = 0
    for user_id in user_ids:
        async with tenant_connection(user_id) as conn:
            goal_rows = await goals.list_goals(conn)
        for goal in goal_rows:
            try:
                async with tenant_connection(user_id) as conn:
                    await assess_goal(conn, user_id, goal)
                assessed += 1
            except Exception:
                logger.exception("Goal assessment failed for user %s goal %s", user_id, goal["id"])
    return {"users_due": len(user_ids), "assessments_generated": assessed}
