"""Split sources into retrievable chunks with section anchors and citation labels.

Anchors: manual / SOP section numbers ("§4.2") or PDF pages ("p. 3"), ticket numbers
("#1182"), chat date and author role ("12 Nov, senior technician").
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import datetime

from kaam_saathi.knowledge.text import normalise

MAX_CHARS = 1400
SAFETY_WORDS = (
    "safety",
    "lock-out",
    "lockout",
    "lock out",
    "loto",
    "tag-out",
    "सुरक्षा",
    "लॉकआउट",
    "భద్రత",
    "సేఫ్టీ",
    "பாதுகாப்பு",
)


@dataclass
class SourceMeta:
    """What the chunker needs to know about a source."""

    id: str
    type: str
    label: str
    title: str
    language: str
    machine_id: str | None
    tags: list[str] = field(default_factory=list)
    roles: dict[str, str] = field(default_factory=dict)


@dataclass
class ChunkData:
    id: str
    source_id: str
    ordinal: int
    anchor: str
    label: str
    language: str
    machine_id: str | None
    tags: list[str]
    text: str


def _is_safety(text: str) -> bool:
    low = normalise(text)
    return any(w in low for w in SAFETY_WORDS)


def _split_long(text: str, limit: int = MAX_CHARS) -> list[str]:
    """Split on paragraph (then line) boundaries into pieces of at most ~limit chars."""
    if len(text) <= limit:
        return [text]
    pieces: list[str] = []
    current = ""
    blocks = re.split(r"\n\s*\n", text)
    for block in blocks:
        parts = [block] if len(block) <= limit else block.split("\n")
        for part in parts:
            if len(current) + len(part) + 2 > limit and current:
                pieces.append(current.strip())
                current = ""
            current += part + ("\n\n" if part is block else "\n")
    if current.strip():
        pieces.append(current.strip())
    return pieces


class _Builder:
    def __init__(self, meta: SourceMeta) -> None:
        self.meta = meta
        self.chunks: list[ChunkData] = []

    def add(self, anchor: str, label: str, text: str, extra_tags: list[str] | None = None) -> None:
        tags = list(dict.fromkeys([*self.meta.tags, *(extra_tags or [])]))
        pieces = _split_long(text.strip())
        for i, piece in enumerate(pieces):
            n = len(self.chunks)
            self.chunks.append(
                ChunkData(
                    id=f"{self.meta.id}:{n}",
                    source_id=self.meta.id,
                    ordinal=n,
                    anchor=anchor if len(pieces) == 1 else f"{anchor} ({i + 1}/{len(pieces)})",
                    label=label,
                    language=self.meta.language,
                    machine_id=self.meta.machine_id,
                    tags=tags,
                    text=piece,
                )
            )


_HEADING = re.compile(r"^(#{1,4})\s+(.*)$")
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(.+)$")


def _section_label(meta: SourceMeta, heading: str) -> tuple[str, str]:
    """(anchor, citation label) for a heading."""
    m = _NUMBERED.match(heading.strip())
    if m and meta.type in ("manual", "sop"):
        return f"§{m.group(1)}", f"{meta.label} §{m.group(1)}"
    if meta.type in ("manual", "sop") and heading:
        return heading, f"{meta.label}: {heading}"
    return heading or meta.title, meta.label


def chunk_markdown(meta: SourceMeta, body: str) -> list[ChunkData]:
    """One chunk per section (### or ##), with the parent heading kept for context."""
    b = _Builder(meta)
    parent = ""
    heading = ""
    lines: list[str] = []

    def flush() -> None:
        text = "\n".join(lines).strip()
        if not text or len([ln for ln in lines if ln.strip()]) < 2:
            return
        anchor, label = _section_label(meta, heading)
        is_safety_section = _is_safety(heading) or _is_safety(parent)
        context = f"{parent}\n" if parent and parent != heading else ""
        b.add(anchor, label, context + text, ["safety"] if is_safety_section else None)

    for line in body.splitlines():
        hm = _HEADING.match(line)
        if hm:
            level = len(hm.group(1))
            if level <= 2:
                flush()
                lines = [line]
                heading = hm.group(2).strip() if level == 2 else ""
                parent = heading
                continue
            if level == 3:
                flush()
                lines = [line]
                heading = hm.group(2).strip()
                continue
        lines.append(line)
    flush()
    return b.chunks


_PDF_HEADING = re.compile(r"^(\d+(?:\.\d+)?)\s+([A-Z][^\n]{2,90})$")


def pdf_pages(raw: bytes) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    return [(page.extract_text() or "") for page in reader.pages]


def chunk_pdf(meta: SourceMeta, raw: bytes) -> list[ChunkData]:
    """Chunk a PDF's text layer by numbered section, anchored with section and page."""
    b = _Builder(meta)
    section = ""
    start_page = 1
    lines: list[str] = []

    def flush() -> None:
        text = "\n".join(lines).strip()
        if not text or len([ln for ln in lines if ln.strip()]) < 2:
            return
        if section:
            anchor = f"§{section} (p. {start_page})"
            label = f"{meta.label} §{section}"
        else:
            anchor = f"p. {start_page}"
            label = f"{meta.label} p. {start_page}"
        b.add(anchor, label, text, ["safety"] if _is_safety(lines[0]) else None)

    for page_no, page_text in enumerate(pdf_pages(raw), start=1):
        for line in page_text.splitlines():
            m = _PDF_HEADING.match(line.strip())
            if m:
                flush()
                section = m.group(1)
                start_page = page_no
                lines = [line.strip()]
            else:
                if not lines:
                    start_page = page_no
                lines.append(line)
    flush()
    return b.chunks


def chunk_ticket(meta: SourceMeta, text: str) -> list[ChunkData]:
    b = _Builder(meta)
    anchor = meta.label.replace("Ticket ", "")
    b.add(anchor, meta.label, text)
    return b.chunks


_CHAT_LINE = re.compile(
    r"^(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2})\s?([apAP][mM])?\s+-\s+([^:]{1,60}):\s?(.*)$"
)
_ROLE_RANK = {"senior technician": 3, "supervisor": 2, "shift supervisor": 2, "planner": 1}


@dataclass
class ChatMessage:
    day: datetime
    time: str
    author: str
    text: str


def parse_whatsapp(text: str) -> list[ChatMessage]:
    """Parse an Android/iOS WhatsApp text export (dd/mm/yy, h:mm am - Name: message)."""
    messages: list[ChatMessage] = []
    for raw in text.splitlines():
        line = raw.strip("‎﻿ ")
        m = _CHAT_LINE.match(line)
        if m:
            date_s, time_s, ampm, author, msg = m.groups()
            fmt = "%d/%m/%y" if len(date_s.split("/")[-1]) == 2 else "%d/%m/%Y"
            try:
                day = datetime.strptime(date_s, fmt)
            except ValueError:
                continue
            messages.append(
                ChatMessage(day, f"{time_s} {ampm or ''}".strip(), author.strip(), msg.strip())
            )
        elif messages and line and not re.match(r"^\d{1,2}/\d{1,2}/\d{2,4},", line):
            messages[-1].text += "\n" + line
    return messages


def chunk_chat(meta: SourceMeta, text: str) -> list[ChunkData]:
    """Group messages by day; label with the date and the most senior contributing role."""
    b = _Builder(meta)
    by_day: dict[datetime, list[ChatMessage]] = {}
    for msg in parse_whatsapp(text):
        if msg.text in ("<Media omitted>", "This message was deleted"):
            continue
        by_day.setdefault(msg.day, []).append(msg)
    for day, msgs in sorted(by_day.items()):
        groups: list[list[ChatMessage]] = [[]]
        size = 0
        for msg in msgs:
            if size + len(msg.text) > MAX_CHARS and groups[-1]:
                groups.append([])
                size = 0
            groups[-1].append(msg)
            size += len(msg.text) + len(msg.author) + 4
        for group in groups:
            chars: dict[str, int] = {}
            for msg in group:
                role = meta.roles.get(msg.author, "technician")
                chars[role] = chars.get(role, 0) + len(msg.text)
            role = max(chars, key=lambda r: (_ROLE_RANK.get(r, 0) > 0, chars[r]))
            day_s = f"{day.day} {day.strftime('%b')}"
            lines = [
                f"{m.author} ({meta.roles.get(m.author, 'technician')}), {m.time}: {m.text}"
                for m in group
            ]
            body = f"{meta.title}, {day.strftime('%d %b %Y')}\n" + "\n".join(lines)
            b.add(f"{day_s} {group[0].time}", f"Chat {day_s}, {role}", body)
    return b.chunks


def chunk_text(meta: SourceMeta, text: str) -> list[ChunkData]:
    b = _Builder(meta)
    for i, piece in enumerate(_split_long(text.strip())):
        b.add(f"part {i + 1}", meta.label, piece)
    return b.chunks


def chunk_source(meta: SourceMeta, text: str, raw: bytes | None, mime: str) -> list[ChunkData]:
    """Dispatch on source type / MIME type."""
    if mime == "application/pdf" and raw:
        return chunk_pdf(meta, raw)
    if meta.type == "chat" or mime == "text/x-whatsapp":
        return chunk_chat(meta, text)
    if meta.type == "ticket":
        return chunk_ticket(meta, text)
    if meta.type == "captured":  # one reviewed entry, cited as a whole
        return chunk_text(meta, text)
    if mime == "text/markdown" or re.search(r"^#{1,3} ", text, re.M):
        return chunk_markdown(meta, text)
    return chunk_text(meta, text)
