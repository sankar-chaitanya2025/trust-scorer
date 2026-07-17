"""
Stage 3 — Claim ↔ Evidence Matching (LLM judge)
Input:  claims + evidence
Output: list of verdict dicts:
  {
    "claim_id": "c1",
    "verdict": "supported | contradicted | unverifiable",
    "reasoning": "...",
    "evidence_url": "https://...",
    "evidence_snippet": "...",
  }

Judge prompt principles (from spec):
- Require a specific, dated evidence citation
- Default to 'unverifiable' when evidence is thin
- Never invent evidence — if none was gathered, return 'unverifiable', full stop
- 'contradicted' only when evidence DIRECTLY conflicts, not merely absent
"""
from __future__ import annotations

import json
import re
from typing import Any

from receipts import config
from receipts.cost_tracker import CostTracker

VALID_VERDICTS = {"supported", "contradicted", "unverifiable"}


def _get_claim_evidence(
    claim: dict,
    evidence: list[dict],
) -> list[dict]:
    """Filter evidence items that belong to this claim."""
    return [e for e in evidence if e.get("claim_id") == claim["claim_id"]]


def judge_claims(
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    tracker: CostTracker,
    model: str | None = None,
) -> list[dict[str, Any]]:
    """
    Run the LLM judge for each claim and return verdicts.
    If no evidence is available for a claim, auto-return 'unverifiable' without
    an LLM call (saves tokens and avoids hallucination).
    """
    model = model or config.JUDGE_MODEL_DEFAULT

    prompt_path = config.PROMPTS_DIR / "claim_judge.md"
    system_prompt = prompt_path.read_text()

    import anthropic
    client = anthropic.Anthropic(api_key=config.get_api_key())

    verdicts: list[dict[str, Any]] = []

    for claim in claims:
        cid = claim["claim_id"]
        claim_evidence = _get_claim_evidence(claim, evidence)

        # Fast path: no evidence → unverifiable, no LLM call
        if not claim_evidence:
            verdicts.append({
                "claim_id": cid,
                "verdict": "unverifiable",
                "reasoning": "No public evidence found for this claim.",
                "evidence_url": "",
                "evidence_snippet": "",
            })
            print(f"[stage3] {cid}: unverifiable (no evidence, skipped LLM call)")
            continue

        # Build evidence block
        evidence_block = "\n\n".join(
            f"[{e['evidence_type']}] [{e['evidence_date']}] {e['evidence_snippet']}\nURL: {e['evidence_url']}"
            for e in claim_evidence
        )

        user_msg = (
            f"CLAIM (made on {claim.get('date', 'unknown date')}):\n"
            f"\"{claim['claim']}\"\n\n"
            f"EVIDENCE:\n{evidence_block}\n\n"
            "Respond with a single JSON object containing: "
            "verdict (supported|contradicted|unverifiable), reasoning (1-2 sentences), "
            "evidence_url (URL of the key evidence item), "
            "evidence_snippet (the key evidence phrase)."
        )

        try:
            resp = client.messages.create(
                model=model,
                max_tokens=500,
                messages=[{"role": "user", "content": user_msg}],
                system=system_prompt,
            )

            tracker.record(
                model=model,
                stage="judge_claims",
                input_tokens=resp.usage.input_tokens,
                output_tokens=resp.usage.output_tokens,
            )

            raw = resp.content[0].text.strip()
            raw = re.sub(r"^```(?:json)?\s*", "", raw)
            raw = re.sub(r"\s*```$", "", raw)

            parsed = json.loads(raw)

            # Validate verdict field
            verdict = parsed.get("verdict", "unverifiable").lower()
            if verdict not in VALID_VERDICTS:
                verdict = "unverifiable"

            verdicts.append({
                "claim_id": cid,
                "verdict": verdict,
                "reasoning": parsed.get("reasoning", "")[:400],
                "evidence_url": parsed.get("evidence_url", ""),
                "evidence_snippet": parsed.get("evidence_snippet", "")[:200],
            })
            print(f"[stage3] {cid}: {verdict}")

        except json.JSONDecodeError as exc:
            print(f"[stage3] JSON parse error for {cid}: {exc}")
            verdicts.append({
                "claim_id": cid,
                "verdict": "unverifiable",
                "reasoning": "Judge returned unparseable response.",
                "evidence_url": "",
                "evidence_snippet": "",
            })
        except Exception as exc:
            print(f"[stage3] LLM error for {cid}: {exc}")
            verdicts.append({
                "claim_id": cid,
                "verdict": "unverifiable",
                "reasoning": f"LLM error: {str(exc)[:100]}",
                "evidence_url": "",
                "evidence_snippet": "",
            })

    return verdicts


def no_llm_judge(
    claims: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Keyword-only judge: no LLM. Used with --no-llm-judge flag for testing.
    Every claim with evidence → 'unverifiable' (conservative), without → 'unverifiable'.
    """
    verdicts = []
    for claim in claims:
        cid = claim["claim_id"]
        claim_evidence = _get_claim_evidence(claim, evidence)
        verdicts.append({
            "claim_id": cid,
            "verdict": "unverifiable",
            "reasoning": "LLM judge disabled — keyword-only mode.",
            "evidence_url": claim_evidence[0]["evidence_url"] if claim_evidence else "",
            "evidence_snippet": claim_evidence[0]["evidence_snippet"] if claim_evidence else "",
        })
    return verdicts
