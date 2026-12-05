"""The agent's system instruction: versioned in `agent/instructions.md`, rendered at runtime."""

from __future__ import annotations

import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from kaam_saathi.cmms.interface import MachineRec
from kaam_saathi.demo.plant import PLANT_NAME
from kaam_saathi.timefmt import IST

INSTRUCTIONS_PATH = Path(__file__).resolve().parents[2] / "agent" / "instructions.md"


@lru_cache(maxsize=1)
def template() -> str:
    text = INSTRUCTIONS_PATH.read_text(encoding="utf-8")
    return re.sub(r"<!--.*?-->\s*", "", text, flags=re.S).strip()


def version() -> str:
    m = re.search(r"Version:\s*([\w.]+)", INSTRUCTIONS_PATH.read_text(encoding="utf-8"))
    return m.group(1) if m else "unknown"


def machines_block(machines: list[MachineRec]) -> str:
    lines = []
    for mc in machines:
        codes = ", ".join(f"{c} ({meaning.split(':')[0]})" for c, meaning in mc.error_codes.items())
        lines.append(f"- {mc.id}: {mc.name}, {mc.type}, {mc.location}. Error codes: {codes}.")
    return "\n".join(lines)


def render(machines: list[MachineRec], now: datetime | None = None) -> str:
    today = (now or datetime.now(IST)).astimezone(IST).strftime("%A %d %B %Y")
    return (
        template()
        .replace("{plant}", PLANT_NAME)
        .replace("{today}", today)
        .replace("{machines}", machines_block(machines))
    )
