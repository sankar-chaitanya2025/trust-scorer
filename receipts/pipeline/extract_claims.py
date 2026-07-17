"""
Stage 1 — Claim Extraction
Input:  list of raw tweet dicts
Output: list of structured Claim dicts

Two-pass design:
1. Cheap keyword pass — filter tweets with claim-shaped language (~80% cost reduction)
2. LLM structuring pass — extract structured, checkable claims
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from receipts import config
from receipts.cost_tracker import CostTracker


def _keyword_filter(tweets: list[dict]) -> list[dict]:
    """Keep only tweets that contain at least one claim-shaped keyword."""
    keywords = config.CLAIM_KEYWORDS
    pattern = re.compile("|".join(re.escape(k) for k in keywords), re.IGNORECASE)
    return [t for t in tweets if pattern.search(t.get("text", ""))]


def extract_claims(
    tweets: list[dict[str, Any]],
    tracker: CostTracker,
    model: str | None = None,
) -> list[dict[str, Any]]:
    """
    Run Stage 1 and return list of claim dicts:
    {
        "claim_id": "c1",
        "claim": "...",
        "category": "shipping_velocity",
        "date": "2026-06-14",
        "source_url": "https://x.com/...",
        "confidence": "explicit"
    }
    """
    model = model or config.EXTRACTION_MODEL

    # --- Pass 1: keyword filter ---
    filtered = _keyword_filter(tweets)
    print(f"[stage1] {len(tweets)} tweets → {len(filtered)} after keyword filter")

    if not filtered:
        return []

    # --- Pass 2: LLM structuring ---
    prompt_path = config.PROMPTS_DIR / "claim_extraction.md"
    system_prompt = prompt_path.read_text()

    # Build user message: feed tweets in batches of 30
    claims: list[dict[str, Any]] = []
    batch_size = 30

    import anthropic
    client = anthropic.Anthropic(api_key=config.get_api_key())

    for i in range(0, len(filtered), batch_size):
        batch = filtered[i : i + batch_size]
        tweet_block = "\n\n".join(
            f"[{t['date']}] {t['text']}\nURL: {t['url']}" for t in batch
        )

        user_msg = (
            "Extract checkable claims from the following tweets. "
            "Return ONLY a JSON array of claim objects. "
            "If no checkable claims exist, return [].\n\n"
            f"{tweet_block}"
        )

        resp = client.messages.create(
            model=model,
            max_tokens=2000,
            messages=[{"role": "user", "content": user_msg}],
            system=system_prompt,
        )

        tracker.record(
            model=model,
            stage="extract_claims",
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
        )

        raw = resp.content[0].text.strip()
        # Strip markdown code fences if present
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

        try:
            batch_claims = json.loads(raw)
            if isinstance(batch_claims, list):
                claims.extend(batch_claims)
        except json.JSONDecodeError as exc:
            print(f"[stage1] JSON parse error in batch {i // batch_size}: {exc}")
            print(f"[stage1] Raw response: {raw[:300]}")

    # Assign stable IDs
    for idx, c in enumerate(claims):
        c["claim_id"] = f"c{idx + 1}"
        # Fill missing fields with safe defaults
        c.setdefault("confidence", "implied")
        c.setdefault("category", "general")

    print(f"[stage1] Extracted {len(claims)} checkable claims")
    return claims


def keyword_only_extract(tweets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    No-LLM fallback: keyword-filter only, wraps matching tweets as 'unstructured' claims.
    Used when --no-llm-judge flag is set, mainly for testing.
    """
    filtered = _keyword_filter(tweets)
    claims = []
    for idx, t in enumerate(filtered):
        claims.append({
            "claim_id": f"c{idx + 1}",
            "claim": t["text"][:300],
            "category": "general",
            "date": t.get("date", ""),
            "source_url": t.get("url", ""),
            "confidence": "implied",
        })
    return claims
