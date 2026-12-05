#!/usr/bin/env python3
"""Build the prototype deck: docs/submission/deck.html (Jinja template) -> PDF.

  uv run python scripts/build_deck.py [--video URL] [--live URL] [--html-only]

Every number comes from the code, the demo data, PROGRESS.md or eval/results/*.json; none is
typed into the template. Slides about backlog items that are not merged are left out. The PDF
is printed by Playwright Chromium with real text and the build fails over 5 MB or 20 pages.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

ROOT = Path(__file__).resolve().parents[1]
SUB = ROOT / "docs" / "submission"
TEMPLATE = "deck.html"
OUT_HTML = SUB / "build" / "deck.rendered.html"
OUT_PDF = SUB / "Kaam-Saathi-Prototype-Deck.pdf"
REPO = "https://github.com/sandeep-sakilam/kaam-saathi"
MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 20
SANDBOX_CHROMIUM = "/opt/pw-browsers/chromium"

sys.path.insert(0, str(ROOT))


def done_items() -> set[str]:
    """Backlog items ticked in PROGRESS.md, e.g. {"K01", ..., "K17"}."""
    text = (ROOT / "PROGRESS.md").read_text()
    return set(re.findall(r"- \[x\] (K\d\d)", text))


def plant_facts() -> dict[str, Any]:
    from sqlalchemy import func, select

    from kaam_saathi import models as m
    from kaam_saathi.cmms.tools import TOOL_SPECS
    from kaam_saathi.db import Database
    from kaam_saathi.demo.plant import POLICY
    from kaam_saathi.demo.seed import seed_if_empty
    from kaam_saathi.knowledge.service import KnowledgeService

    db = Database("sqlite://")
    db.create_all()
    seed_if_empty(db)
    ks = KnowledgeService(db)
    ks.ensure_indexed()
    ks.reload()
    with db.session() as s:
        sources = s.scalars(select(m.Source)).all()
        machines = s.scalar(select(func.count()).select_from(m.Machine)) or 0
        spares = s.scalar(select(func.count()).select_from(m.Spare)) or 0
    by_type = Counter(x.type for x in sources)
    langs = Counter(x.language.split("-")[0] for x in sources)
    return {
        "machines": machines,
        "spares": spares,
        "sources": len(sources),
        "chunks": len(ks.chunks),
        "by_type": dict(by_type),
        "languages": sorted(langs),
        "non_english_sources": sum(1 for x in sources if x.language != "en"),
        "tools": [t["name"] for t in TOOL_SPECS],
        "policy": vars(POLICY),
    }


def eval_facts() -> dict[str, Any]:
    res = ROOT / "eval" / "results"
    out: dict[str, Any] = {}
    for mode in ("mock", "live"):
        p = res / f"{mode}.json"
        if p.exists():
            out[mode] = json.loads(p.read_text())
    out["best"] = out.get("live") or out.get("mock") or {}
    out["is_live"] = "live" in out
    return out


def settings_facts() -> dict[str, Any]:
    from kaam_saathi.settings import Settings

    s = Settings(_env_file=None, gemini_api_key="")  # type: ignore[call-arg]
    return {
        "live_model": s.gemini_live_model,
        "text_model": s.gemini_text_model,
        "embedding_model": s.gemini_embedding_model,
        "caps": {
            "concurrent": s.live_max_concurrent,
            "per_ip_hour": s.live_sessions_per_ip_hour,
            "session_min": round(s.session_max_seconds / 60),
            "daily_min": s.live_daily_minutes,
        },
    }


def pct(x: float | None) -> str:
    return "–" if x is None else f"{100 * x:.0f}%"


def render(video: str, live: str) -> str:
    env = Environment(loader=FileSystemLoader(SUB), undefined=StrictUndefined, autoescape=True)
    env.filters["pct"] = pct
    ctx = {
        "done": done_items(),
        "plant": plant_facts(),
        "ev": eval_facts(),
        "cfg": settings_facts(),
        "links": {"video": video, "live": live, "repo": REPO},
        "ge_confirmed": os.environ.get("GE_REGISTERED_CONFIRMED", "") == "1",
    }
    return env.get_template(TEMPLATE).render(**ctx)


def chromium_launch(p: Any) -> Any:
    exe = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    if exe:
        return p.chromium.launch(executable_path=exe)
    try:
        return p.chromium.launch()
    except Exception:
        if Path(SANDBOX_CHROMIUM).exists():
            return p.chromium.launch(executable_path=SANDBOX_CHROMIUM)
        raise


def build_pdf(html_path: Path, pdf_path: Path) -> int:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = chromium_launch(p)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.goto(html_path.as_uri())
        page.wait_for_load_state("networkidle")
        over = page.evaluate(
            "() => [...document.querySelectorAll('section.slide')]"
            ".map((s, i) => [i + 1, s.scrollHeight - s.clientHeight]).filter(([, d]) => d > 1)"
        )
        if over:  # text would be cut off in the PDF
            browser.close()
            raise SystemExit(f"slide content overflows (slide, extra px): {over}")
        page.pdf(path=str(pdf_path), width="1280px", height="720px", print_background=True,
                 margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})  # fmt: skip
        slides = page.locator("section.slide").count()
        browser.close()
    return slides


def pdf_pages(path: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(path)).pages)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--video", default="", help="YouTube link of the demo video")
    ap.add_argument("--live", default="", help="public Cloud Run link of the prototype")
    ap.add_argument("--html-only", action="store_true")
    args = ap.parse_args()
    html = render(args.video, args.live)
    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUT_HTML.write_text(html)
    print(f"wrote {OUT_HTML.relative_to(ROOT)}")
    if args.html_only:
        return 0
    slides = build_pdf(OUT_HTML, OUT_PDF)
    size, pages = OUT_PDF.stat().st_size, pdf_pages(OUT_PDF)
    print(
        f"wrote {OUT_PDF.relative_to(ROOT)}: {pages} pages ({slides} slides), {size / 1024:.0f} KB"
    )
    if size > MAX_BYTES or pages > MAX_PAGES:
        print(
            f"FAIL: the deck must be at most {MAX_BYTES // 1024 // 1024} MB and {MAX_PAGES} pages"
        )
        return 1
    if not args.video or not args.live:
        print("note: pass --video and --live to fill the links slide before submitting")
    return 0


if __name__ == "__main__":
    sys.exit(main())
