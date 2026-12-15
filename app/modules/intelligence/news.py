"""Google News RSS fetch for asset-level headlines (Phase 4 scope item 2).

Free, keyless, confirmed reachable (verified live against
`news.google.com/rss/search`). BSE/NSE corporate-announcement scraping from
the plan's scope item 2 is a known gap — left for a later pass, since Google
News already covers material corporate news for any listed asset and this
phase's deliverable only requires *some* real headline source, not every
possible one.
"""

import hashlib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

RSS_URL = "https://news.google.com/rss/search"


class NewsItem:
    __slots__ = ("title", "url", "published_at", "content_hash")

    def __init__(self, title: str, url: str, published_at: datetime):
        self.title = title
        self.url = url
        self.published_at = published_at
        self.content_hash = hashlib.sha256(f"{title}|{url}".encode()).hexdigest()


async def fetch_headlines(query: str, limit: int = 10) -> list[NewsItem]:
    params = {"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        resp = await client.get(RSS_URL, params=params, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        root = ET.fromstring(resp.text)

    items: list[NewsItem] = []
    for item in root.findall("./channel/item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        pub_raw = item.findtext("pubDate")
        try:
            published_at = parsedate_to_datetime(pub_raw) if pub_raw else datetime.now(timezone.utc)
        except (TypeError, ValueError):
            published_at = datetime.now(timezone.utc)
        items.append(NewsItem(title=title, url=link, published_at=published_at))
    return items
