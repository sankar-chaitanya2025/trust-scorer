"""
Cost tracking module.
- Records per-call token usage to runs/cost_log.jsonl
- Tracks cumulative spend in runs/spend_total.txt
- Raises SpendCapExceeded before any LLM call that would breach the cap
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from receipts import config


class SpendCapExceeded(Exception):
    pass


class CostTracker:
    def __init__(self, run_dir: Path, spend_cap_usd: float = config.DEFAULT_SPEND_CAP_USD):
        self.run_dir = run_dir
        self.spend_cap_usd = spend_cap_usd
        self._run_cost = 0.0
        self._run_records: list[dict[str, Any]] = []

        # Ensure directories exist
        config.RUNS_DIR.mkdir(parents=True, exist_ok=True)

    def _compute_cost(self, model: str, input_tokens: int, output_tokens: int) -> float:
        price_in = config.PRICE_PER_MILLION_INPUT.get(model, 1.0) / 1_000_000
        price_out = config.PRICE_PER_MILLION_OUTPUT.get(model, 5.0) / 1_000_000
        return (input_tokens * price_in) + (output_tokens * price_out)

    def _cumulative_spend(self) -> float:
        if not config.SPEND_TOTAL_FILE.exists():
            return 0.0
        try:
            return float(config.SPEND_TOTAL_FILE.read_text().strip())
        except (ValueError, OSError):
            return 0.0

    def check_cap(self, estimated_cost: float = 0.0) -> None:
        """Raise SpendCapExceeded if cumulative spend would breach the cap."""
        current = self._cumulative_spend()
        if current + estimated_cost >= self.spend_cap_usd:
            raise SpendCapExceeded(
                f"Spend cap of ${self.spend_cap_usd:.2f} reached. "
                f"Current cumulative spend: ${current:.4f}. "
                f"Edit RECEIPTS_SPEND_CAP env var or delete runs/spend_total.txt to reset."
            )

    def record(self, model: str, stage: str, input_tokens: int, output_tokens: int) -> None:
        """Record a completed LLM call and update running totals."""
        cost = self._compute_cost(model, input_tokens, output_tokens)
        self._run_cost += cost
        self._update_cumulative(cost)

        record = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "model": model,
            "stage": stage,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": round(cost, 6),
            "cumulative_usd": round(self._cumulative_spend(), 6),
        }
        self._run_records.append(record)

        # Append to global log
        with config.SPEND_LOG.open("a") as f:
            f.write(json.dumps(record) + "\n")

    def _update_cumulative(self, delta: float) -> None:
        current = self._cumulative_spend()
        config.SPEND_TOTAL_FILE.write_text(f"{current + delta:.6f}")

    def print_summary(self) -> None:
        """Print cost summary to stdout at end of run."""
        total_in = sum(r["input_tokens"] for r in self._run_records)
        total_out = sum(r["output_tokens"] for r in self._run_records)
        print(
            f"\n💰 Cost summary — "
            f"in: {total_in:,} tokens | out: {total_out:,} tokens | "
            f"run: ${self._run_cost:.4f} | "
            f"cumulative: ${self._cumulative_spend():.4f} / ${self.spend_cap_usd:.2f} cap"
        )

    @property
    def run_cost(self) -> float:
        return self._run_cost
