"""
Configuration and constants for Receipts.
All tunables live here — no magic numbers scattered across the codebase.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).parent.parent
RUNS_DIR = REPO_ROOT / "runs"
SPEND_LOG = RUNS_DIR / "cost_log.jsonl"
SPEND_TOTAL_FILE = RUNS_DIR / "spend_total.txt"
PROMPTS_DIR = Path(__file__).parent / "prompts"

# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------
EXTRACTION_MODEL = "claude-haiku-4-5-20251001"
JUDGE_MODEL_DEFAULT = "claude-haiku-4-5-20251001"
JUDGE_MODEL_SONNET = "claude-sonnet-4-5"

# Approximate $/token for cost accounting (input / output)
PRICE_PER_MILLION_INPUT = {
    "claude-haiku-4-5-20251001": 0.80,
    "claude-sonnet-4-5": 3.00,
}
PRICE_PER_MILLION_OUTPUT = {
    "claude-haiku-4-5-20251001": 4.00,
    "claude-sonnet-4-5": 15.00,
}

# ---------------------------------------------------------------------------
# Spend cap
# ---------------------------------------------------------------------------
DEFAULT_SPEND_CAP_USD = 15.00  # hard wall; last $5 is headroom

# ---------------------------------------------------------------------------
# Data-collection defaults
# ---------------------------------------------------------------------------
DEFAULT_TWEET_COUNT = 200
DEFAULT_EVIDENCE_WINDOW_DAYS = 7

# ---------------------------------------------------------------------------
# Scoring weights
# ---------------------------------------------------------------------------
SCORE_START = 100
SCORE_CONTRADICTED_PENALTY = 10
SCORE_UNVERIFIABLE_PENALTY = 2
SCORE_SUPPORTED_BONUS = 3

# ---------------------------------------------------------------------------
# Card rendering
# ---------------------------------------------------------------------------
CARD_WIDTH = 1200
CARD_HEIGHT = 1500

# ---------------------------------------------------------------------------
# Keyword filter (Stage 1 cheap pass)
# ---------------------------------------------------------------------------
CLAIM_KEYWORDS = [
    "ship", "shipped", "shipping", "launched", "launch", "built", "building",
    "released", "release", "deployed", "deploy", "revenue", "profitable",
    "profit", "users", "customers", "hired", "hire", "hiring", "acquired",
    "acquisition", "10x", "growth", "funding", "raised", "series",
    "milestone", "announced", "announce", "product", "feature", "beta",
    "alpha", "mvp", "open source", "open-source", "api", "sdk",
    "partnership", "deal", "signed", "closed",
]


def get_api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        raise EnvironmentError(
            "ANTHROPIC_API_KEY environment variable is not set.\n"
            "Export it before running:  export ANTHROPIC_API_KEY=sk-ant-..."
        )
    return key
