from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.db import close_pool, create_pool, service_connection
from app.modules.auth.router import router as auth_router
from app.modules.ledger.router import router as ledger_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_pool()
    yield
    await close_pool()


app = FastAPI(title="PMS Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(ledger_router)


@app.get("/v1/health")
async def health():
    async with service_connection() as conn:
        await conn.fetchval("SELECT 1")
    return {"status": "ok"}
