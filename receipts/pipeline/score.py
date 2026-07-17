"""
Stage 4 — Scoring
Simple, transparent, non-black-box formula (spec §4):

  score = 100
    - (10 × contradicted_claims)
    - (2  × unverifiable_claims)
    + (3  × supported_claims)
  clamp(0, 100)
"""
from __future__ import annotations

from typing import Any

from receipts.config import (
    SCORE_START,
    SCORE_CONTRADICTED_PENALTY,
    SCORE_UNVERIFIABLE_PENALTY,
    SCORE_SUPPORTED_BONUS,
)


def compute_score(
    claims: list[dict[str, Any]],
    verdicts: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Merge claims + verdicts and compute the scorecard.

    Returns:
    {
        "score": int,
        "supported": int,
        "contradicted": int,
        "unverifiable": int,
        "formula": str,
        "items": [
            {
                "claim_id": "c1",
                "claim": "...",
                "category": "...",
                "date": "...",
                "source_url": "...",
                "verdict": "...",
                "reasoning": "...",
                "evidence_url": "...",
                "evidence_snippet": "...",
            }
        ]
    }
    """
    verdict_map = {v["claim_id"]: v for v in verdicts}
    claim_map = {c["claim_id"]: c for c in claims}

    counts = {"supported": 0, "contradicted": 0, "unverifiable": 0}
    items: list[dict[str, Any]] = []

    for cid, claim in claim_map.items():
        v = verdict_map.get(cid, {})
        verdict = v.get("verdict", "unverifiable")
        counts[verdict] = counts.get(verdict, 0) + 1

        items.append({
            "claim_id": cid,
            "claim": claim.get("claim", ""),
            "category": claim.get("category", ""),
            "date": claim.get("date", ""),
            "source_url": claim.get("source_url", ""),
            "verdict": verdict,
            "reasoning": v.get("reasoning", ""),
            "evidence_url": v.get("evidence_url", ""),
            "evidence_snippet": v.get("evidence_snippet", ""),
        })

    raw_score = (
        SCORE_START
        - (SCORE_CONTRADICTED_PENALTY * counts["contradicted"])
        - (SCORE_UNVERIFIABLE_PENALTY * counts["unverifiable"])
        + (SCORE_SUPPORTED_BONUS * counts["supported"])
    )
    final_score = max(0, min(100, raw_score))

    formula_str = (
        f"100 - (10 × {counts['contradicted']} contradicted) "
        f"- (2 × {counts['unverifiable']} unverifiable) "
        f"+ (3 × {counts['supported']} supported) "
        f"= {raw_score} → clamped to {final_score}"
    )

    return {
        "score": final_score,
        "supported": counts["supported"],
        "contradicted": counts["contradicted"],
        "unverifiable": counts["unverifiable"],
        "total_claims": len(items),
        "formula": formula_str,
        "items": items,
    }


def score_label(score: int) -> tuple[str, str]:
    """Return a human label and color hint for the score."""
    if score >= 80:
        return "HIGH CREDIBILITY", "#22c55e"
    elif score >= 60:
        return "MIXED RECORD", "#eab308"
    elif score >= 40:
        return "QUESTIONABLE", "#f97316"
    else:
        return "LOW CREDIBILITY", "#ef4444"
