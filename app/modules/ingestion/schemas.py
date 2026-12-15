from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class DraftTransaction(BaseModel):
    """One normalized-but-not-yet-committed transaction. Every ingestion
    adapter (eCAS, CSV, and later broker API sync) produces this same shape
    from a `.../preview` endpoint; the frontend shows it for review, then
    posts the (possibly edited/filtered) list back to the matching
    `.../confirm` endpoint, which is the only step that actually writes to
    `transactions` — see Phase 2's resolved open questions."""

    account_identifier: str
    account_name: str
    broker_or_amc: str | None = None
    asset_type: str  # MUTUAL_FUND | EQUITY | ETF
    isin: str | None = None
    amfi_code: str | None = None
    asset_name: str
    txn_date: date
    txn_type: str  # BUY | SELL
    units: Decimal
    price: Decimal
    amount: Decimal
    fees: Decimal = Decimal("0")
    is_approximate: bool = False
    fingerprint: str
    duplicate: bool
    source: str  # ECAS_PDF | BROKER_API


class PreviewResponse(BaseModel):
    source: str
    parser: str
    drafts: list[DraftTransaction]
    warnings: list[str] = []


class ConfirmRequest(BaseModel):
    drafts: list[DraftTransaction]


class ConfirmResult(BaseModel):
    inserted: int
    duplicates: int


class BrokerCsvMappingOut(BaseModel):
    id: str
    broker_name: str
    column_mapping: dict


class BrokerCsvMappingCreate(BaseModel):
    broker_name: str
    column_mapping: dict
