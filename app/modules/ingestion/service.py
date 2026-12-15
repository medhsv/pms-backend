import asyncpg

from app.modules.ingestion import normalizer
from app.modules.ingestion.schemas import DraftTransaction
from app.modules.ledger.service import insert_transaction_row

check_duplicates = normalizer.check_duplicates


async def confirm_drafts(conn: asyncpg.Connection, user_id: str, drafts: list[DraftTransaction]) -> tuple[int, int]:
    inserted = 0
    duplicates = 0
    for d in drafts:
        account = await normalizer.get_or_create_account(
            conn, user_id, d.account_name, d.broker_or_amc, d.account_identifier, d.source
        )
        asset = await normalizer.get_or_create_asset(conn, d.asset_type, d.isin, d.amfi_code, d.asset_name)
        _, duplicate = await insert_transaction_row(
            conn,
            user_id,
            str(account["id"]),
            str(asset["id"]),
            d.txn_date,
            d.txn_type,
            d.source,
            d.units,
            d.price,
            d.amount,
            d.fees,
            d.fingerprint,
            d.is_approximate,
        )
        if duplicate:
            duplicates += 1
        else:
            inserted += 1
    return inserted, duplicates
