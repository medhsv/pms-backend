import httpx

MFAPI_BASE = "https://api.mfapi.in/mf"


async def search_schemes(query: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(f"{MFAPI_BASE}/search", params={"q": query})
        resp.raise_for_status()
        return resp.json()


async def get_scheme_nav_history(scheme_code: str) -> dict:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(f"{MFAPI_BASE}/{scheme_code}")
        resp.raise_for_status()
        return resp.json()


def find_nav_for_date(nav_history: list[dict], txn_date_ddmmyyyy: str) -> str | None:
    for entry in nav_history:
        if entry["date"] == txn_date_ddmmyyyy:
            return entry["nav"]
    return None
