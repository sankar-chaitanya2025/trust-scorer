"""
Stage 3-alt — Roast Pattern Detection

Input:  claims.json + evidence.json (same Stage 1/2 outputs forensic mode produces)
Output: roast_patterns.json

One LLM call (Haiku by default) to find genuinely funny, factually-grounded
patterns in the data: streaks/slumps, buzzwords, contradictions, etc.

Fast-path: < 3 checkable claims → skip LLM, return insufficient_data flag.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from receipts import config
from receipts.cost_tracker import CostTracker

PATTERN_TYPES = {"streak_gap", "buzzword", "contradiction", "prediction_fail", "irony"}
MIN_CLAIMS_FOR_ROAST = 3


def find_patterns(
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    tracker: CostTracker,
    model: str | None = None,
) -> dict[str, Any]:
    """
    Find comedy-material patterns in claims + evidence.

    Returns:
    {
        "insufficient_data": bool,
        "patterns": [...]
    }
    """
    model = model or config.EXTRACTION_MODEL

    # Fast-path: not enough data to roast meaningfully
    if len(claims) < MIN_CLAIMS_FOR_ROAST:
        return {
            "insufficient_data": True,
            "reason": f"Only {len(claims)} checkable claim(s) found (minimum {MIN_CLAIMS_FOR_ROAST} needed for a roast). Try --tweets 500 to pull more data.",
            "patterns": [],
        }

    # Build the user message: dump all claims + evidence as structured context
    claim_block = json.dumps(claims, indent=2)
    evidence_block = json.dumps(evidence[:60], indent=2)  # cap to avoid token blowout

    user_msg = (
        "Here are the claims extracted from this person's public tweets:\n\n"
        f"```json\n{claim_block}\n```\n\n"
        "And here is the evidence gathered for those claims:\n\n"
        f"```json\n{evidence_block}\n```\n\n"
        "Find the genuinely funny, factually-grounded patterns as instructed. "
        "Return ONLY the JSON object with a 'patterns' array."
    )

    system_prompt = (config.PROMPTS_DIR / "roast_patterns.md").read_text()

    import anthropic
    client = anthropic.Anthropic(api_key=config.get_api_key())

    # Check spend cap before calling
    tracker.check_cap()

    resp = client.messages.create(
        model=model,
        max_tokens=2000,
        messages=[{"role": "user", "content": user_msg}],
        system=system_prompt,
    )

    tracker.record(
        model=model,
        stage="roast_patterns",
        input_tokens=resp.usage.input_tokens,
        output_tokens=resp.usage.output_tokens,
    )

    raw = resp.content[0].text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    try:
        parsed = json.loads(raw)
        patterns = parsed.get("patterns", [])
        if not isinstance(patterns, list):
            patterns = []
    except json.JSONDecodeError as exc:
        print(f"[roast_patterns] JSON parse error: {exc}\nRaw: {raw[:300]}")
        patterns = []

    # Validate + sanitise pattern types
    valid_patterns = []
    for i, p in enumerate(patterns):
        p.setdefault("pattern_id", f"p{i + 1}")
        p.setdefault("type", "irony")
        if p["type"] not in PATTERN_TYPES:
            p["type"] = "irony"
        p.setdefault("summary", "")
        p.setdefault("source_claim_ids", [])
        p.setdefault("source_evidence", [])
        p.setdefault("date_range", "")
        valid_patterns.append(p)

    print(f"[roast_patterns] Found {len(valid_patterns)} patterns")
    return {"insufficient_data": False, "patterns": valid_patterns}
