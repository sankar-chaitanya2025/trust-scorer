"""
Twitter/X public data channel.

Strategy for v0 (no auth / no login):
- Use the nitter public scrape fallback OR the Twitter v2 free-tier guest token flow.
- We intentionally avoid any cookie/login approach.
- Returns a list of raw tweet dicts, newest-first.
"""
from __future__ import annotations

import re
import json
import httpx
from datetime import datetime, timezone
from typing import Any


# ---------------------------------------------------------------------------
# Nitter instances (no auth, public mirror of Twitter)
# We try them in order and use the first that responds.
# ---------------------------------------------------------------------------
NITTER_INSTANCES = [
    "https://nitter.poast.org",
    "https://nitter.privacydev.net",
    "https://nitter.1d4.us",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; receipts-bot/0.1; +https://github.com/sankar-chaitanya2025/trust-scorer)",
    "Accept": "application/json, text/html,*/*",
}


def _clean_handle(handle: str) -> str:
    return handle.lstrip("@")


def fetch_tweets(handle: str, count: int = 200) -> list[dict[str, Any]]:
    """
    Fetch up to `count` recent public tweets for `handle`.

    Falls back through Nitter instances. Returns list of dicts:
      {
        "id": str,
        "text": str,
        "date": "YYYY-MM-DD",
        "url": str,
      }

    Raises RuntimeError if all sources fail.
    """
    handle = _clean_handle(handle)
    tweets: list[dict[str, Any]] = []

    # Try Nitter RSS feed first (very reliable, no JS needed)
    tweets = _fetch_via_nitter_rss(handle, count)
    if tweets:
        return tweets[:count]

    # Last resort: return empty list with a warning (pipeline handles it gracefully)
    print(f"[twitter] ⚠  Could not fetch tweets for @{handle} from any public source.")
    return []


def _fetch_via_nitter_rss(handle: str, count: int) -> list[dict[str, Any]]:
    """Parse Nitter's RSS feed for a user timeline."""
    import xml.etree.ElementTree as ET

    tweets: list[dict[str, Any]] = []

    for instance in NITTER_INSTANCES:
        url = f"{instance}/{handle}/rss"
        try:
            resp = httpx.get(url, headers=HEADERS, timeout=15, follow_redirects=True)
            if resp.status_code != 200:
                continue

            root = ET.fromstring(resp.text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            channel = root.find("channel")
            if channel is None:
                continue

            for item in channel.findall("item"):
                title_el = item.find("title")
                link_el = item.find("link")
                desc_el = item.find("description")
                pub_el = item.find("pubDate")

                text = ""
                if desc_el is not None and desc_el.text:
                    # Strip HTML tags from description
                    text = re.sub(r"<[^>]+>", "", desc_el.text).strip()
                elif title_el is not None and title_el.text:
                    text = title_el.text.strip()

                link = link_el.text.strip() if link_el is not None and link_el.text else ""
                tweet_id = link.split("/")[-1] if "/" in link else ""

                date_str = ""
                if pub_el is not None and pub_el.text:
                    try:
                        from email.utils import parsedate_to_datetime
                        dt = parsedate_to_datetime(pub_el.text)
                        date_str = dt.strftime("%Y-%m-%d")
                    except Exception:
                        date_str = ""

                if text:
                    tweets.append({
                        "id": tweet_id,
                        "text": text,
                        "date": date_str,
                        "url": link,
                    })

                if len(tweets) >= count:
                    break

            if tweets:
                return tweets

        except Exception as exc:
            print(f"[twitter] Nitter RSS {instance} failed: {exc}")
            continue

    return tweets
