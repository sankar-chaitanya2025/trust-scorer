"""
Stage 5-alt — Roast Card Renderer

Loops over roast_lines.json and renders one 1080×1080 PNG per card using
the same Playwright pattern as card.py. Also writes a roast_summary.html
for easy scrollable preview.

Card sequence:
  01_cover.png        — cover stat + vibe rating
  02_<type>.png       — one card per roast line
  NN_overall.png      — closing kicker
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

TEMPLATE_DIR = Path(__file__).parent
TEMPLATE_NAME = "roast_template.html"
CARD_SIZE = 1080  # square, Wrapped-style

# Map card_type → CSS class suffix + display label
CARD_TYPE_META = {
    "commit_shame":    ("commit",     "Commit Activity"),
    "tweet_hypocrisy": ("hypocrisy",  "Claim vs Reality"),
    "prediction_fail": ("prediction", "Prediction Fail"),
    "buzzword_bingo":  ("buzzword",   "Buzzword Bingo"),
    "overall":         ("overall",    "Final Verdict"),
}


def _ct_class(card_type: str) -> str:
    return CARD_TYPE_META.get(card_type, ("generic", ""))[0]


def _ct_label(card_type: str) -> str:
    return CARD_TYPE_META.get(card_type, ("", card_type.replace("_", " ").title()))[1]


def _render_html(template: Any, context: dict) -> str:
    return template.render(**context)


def render_roast_cards(
    roast_lines: dict[str, Any],
    handle: str,
    output_dir: Path,
    max_cards: int = 6,
) -> list[Path]:
    """
    Render a sequence of 1080×1080 PNGs from roast_lines data.

    Args:
        roast_lines: Output from pipeline.roast_writer.write_roast()
        handle: Twitter handle (without @)
        output_dir: run directory (e.g. runs/handle-ts/)
        max_cards: Maximum number of line cards to render (excl. cover + overall)

    Returns:
        List of rendered PNG paths in sequence order.
    """
    from playwright.sync_api import sync_playwright

    handle = handle.lstrip("@")
    cards_dir = output_dir / "cards"
    cards_dir.mkdir(parents=True, exist_ok=True)

    generated_at = time.strftime("%Y-%m-%d %H:%M", time.gmtime())

    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=True)
    tmpl = env.get_template(TEMPLATE_NAME)

    lines = roast_lines.get("lines", [])[:max_cards]
    cover_stat = roast_lines.get("cover_stat", "")
    overall_line = roast_lines.get("overall_line", "")
    vibe_rating = roast_lines.get("vibe_rating", "")

    # Calculate total card count: cover + lines + overall
    total_cards = 1 + len(lines) + 1

    # Build card list: cover → lines → overall
    card_specs: list[dict] = []

    card_specs.append({
        "filename": "01_cover.png",
        "card_type": "cover",
        "card_index": "01",
        "context": {
            "card_type": "cover",
            "handle": handle,
            "cover_stat": cover_stat,
            "vibe_rating": vibe_rating,
            "card_index": "01",
            "total_cards": str(total_cards).zfill(2),
            "generated_at": generated_at,
        },
    })

    for i, line_item in enumerate(lines, start=2):
        ct = line_item.get("card_type", "overall")
        idx = str(i).zfill(2)
        card_specs.append({
            "filename": f"{idx}_{ct}.png",
            "card_type": "line",
            "card_index": idx,
            "context": {
                "card_type": "line",
                "handle": handle,
                "line": line_item.get("line", ""),
                "evidence_url": line_item.get("evidence_url", ""),
                "ct_class": _ct_class(ct),
                "pattern_type_label": _ct_label(ct),
                "card_index": idx,
                "total_cards": str(total_cards).zfill(2),
                "generated_at": generated_at,
            },
        })

    overall_idx = str(1 + len(lines) + 1).zfill(2)
    card_specs.append({
        "filename": f"{overall_idx}_overall.png",
        "card_type": "overall",
        "card_index": overall_idx,
        "context": {
            "card_type": "overall",
            "handle": handle,
            "line": overall_line,
            "vibe_rating": vibe_rating,
            "card_index": overall_idx,
            "total_cards": str(total_cards).zfill(2),
            "generated_at": generated_at,
        },
    })

    rendered_paths: list[Path] = []
    html_snippets: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": CARD_SIZE, "height": CARD_SIZE})

        for spec in card_specs:
            html_content = _render_html(tmpl, spec["context"])
            page.set_content(html_content, wait_until="networkidle")
            page.wait_for_timeout(1000)

            out_path = cards_dir / spec["filename"]
            page.screenshot(
                path=str(out_path),
                clip={"x": 0, "y": 0, "width": CARD_SIZE, "height": CARD_SIZE},
                full_page=False,
            )
            rendered_paths.append(out_path)
            print(f"[roast_cards] Rendered → {out_path.name}")

            # Collect inline HTML for summary page
            html_snippets.append(html_content)

        browser.close()

    # Write summary HTML
    summary_path = _write_summary(html_snippets, handle, cards_dir, generated_at)
    print(f"[roast_cards] Summary → {summary_path}")

    return rendered_paths


def _write_summary(
    html_snippets: list[str],
    handle: str,
    cards_dir: Path,
    generated_at: str,
) -> Path:
    """Write a scrollable HTML page embedding all cards in order."""
    import base64

    # Build card thumbnails by embedding the PNGs as base64 img tags
    card_blocks = []
    for png_path in sorted(cards_dir.glob("*.png")):
        b64 = base64.b64encode(png_path.read_bytes()).decode()
        card_blocks.append(
            f'<div class="card-wrap">'
            f'<img src="data:image/png;base64,{b64}" width="540" height="540" />'
            f'<p class="card-name">{png_path.name}</p>'
            f'</div>'
        )

    summary_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<title>Receipts Roast — @{handle}</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&display=swap');
  body {{
    background: #0a0a0a;
    color: #e0e0e0;
    font-family: 'IBM Plex Mono', monospace;
    padding: 40px;
    margin: 0;
  }}
  h1 {{
    font-size: 22px;
    color: #f0c040;
    letter-spacing: 0.1em;
    margin-bottom: 8px;
  }}
  .sub {{
    font-size: 11px;
    color: #555;
    margin-bottom: 40px;
    letter-spacing: 0.1em;
  }}
  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, 540px);
    gap: 32px;
  }}
  .card-wrap {{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
  }}
  .card-wrap img {{
    border: 1px solid #222;
    display: block;
  }}
  .card-name {{
    font-size: 10px;
    color: #444;
    letter-spacing: 0.1em;
  }}
  footer {{
    margin-top: 60px;
    font-size: 10px;
    color: #333;
    letter-spacing: 0.1em;
    border-top: 1px solid #1a1a1a;
    padding-top: 20px;
  }}
</style>
</head>
<body>
<h1>▸ Receipts Roast — @{handle}</h1>
<div class="sub">Generated {generated_at} UTC · For entertainment only · Public data only · github.com/sankar-chaitanya2025/trust-scorer</div>
<div class="grid">
{"".join(card_blocks)}
</div>
<footer>For entertainment only. Public data only. Every roast line traces to a specific public claim or evidence item.</footer>
</body>
</html>"""

    summary_path = cards_dir.parent / "roast_summary.html"
    summary_path.write_text(summary_html, encoding="utf-8")
    return summary_path
