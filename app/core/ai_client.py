"""Shared OpenRouter client (see CLAUDE.md's AI usage accounting invariant).

Every AI call in the backend — Phase 2's eCAS fallback parser, Phase 4's
asset-news/goal-narrative calls — must go through `complete_json` or
`complete_anonymized_json` rather than calling OpenRouter directly from a
module, so each call logs exactly one row to `ai_usage_logs`.

Fallback behaviour (Phase 4 scope item 1): tries `deepseek-v4.1-flash` first,
then `glm-5.3-flash`, then `gemini-3.1-flash-lite`. A failed attempt logs an
`ERROR` row and moves to the next model; the final successful attempt logs
`SUCCESS` (first model) or `FALLBACK_MODEL_USED` (any later model) — resolved
open question 5 says this substitution stays transparent to the end user and
is only ever surfaced via this log, never in the response itself.
"""

import time

import asyncpg
import httpx

from app.core.anonymization import AnonymizedPayload
from app.core.config import settings

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
FALLBACK_MODELS = [DEFAULT_MODEL, "z-ai/glm-5.3-flash", "google/gemini-3.1-flash-lite"]


class AIClientError(Exception):
    pass


async def _log_usage(
    conn: asyncpg.Connection,
    user_id: str,
    feature: str,
    model: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    cost_usd: float | None,
    latency_ms: int,
    status: str,
    error_message: str | None = None,
) -> None:
    await conn.execute(
        """
        INSERT INTO ai_usage_logs
            (user_id, feature, model, prompt_tokens, completion_tokens, cost_usd, latency_ms, status, error_message)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
        """,
        user_id,
        feature,
        model,
        prompt_tokens,
        completion_tokens,
        cost_usd,
        latency_ms,
        status,
        error_message,
    )


async def _call_model(conn: asyncpg.Connection, user_id: str, feature: str, system_prompt: str, user_content: str, model: str, is_fallback: bool) -> str:
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {settings.openrouter_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                    "provider": {"data_collection": "deny"},
                },
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        latency_ms = int((time.monotonic() - started) * 1000)
        await _log_usage(conn, user_id, feature, model, None, None, None, latency_ms, "ERROR", str(exc)[:500])
        raise

    latency_ms = int((time.monotonic() - started) * 1000)
    usage = data.get("usage") or {}
    await _log_usage(
        conn,
        user_id,
        feature,
        model,
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
        usage.get("cost"),
        latency_ms,
        "FALLBACK_MODEL_USED" if is_fallback else "SUCCESS",
    )
    return data["choices"][0]["message"]["content"]


async def _complete_with_fallback(
    conn: asyncpg.Connection, user_id: str, feature: str, system_prompt: str, user_content: str, model: str
) -> str:
    if not settings.openrouter_api_key:
        raise AIClientError(
            "OPENROUTER_API_KEY is not configured — add it to the backend .env to enable AI-assisted features."
        )

    models_to_try = [model] + [m for m in FALLBACK_MODELS if m != model]
    last_exc: Exception | None = None
    for i, m in enumerate(models_to_try):
        try:
            return await _call_model(conn, user_id, feature, system_prompt, user_content, m, is_fallback=(i > 0))
        except Exception as exc:  # noqa: BLE001 - deliberately broad, falls through to next model
            last_exc = exc
    raise AIClientError(f"OpenRouter call failed on every fallback model: {last_exc}") from last_exc


async def complete_json(
    conn: asyncpg.Connection,
    user_id: str,
    feature: str,
    system_prompt: str,
    user_content: str,
    model: str = DEFAULT_MODEL,
) -> str:
    """Send one plain-text prompt to OpenRouter and return the raw assistant
    text, with automatic fallback through `FALLBACK_MODELS`. Use this only
    for calls that don't narrate a user's own portfolio data (e.g. the eCAS
    document-extraction fallback) — for anything else, use
    `complete_anonymized_json` so the anonymization boundary is enforced."""
    return await _complete_with_fallback(conn, user_id, feature, system_prompt, user_content, model)


async def complete_anonymized_json(
    conn: asyncpg.Connection,
    user_id: str,
    feature: str,
    system_prompt: str,
    payload: AnonymizedPayload,
    model: str = DEFAULT_MODEL,
) -> str:
    """Like `complete_json`, but the request body must be an `AnonymizedPayload`
    instance — never a raw dict/string — so a future call site can't
    accidentally serialize raw rupee balances or PII into an OpenRouter
    request. See app/core/anonymization.py."""
    return await _complete_with_fallback(conn, user_id, feature, system_prompt, payload.model_dump_json(), model)
