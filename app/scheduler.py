"""APScheduler job definitions (Phase 3/4). Imported and started by main.py's
lifespan hook only — there is no separate worker process (see CLAUDE.md's
architecture note): this scheduler runs in the same FastAPI process that
serves /v1/* traffic.
"""

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import settings
from app.modules.intelligence.service import run_goal_assessments_job, run_news_job
from app.modules.pricing.service import run_eod_job

logger = logging.getLogger("pms.scheduler")

_scheduler: AsyncIOScheduler | None = None


async def _run_eod_job_logged() -> None:
    try:
        result = await run_eod_job()
        logger.info("EOD job completed: %s", result)
    except Exception:
        logger.exception("EOD job failed")


async def _run_news_job_logged() -> None:
    try:
        result = await run_news_job()
        logger.info("News job completed: %s", result)
    except Exception:
        logger.exception("News job failed")


async def _run_goal_assessments_job_logged() -> None:
    try:
        result = await run_goal_assessments_job()
        logger.info("Goal assessments job completed: %s", result)
    except Exception:
        logger.exception("Goal assessments job failed")


def start_scheduler() -> None:
    global _scheduler
    _scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")
    _scheduler.add_job(_run_eod_job_logged, CronTrigger(hour=23, minute=30), id="nightly_eod_job")
    # Goal review cadence is independently configured per user
    # (user_ai_preferences.review_frequency) — this cron just has to run
    # at least once a day, after the EOD job, so that cadence can be honored.
    _scheduler.add_job(_run_goal_assessments_job_logged, CronTrigger(hour=23, minute=45), id="nightly_goal_assessments_job")
    # Intraday, not once-a-night (Phase 5 resolved open question 2) — asset
    # insights + general market news + retention purge, every N hours so no
    # single run risks overrunning the scheduled VM uptime window, and so
    # news doesn't go stale for a whole day between checks.
    _scheduler.add_job(
        _run_news_job_logged,
        IntervalTrigger(hours=settings.news_job_interval_hours),
        id="intraday_news_job",
    )
    _scheduler.start()


def stop_scheduler() -> None:
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
