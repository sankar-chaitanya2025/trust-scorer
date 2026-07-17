"""
Stage 2 — Evidence Gathering
Input:  list of Claim dicts + handle metadata
Output: list of Evidence dicts
  {
    "claim_id": "c1",
    "evidence_snippet": "...",
    "evidence_url": "https://...",
    "evidence_date": "YYYY-MM-DD",
    "evidence_type": "github_commit | github_release | hn_mention | reddit_mention | rss_entry",
  }
"""
from __future__ import annotations

from typing import Any

from receipts import config
from receipts.channels import github as gh_channel
from receipts.channels import hn_reddit as social_channel
from receipts.channels import rss as rss_channel


TECHNICAL_CATEGORIES = {
    "shipping_velocity",
    "technical",
    "launch",
    "open_source",
    "engineering",
    "product",
}

SOCIAL_CATEGORIES = {
    "revenue",
    "growth",
    "hiring",
    "funding",
    "partnership",
    "users",
    "customers",
    "acquisition",
}


def gather_evidence(
    claims: list[dict[str, Any]],
    handle: str,
    github_username: str | None = None,
    window_days: int = config.DEFAULT_EVIDENCE_WINDOW_DAYS,
) -> list[dict[str, Any]]:
    """
    For each claim, gather relevant evidence from public sources.
    Returns flat list of evidence dicts.
    """
    handle_clean = handle.lstrip("@")
    all_evidence: list[dict[str, Any]] = []

    # Resolve GitHub username once
    gh_user = github_username
    if gh_user is None:
        print(f"[stage2] Trying to resolve GitHub username for @{handle_clean}...")
        gh_user = gh_channel.resolve_github_username(handle_clean)
        if gh_user:
            print(f"[stage2] GitHub user resolved: {gh_user}")
        else:
            print(f"[stage2] No GitHub account found for @{handle_clean}")

    for claim in claims:
        cid = claim["claim_id"]
        category = claim.get("category", "general")
        date = claim.get("date") or ""

        claim_evidence: list[dict[str, Any]] = []

        # --- GitHub evidence for technical / shipping claims ---
        if gh_user and (category in TECHNICAL_CATEGORIES or category == "general"):
            if date:
                commits = gh_channel.fetch_commit_activity(gh_user, date, window_days)
                for c in commits[:5]:
                    claim_evidence.append({
                        "claim_id": cid,
                        "evidence_snippet": f"Commit in {c['repo']}: {c['message'][:150]}",
                        "evidence_url": c["url"],
                        "evidence_date": c["date"],
                        "evidence_type": "github_commit",
                    })

                releases = gh_channel.fetch_releases(gh_user, date, window_days)
                for r in releases[:3]:
                    claim_evidence.append({
                        "claim_id": cid,
                        "evidence_snippet": f"Release {r['tag']} in {r['repo']}: {r['name']}",
                        "evidence_url": r["url"],
                        "evidence_date": r["date"],
                        "evidence_type": "github_release",
                    })

        # --- HN / Reddit mentions for social / growth / revenue claims ---
        search_query = f"{handle_clean} {_claim_to_search_query(claim['claim'])}"
        mentions = social_channel.search_mentions(search_query, date, window_days)
        for m in mentions[:4]:
            snippet = m.get("title", "")[:200]
            if not snippet:
                continue
            claim_evidence.append({
                "claim_id": cid,
                "evidence_snippet": snippet,
                "evidence_url": m.get("hn_url") or m.get("reddit_url") or m.get("url", ""),
                "evidence_date": m.get("date", ""),
                "evidence_type": f"{m['source']}_mention",
            })

        all_evidence.extend(claim_evidence)
        print(f"[stage2] claim {cid}: {len(claim_evidence)} evidence items")

    print(f"[stage2] Total evidence items: {len(all_evidence)}")
    return all_evidence


def _claim_to_search_query(claim_text: str) -> str:
    """Extract key terms from a claim for search."""
    # Take first 8 words, strip punctuation
    import re
    words = re.sub(r"[^\w\s]", " ", claim_text).split()[:8]
    return " ".join(words)
