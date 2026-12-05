"""Load the demo plant's knowledge sources from `content/`.

Formats:
- Markdown with a front-matter block (manuals, SOPs, wiki pages).
- PDF manuals with a `<id>.meta.json` sidecar (generated from `pdf_src/`).
- `tickets/tickets.json`: a CMMS ticket export; each ticket becomes one source.
- `chats/*.txt`: WhatsApp text exports, described by `chats/index.json`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONTENT_DIR = Path(__file__).resolve().parent / "content"


@dataclass
class SourceDoc:
    id: str
    type: str
    label: str
    title: str
    language: str
    machine_id: str | None
    owner: str
    tags: list[str]
    uri: str
    mime: str = "text/markdown"
    text: str = ""
    raw: bytes | None = None
    meta: dict[str, Any] = field(default_factory=dict)


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Split a `---` front-matter block (simple `key: value` lines) from the body."""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    meta: dict[str, str] = {}
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            body = "\n".join(lines[i + 1 :]).lstrip("\n")
            return meta, body
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return {}, text


def split_tags(value: str | None) -> list[str]:
    if not value:
        return []
    return [t.strip().lower() for t in value.split(",") if t.strip()]


def _none_if_empty(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return None if value.lower() in ("", "null", "none", "-") else value


def markdown_source(path: Path, base: Path = CONTENT_DIR) -> SourceDoc:
    meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
    sid = meta.get("id") or path.stem
    return SourceDoc(
        id=sid,
        type=meta.get("type", "wiki"),
        label=meta.get("label", sid),
        title=meta.get("title", sid),
        language=meta.get("language", "en"),
        machine_id=_none_if_empty(meta.get("machine_id")),
        owner=meta.get("owner", "Maintenance"),
        tags=split_tags(meta.get("tags")),
        uri=f"demo://{path.relative_to(base).as_posix()}",
        text=body,
    )


def pdf_source(path: Path, base: Path = CONTENT_DIR) -> SourceDoc:
    meta_path = path.with_suffix(".meta.json")
    meta: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))
    return SourceDoc(
        id=meta["id"],
        type=meta.get("type", "manual"),
        label=meta.get("label", meta["id"]),
        title=meta.get("title", meta["id"]),
        language=meta.get("language", "en"),
        machine_id=meta.get("machine_id"),
        owner=meta.get("owner", "Maintenance planning"),
        tags=list(meta.get("tags", [])),
        uri=f"demo://{path.relative_to(base).as_posix()}",
        mime="application/pdf",
        raw=path.read_bytes(),
    )


def ticket_text(t: dict[str, Any]) -> str:
    parts = ", ".join(t.get("parts_used") or []) or "none"
    refs = ", ".join(f"#{r}" for r in t.get("references") or []) or "none"
    return (
        f"Ticket #{t['number']}: {t['title']}\n"
        f"Machine: {t['machine_id']}. Fault code: {t.get('fault_code') or 'none'}.\n"
        f"Reported: {t['reported_at']} by {t.get('reported_by', '')}. "
        f"Closed: {t['closed_at']} by {t.get('fixed_by', '')}.\n"
        f"Time to fix: {t['time_to_fix_min']} min. Downtime: {t.get('downtime_min', '')} min.\n"
        f"Symptoms: {t['symptoms']}\n"
        f"Cause: {t['cause']}\n"
        f"Action: {t['action']}\n"
        f"Parts used: {parts}. Related tickets: {refs}."
    )


def load_tickets(base: Path = CONTENT_DIR) -> list[dict[str, Any]]:
    path = base / "tickets" / "tickets.json"
    if not path.exists():
        return []
    data: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return sorted(data, key=lambda t: t["number"])


def ticket_sources(base: Path = CONTENT_DIR) -> list[SourceDoc]:
    docs = []
    for t in load_tickets(base):
        tags = ["ticket"]
        if t.get("fault_code"):
            tags.append(str(t["fault_code"]).lower())
        docs.append(
            SourceDoc(
                id=f"TICKET-{t['number']}",
                type="ticket",
                label=f"Ticket #{t['number']}",
                title=t["title"],
                language=t.get("language", "en"),
                machine_id=t.get("machine_id"),
                owner="CMMS export",
                tags=tags,
                uri="demo://tickets/tickets.json",
                mime="text/plain",
                text=ticket_text(t),
                meta={"ticket": t},
            )
        )
    return docs


def chat_sources(base: Path = CONTENT_DIR) -> list[SourceDoc]:
    index = base / "chats" / "index.json"
    if not index.exists():
        return []
    docs = []
    for entry in json.loads(index.read_text(encoding="utf-8")):
        path = base / "chats" / entry["file"]
        docs.append(
            SourceDoc(
                id=entry["id"],
                type="chat",
                label=entry.get("title", entry["id"]),
                title=entry.get("title", entry["id"]),
                language=entry.get("language", "en"),
                machine_id=entry.get("machine_id"),
                owner=entry.get("owner", "Maintenance team"),
                tags=["chat", *entry.get("tags", [])],
                uri=f"demo://chats/{entry['file']}",
                mime="text/x-whatsapp",
                text=path.read_text(encoding="utf-8"),
                meta={"roles": entry.get("roles", {})},
            )
        )
    return docs


def load_demo_sources(base: Path = CONTENT_DIR) -> list[SourceDoc]:
    """Every demo source, in a stable order."""
    docs: list[SourceDoc] = []
    for folder in ("manuals", "sops", "wiki"):
        for path in sorted((base / folder).glob("*.md")):
            docs.append(markdown_source(path, base))
    for path in sorted((base / "manuals").glob("*.pdf")):
        docs.append(pdf_source(path, base))
    docs.extend(ticket_sources(base))
    docs.extend(chat_sources(base))
    return docs
