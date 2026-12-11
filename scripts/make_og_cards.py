"""Render the page-specific social cards (og:image) in site/assets/.

Run by hand after changing a card's text; the PNGs are committed, so the site
build never needs a browser:

    uv run --with playwright python scripts/make_og_cards.py

The cards carry no figures on purpose. X and LinkedIn keep a link's card for
days after first fetching it, so a number on the card would outlive the page's
next refresh. The layout matches assets/og.png (red panel with the leaf on the
left, Source Serif headline on the right), so a shared link still reads as
MapleStats at a glance.
"""

from __future__ import annotations

import html
import os
from pathlib import Path

# Not a project dependency: the script runs with `uv run --with playwright`.
from playwright.sync_api import sync_playwright  # pyright: ignore[reportMissingImports]

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "site" / "assets"

# file name -> (lang, headline, topic chips, source line)
CARDS: dict[str, tuple[str, str, list[str], str]] = {
    "og-pulse.png": (
        "en",
        "Canada’s economy at a glance",
        ["Growth", "Jobs", "Inflation", "Rates", "Housing"],
        "13 indicators · Statistics Canada · Bank of Canada",
    ),
    "og-pulse-fr.png": (
        "fr",
        "L’économie canadienne en un coup d’œil",
        ["Croissance", "Emploi", "Inflation", "Taux", "Logement"],
        "13 indicateurs · Statistique Canada · Banque du Canada",
    ),
}

TEMPLATE = """<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<link rel="stylesheet" href="{fonts}">
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  html, body {{ width: 1200px; height: 630px; overflow: hidden; background: #fff; }}
  body {{ display: flex; font-family: 'Source Sans 3', sans-serif; color: #1a1a1a; }}
  .brand {{ width: 630px; height: 630px; background: #d8261c; border-right: 2px solid #1a1a1a;
           display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 28px; }}
  .brand img {{ width: 400px; height: 400px; }}
  .brand p {{ font-family: 'Source Serif 4', serif; font-weight: 600; font-size: 56px; color: #fff;
             letter-spacing: -0.5px; }}
  .text {{ flex: 1; padding: 0 56px 0 60px; display: flex; flex-direction: column; justify-content: center; }}
  h1 {{ font-family: 'Source Serif 4', serif; font-weight: 700; font-size: {size}px; line-height: 1.08;
       letter-spacing: -0.5px; }}
  .rule {{ width: 96px; height: 7px; background: #d8261c; margin: 34px 0 30px; }}
  ul {{ list-style: none; display: flex; flex-wrap: wrap; gap: 10px; }}
  li {{ font-size: 21px; font-weight: 600; padding: 4px 12px; border: 2px solid #1a1a1a; border-radius: 4px; }}
  .src {{ margin-top: 26px; font-size: 21px; color: #444; }}
</style></head>
<body>
  <div class="brand"><img src="{mark}" alt=""><p>maplestats-mcp</p></div>
  <div class="text">
    <h1>{headline}</h1>
    <div class="rule"></div>
    <ul>{chips}</ul>
    <p class="src">{source}</p>
  </div>
</body></html>
"""


def main() -> None:
    with sync_playwright() as p:
        # CHROMIUM names a browser binary when Playwright's own download is absent.
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
        for name, (lang, headline, chips, source) in CARDS.items():
            doc = TEMPLATE.format(
                lang=lang,
                fonts=(ASSETS / "fonts.css").as_uri(),
                # The favicon mark; its red square disappears into the red panel.
                mark=(ASSETS / "mark.svg").as_uri(),
                size=58 if lang == "en" else 52,
                headline=html.escape(headline),
                chips="".join(f"<li>{html.escape(c)}</li>" for c in chips),
                # An agency name never breaks across lines.
                source=" · ".join(
                    html.escape(part).replace(" ", "&nbsp;") for part in source.split(" · ")
                ),
            )
            tmp = ASSETS / f".{name}.html"
            tmp.write_text(doc, encoding="utf-8")
            try:
                page.goto(tmp.as_uri())
                page.evaluate("document.fonts.ready")
                page.screenshot(path=str(ASSETS / name), type="png")
            finally:
                tmp.unlink()
            print(f"wrote site/assets/{name}")
        browser.close()


if __name__ == "__main__":
    main()
