"""K18: submission pack limits and the deck build."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SUB = ROOT / "docs" / "submission"


@pytest.mark.parametrize("name", ["PROTOTYPE_BRIEF.txt", "BUILD_JOURNEY.txt"])
def test_texts_fit_the_form(name: str) -> None:
    text = (SUB / name).read_text().strip()
    assert 200 < len(text) <= 1024, len(text)


def test_build_journey_leaves_room_for_post_links() -> None:
    text = (SUB / "BUILD_JOURNEY.txt").read_text().strip()
    assert "<link>" in text
    # two real post URLs are about 150 characters longer than the placeholders
    assert len(text) + 150 <= 1024


def test_posts_tag_everyone() -> None:
    posts = (SUB / "POSTS.md").read_text()
    sections = re.split(r"^## ", posts, flags=re.M)[1:]
    assert len(sections) == 3
    for sec in sections:
        for tag in ("Google Cloud", "YourStory", "Hack2skill", "#BuildwithGemini"):
            assert tag in sec, (tag, sec[:40])


def test_demo_script_covers_every_required_element() -> None:
    script = (SUB / "DEMO_SCRIPT.md").read_text()
    for tag in ("[R1]", "[R2]", "[R3]", "[R4]", "[R5]", "[R6]"):
        assert tag in script
    assert "factory_noise.wav" in script


def _build_deck() -> object:
    spec = importlib.util.spec_from_file_location("build_deck", ROOT / "scripts" / "build_deck.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_deck_renders_numbers_from_data_and_hides_unmerged_items() -> None:
    deck = _build_deck()
    html = deck.render("https://youtu.be/x", "https://ks.example.run.app")  # type: ignore[attr-defined]
    assert "https://ks.example.run.app" in html and "https://youtu.be/x" in html
    assert "₹5,000" in html  # from the approval policy, not typed
    done = deck.done_items()  # type: ignore[attr-defined]
    if "K14" not in done:
        assert "Gemini Enterprise" not in html and "Agent Engine" not in html
    if "K14" in done and os.environ.get("GE_REGISTERED_CONFIRMED") != "1":
        assert "Registered in Gemini Enterprise" not in html
    if "K15" not in done:
        assert "phone channel" not in html.lower()
    if "K10" not in done:
        assert "knowledge capture" not in html.lower() and "captured fix" not in html.lower()


@pytest.mark.e2e
def test_deck_pdf_builds_within_limits(tmp_path: Path) -> None:
    # A subprocess: the e2e suite runs an asyncio loop, where Playwright's sync API refuses.
    deck = _build_deck()
    html = tmp_path / "deck.html"
    html.write_text(deck.render("", ""))  # type: ignore[attr-defined]
    pdf = tmp_path / "deck.pdf"
    code = (
        "import sys; sys.path.insert(0, 'scripts'); from pathlib import Path; import build_deck; "
        f"print(build_deck.build_pdf(Path({str(html)!r}), Path({str(pdf)!r})))"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                         timeout=180)  # fmt: skip
    assert out.returncode == 0, out.stderr[-2000:]  # e.g. which slide overflows
    slides = int(out.stdout.strip().splitlines()[-1])
    assert pdf.stat().st_size <= 5 * 1024 * 1024
    assert deck.pdf_pages(pdf) == slides <= 20  # type: ignore[attr-defined]
