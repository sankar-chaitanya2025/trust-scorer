"""
Twitter/X public data channel.

Strategy for v0 (no auth / no login):
1. Nitter RSS (no JS, various public instances) — fastest
2. Twitter v2 guest token (free, public, no account needed) — reliable fallback
3. Returns [] gracefully if all fail — pipeline handles it

Returns list of tweet dicts, newest-first.
"""
from __future__ import annotations

import re
import json
import time
import httpx
from typing import Any


# ---------------------------------------------------------------------------
# Nitter instances
# ---------------------------------------------------------------------------
NITTER_INSTANCES = [
    "https://nitter.poast.org",
    "https://nitter.privacydev.net",
    "https://nitter.1d4.us",
    "https://nitter.net",
]

HEADERS_RSS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}

HEADERS_JSON = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://twitter.com/",
    "Origin": "https://twitter.com",
}

# Twitter guest token endpoints
TWITTER_GUEST_TOKEN_URL = "https://api.twitter.com/1.1/guest/activate.json"
TWITTER_BEARER = (
    "AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81"
    "IUq16cHjhLTvJu4FA33AGWWjCpTnA"
)
TWITTER_TIMELINE_URL = "https://twitter.com/i/api/graphql"


def _clean_handle(handle: str) -> str:
    return handle.lstrip("@").lower()


def fetch_tweets(handle: str, count: int = 200) -> list[dict[str, Any]]:
    """
    Fetch up to `count` recent public tweets for `handle`.
    Returns list of dicts: {id, text, date, url}
    """
    handle = _clean_handle(handle)

    # Try Nitter RSS first
    tweets = _fetch_via_nitter_rss(handle, count)
    if tweets:
        print(f"[twitter] Fetched {len(tweets)} tweets via Nitter RSS")
        return tweets[:count]

    # Fallback: Twitter guest token API
    tweets = _fetch_via_guest_token(handle, count)
    if tweets:
        print(f"[twitter] Fetched {len(tweets)} tweets via Twitter guest API")
        return tweets[:count]

    print(f"[twitter] ⚠  Could not fetch tweets for @{handle} from any public source.")
    return []


# ---------------------------------------------------------------------------
# Strategy 1: Nitter RSS
# ---------------------------------------------------------------------------

def _fetch_via_nitter_rss(handle: str, count: int) -> list[dict[str, Any]]:
    import xml.etree.ElementTree as ET
    tweets: list[dict[str, Any]] = []

    for instance in NITTER_INSTANCES:
        url = f"{instance}/{handle}/rss"
        try:
            with httpx.Client(timeout=12, follow_redirects=True) as client:
                resp = client.get(url, headers=HEADERS_RSS)
            if resp.status_code != 200:
                continue

            root = ET.fromstring(resp.text)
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
                    text = re.sub(r"<[^>]+>", "", desc_el.text).strip()
                elif title_el is not None and title_el.text:
                    text = title_el.text.strip()

                link = link_el.text.strip() if link_el is not None and link_el.text else ""
                tweet_id = link.split("/")[-1].split("#")[0] if "/" in link else ""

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

        except httpx.ConnectError:
            continue
        except httpx.TimeoutException:
            continue
        except Exception as exc:
            print(f"[twitter] Nitter RSS {instance} failed: {type(exc).__name__}: {exc}")
            continue

    return tweets


# ---------------------------------------------------------------------------
# Strategy 2: Twitter v2 guest token (no login)
# ---------------------------------------------------------------------------

def _get_guest_token() -> str | None:
    """Obtain a short-lived guest token from Twitter's public API."""
    headers = {
        **HEADERS_JSON,
        "Authorization": f"Bearer {TWITTER_BEARER}",
    }
    try:
        with httpx.Client(timeout=10) as client:
            resp = client.post(TWITTER_GUEST_TOKEN_URL, headers=headers)
        if resp.status_code == 200:
            return resp.json().get("guest_token")
    except Exception as exc:
        print(f"[twitter] Guest token fetch failed: {exc}")
    return None


def _fetch_via_guest_token(handle: str, count: int) -> list[dict[str, Any]]:
    """
    Fetch tweets via Twitter's internal GraphQL API using a guest token.
    This is the same path the unauthenticated Twitter web app uses.
    """
    guest_token = _get_guest_token()
    if not guest_token:
        return []

    # User ID lookup first
    user_id = _get_user_id(handle, guest_token)
    if not user_id:
        return []

    return _get_user_timeline(user_id, handle, guest_token, count)


def _get_user_id(handle: str, guest_token: str) -> str | None:
    """Resolve handle to Twitter numeric user ID via public API."""
    # Use the legacy v1.1 endpoint (still works for guest tokens)
    url = f"https://api.twitter.com/1.1/users/show.json?screen_name={handle}"
    headers = {
        **HEADERS_JSON,
        "Authorization": f"Bearer {TWITTER_BEARER}",
        "x-guest-token": guest_token,
    }
    try:
        with httpx.Client(timeout=10) as client:
            resp = client.get(url, headers=headers)
        if resp.status_code == 200:
            return str(resp.json().get("id", ""))
    except Exception as exc:
        print(f"[twitter] User ID lookup failed: {exc}")
    return None


def _get_user_timeline(
    user_id: str,
    handle: str,
    guest_token: str,
    count: int,
) -> list[dict[str, Any]]:
    """Fetch timeline via v1.1 statuses endpoint (public with guest token)."""
    url = "https://api.twitter.com/1.1/statuses/user_timeline.json"
    headers = {
        **HEADERS_JSON,
        "Authorization": f"Bearer {TWITTER_BEARER}",
        "x-guest-token": guest_token,
    }
    params = {
        "user_id": user_id,
        "count": min(count, 200),
        "tweet_mode": "extended",
        "exclude_replies": "false",
        "include_rts": "false",
    }

    tweets: list[dict[str, Any]] = []
    try:
        with httpx.Client(timeout=15) as client:
            resp = client.get(url, headers=headers, params=params)

        if resp.status_code != 200:
            print(f"[twitter] Timeline API returned {resp.status_code}")
            return []

        for t in resp.json():
            text = t.get("full_text") or t.get("text", "")
            created = t.get("created_at", "")
            date_str = ""
            if created:
                try:
                    from email.utils import parsedate_to_datetime
                    dt = parsedate_to_datetime(created)
                    date_str = dt.strftime("%Y-%m-%d")
                except Exception:
                    pass

            tid = str(t.get("id", ""))
            tweets.append({
                "id": tid,
                "text": text,
                "date": date_str,
                "url": f"https://x.com/{handle}/status/{tid}",
            })

    except Exception as exc:
        print(f"[twitter] Timeline fetch failed: {exc}")

    return tweets
