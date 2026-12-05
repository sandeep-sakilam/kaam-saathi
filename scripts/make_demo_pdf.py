"""Render the demo conveyor manual (Markdown in content/pdf_src/) to a real PDF.

Usage: uv run python scripts/make_demo_pdf.py
Writes content/manuals/MAN-CV5.pdf and its .meta.json sidecar. Both are committed,
so the app never needs this script at runtime; it exists to regenerate them.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kaam_saathi.demo.content import CONTENT_DIR, parse_front_matter, split_tags  # noqa: E402


def render(src: Path, out_dir: Path) -> Path:
    meta, body = parse_front_matter(src.read_text(encoding="utf-8"))
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_title(meta.get("title", src.stem))
    pdf.set_author("Krishna Conveyors (fictional) - Demo data")
    pdf.set_creation_date(datetime(2026, 1, 15, tzinfo=UTC))
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 15)
    pdf.multi_cell(0, 8, meta.get("title", src.stem), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(
        0,
        5,
        "Demo data - Sri Venkateswara Precision Components, Plant 1 (fictional)",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(3)
    for raw in body.splitlines():
        line = raw.rstrip()
        if not line:
            pdf.ln(2)
            continue
        if line.startswith("## "):
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 13)
            pdf.multi_cell(0, 7, line[3:], new_x="LMARGIN", new_y="NEXT")
        elif line.startswith("### "):
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(0, 6, line[4:], new_x="LMARGIN", new_y="NEXT")
        elif line.startswith("#"):
            pdf.set_font("Helvetica", "B", 14)
            pdf.multi_cell(0, 7, line.lstrip("# "), new_x="LMARGIN", new_y="NEXT")
        elif line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            pdf.set_font("Helvetica", "", 9)
            pdf.multi_cell(0, 5, "  |  ".join(cells), new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.set_font("Helvetica", "", 10)
            text = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
            pdf.multi_cell(0, 5, text, new_x="LMARGIN", new_y="NEXT")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{meta.get('id', src.stem)}.pdf"
    pdf.output(str(out))
    sidecar = {
        "id": meta.get("id", src.stem),
        "type": meta.get("type", "manual"),
        "label": meta.get("label", src.stem),
        "title": meta.get("title", src.stem),
        "language": meta.get("language", "en"),
        "machine_id": meta.get("machine_id") or None,
        "owner": meta.get("owner", "Maintenance planning"),
        "tags": split_tags(meta.get("tags")),
    }
    out.with_suffix(".meta.json").write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    for path in sorted((CONTENT_DIR / "pdf_src").glob("*.md")):
        print(render(path, CONTENT_DIR / "manuals"))
