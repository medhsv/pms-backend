"""Mutual fund EOD NAV + SEBI category (Phase 3 scope items 1 & 2).

AMFI's `NAVAll.txt` is a single free, zero-key file covering every mutual fund
scheme's NAV for the day — and it also doubles as the SEBI-category source: a
plain-text section header (`Open Ended Schemes(Equity Scheme - Large Cap
Fund)`) precedes each category's scheme rows, so no second data source is
needed for the master plan's "AMFI/SEBI scheme categories" classification.
"""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import httpx

NAVALL_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
_SECTION_RE = re.compile(r"^Open Ended Schemes\((.+)\)\s*$")


class ParsedNavRow:
    __slots__ = ("scheme_code", "isin", "isin_reinvest", "scheme_name", "nav", "price_date", "sebi_category", "market_cap_tier")

    def __init__(self, scheme_code, isin, isin_reinvest, scheme_name, nav, price_date, sebi_category, market_cap_tier):
        self.scheme_code = scheme_code
        self.isin = isin
        self.isin_reinvest = isin_reinvest
        self.scheme_name = scheme_name
        self.nav = nav
        self.price_date = price_date
        self.sebi_category = sebi_category
        self.market_cap_tier = market_cap_tier


def _parse_category(raw: str) -> tuple[str, str | None]:
    label = raw.split(" - ", 1)[-1].strip()
    low = label.lower()
    tier = None
    if "&" in low or " and " in low:
        tier = None  # blended tier, e.g. "Large & Mid Cap Fund" — don't force a single tier
    elif "large cap" in low:
        tier = "LARGE_CAP"
    elif "mid cap" in low:
        tier = "MID_CAP"
    elif "small cap" in low:
        tier = "SMALL_CAP"
    return label, tier


async def fetch_navall_text() -> str:
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        resp = await client.get(NAVALL_URL)
        resp.raise_for_status()
        return resp.text


def parse_navall(text: str) -> list[ParsedNavRow]:
    rows: list[ParsedNavRow] = []
    category, tier = "Unclassified", None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        section = _SECTION_RE.match(line)
        if section:
            category, tier = _parse_category(section.group(1))
            continue
        fields = line.split(";")
        if len(fields) != 8:
            continue  # AMC name lines, stray headers — not a data row
        scheme_code, isin, isin_reinvest, scheme_name, plan, option, nav_raw, date_raw = fields
        if not scheme_code.strip().isdigit():
            continue
        try:
            nav = Decimal(nav_raw.strip())
            price_date = datetime.strptime(date_raw.strip(), "%d-%b-%Y").date()
        except (InvalidOperation, ValueError):
            continue
        isin = isin.strip()
        rows.append(
            ParsedNavRow(
                scheme_code=scheme_code.strip(),
                isin=isin if isin and isin != "-" else None,
                isin_reinvest=isin_reinvest.strip() if isin_reinvest.strip() not in ("", "-") else None,
                scheme_name=f"{scheme_name.strip()} - {plan.strip()} - {option.strip()}",
                nav=nav,
                price_date=price_date,
                sebi_category=category,
                market_cap_tier=tier,
            )
        )
    return rows
