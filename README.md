# Receipts

> Give it a public handle. It pulls their public claims and their public track record, cross-references them, and outputs one shareable **"Claims vs Reality" scorecard image**.

```bash
pip install -e .
playwright install chromium
export ANTHROPIC_API_KEY=sk-ant-...
receipts run @sama
```

That's it. One command → one PNG scorecard.

---

## What it does

1. **Fetches** the last 200 tweets from any public account
2. **Extracts** checkable, falsifiable claims (shipping, revenue, hiring, launches)
3. **Gathers evidence** from GitHub activity, Hacker News, Reddit, and RSS changelogs
4. **Judges** each claim against the evidence (LLM judge, citation-required)
5. **Scores** and **renders** a shareable courtroom-exhibit-style PNG

---

## Install

Requires Python 3.10+ and an [Anthropic API key](https://console.anthropic.com/).

```bash
git clone https://github.com/sankar-chaitanya2025/trust-scorer.git
cd trust-scorer
pip install -e .
playwright install chromium
export ANTHROPIC_API_KEY=sk-ant-...
```

---

## Usage

```bash
# Basic run
receipts run @handle

# Tune extraction window
receipts run @handle --tweets 100 --window-days 5

# Print claims + verdicts as JSON, skip rendering
receipts run @handle --dry-run

# Skip LLM calls entirely (for testing without burning API credits)
receipts run @handle --no-llm-judge

# Use Sonnet for higher-stakes judging
receipts run @handle --judge-model sonnet

# Override GitHub username
receipts run @handle --github-user someuser

# Check cumulative spend
receipts cost

# Reset spend counter
receipts reset-spend
```

Output is written to `runs/<handle>-<timestamp>/`:
- `card.png` — the shareable scorecard image
- `scorecard.json` — full structured results
- `claims.json`, `evidence.json`, `verdicts.json` — intermediate stage data

---

## Scoring formula

```
score = 100
  - (10 × contradicted_claims)
  - (2  × unverifiable_claims)
  + (3  × supported_claims)
clamp(0, 100)
```

Score is shown with full counts — "Score: 41 — 2 supported / 5 contradicted / 3 unverifiable." Transparency is what keeps this "receipts" instead of "libel."

---

## Data sources (public only — no login)

| Source | Used for |
|---|---|
| Twitter/X (Nitter RSS) | Claim extraction |
| GitHub REST API | Commit history, releases |
| Hacker News (Algolia) | Community mentions |
| Reddit public search | Community mentions |
| RSS / changelogs | Product shipping claims |

---

## Guardrails

- **Public figures + public professional claims only** — the tool warns on handles with no public-facing claims.
- **No login-gated data** — if a claim can only be checked via private data, it's marked `unverifiable`.
- **Biased toward `unverifiable` over `contradicted`** — false positives are the biggest risk to credibility and legal exposure.
- **Every verdict cites a public, independently checkable source** on the card.
- **No auto-posting** — a human decides what gets shared, always.
- **Hard spend cap** — stops all LLM calls when cumulative spend hits the configured cap (default $15).

---

## Cost

| Mode | Cost per run |
|---|---|
| All-Haiku (default) | ~$0.02 |
| Haiku extract + Sonnet judge | ~$0.03 |

Budget: $20 in Anthropic credits ≈ 700–1,000 runs.

---

## Project structure

```
receipts/
├── receipts/
│   ├── cli.py                 # entrypoint: receipts run <handle>
│   ├── config.py              # all tunables in one place
│   ├── cost_tracker.py        # token accounting + spend cap
│   ├── channels/              # data source wrappers
│   │   ├── twitter.py
│   │   ├── github.py
│   │   ├── hn_reddit.py
│   │   └── rss.py
│   ├── pipeline/
│   │   ├── extract_claims.py  # Stage 1: keyword filter + LLM structuring
│   │   ├── gather_evidence.py # Stage 2: per-claim evidence gathering
│   │   ├── match.py           # Stage 3: LLM judge
│   │   └── score.py           # Stage 4: transparent scoring formula
│   ├── prompts/
│   │   ├── claim_extraction.md
│   │   └── claim_judge.md
│   └── render/
│       ├── template.html      # courtroom-exhibit card
│       └── card.py            # Stage 5: Playwright → PNG
├── runs/                      # gitignored: intermediate JSON + output PNGs
└── pyproject.toml
```

---

## License

MIT — run it on yourself, run it on public figures, share the receipts.
