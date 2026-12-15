from contextlib import asynccontextmanager

import asyncpg

from app.core.config import settings

_pool: asyncpg.Pool | None = None
_worker_pool: asyncpg.Pool | None = None


async def create_pool() -> None:
    global _pool, _worker_pool
    _pool = await asyncpg.create_pool(settings.database_url)
    if settings.worker_database_url:
        _worker_pool = await asyncpg.create_pool(settings.worker_database_url)


async def close_pool() -> None:
    if _pool is not None:
        await _pool.close()
    if _worker_pool is not None:
        await _worker_pool.close()


def get_pool() -> asyncpg.Pool:
    assert _pool is not None, "DB pool not initialized"
    return _pool


@asynccontextmanager
async def tenant_connection(user_id: str | None):
    """
    Acquires a connection and opens a transaction with app.current_user_id set via
    set_config(..., true), which behaves like SET LOCAL — scoped to this transaction only.
    Every RLS policy in sql/*.sql keys off this session variable.
    """
    pool = get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            if user_id is not None:
                await conn.execute("SELECT set_config('app.current_user_id', $1, true)", user_id)
            yield conn


@asynccontextmanager
async def service_connection():
    """For pre-auth flows (login lookup, OTP) that have no user_id context yet."""
    pool = get_pool()
    async with pool.acquire() as conn:
        yield conn


class WorkerNotConfiguredError(Exception):
    """WORKER_DATABASE_URL isn't set — see .env.example and scripts/bootstrap_roles.sql."""


@asynccontextmanager
async def worker_connection():
    """BYPASSRLS connection (`app_worker`) used only by the nightly job to list
    due SIPs across every user in one query — Phase 3's resolved need for a
    cross-tenant read, see database-schema-review.md note 3. The job then
    performs each actual write through a normal per-user tenant_connection,
    not through this one."""
    if _worker_pool is None:
        raise WorkerNotConfiguredError(
            "WORKER_DATABASE_URL is not configured — SIP execution across all users needs the "
            "app_worker role (see scripts/bootstrap_roles.sql)."
        )
    async with _worker_pool.acquire() as conn:
        yield conn
