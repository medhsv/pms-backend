"""Intelligence job orchestration (Phase 4 scope items 2 & 3).

Split into two independently-scheduled jobs (see app/scheduler.py):
- `run_news_job()` — intraday, every `settings.news_job_interval_hours`:
  refreshes portfolio asset insights, general market news + its digest, and
  purges news older than `settings.news_retention_days`. This is also what
  the on-demand "refresh now" endpoints trigger a scoped slice of.
- `run_goal_assessments_job()` — still a once-a-day cron, since goal review
  cadence is independently configured per user (DAILY/WEEKLY/MONTHLY/MANUAL
  in `user_ai_preferences`) and has nothing to do with news freshness.
"""

from app.core.config import settings
from app.modules.intelligence import general_news, goal_narrative, insights


async def run_news_job() -> dict:
    insights_result = await insights.run_batch_insights()
    general_result = await general_news.refresh_general_news()
    purged_asset_news = await insights.purge_old_asset_news(settings.news_retention_days)
    purged_general_news = await general_news.purge_old_general_news(settings.news_retention_days)
    return {
        "asset_insights": insights_result,
        "general_news": general_result,
        "purged": {"asset_news": purged_asset_news, "general_news": purged_general_news},
    }


async def run_goal_assessments_job() -> dict:
    return await goal_narrative.run_due_assessments()
