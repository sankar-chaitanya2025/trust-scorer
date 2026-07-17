"""GitHub public data channel — no auth needed for public repos."""
from __future__ import annotations

import httpx
from datetime import datetime, timedelta, timezone
from typing import Any

GH_API = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "receipts-bot/0.1",
}


def _get(path: str, params: dict | None = None) -> Any:
    try:
        resp = httpx.get(f"{GH_API}{path}", headers=HEADERS, params=params, timeout=15)
    except Exception as exc:
        print(f"[github] Request failed for {path}: {exc}")
        return None
    if resp.status_code == 404:
        return None
    if resp.status_code in (403, 429):
        print(f"[github] Rate limited ({resp.status_code}) on {path} — skipping")
        return None
    if resp.status_code >= 400:
        print(f"[github] HTTP {resp.status_code} on {path} — skipping")
        return None
    return resp.json()


def resolve_github_username(handle: str) -> str | None:
    """
    Try to map a Twitter handle to a GitHub username.
    Strategy: search GitHub users for the same handle.
    Returns None if nothing plausible is found.
    """
    handle = handle.lstrip("@")

    # Direct lookup first (many people use the same handle on both)
    data = _get(f"/users/{handle}")
    if data:
        return data["login"]

    # Fallback: search
    search = _get("/search/users", params={"q": handle, "per_page": 1})
    if search and search.get("total_count", 0) > 0:
        return search["items"][0]["login"]

    return None


def fetch_commit_activity(
    github_username: str,
    around_date: str,
    window_days: int = 7,
) -> list[dict[str, Any]]:
    """
    Return commits across public repos within ±window_days of around_date.
    around_date: 'YYYY-MM-DD'
    """
    dt = datetime.fromisoformat(around_date).replace(tzinfo=timezone.utc)
    since = (dt - timedelta(days=window_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    until = (dt + timedelta(days=window_days)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Get user's public repos (up to 30, sorted by recent push)
    repos = _get(f"/users/{github_username}/repos", params={"sort": "pushed", "per_page": 30})
    if not repos:
        return []

    results: list[dict[str, Any]] = []
    for repo in repos[:15]:  # cap to avoid rate limits
        repo_name = repo["full_name"]
        commits = _get(
            f"/repos/{repo_name}/commits",
            params={"author": github_username, "since": since, "until": until, "per_page": 20},
        )
        if not commits:
            continue
        for c in commits:
            results.append({
                "type": "commit",
                "repo": repo_name,
                "sha": c["sha"][:8],
                "message": (c.get("commit", {}).get("message") or "")[:200],
                "date": (c.get("commit", {}).get("committer", {}) or {}).get("date", "")[:10],
                "url": c.get("html_url", ""),
            })

    return results


def fetch_releases(
    github_username: str,
    around_date: str,
    window_days: int = 7,
) -> list[dict[str, Any]]:
    """Return GitHub releases near around_date."""
    dt = datetime.fromisoformat(around_date).replace(tzinfo=timezone.utc)
    since_dt = dt - timedelta(days=window_days)
    until_dt = dt + timedelta(days=window_days)

    repos = _get(f"/users/{github_username}/repos", params={"sort": "pushed", "per_page": 30})
    if not repos:
        return []

    results: list[dict[str, Any]] = []
    for repo in repos[:10]:
        releases = _get(f"/repos/{repo['full_name']}/releases", params={"per_page": 10})
        if not releases:
            continue
        for r in releases:
            pub = r.get("published_at", "")[:10]
            if pub:
                pub_dt = datetime.fromisoformat(pub).replace(tzinfo=timezone.utc)
                if since_dt <= pub_dt <= until_dt:
                    results.append({
                        "type": "release",
                        "repo": repo["full_name"],
                        "tag": r.get("tag_name", ""),
                        "name": r.get("name", ""),
                        "date": pub,
                        "url": r.get("html_url", ""),
                    })

    return results


def fetch_public_events(github_username: str, max_pages: int = 3) -> list[dict[str, Any]]:
    """Fetch recent public events (push, create, release) for the user."""
    results: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        events = _get(f"/users/{github_username}/events/public", params={"per_page": 30, "page": page})
        if not events:
            break
        for e in events:
            etype = e.get("type", "")
            if etype in ("PushEvent", "CreateEvent", "ReleaseEvent"):
                results.append({
                    "type": etype,
                    "repo": (e.get("repo") or {}).get("name", ""),
                    "date": (e.get("created_at") or "")[:10],
                    "payload_summary": _summarize_payload(e.get("payload", {})),
                    "url": f"https://github.com/{(e.get('repo') or {}).get('name', '')}",
                })
    return results


def _summarize_payload(payload: dict) -> str:
    if "commits" in payload:
        msgs = [c.get("message", "")[:80] for c in payload["commits"][:3]]
        return "; ".join(msgs)
    if "ref" in payload:
        return f"created {payload.get('ref_type', '')} {payload.get('ref', '')}"
    if "release" in payload:
        r = payload["release"]
        return f"released {r.get('tag_name', '')} — {r.get('name', '')}"
    return ""
