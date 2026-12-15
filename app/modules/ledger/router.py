import uuid

import asyncpg
from fastapi import APIRouter, Depends, Query

from app.core.deps import CurrentUser, get_current_user, get_tenant_conn, require_roles
from app.modules.ledger import mfapi, service
from app.modules.ledger.schemas import (
    AccountCreate,
    AccountOut,
    AccountUpdate,
    AssetOut,
    AssetSearchResult,
    AssetUpsertRequest,
    EquityUpsertRequest,
    ShareCreate,
    ShareOut,
    SipScheduleCreate,
    SipScheduleOut,
    TransactionCreate,
    TransactionOut,
)

router = APIRouter(tags=["ledger"])

can_write = require_roles("STANDARD_USER", "SUPER_ADMIN")


def _record_to_dict(row: asyncpg.Record) -> dict:
    return {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in dict(row).items()}


def _account_out(row: asyncpg.Record) -> AccountOut:
    return AccountOut(**_record_to_dict(row))


def _share_out(row: asyncpg.Record) -> ShareOut:
    return ShareOut(**_record_to_dict(row))


def _sip_out(row: asyncpg.Record) -> SipScheduleOut:
    return SipScheduleOut(**_record_to_dict(row))


def _txn_out(row: asyncpg.Record, duplicate: bool = False) -> TransactionOut:
    return TransactionOut(**_record_to_dict(row), duplicate=duplicate)


# ---- accounts --------------------------------------------------------------


@router.post("/v1/accounts", response_model=AccountOut)
async def create_account(
    body: AccountCreate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await service.create_account(conn, current_user.user_id, body.name, body.broker_or_amc, body.account_identifier)
    return _account_out(row)


@router.get("/v1/accounts", response_model=list[AccountOut])
async def list_accounts(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    rows = await service.list_accounts(conn)
    return [_account_out(r) for r in rows]


@router.get("/v1/accounts/{account_id}", response_model=AccountOut)
async def get_account(
    account_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await service.get_account_or_404(conn, account_id)
    return _account_out(row)


@router.patch("/v1/accounts/{account_id}", response_model=AccountOut)
async def update_account(
    account_id: str,
    body: AccountUpdate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await service.update_account(conn, account_id, body.name, body.broker_or_amc, body.account_identifier)
    return _account_out(row)


@router.delete("/v1/accounts/{account_id}", status_code=204)
async def delete_account(
    account_id: str,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    await service.delete_account(conn, account_id)


# ---- sharing ---------------------------------------------------------------


@router.post("/v1/accounts/{account_id}/shares", response_model=ShareOut)
async def create_share(
    account_id: str,
    body: ShareCreate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await service.create_share(conn, account_id, body.email, body.permission_level, current_user.user_id)
    return _share_out(row)


@router.get("/v1/accounts/{account_id}/shares", response_model=list[ShareOut])
async def list_shares(
    account_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    rows = await service.list_shares(conn, account_id)
    return [_share_out(r) for r in rows]


@router.delete("/v1/accounts/{account_id}/shares/{share_id}", status_code=204)
async def delete_share(
    account_id: str,
    share_id: str,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    await service.delete_share(conn, share_id)


# ---- sip schedules ----------------------------------------------------------


@router.post("/v1/sip-schedules", response_model=SipScheduleOut)
async def create_sip_schedule(
    body: SipScheduleCreate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await service.create_sip_schedule(
        conn,
        current_user.user_id,
        body.account_id,
        body.asset_id,
        body.sip_mode,
        body.amount,
        body.quantity,
        body.frequency,
        body.execution_day,
        body.start_date,
    )
    return _sip_out(row)


@router.get("/v1/sip-schedules", response_model=list[SipScheduleOut])
async def list_sip_schedules(
    account_id: str | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    rows = await service.list_sip_schedules(conn, account_id)
    return [_sip_out(r) for r in rows]


@router.patch("/v1/sip-schedules/{sip_id}/pause", response_model=SipScheduleOut)
async def pause_sip(
    sip_id: str,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    return _sip_out(await service.pause_sip(conn, sip_id))


@router.patch("/v1/sip-schedules/{sip_id}/resume", response_model=SipScheduleOut)
async def resume_sip(
    sip_id: str,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    return _sip_out(await service.resume_sip(conn, sip_id))


@router.patch("/v1/sip-schedules/{sip_id}/stop", response_model=SipScheduleOut)
async def stop_sip(
    sip_id: str,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    return _sip_out(await service.stop_sip(conn, sip_id))


# ---- assets (MFapi-backed manual entry helpers) ----------------------------


@router.get("/v1/assets/mf-search", response_model=list[AssetSearchResult])
async def search_mf_schemes(q: str, current_user: CurrentUser = Depends(get_current_user)):
    results = await mfapi.search_schemes(q)
    return [AssetSearchResult(scheme_code=str(r["schemeCode"]), scheme_name=r["schemeName"]) for r in results]


@router.get("/v1/assets/mf-nav")
async def get_mf_nav(scheme_code: str, txn_date: str, current_user: CurrentUser = Depends(get_current_user)):
    history = await mfapi.get_scheme_nav_history(scheme_code)
    nav = mfapi.find_nav_for_date(history.get("data", []), txn_date)
    return {"scheme_code": scheme_code, "txn_date": txn_date, "nav": nav}


@router.post("/v1/assets/mf-upsert", response_model=AssetOut)
async def upsert_mf_asset(
    body: AssetUpsertRequest,
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await service.upsert_mf_asset(conn, body.scheme_code, body.scheme_name)
    return AssetOut(**_record_to_dict(row))


@router.post("/v1/assets/equity-upsert", response_model=AssetOut)
async def upsert_equity_asset(
    body: EquityUpsertRequest,
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await service.upsert_equity_asset(conn, body.ticker, body.name, body.isin, body.asset_type)
    return AssetOut(**_record_to_dict(row))


# ---- transactions (manual entry) -------------------------------------------


@router.post("/v1/transactions", response_model=TransactionOut)
async def create_transaction(
    body: TransactionCreate,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row, duplicate = await service.create_manual_transaction(
        conn,
        current_user.user_id,
        body.account_id,
        body.asset_id,
        body.txn_date,
        body.txn_type,
        body.units,
        body.price,
        body.amount,
        body.fees,
    )
    return _txn_out(row, duplicate)


@router.get("/v1/transactions", response_model=list[TransactionOut])
async def list_transactions(
    account_id: str | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    rows = await service.list_transactions(conn, account_id)
    return [_txn_out(r) for r in rows]
