"""
receipts CLI — main entrypoint

Usage:
  receipts run @handle
  receipts run @handle --tweets 100 --window-days 5
  receipts run @handle --dry-run
  receipts run @handle --no-llm-judge
  receipts run @handle --judge-model sonnet
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import click
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.panel import Panel
from rich.text import Text

from receipts import config
from receipts.cost_tracker import CostTracker, SpendCapExceeded

console = Console()


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _make_run_dir(handle: str) -> Path:
    ts = time.strftime("%Y%m%d-%H%M%S", time.localtime())
    run_dir = config.RUNS_DIR / f"{handle.lstrip('@')}-{ts}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def _save_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))


def _open_file(path: Path) -> None:
    """Open a file with the system default viewer."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        elif sys.platform.startswith("linux"):
            subprocess.Popen(["xdg-open", str(path)])
        else:
            os.startfile(str(path))  # type: ignore[attr-defined]
    except Exception:
        pass  # Non-fatal if file viewer isn't available


def _print_dry_run(handle: str, claims: list, verdicts: list, scorecard: dict) -> None:
    """Print full JSON output for --dry-run mode."""
    output = {
        "handle": handle,
        "score": scorecard["score"],
        "breakdown": {
            "supported": scorecard["supported"],
            "contradicted": scorecard["contradicted"],
            "unverifiable": scorecard["unverifiable"],
        },
        "claims": claims,
        "verdicts": verdicts,
        "items": scorecard.get("items", []),
    }
    console.print_json(json.dumps(output, indent=2))


# ──────────────────────────────────────────────────────────────────────────────
# CLI Group
# ──────────────────────────────────────────────────────────────────────────────

@click.group()
@click.version_option(version="0.1.0", prog_name="receipts")
def cli():
    """
    Receipts — Claims vs Reality scorecard generator.

    Give it a public handle. It pulls their public claims and their public
    track record, cross-references them, and outputs one shareable
    'Claims vs Reality' scorecard image.
    """


