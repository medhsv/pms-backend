"""AI-assisted eCAS fallback (Phase 2 scope item 6 / resolved open question 1).

Used only when `casparser` can't read a statement at all (unrecognized
layout). Extracts raw text locally (the PDF itself is never sent anywhere —
only its anonymized text goes to OpenRouter, via the shared
`app.core.ai_client`, consistent with the project's privacy constraints),
asks the model to map it to the same canonical shape casparser produces, and
always returns the result for user review — resolved open question 5 says
this path is never auto-committed, which the frontend enforces by always
routing through the same preview → confirm flow regardless of parser.
"""

import io
import json
import re
from datetime import date
from decimal import Decimal

import asyncpg
import pypdfium2 as pdfium

from app.core import ai_client
from app.modules.ingestion.schemas import DraftTransaction
from app.modules.ledger.service import compute_fingerprint

SYSTEM_PROMPT = (
    "You convert raw text from a mutual fund or demat Consolidated Account "
    "Statement into a JSON array of transactions. Each element must have "
    "exactly these fields: account_identifier (folio or demat account id, "
    "string), asset_name (string), isin (string or null), amfi_code (string "
    "or null), txn_date (YYYY-MM-DD), txn_type (\"BUY\" or \"SELL\" only — "
    "skip dividends, taxes, and anything that isn't a clear buy or sell), "
    "units (number), price (number), amount (number). Respond with ONLY the "
    "JSON array, no prose, no markdown fences. If you cannot confidently "
    "parse any transaction, respond with []."
)

_PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")


def extract_text(pdf_bytes: bytes, password: str) -> str:
    pdf = pdfium.PdfDocument(io.BytesIO(pdf_bytes), password=password or None)
    try:
        pages = [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
    finally:
        pdf.close()
    return "\n".join(pages)


async def parse_with_ai(conn: asyncpg.Connection, user_id: str, pdf_bytes: bytes, password: str) -> list[dict]:
    text = extract_text(pdf_bytes, password)
    text = _PAN_RE.sub("[PAN]", text)[:12000]
    raw = await ai_client.complete_json(conn, user_id, "ECAS_FALLBACK_PARSE", SYSTEM_PROMPT, text)
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


def to_drafts(user_id: str, raw: list[dict]) -> list[DraftTransaction]:
    drafts: list[DraftTransaction] = []
    for item in raw:
        txn_type = str(item.get("txn_type", "")).upper()
        if txn_type not in ("BUY", "SELL"):
            continue
        try:
            txn_date = date.fromisoformat(item["txn_date"])
            units = Decimal(str(item["units"]))
            price = Decimal(str(item["price"]))
        except (KeyError, ValueError, TypeError):
            continue
        amount = Decimal(str(item["amount"])) if item.get("amount") is not None else units * price
        isin = item.get("isin") or None
        amfi_code = item.get("amfi_code") or None
        asset_name = item.get("asset_name") or isin or amfi_code or "Unknown asset"
        account_identifier = item.get("account_identifier") or "AI_FALLBACK"
        identifier = isin or amfi_code or asset_name
        fingerprint = compute_fingerprint(user_id, account_identifier, identifier, txn_date, txn_type, units, amount)
        drafts.append(
            DraftTransaction(
                account_identifier=account_identifier,
                account_name=account_identifier,
                broker_or_amc=None,
                asset_type="MUTUAL_FUND" if amfi_code else "EQUITY",
                isin=isin,
                amfi_code=amfi_code,
                asset_name=asset_name,
                txn_date=txn_date,
                txn_type=txn_type,
                units=units,
                price=price,
                amount=amount,
                fingerprint=fingerprint,
                duplicate=False,
                source="ECAS_PDF",
            )
        )
    return drafts
