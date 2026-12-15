"""eCAS PDF parsing (Phase 2 scope item 1), primary path.

`casparser` auto-detects the statement issuer from the PDF itself and returns
one of two shapes:
  - `CASData` (CAMS / KFintech mutual-fund RTA statements) — full per-scheme
    transaction history, so these become dated BUY/SELL rows.
  - `NSDLCASData` (NSDL / CDSL depository statements) — a point-in-time
    holdings snapshot only (equities, demat-held MFs, bonds), no transaction
    history. Each holding becomes one synthetic BUY dated at the statement's
    "to" date, flagged `is_approximate` — same treatment Phase 2 settled on
    for broker-API holdings syncs (see that phase's resolved open question 2).

If casparser can't read the file at all (unsupported format/layout), it
raises, and the caller (app/modules/ingestion/router.py) falls back to
app/modules/ingestion/ai_fallback.py.
"""

import io
from datetime import date
from decimal import Decimal

from app.modules.ingestion.schemas import DraftTransaction
from app.modules.ledger.service import compute_fingerprint

try:
    import casparser
    from casparser.types import CASData, NSDLCASData
except ImportError:  # pragma: no cover - dev env without the dep installed
    casparser = None
    CASData = NSDLCASData = object

_MF_BUY_TYPES = {"PURCHASE", "PURCHASE_SIP", "SWITCH_IN", "SWITCH_IN_MERGER", "BONUS", "GIFT_IN", "TRANSMISSION_IN"}
_MF_SELL_TYPES = {"REDEMPTION", "SWITCH_OUT", "SWITCH_OUT_MERGER", "GIFT_OUT", "TRANSMISSION_OUT"}


def _enum_str(value) -> str:
    return value if isinstance(value, str) else getattr(value, "value", str(value))


def _as_date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _draft(
    user_id: str,
    account_identifier: str,
    account_name: str,
    broker_or_amc: str | None,
    asset_type: str,
    isin: str | None,
    amfi_code: str | None,
    asset_name: str,
    txn_date: date,
    txn_type: str,
    units: Decimal,
    price: Decimal,
    amount: Decimal,
    is_approximate: bool = False,
) -> DraftTransaction:
    identifier = isin or amfi_code or asset_name
    fingerprint = compute_fingerprint(user_id, account_identifier, identifier, txn_date, txn_type, units, amount)
    return DraftTransaction(
        account_identifier=account_identifier,
        account_name=account_name,
        broker_or_amc=broker_or_amc,
        asset_type=asset_type,
        isin=isin,
        amfi_code=amfi_code,
        asset_name=asset_name,
        txn_date=txn_date,
        txn_type=txn_type,
        units=units,
        price=price,
        amount=amount,
        is_approximate=is_approximate,
        fingerprint=fingerprint,
        duplicate=False,
        source="ECAS_PDF",
    )


def _from_cams_kfintech(user_id: str, data) -> tuple[list[DraftTransaction], list[str]]:
    drafts: list[DraftTransaction] = []
    for folio in data.folios:
        for scheme in folio.schemes:
            for txn in scheme.transactions:
                txn_type_name = _enum_str(txn.type)
                if txn_type_name in _MF_BUY_TYPES:
                    txn_type = "BUY"
                elif txn_type_name in _MF_SELL_TYPES:
                    txn_type = "SELL"
                else:
                    continue  # dividends, taxes, reversals — not in the canonical BUY/SELL ledger yet
                units = abs(txn.units) if txn.units else Decimal("0")
                if units == 0:
                    continue
                txn_date = _as_date(txn.date)
                nav = txn.nav or Decimal("0")
                amount = abs(txn.amount) if txn.amount is not None else units * nav
                drafts.append(
                    _draft(
                        user_id,
                        folio.folio,
                        f"{folio.amc} — {folio.folio}",
                        folio.amc,
                        "MUTUAL_FUND",
                        scheme.isin,
                        scheme.amfi,
                        scheme.scheme,
                        txn_date,
                        txn_type,
                        units,
                        nav,
                        amount,
                    )
                )
    return drafts, list(data.parse_warnings)


def _from_demat(user_id: str, data) -> tuple[list[DraftTransaction], list[str]]:
    as_of = _as_date(data.statement_period.to)
    drafts: list[DraftTransaction] = []
    for account in data.accounts:
        account_identifier = account.client_id or account.dp_id or account.name
        for eq in account.equities:
            if eq.num_shares <= 0:
                continue
            price = (eq.value / eq.num_shares) if eq.num_shares else Decimal("0")
            drafts.append(
                _draft(
                    user_id,
                    account_identifier,
                    f"{account.name} (Demat)",
                    "NSDL/CDSL",
                    "EQUITY",
                    eq.isin,
                    None,
                    eq.name or eq.symbol or eq.isin,
                    as_of,
                    "BUY",
                    eq.num_shares,
                    price,
                    eq.value,
                    is_approximate=True,
                )
            )
        for mf in account.mutual_funds:
            if mf.balance <= 0:
                continue
            drafts.append(
                _draft(
                    user_id,
                    account_identifier,
                    f"{account.name} (Demat)",
                    "NSDL/CDSL",
                    "MUTUAL_FUND",
                    mf.isin,
                    mf.amfi,
                    mf.name or mf.isin,
                    as_of,
                    "BUY",
                    mf.balance,
                    mf.nav,
                    mf.value,
                    is_approximate=True,
                )
            )
    return drafts, list(data.parse_warnings)


def parse_cas_pdf(user_id: str, pdf_bytes: bytes, password: str) -> tuple[list[DraftTransaction], str, list[str]]:
    """Returns (drafts, parser_name, warnings). Raises if casparser can't
    read the file at all — the caller should fall back to the AI parser."""
    if casparser is None:
        raise RuntimeError("casparser is not installed in this environment")
    data = casparser.read_cas_pdf(io.BytesIO(pdf_bytes), password)
    if isinstance(data, NSDLCASData):
        drafts, warnings = _from_demat(user_id, data)
    else:
        drafts, warnings = _from_cams_kfintech(user_id, data)
    return drafts, "casparser", warnings
