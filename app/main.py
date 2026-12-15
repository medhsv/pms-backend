from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.db import close_pool, create_pool, service_connection
from app.modules.analytics.router import router as analytics_router
from app.modules.auth.router import router as auth_router
from app.modules.ingestion.router import router as ingestion_router
from app.modules.intelligence.router import router as intelligence_router
from app.modules.ledger.router import router as ledger_router
from app.modules.pricing.router import router as pricing_router
from app.scheduler import start_scheduler, stop_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_pool()
    start_scheduler()
    yield
    stop_scheduler()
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
app.include_router(ingestion_router)
app.include_router(pricing_router)
app.include_router(analytics_router)
app.include_router(intelligence_router)


@app.get("/v1/health")
async def health():
    async with service_connection() as conn:
        await conn.fetchval("SELECT 1")
    return {"status": "ok"}
