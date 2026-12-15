import json

import asyncpg
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.core.ai_client import AIClientError
from app.core.deps import CurrentUser, get_current_user, get_tenant_conn, require_roles
from app.modules.ingestion import ai_fallback, csv_importer, ecas, service
from app.modules.ingestion.schemas import (
    BrokerCsvMappingCreate,
    BrokerCsvMappingOut,
    ConfirmRequest,
    ConfirmResult,
    PreviewResponse,
)

router = APIRouter(tags=["ingestion"])
can_write = require_roles("STANDARD_USER", "SUPER_ADMIN")


async def _with_duplicates(conn: asyncpg.Connection, user_id: str, drafts: list) -> list:
    dupes = await service.check_duplicates(conn, user_id, [d.fingerprint for d in drafts])
    for d in drafts:
        d.duplicate = d.fingerprint in dupes
    return drafts


# ---- eCAS PDF upload (casparser primary, OpenRouter fallback) -------------


@router.post("/v1/ingestion/ecas/preview", response_model=PreviewResponse)
async def preview_ecas(
    file: UploadFile = File(...),
    password: str = Form(""),
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    pdf_bytes = await file.read()
    try:
        drafts, parser, warnings = ecas.parse_cas_pdf(current_user.user_id, pdf_bytes, password)
    except Exception:
        try:
            raw = await ai_fallback.parse_with_ai(conn, current_user.user_id, pdf_bytes, password)
        except AIClientError as exc:
            raise HTTPException(status_code=422, detail=f"Could not parse this statement: {exc}") from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Could not parse this statement — unrecognized format.") from exc
        drafts = ai_fallback.to_drafts(current_user.user_id, raw)
        parser = "ai_fallback"
        warnings = [
            "This statement format isn't deterministically supported — an AI model mapped it instead. "
            "Review every row carefully before confirming."
        ]

    drafts = await _with_duplicates(conn, current_user.user_id, drafts)
    return PreviewResponse(source="ECAS_PDF", parser=parser, drafts=drafts, warnings=warnings)


@router.post("/v1/ingestion/ecas/confirm", response_model=ConfirmResult)
async def confirm_ecas(
    body: ConfirmRequest,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    inserted, duplicates = await service.confirm_drafts(conn, current_user.user_id, body.drafts)
    return ConfirmResult(inserted=inserted, duplicates=duplicates)


# ---- CSV / tradebook importer ----------------------------------------------


@router.get("/v1/ingestion/csv-mappings", response_model=list[BrokerCsvMappingOut])
async def list_csv_mappings(
    current_user: CurrentUser = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    rows = await conn.fetch("SELECT id, broker_name, column_mapping FROM broker_csv_mappings ORDER BY broker_name")
    return [
        BrokerCsvMappingOut(id=str(r["id"]), broker_name=r["broker_name"], column_mapping=json.loads(r["column_mapping"]))
        for r in rows
    ]


@router.post("/v1/ingestion/csv-mappings", response_model=BrokerCsvMappingOut)
async def create_csv_mapping(
    body: BrokerCsvMappingCreate,
    current_user: CurrentUser = Depends(require_roles("SUPER_ADMIN")),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    row = await conn.fetchrow(
        """
        INSERT INTO broker_csv_mappings (broker_name, column_mapping, created_by_user_id)
        VALUES ($1, $2::jsonb, $3)
        ON CONFLICT (broker_name) DO UPDATE SET column_mapping = EXCLUDED.column_mapping
        RETURNING id, broker_name, column_mapping
        """,
        body.broker_name,
        json.dumps(body.column_mapping),
        current_user.user_id,
    )
    return BrokerCsvMappingOut(id=str(row["id"]), broker_name=row["broker_name"], column_mapping=json.loads(row["column_mapping"]))


@router.post("/v1/ingestion/csv/preview", response_model=PreviewResponse)
async def preview_csv(
    file: UploadFile = File(...),
    broker_name: str = Form(...),
    account_identifier: str = Form(...),
    account_name: str = Form(...),
    asset_type: str = Form("EQUITY"),
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    if asset_type not in ("EQUITY", "ETF"):
        raise HTTPException(status_code=400, detail="asset_type must be EQUITY or ETF")
    mapping_row = await conn.fetchrow("SELECT column_mapping FROM broker_csv_mappings WHERE broker_name = $1", broker_name)
    if mapping_row is None:
        raise HTTPException(status_code=404, detail=f"No column mapping configured for broker '{broker_name}'")
    mapping = json.loads(mapping_row["column_mapping"])
    file_bytes = await file.read()
    try:
        df = csv_importer.parse_csv_or_xlsx(file_bytes, file.filename or "upload.csv")
        drafts = csv_importer.build_drafts(current_user.user_id, df, mapping, account_identifier, account_name, broker_name, asset_type)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not parse this file with the '{broker_name}' mapping: {exc}") from exc

    drafts = await _with_duplicates(conn, current_user.user_id, drafts)
    return PreviewResponse(source="BROKER_API", parser="csv", drafts=drafts, warnings=[])


@router.post("/v1/ingestion/csv/confirm", response_model=ConfirmResult)
async def confirm_csv(
    body: ConfirmRequest,
    current_user: CurrentUser = Depends(can_write),
    conn: asyncpg.Connection = Depends(get_tenant_conn),
):
    inserted, duplicates = await service.confirm_drafts(conn, current_user.user_id, body.drafts)
    return ConfirmResult(inserted=inserted, duplicates=duplicates)
