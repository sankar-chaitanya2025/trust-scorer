"""RSS / changelog feed channel (no auth required)."""
from __future__ import annotations

import httpx
import feedparser
from datetime import datetime, timedelta, timezone
from typing import Any


COMMON_CHANGELOG_PATHS = [
    "/changelog",
    "/changelog.xml",
    "/feed.xml",
    "/rss.xml",
    "/atom.xml",
    "/blog/feed",
    "/blog/rss",
    "/updates/feed",
]

HEADERS = {
    "User-Agent": "receipts-bot/0.1",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
}


def fetch_feed(feed_url: str, around_date: str = "", window_days: int = 7) -> list[dict[str, Any]]:
    """Parse an RSS/Atom feed and return entries near around_date."""
    try:
        resp = httpx.get(feed_url, headers=HEADERS, timeout=15, follow_redirects=True)
        if resp.status_code != 200:
            return []
        parsed = feedparser.parse(resp.text)
    except Exception as exc:
        print(f"[rss] Feed fetch failed for {feed_url}: {exc}")
        return []

    entries: list[dict[str, Any]] = []
    for entry in parsed.entries:
        title = entry.get("title", "")
        link = entry.get("link", "")
        summary = entry.get("summary", "")[:300]

        # Parse date
        pub = entry.get("published_parsed") or entry.get("updated_parsed")
        if pub:
            try:
                dt = datetime(*pub[:6], tzinfo=timezone.utc)
                date_str = dt.strftime("%Y-%m-%d")
            except Exception:
                date_str = ""
        else:
            date_str = ""

        # Filter by window if requested
        if around_date and date_str:
            try:
                target = datetime.fromisoformat(around_date).replace(tzinfo=timezone.utc)
                entry_dt = datetime.fromisoformat(date_str).replace(tzinfo=timezone.utc)
                if abs((entry_dt - target).days) > window_days:
                    continue
            except Exception:
                pass

        entries.append({
            "source": "rss",
            "type": "changelog",
            "title": title,
            "url": link,
            "date": date_str,
            "summary": summary,
            "feed_url": feed_url,
        })

    return entries


def discover_and_fetch_feeds(
    domain: str,
    around_date: str = "",
    window_days: int = 7,
) -> list[dict[str, Any]]:
    """
    Try common changelog/feed paths on a domain and return all entries found.
    domain: e.g. 'example.com' or 'https://example.com'
    """
    if not domain.startswith("http"):
        domain = f"https://{domain}"
    domain = domain.rstrip("/")

    all_entries: list[dict[str, Any]] = []
    for path in COMMON_CHANGELOG_PATHS:
        url = f"{domain}{path}"
        entries = fetch_feed(url, around_date, window_days)
        all_entries.extend(entries)
        if entries:
            break  # Stop at first successful feed

    return all_entries
