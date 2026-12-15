from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel


class AccountCreate(BaseModel):
    name: str
    broker_or_amc: str | None = None
    account_identifier: str | None = None


class AccountUpdate(BaseModel):
    name: str | None = None
    broker_or_amc: str | None = None
    account_identifier: str | None = None


class AccountOut(BaseModel):
    id: str
    user_id: str
    name: str
    broker_or_amc: str | None
    account_identifier: str | None
    primary_source: str
    created_at: datetime


class ShareCreate(BaseModel):
    email: str
    permission_level: str


class ShareOut(BaseModel):
    id: str
    account_id: str
    granted_to_user_id: str
    permission_level: str
    granted_by_user_id: str


class SipScheduleCreate(BaseModel):
    account_id: str
    asset_id: str
    sip_mode: str
    amount: Decimal | None = None
    quantity: Decimal | None = None
    frequency: str
    execution_day: int
    start_date: date


class SipScheduleOut(BaseModel):
    id: str
    account_id: str
    asset_id: str
    sip_mode: str
    amount: Decimal | None
    quantity: Decimal | None
    frequency: str
    execution_day: int
    start_date: date
    next_run_date: date
    status: str


class TransactionCreate(BaseModel):
    account_id: str
    asset_id: str
    txn_date: date
    txn_type: str
    units: Decimal
    price: Decimal
    amount: Decimal
    fees: Decimal = Decimal("0")


class TransactionOut(BaseModel):
    id: str
    account_id: str
    asset_id: str
    txn_date: date
    txn_type: str
    source: str
    units: Decimal
    price: Decimal
    amount: Decimal
    fees: Decimal
    is_approximate: bool = False
    duplicate: bool = False
    asset_name: str | None = None
    asset_type: str | None = None
    isin: str | None = None
    amfi_code: str | None = None


class AssetSearchResult(BaseModel):
    scheme_code: str
    scheme_name: str


class AssetUpsertRequest(BaseModel):
    scheme_code: str
    scheme_name: str


class EquityUpsertRequest(BaseModel):
    ticker: str
    name: str
    isin: str | None = None
    asset_type: str = "EQUITY"


class AssetOut(BaseModel):
    id: str
    isin: str | None
    amfi_code: str | None
    name: str
    asset_type: str
