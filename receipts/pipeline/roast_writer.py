"""
Stage 4-alt — Roast Writer

Input:  roast_patterns.json + intensity level
Output: roast_lines.json

One LLM call (Haiku by default, swappable via same --judge-model pattern)
turns each pattern into a punchy, fact-grounded roast line.
"""
from __future__ import annotations

import json
import re
from typing import Any

from receipts import config
from receipts.cost_tracker import CostTracker

VALID_INTENSITIES = {"mild", "savage", "nuclear"}
VALID_CARD_TYPES = {"commit_shame", "tweet_hypocrisy", "prediction_fail", "buzzword_bingo", "overall"}


def write_roast(
    patterns_result: dict[str, Any],
    handle: str,
    tracker: CostTracker,
    intensity: str = "savage",
    model: str | None = None,
) -> dict[str, Any]:
    """
    Turn patterns into roast lines.

    Returns the full roast_lines dict:
    {
        "cover_stat": str,
        "lines": [...],
        "overall_line": str,
        "vibe_rating": str,
    }
    """
    model = model or config.EXTRACTION_MODEL

    if intensity not in VALID_INTENSITIES:
        intensity = "savage"

    patterns = patterns_result.get("patterns", [])

    if not patterns:
        # Nothing to roast — return a friendly empty result
        return {
            "cover_stat": "Nothing to roast yet.",
            "lines": [],
            "overall_line": "Keep posting. We'll be back.",
            "vibe_rating": "suspiciously quiet",
            "insufficient_data": True,
        }

    patterns_json = json.dumps(patterns, indent=2)

    user_msg = (
        f"Handle: @{handle.lstrip('@')}\n"
        f"Intensity: {intensity}\n\n"
        "Here are the patterns to roast:\n\n"
        f"```json\n{patterns_json}\n```\n\n"
        "Write one roast line per pattern, a punchy cover_stat, "
        "an overall closing line, and a vibe_rating. "
        "Return ONLY the JSON object matching the schema."
    )

    system_prompt = (config.PROMPTS_DIR / "roast_writer.md").read_text()

    import anthropic
    client = anthropic.Anthropic(api_key=config.get_api_key())

    tracker.check_cap()

    resp = client.messages.create(
        model=model,
        max_tokens=2000,
        messages=[{"role": "user", "content": user_msg}],
        system=system_prompt,
    )

    tracker.record(
        model=model,
        stage="roast_writer",
        input_tokens=resp.usage.input_tokens,
        output_tokens=resp.usage.output_tokens,
    )

    raw = resp.content[0].text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    try:
        result = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"[roast_writer] JSON parse error: {exc}\nRaw: {raw[:300]}")
        result = {
            "cover_stat": "The data was there. The jokes refused to load.",
            "lines": [],
            "overall_line": "Even the roast bot needs more data.",
            "vibe_rating": "parse error vibes",
        }

    # Normalise lines
    lines = result.get("lines", [])
    for line in lines:
        line.setdefault("pattern_id", "")
        line.setdefault("card_type", "overall")
        if line["card_type"] not in VALID_CARD_TYPES:
            line["card_type"] = "overall"
        line.setdefault("line", "")
        line.setdefault("evidence_url", "")

    result["lines"] = lines
    result.setdefault("cover_stat", "")
    result.setdefault("overall_line", "")
    result.setdefault("vibe_rating", "")
    result["intensity"] = intensity
    result["handle"] = handle.lstrip("@")

    print(f"[roast_writer] Generated {len(lines)} roast lines (intensity={intensity})")
    return result