# ──────────────────────────────────────────────────────────────────────────────
# `receipts run` command
# ──────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("handle")
@click.option(
    "--tweets", "-t",
    default=config.DEFAULT_TWEET_COUNT,
    show_default=True,
    help="Number of recent tweets to fetch.",
)
@click.option(
    "--window-days", "-w",
    default=config.DEFAULT_EVIDENCE_WINDOW_DAYS,
    show_default=True,
    help="Evidence window in days around each claim date.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Print claims + verdicts as JSON, skip card rendering.",
)
@click.option(
    "--no-llm-judge",
    is_flag=True,
    default=False,
    help="Skip LLM calls entirely (keyword filter + evidence gathering only). For testing.",
)
@click.option(
    "--judge-model",
    type=click.Choice(["haiku", "sonnet"]),
    default="haiku",
    show_default=True,
    help="LLM model for Stage 3 judging. Use 'sonnet' for higher-stakes runs.",
)
@click.option(
    "--github-user",
    default=None,
    help="Override GitHub username (skip auto-resolution).",
)
@click.option(
    "--spend-cap",
    default=None,
    type=float,
    help=f"Override spend cap in USD (default: ${config.DEFAULT_SPEND_CAP_USD:.2f}).",
)
@click.option(
    "--no-open",
    is_flag=True,
    default=False,
    help="Don't auto-open the card PNG when done.",
)
def run(
    handle: str,
    tweets: int,
    window_days: int,
    dry_run: bool,
    no_llm_judge: bool,
    judge_model: str,
    github_user: str | None,
    spend_cap: float | None,
    no_open: bool,
):
    """
    Run the full Receipts pipeline for HANDLE (e.g. @sama or sama).

    Produces a PNG scorecard in runs/<handle>-<timestamp>/card.png
    """
    handle = handle.lstrip("@")
    cap = spend_cap or float(os.environ.get("RECEIPTS_SPEND_CAP", config.DEFAULT_SPEND_CAP_USD))

    # Validate API key early (unless --no-llm-judge)
    if not no_llm_judge:
        try:
            config.get_api_key()
        except EnvironmentError as exc:
            console.print(f"[red]✗ {exc}[/red]")
            sys.exit(1)

    # Judge model selection
    judge_model_id = (
        config.JUDGE_MODEL_SONNET if judge_model == "sonnet" else config.JUDGE_MODEL_DEFAULT
    )

    console.print(Panel.fit(
        f"[bold yellow]▸ Receipts[/bold yellow] — analyzing [bold]@{handle}[/bold]\n"
        f"  tweets: {tweets} | window: {window_days}d | judge: {judge_model_id}\n"
        f"  spend cap: ${cap:.2f}",
        border_style="yellow",
    ))

    run_dir = _make_run_dir(handle)
    tracker = CostTracker(run_dir=run_dir, spend_cap_usd=cap)

    try:
        tracker.check_cap()
    except SpendCapExceeded as exc:
        console.print(f"[red]✗ {exc}[/red]")
        sys.exit(1)

    # ──────────────────────────
    # Stage 1: Claim Extraction
    # ──────────────────────────
    with console.status(f"[bold]Stage 1[/bold] — Fetching tweets for @{handle}..."):
        from receipts.channels.twitter import fetch_tweets
        raw_tweets = fetch_tweets(handle, count=tweets)
        _save_json(run_dir / "tweets.json", raw_tweets)
        console.print(f"  [green]✓[/green] Fetched {len(raw_tweets)} tweets")

    if not raw_tweets:
        console.print("[yellow]⚠  No tweets fetched. The account may be private or the handle doesn't exist.[/yellow]")
        console.print("[yellow]   Continuing with empty claims (will produce unverifiable scorecard).[/yellow]")

    with console.status(f"[bold]Stage 1[/bold] — Extracting claims..."):
        if no_llm_judge:
            from receipts.pipeline.extract_claims import keyword_only_extract
            claims = keyword_only_extract(raw_tweets)
        else:
            from receipts.pipeline.extract_claims import extract_claims
            try:
                tracker.check_cap()
                claims = extract_claims(raw_tweets, tracker)
            except SpendCapExceeded as exc:
                console.print(f"[red]✗ {exc}[/red]")
                sys.exit(1)

        _save_json(run_dir / "claims.json", claims)
        console.print(f"  [green]✓[/green] Extracted {len(claims)} checkable claims")

    # ──────────────────────────
    # Stage 2: Evidence Gathering
    # ──────────────────────────
    with console.status("[bold]Stage 2[/bold] — Gathering evidence..."):
        from receipts.pipeline.gather_evidence import gather_evidence
        evidence = gather_evidence(
            claims=claims,
            handle=handle,
            github_username=github_user,
            window_days=window_days,
        )
        _save_json(run_dir / "evidence.json", evidence)
        console.print(f"  [green]✓[/green] Gathered {len(evidence)} evidence items")

    # ──────────────────────────
    # Stage 3: Judging
    # ──────────────────────────
    with console.status("[bold]Stage 3[/bold] — Running LLM judge..."):
        if no_llm_judge:
            from receipts.pipeline.match import no_llm_judge as keyword_judge
            verdicts = keyword_judge(claims, evidence)
        else:
            from receipts.pipeline.match import judge_claims
            try:
                tracker.check_cap()
                verdicts = judge_claims(claims, evidence, tracker, model=judge_model_id)
            except SpendCapExceeded as exc:
                console.print(f"[red]✗ {exc}[/red]")
                sys.exit(1)

        _save_json(run_dir / "verdicts.json", verdicts)
        console.print(f"  [green]✓[/green] Judged {len(verdicts)} claims")

    # ──────────────────────────
    # Stage 4: Scoring
    # ──────────────────────────
    from receipts.pipeline.score import compute_score, score_label
    scorecard = compute_score(claims, verdicts)
    _save_json(run_dir / "scorecard.json", scorecard)

    label, color_hint = score_label(scorecard["score"])
    console.print(
        f"\n  [bold]Score: {scorecard['score']}/100[/bold] — {label}\n"
        f"  {scorecard['supported']} supported / "
        f"{scorecard['contradicted']} contradicted / "
        f"{scorecard['unverifiable']} unverifiable"
    )

    # ──────────────────────────
    # Dry run: print JSON & exit
    # ──────────────────────────
    if dry_run:
        console.print("\n[yellow]-- DRY RUN — full scorecard below --[/yellow]")
        _print_dry_run(handle, claims, verdicts, scorecard)
        tracker.print_summary()
        console.print(f"\n[dim]Run artifacts saved to: {run_dir}[/dim]")
        return

    # ──────────────────────────
    # Stage 5: Card Rendering
    # ──────────────────────────
    with console.status("[bold]Stage 5[/bold] — Rendering card..."):
        from receipts.render.card import render_card

        # Resolve github_user for card display
        resolved_gh = github_user
        if resolved_gh is None:
            # Try to pull from gathered evidence metadata
            gh_evidence = [e for e in evidence if "github" in e.get("evidence_type", "")]
            if gh_evidence:
                # Extract repo owner from any GitHub URL
                import re
                for e in gh_evidence:
                    m = re.search(r"github\.com/([^/]+)/", e.get("evidence_url", ""))
                    if m:
                        resolved_gh = m.group(1)
                        break

        output_png = run_dir / "card.png"
        render_card(
            handle=handle,
            scorecard=scorecard,
            output_path=output_png,
            tweet_count=tweets,
            github_user=resolved_gh,
        )

    tracker.print_summary()

    console.print(f"\n[bold green]✓ Done![/bold green]")
    console.print(f"  PNG  → {output_png}")
    console.print(f"  JSON → {run_dir}/scorecard.json")
    console.print(f"  [dim]All run artifacts: {run_dir}[/dim]")

    if not no_open:
        _open_file(output_png)


