"""CSV / tradebook importer (Phase 2 scope item 3) — config-driven `pandas`
column mapper, keyed off a `broker_csv_mappings` row so a new broker format
only needs a new mapping row (via the SUPER_ADMIN endpoint), not a deploy."""

import io
from datetime import datetime
from decimal import Decimal

import pandas as pd

from app.modules.ingestion.schemas import DraftTransaction
from app.modules.ledger.service import compute_fingerprint


def parse_csv_or_xlsx(file_bytes: bytes, filename: str) -> pd.DataFrame:
    if filename.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(file_bytes))
    return pd.read_csv(io.BytesIO(file_bytes))


def build_drafts(
    user_id: str,
    df: pd.DataFrame,
    mapping: dict,
    account_identifier: str,
    account_name: str,
    broker_name: str,
    asset_type: str = "EQUITY",
) -> list[DraftTransaction]:
    cols = mapping["columns"]
    txn_type_map = mapping.get("txn_type_map", {})
    date_format = mapping.get("date_format", "%Y-%m-%d")
    isin_col = cols.get("isin")

    drafts: list[DraftTransaction] = []
    for _, row in df.iterrows():
        symbol = str(row[cols["symbol"]]).strip()
        isin = None
        if isin_col and isin_col in df.columns and pd.notna(row.get(isin_col)):
            isin = str(row[isin_col]).strip() or None

        raw_type = str(row[cols["txn_type"]]).strip()
        txn_type = txn_type_map.get(raw_type) or txn_type_map.get(raw_type.lower()) or raw_type.upper()
        if txn_type not in ("BUY", "SELL"):
            continue

        txn_date = datetime.strptime(str(row[cols["txn_date"]]).strip(), date_format).date()
        units = Decimal(str(row[cols["units"]]))
        price = Decimal(str(row[cols["price"]]))
        amount = units * price
        identifier = isin or symbol
        fingerprint = compute_fingerprint(user_id, account_identifier, identifier, txn_date, txn_type, units, amount)

        drafts.append(
            DraftTransaction(
                account_identifier=account_identifier,
                account_name=account_name,
                broker_or_amc=broker_name,
                asset_type=asset_type,
                isin=isin,
                amfi_code=None,
                asset_name=symbol,
                txn_date=txn_date,
                txn_type=txn_type,
                units=units,
                price=price,
                amount=amount,
                fingerprint=fingerprint,
                duplicate=False,
                source="BROKER_API",
            )
        )
    return drafts
