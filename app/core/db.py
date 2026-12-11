from contextlib import asynccontextmanager

import asyncpg

from app.core.config import settings

_pool: asyncpg.Pool | None = None


async def create_pool() -> None:
    global _pool
    _pool = await asyncpg.create_pool(settings.database_url)


async def close_pool() -> None:
    if _pool is not None:
        await _pool.close()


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