# ──────────────────────────────────────────────────────────────────────────────
# `receipts roast` command
# ──────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("handle")
@click.option(
    "--self", "is_self",
    is_flag=True,
    default=False,
    help="Required: declare this is your own handle. Roast mode is self-only in v0.",
)
@click.option(
    "--tweets", "-t",
    default=config.DEFAULT_TWEET_COUNT,
    show_default=True,
    help="Number of recent tweets to fetch.",
)
@click.option(
    "--window-days", "-w",
    default=config.DEFAULT_EVIDENCE_WINDOW_DAYS,
    show_default=True,
    help="Evidence window in days around each claim date.",
)
@click.option(
    "--intensity",
    type=click.Choice(["mild", "savage", "nuclear"]),
    default="savage",
    show_default=True,
    help="Roast intensity level.",
)
@click.option(
    "--cards",
    default=6,
    show_default=True,
    help="Max number of roast line cards to render (excl. cover + overall).",
)
@click.option(
    "--judge-model",
    type=click.Choice(["haiku", "sonnet"]),
    default="haiku",
    show_default=True,
    help="LLM model for roast pipeline. Use 'sonnet' for better jokes.",
)
@click.option(
    "--github-user",
    default=None,
    help="Override GitHub username (skip auto-resolution).",
)
@click.option(
    "--spend-cap",
    default=None,
    type=float,
    help=f"Override spend cap in USD (default: ${config.DEFAULT_SPEND_CAP_USD:.2f}).",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Print patterns + roast lines as JSON, skip card rendering.",
)
@click.option(
    "--no-open",
    is_flag=True,
    default=False,
    help="Don't auto-open roast_summary.html when done.",
)
def roast(
    handle: str,
    is_self: bool,
    tweets: int,
    window_days: int,
    intensity: str,
    cards: int,
    judge_model: str,
    github_user: str | None,
    spend_cap: float | None,
    dry_run: bool,
    no_open: bool,
):
    """
    Generate a Wrapped-style roast card set for HANDLE (must be your own — use --self).

    Reuses Stage 1/2 outputs from forensic mode then branches into a separate
    roast pipeline. Produces a set of 1080×1080 PNGs + a scrollable summary HTML.
    """
    # ── Constraint #2: --self required ──
    if not is_self:
        console.print(
            "[red]✗ --self flag is required.[/red]\n"
            "  Roast mode is self-only in v0 to avoid misuse against third parties.\n"
            "  Run:  receipts roast @yourhandle --self\n"
            "  See spec constraint #2 for the reasoning."
        )
        sys.exit(1)

    handle = handle.lstrip("@")
    cap = spend_cap or float(os.environ.get("RECEIPTS_SPEND_CAP", config.DEFAULT_SPEND_CAP_USD))
    model_id = config.JUDGE_MODEL_SONNET if judge_model == "sonnet" else config.EXTRACTION_MODEL

    try:
        config.get_api_key()
    except EnvironmentError as exc:
        console.print(f"[red]✗ {exc}[/red]")
        sys.exit(1)

    console.print(Panel.fit(
        f"[bold magenta]▸ Receipts Roast[/bold magenta] — roasting [bold]@{handle}[/bold]\n"
        f"  intensity: {intensity} | tweets: {tweets} | model: {model_id}\n"
        f"  spend cap: ${cap:.2f}",
        border_style="magenta",
    ))

    run_dir = _make_run_dir(f"{handle}-roast")
    tracker = CostTracker(run_dir=run_dir, spend_cap_usd=cap)

    try:
        tracker.check_cap()
    except SpendCapExceeded as exc:
        console.print(f"[red]✗ {exc}[/red]")
        sys.exit(1)

    # ──────────────────────────
    # Stage 1: Fetch tweets + extract claims (shared with forensic mode)
    # ──────────────────────────
    with console.status(f"[bold]Stage 1[/bold] — Fetching tweets for @{handle}..."):
        from receipts.channels.twitter import fetch_tweets
        raw_tweets = fetch_tweets(handle, count=tweets)
        _save_json(run_dir / "tweets.json", raw_tweets)
        console.print(f"  [green]✓[/green] Fetched {len(raw_tweets)} tweets")

    if not raw_tweets:
        console.print("[yellow]⚠  No tweets fetched — continuing with empty claims.[/yellow]")

    with console.status("[bold]Stage 1[/bold] — Extracting claims..."):
        from receipts.pipeline.extract_claims import extract_claims
        try:
            tracker.check_cap()
            claims = extract_claims(raw_tweets, tracker, model=model_id)
        except SpendCapExceeded as exc:
            console.print(f"[red]✗ {exc}[/red]")
            sys.exit(1)
        _save_json(run_dir / "claims.json", claims)
        console.print(f"  [green]✓[/green] Extracted {len(claims)} checkable claims")

    # ──────────────────────────
    # Stage 2: Evidence gathering (shared with forensic mode)
    # ──────────────────────────
    with console.status("[bold]Stage 2[/bold] — Gathering evidence..."):
        from receipts.pipeline.gather_evidence import gather_evidence
        evidence = gather_evidence(
            claims=claims,
            handle=handle,
            github_username=github_user,
            window_days=window_days,
        )
        _save_json(run_dir / "evidence.json", evidence)
        console.print(f"  [green]✓[/green] Gathered {len(evidence)} evidence items")

    # ──────────────────────────
    # Stage 3-alt: Roast Pattern Detection
    # ──────────────────────────
    with console.status("[bold]Stage 3-alt[/bold] — Finding roast patterns..."):
        from receipts.pipeline.roast_patterns import find_patterns
        try:
            tracker.check_cap()
            patterns_result = find_patterns(claims, evidence, tracker, model=model_id)
        except SpendCapExceeded as exc:
            console.print(f"[red]✗ {exc}[/red]")
            sys.exit(1)
        _save_json(run_dir / "roast_patterns.json", patterns_result)

        if patterns_result.get("insufficient_data"):
            console.print(
                f"[yellow]⚠  {patterns_result.get('reason', 'Not enough public data to roast yet.')}[/yellow]"
            )
            console.print("[yellow]   Try --tweets 500 to pull more data, or use a more active account.[/yellow]")
            tracker.print_summary()
            sys.exit(0)

        n_patterns = len(patterns_result.get("patterns", []))
        console.print(f"  [green]✓[/green] Found {n_patterns} roastable patterns")

    # ──────────────────────────
    # Stage 4-alt: Roast Writer
    # ──────────────────────────
    with console.status("[bold]Stage 4-alt[/bold] — Writing roast lines..."):
        from receipts.pipeline.roast_writer import write_roast
        try:
            tracker.check_cap()
            roast_lines = write_roast(
                patterns_result=patterns_result,
                handle=handle,
                tracker=tracker,
                intensity=intensity,
                model=model_id,
            )
        except SpendCapExceeded as exc:
            console.print(f"[red]✗ {exc}[/red]")
            sys.exit(1)
        _save_json(run_dir / "roast_lines.json", roast_lines)
        n_lines = len(roast_lines.get("lines", []))
        console.print(f"  [green]✓[/green] Wrote {n_lines} roast lines")

    # ── Dry run: print JSON and exit ──
    if dry_run:
        console.print("\n[magenta]-- DRY RUN — roast output below --[/magenta]")
        dry_output = {
            "handle": handle,
            "intensity": intensity,
            "patterns": patterns_result,
            "roast_lines": roast_lines,
        }
        console.print_json(json.dumps(dry_output, indent=2))
        tracker.print_summary()
        console.print(f"\n[dim]Run artifacts saved to: {run_dir}[/dim]")
        return

    # ──────────────────────────
    # Stage 5-alt: Card Rendering
    # ──────────────────────────
    with console.status("[bold]Stage 5-alt[/bold] — Rendering roast cards..."):
        from receipts.render.roast_cards import render_roast_cards
        rendered = render_roast_cards(
            roast_lines=roast_lines,
            handle=handle,
            output_dir=run_dir,
            max_cards=cards,
        )

    tracker.print_summary()

    summary_html = run_dir / "roast_summary.html"
    console.print(f"\n[bold magenta]✓ Roast complete![/bold magenta]")
    console.print(f"  Cards → {run_dir / 'cards'} ({len(rendered)} PNGs)")
    console.print(f"  Summary → {summary_html}")
    console.print(f"  [dim]All run artifacts: {run_dir}[/dim]")

    if not no_open:
        _open_file(summary_html)


