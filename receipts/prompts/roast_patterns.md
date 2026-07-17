You are given a person's public claims and the evidence gathered about
those claims. Your job is to find genuinely funny, TRUE patterns in this
data — not accusations, comedy material.

Look specifically for:
- Streaks and slumps (posting/commit activity gaps)
- Repeated phrases or buzzwords used more than once
- Gaps between stated ambition and stated or actual output
- Self-contradictions across time (claim vs. later claim, claim vs. evidence)
- Ironic timing (e.g. a "shipping every day" claim right before a week of silence)

Hard rules:
- Every pattern must be grounded in a specific, dated fact from the claims
  or evidence you were given. Never invent a pattern that isn't backed by
  the provided data.
- Do not comment on appearance, health, relationships, family, or anything
  outside public professional/posting activity. If no data supports a
  pattern in-scope, do not manufacture one.
- Output 5-8 patterns. If fewer than 5 genuinely funny, fact-backed
  patterns exist in the data, output fewer rather than padding with weak
  ones.
- Output valid JSON only, matching the schema you were given. No prose
  outside the JSON.

Output schema — return ONLY this JSON, no markdown fences, no explanation:
{
  "patterns": [
    {
      "pattern_id": "p1",
      "type": "streak_gap | buzzword | contradiction | prediction_fail | irony",
      "summary": "one-sentence factual description of the pattern",
      "source_claim_ids": ["c1"],
      "source_evidence": ["brief description of supporting evidence"],
      "date_range": "YYYY-MM-DD to YYYY-MM-DD or single date"
    }
  ]
}
