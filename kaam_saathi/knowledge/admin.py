"""Knowledge admin (K11): turn uploads into sources, and report source health.

Uploads are untrusted data: size-limited, decoded as text (or a PDF's text layer), flagged
when they contain instruction-like sentences (which are cut out of what the model sees, K16),
and indexed with the same chunker and citations as the demo sources.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from kaam_saathi import models as m
from kaam_saathi.knowledge.chunking import parse_whatsapp, pdf_pages
from kaam_saathi.knowledge.text import detect_language, language_name
from kaam_saathi.knowledge.untrusted import scan

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 1_000_000
MAX_UPLOADED_SOURCES = 200
TYPES = ("manual", "sop", "ticket", "wiki", "chat")
EXTENSIONS = (".md", ".markdown", ".txt", ".pdf")


class UploadError(ValueError):
    """The upload cannot become a source; the message is shown to the user."""


@dataclass
class Prepared:
    mime: str
    text: str
    raw: bytes | None
    pages: int = 0
    needs_ocr: bool = False


def sniff(filename: str, data: bytes) -> str:
    """MIME type from content first, then the file name."""
    if data[:5] == b"%PDF-":
        return "application/pdf"
    name = filename.lower()
    if name.endswith(".pdf"):
        raise UploadError("the file is named .pdf but is not a PDF")
    if data[:4] in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0") or b"\x00" in data[:4096]:
        raise UploadError("binary files are not supported: upload Markdown, text or PDF")
    text = decode(data)
    if len(parse_whatsapp(text[:20000])) >= 2:
        return "text/x-whatsapp"
    if name.endswith((".md", ".markdown")) or re.search(r"^#{1,3} \S", text, re.M):
        return "text/markdown"
    return "text/plain"


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("utf-8", errors="replace")
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    return "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc")


def prepare(filename: str, data: bytes) -> Prepared:
    if not data:
        raise UploadError("the file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError(f"the file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    if not filename.lower().endswith(EXTENSIONS):
        raise UploadError("upload a .md, .txt (including WhatsApp chat exports) or .pdf file")
    mime = sniff(filename, data)
    if mime == "application/pdf":
        try:
            pages = pdf_pages(data)
        except Exception as exc:
            raise UploadError(f"the PDF could not be read ({exc.__class__.__name__})") from exc
        text = "\n\n".join(pages)
        return Prepared(mime, "", data, len(pages), needs_ocr=len(text.strip()) < 40)
    text = decode(data)
    if len(text) > MAX_TEXT_CHARS:
        raise UploadError(f"the text is longer than {MAX_TEXT_CHARS:,} characters")
    if len(text.strip()) < 20:
        raise UploadError("the file has almost no text")
    return Prepared(mime, text, None)


def slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").upper()
    return s[:24] or "DOC"


def default_label(kind: str, title: str, machine_id: str | None, language: str) -> str:
    lang = "" if language == "en" else f" ({language_name(language)})"
    if kind == "manual":
        return f"Manual {machine_id or title}{lang}"
    if kind == "sop":
        return f"SOP {title}{lang}"
    if kind == "ticket":
        return f"Ticket {title}"
    if kind == "wiki":
        return f"Wiki{lang}: {title}"
    return f"Chat: {title}"


def new_source_id(s: Session, kind: str, title: str) -> str:
    base = f"UP-{kind.upper()}-{slug(title)}"
    sid, n = base, 1
    while s.get(m.Source, sid) is not None:
        n += 1
        sid = f"{base}-{n}"
    return sid


def guess_language(text: str) -> str:
    sample = text[:4000]
    return detect_language(sample) if sample.strip() else "en"


# --------------------------------------------------------------------------- views
def source_row(src: m.Source, chunks: int) -> dict[str, Any]:
    text = src.text or ""
    return {
        "id": src.id,
        "type": src.type,
        "label": src.label,
        "title": src.title,
        "language": src.language,
        "language_name": language_name(src.language),
        "machine_id": src.machine_id,
        "mime": src.mime,
        "owner": src.owner,
        "is_demo": src.is_demo,
        "uploaded": not src.is_demo and src.type != "captured",
        "chunks": chunks,
        "chars": len(text),
        "bytes": len(src.raw) if src.raw else len(text.encode("utf-8")),
        "instruction_like": len(scan(text)),
        "created_at": src.created_at.isoformat() if src.created_at else None,
        "indexed_at": src.indexed_at.isoformat() if src.indexed_at else None,
        "meta": {k: v for k, v in (src.meta or {}).items() if k in ("filename", "pages", "ocr")},
    }


def chunk_counts(s: Session) -> dict[str, int]:
    q = select(m.Chunk.source_id, func.count()).group_by(m.Chunk.source_id)
    return {sid: int(n) for sid, n in s.execute(q).all()}


def health(s: Session, embedder_name: str | None) -> dict[str, Any]:
    counts = chunk_counts(s)
    sources = list(s.scalars(select(m.Source)))
    by_type: dict[str, int] = {}
    by_lang: dict[str, int] = {}
    for x in sources:
        by_type[x.type] = by_type.get(x.type, 0) + 1
        by_lang[x.language] = by_lang.get(x.language, 0) + 1
    total_chunks = sum(counts.values())
    embedded = 0
    if embedder_name:
        q = (
            select(func.count())
            .select_from(m.Chunk)
            .where(m.Chunk.embedding_model == embedder_name)
        )
        embedded = int(s.scalar(q) or 0)
    indexed = [x.indexed_at for x in sources if x.indexed_at]
    problems = []
    for x in sources:
        if x.indexed_at is None:
            problems.append({"id": x.id, "problem": "not indexed yet"})
        elif counts.get(x.id, 0) == 0:
            problems.append({"id": x.id, "problem": "no passages (empty or unreadable)"})
        if scan(x.text or ""):
            problems.append(
                {"id": x.id, "problem": "instruction-like text (cut out for the model)"}
            )
    return {
        "sources": len(sources),
        "uploaded": sum(1 for x in sources if not x.is_demo and x.type != "captured"),
        "by_type": dict(sorted(by_type.items())),
        "by_language": {
            language_name(k): v for k, v in sorted(by_lang.items(), key=lambda kv: -kv[1])
        },
        "chunks": total_chunks,
        "embedded": embedded,
        "embedding_model": embedder_name,
        "last_indexed_at": max(indexed).isoformat() if indexed else None,
        "problems": problems,
    }
