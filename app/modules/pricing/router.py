from fastapi import APIRouter, Depends

from app.core.deps import CurrentUser, require_roles
from app.modules.pricing.service import run_eod_job

router = APIRouter(tags=["pricing"])


@router.post("/v1/admin/run-eod-job")
async def trigger_eod_job(current_user: CurrentUser = Depends(require_roles("SUPER_ADMIN"))):
    """Manual trigger for the nightly EOD job — RBAC model's "SUPER_ADMIN:
    manual EOD/AI cron triggers" capability. The scheduled version runs
    automatically from app/scheduler.py; this is for ops/testing."""
    return await run_eod_job()
