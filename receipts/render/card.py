"""
Stage 5 — Card Rendering
Uses Playwright to screenshot an HTML/CSS template → PNG
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from receipts import config
from receipts.pipeline.score import score_label as get_score_label

TEMPLATE_DIR = Path(__file__).parent
TEMPLATE_NAME = "template.html"


def render_card(
    handle: str,
    scorecard: dict[str, Any],
    output_path: Path,
    tweet_count: int = config.DEFAULT_TWEET_COUNT,
    github_user: str | None = None,
) -> Path:
    """
    Render the scorecard as a PNG using Playwright.

    Args:
        handle: Twitter handle (without @)
        scorecard: Output from pipeline.score.compute_score()
        output_path: Where to write the PNG
        tweet_count: Number of tweets analyzed
        github_user: Resolved GitHub username (or None)

    Returns:
        Path to the written PNG file.
    """
    # Build template context
    score = scorecard["score"]
    label, color = get_score_label(score)

    # Show top 4 claims on card (prioritize contradicted, then supported, then unverifiable)
    items = scorecard.get("items", [])
    priority_order = {"contradicted": 0, "supported": 1, "unverifiable": 2}
    sorted_items = sorted(items, key=lambda x: priority_order.get(x["verdict"], 99))

    display_items = sorted_items[:4]
    remaining = max(0, len(items) - len(display_items))

    generated_at = time.strftime("%Y-%m-%d %H:%M", time.gmtime())
    handle_clean = handle.lstrip("@")

    context = {
        "handle": handle_clean,
        "handle_initial": handle_clean[0].upper() if handle_clean else "?",
        "score": score,
        "score_color": color,
        "score_label": label,
        "formula": scorecard.get("formula", ""),
        "supported": scorecard["supported"],
        "contradicted": scorecard["contradicted"],
        "unverifiable": scorecard["unverifiable"],
        "total_claims": scorecard["total_claims"],
        "tweet_count": tweet_count,
        "github_user": github_user,
        "display_items": display_items,
        "remaining_claims": remaining,
        "generated_at": generated_at,
    }

    # Render HTML
    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=True)
    tmpl = env.get_template(TEMPLATE_NAME)
    html_content = tmpl.render(**context)

    # Write intermediate HTML (useful for debugging)
    html_path = output_path.with_suffix(".html")
    html_path.write_text(html_content, encoding="utf-8")

    # Screenshot with Playwright
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError(
            "Playwright is not installed or browsers are not set up.\n"
            "Run: pip install playwright && playwright install chromium"
        )

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(
            viewport={"width": config.CARD_WIDTH, "height": config.CARD_HEIGHT}
        )
        page.set_content(html_content, wait_until="networkidle")

        # Wait for fonts to load
        page.wait_for_timeout(1500)

        page.screenshot(
            path=str(output_path),
            clip={"x": 0, "y": 0, "width": config.CARD_WIDTH, "height": config.CARD_HEIGHT},
            full_page=False,
        )
        browser.close()

    print(f"[render] Card written → {output_path}")
    return output_path
