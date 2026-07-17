"""Hacker News + Reddit public search channel (no auth required)."""
from __future__ import annotations

import httpx
from typing import Any

HN_SEARCH_API = "https://hn.algolia.com/api/v1/search"
REDDIT_SEARCH = "https://www.reddit.com/search.json"

HEADERS = {
    "User-Agent": "receipts-bot/0.1 (public research tool)",
    "Accept": "application/json",
}


def search_hn(query: str, around_date: str = "", window_days: int = 7) -> list[dict[str, Any]]:
    """
    Search HN for mentions of query.
    Returns list of {title, url, date, points, type, hn_url}.
    """
    params: dict[str, Any] = {
        "query": query,
        "tags": "story,comment",
        "hitsPerPage": 20,
    }
    if around_date:
        from datetime import datetime, timedelta, timezone
        dt = datetime.fromisoformat(around_date).replace(tzinfo=timezone.utc)
        ts_from = int((dt - timedelta(days=window_days)).timestamp())
        ts_to = int((dt + timedelta(days=window_days)).timestamp())
        params["numericFilters"] = f"created_at_i>{ts_from},created_at_i<{ts_to}"

    try:
        resp = httpx.get(HN_SEARCH_API, params=params, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        print(f"[hn] Search failed: {exc}")
        return []

    results: list[dict[str, Any]] = []
    for hit in data.get("hits", []):
        obj_type = hit.get("_tags", [""])[0] if hit.get("_tags") else "unknown"
        results.append({
            "source": "hn",
            "type": obj_type,
            "title": hit.get("title") or hit.get("comment_text", "")[:120],
            "url": hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}",
            "hn_url": f"https://news.ycombinator.com/item?id={hit.get('objectID')}",
            "date": (hit.get("created_at") or "")[:10],
            "points": hit.get("points", 0),
            "author": hit.get("author", ""),
        })

    return results


def search_reddit(query: str, around_date: str = "", window_days: int = 7) -> list[dict[str, Any]]:
    """
    Search Reddit for public mentions of query.
    Returns list of {title, url, date, score, subreddit}.
    """
    # Use pushshift-style search via old.reddit.com (more permissive)
    reddit_endpoints = [
        ("https://old.reddit.com/search.json", {"q": query, "sort": "relevance", "limit": 15, "type": "link"}),
        ("https://www.reddit.com/search.json", {"q": query, "sort": "relevance", "limit": 15, "type": "link"}),
    ]

    data = None
    for endpoint, params in reddit_endpoints:
        try:
            resp = httpx.get(endpoint, params=params, headers=HEADERS, timeout=10, follow_redirects=True)
            if resp.status_code == 200:
                data = resp.json()
                break
            elif resp.status_code in (403, 429):
                # Reddit blocks automated clients — not an error, just skip
                continue
        except Exception as exc:
            print(f"[reddit] Search failed ({endpoint}): {exc}")
            continue

    if data is None:
        return []

    results: list[dict[str, Any]] = []
    for child in data.get("data", {}).get("children", []):
        post = child.get("data", {})
        import datetime as _dt
        created = post.get("created_utc", 0)
        date_str = _dt.datetime.utcfromtimestamp(created).strftime("%Y-%m-%d") if created else ""

        # Filter by date window if requested
        if around_date and date_str:
            from datetime import datetime, timedelta, timezone
            dt = datetime.fromisoformat(around_date).replace(tzinfo=timezone.utc)
            post_dt = datetime.fromisoformat(date_str).replace(tzinfo=timezone.utc)
            if abs((post_dt - dt).days) > window_days:
                continue

        results.append({
            "source": "reddit",
            "type": "post",
            "title": post.get("title", "")[:200],
            "url": post.get("url", ""),
            "reddit_url": f"https://reddit.com{post.get('permalink', '')}",
            "date": date_str,
            "score": post.get("score", 0),
            "subreddit": post.get("subreddit", ""),
        })

    return results


def search_mentions(
    query: str,
    around_date: str = "",
    window_days: int = 7,
) -> list[dict[str, Any]]:
    """Combined HN + Reddit search."""
    hn = search_hn(query, around_date, window_days)
    reddit = search_reddit(query, around_date, window_days)
    return hn + reddit