# ──────────────────────────────────────────────────────────────────────────────
# `receipts cost` — show cumulative spend
# ──────────────────────────────────────────────────────────────────────────────

@cli.command()
def cost():
    """Show cumulative spend across all runs."""
    spend = 0.0
    if config.SPEND_TOTAL_FILE.exists():
        try:
            spend = float(config.SPEND_TOTAL_FILE.read_text().strip())
        except ValueError:
            spend = 0.0

    console.print(
        f"Cumulative spend: [bold]${spend:.4f}[/bold] / "
        f"[yellow]${config.DEFAULT_SPEND_CAP_USD:.2f}[/yellow] cap"
    )

    if config.SPEND_LOG.exists():
        import json
        lines = config.SPEND_LOG.read_text().strip().splitlines()
        console.print(f"Total LLM calls logged: {len(lines)}")
        if lines:
            last = json.loads(lines[-1])
            console.print(f"Last call: {last.get('timestamp')} — {last.get('model')} ({last.get('stage')})")


# ──────────────────────────────────────────────────────────────────────────────
# `receipts reset-spend` — reset spend counter
# ──────────────────────────────────────────────────────────────────────────────

@cli.command("reset-spend")
@click.confirmation_option(prompt="Reset the cumulative spend counter to $0.00?")
def reset_spend():
    """Reset the cumulative spend counter (for testing)."""
    if config.SPEND_TOTAL_FILE.exists():
        config.SPEND_TOTAL_FILE.write_text("0.0")
        console.print("[green]✓ Spend counter reset to $0.00[/green]")
    else:
        console.print("[dim]Nothing to reset.[/dim]")


if __name__ == "__main__":
    cli()
