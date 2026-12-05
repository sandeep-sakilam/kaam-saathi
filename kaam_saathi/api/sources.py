"""Knowledge admin API (K11): upload, list, preview, delete and re-index sources; health."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from pathlib import PurePath
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import func, select

from kaam_saathi import models as m
from kaam_saathi.api.deps import get_services
from kaam_saathi.guards import client_key
from kaam_saathi.knowledge import admin
from kaam_saathi.knowledge.chunking import pdf_pages
from kaam_saathi.knowledge.untrusted import scan
from kaam_saathi.services import Services, start_indexing

router = APIRouter(prefix="/api/sources", tags=["knowledge admin"])
ServicesDep = Annotated[Services, Depends(get_services)]

UPLOADS_PER_IP_HOUR = 30
PREVIEW_CHARS = 600
_uploads: dict[str, deque[float]] = defaultdict(deque)


def _allow_upload(request: Request) -> None:
    key = client_key(request.client.host if request.client else None)
    q = _uploads[key]
    now = time.monotonic()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= UPLOADS_PER_IP_HOUR:
        raise HTTPException(429, f"at most {UPLOADS_PER_IP_HOUR} uploads per hour")
    q.append(now)


def _reindex(services: Services) -> None:
    start_indexing(services, background=services.settings.app_env != "test")


def _detail(services: Services, source_id: str, preview: int = 40) -> dict[str, Any]:
    with services.db.session() as s:
        src = s.get(m.Source, source_id)
        if src is None:
            raise HTTPException(404, "source not found")
        chunks = list(
            s.scalars(
                select(m.Chunk).where(m.Chunk.source_id == source_id).order_by(m.Chunk.ordinal)
            )
        )
        out = admin.source_row(src, len(chunks))
        out["passages"] = [
            {
                "id": c.id,
                "cite": c.label,
                "anchor": c.anchor,
                "safety": "safety" in (c.tags or []),
                "chars": len(c.text),
                "instruction_like": len(scan(c.text)),
                "text": c.text[:PREVIEW_CHARS] + ("…" if len(c.text) > PREVIEW_CHARS else ""),
            }
            for c in chunks[:preview]
        ]
        return out


@router.get("")
def list_sources(services: ServicesDep, type: str | None = None) -> list[dict[str, Any]]:
    with services.db.session() as s:
        counts = admin.chunk_counts(s)
        q = select(m.Source).order_by(m.Source.is_demo, m.Source.created_at.desc(), m.Source.id)
        if type:
            q = q.where(m.Source.type == type)
        return [admin.source_row(x, counts.get(x.id, 0)) for x in s.scalars(q)]


@router.get("/health")
def source_health(services: ServicesDep) -> dict[str, Any]:
    with services.db.session() as s:
        out = admin.health(s, services.embedder.name if services.embedder else None)
    out["index_version"] = services.knowledge.version
    out["retriever"] = services.knowledge.retriever_name
    return out


@router.post("")
async def upload(
    request: Request,
    services: ServicesDep,
    file: Annotated[UploadFile, File()],
    type: Annotated[str, Form()],
    title: Annotated[str, Form(max_length=200)] = "",
    machine_id: Annotated[str, Form(max_length=32)] = "",
    language: Annotated[str, Form(max_length=16)] = "",
    label: Annotated[str, Form(max_length=200)] = "",
    senior_authors: Annotated[str, Form(max_length=500)] = "",
) -> dict[str, Any]:
    """Upload a manual, SOP, ticket, wiki page (Markdown, text or PDF) or a WhatsApp chat export
    (.txt), set its type, machine and language; it is chunked and searchable at once."""
    if type not in admin.TYPES:
        raise HTTPException(422, f"type must be one of {', '.join(admin.TYPES)}")
    machine = machine_id.strip().upper() or None
    if machine and machine not in {x.id for x in services.cmms.list_machines()}:
        raise HTTPException(422, f"unknown machine {machine}")
    _allow_upload(request)
    filename = PurePath(file.filename or "upload.txt").name[:120]
    data = await file.read(admin.MAX_UPLOAD_BYTES + 1)
    try:
        prep = admin.prepare(filename, data)
    except admin.UploadError as exc:
        raise HTTPException(422, str(exc)) from exc
    meta: dict[str, Any] = {"filename": filename}
    if prep.mime == "application/pdf":
        meta["pages"] = prep.pages
        if prep.needs_ocr:
            if services.text.is_mock:
                raise HTTPException(
                    422,
                    "this PDF has no text layer (a scan); reading scans needs a Gemini key. "
                    "Upload a PDF with text, or the text as Markdown.",
                )
            prep.text = await services.text.transcribe_pdf(data)
            prep.mime = "text/markdown"
            meta["ocr"] = services.text.name
    if type == "chat" and prep.mime != "text/x-whatsapp":
        raise HTTPException(422, "a chat must be a WhatsApp text export (date, time - name: text)")
    if prep.mime == "text/x-whatsapp" and type != "chat":
        type = "chat"
    seniors = [x.strip() for x in senior_authors.split(",") if x.strip()]
    if seniors:
        meta["roles"] = {name: "senior technician" for name in seniors[:20]}
    text_for_lang = "\n".join(pdf_pages(data)) if prep.mime == "application/pdf" else prep.text
    with services.db.session() as s:
        uploaded = s.scalar(
            select(func.count()).select_from(m.Source).where(m.Source.is_demo.is_(False))
        )
        if (uploaded or 0) >= admin.MAX_UPLOADED_SOURCES:
            raise HTTPException(409, "too many uploaded sources: delete some or reset the demo")
        lang = language.strip() or admin.guess_language(text_for_lang)
        name = title.strip() or PurePath(filename).stem.replace("_", " ").replace("-", " ")
        src = m.Source(
            id=admin.new_source_id(s, type, name),
            type=type,
            label=label.strip() or admin.default_label(type, name, machine, lang),
            title=name[:300],
            language=lang,
            machine_id=machine,
            uri=f"uploads/{filename}",
            owner="uploaded",
            tags=["uploaded"],
            mime=prep.mime,
            text=prep.text,
            raw=prep.raw,
            meta=meta,
            is_demo=False,
        )
        s.add(src)
        n = services.knowledge.index_source(s, src)
        if n == 0:
            raise HTTPException(422, "no passages could be made from this file")
        source_id = src.id
    _reindex(services)
    services.bus.publish("console", {"type": "source", "action": "uploaded", "id": source_id})
    return _detail(services, source_id)


@router.get("/{source_id}")
def get_source(services: ServicesDep, source_id: str) -> dict[str, Any]:
    return _detail(services, source_id)


@router.delete("/{source_id}")
def delete_source(services: ServicesDep, source_id: str) -> dict[str, Any]:
    with services.db.session() as s:
        src = s.get(m.Source, source_id)
        if src is None:
            raise HTTPException(404, "source not found")
        for c in s.scalars(select(m.Chunk).where(m.Chunk.source_id == source_id)):
            s.delete(c)
        if src.type == "captured":
            for fix in s.scalars(select(m.CapturedFix).where(m.CapturedFix.source_id == source_id)):
                fix.status = "unpublished"
                fix.source_id = None
        s.delete(src)
    services.knowledge.reload()
    services.bus.publish("console", {"type": "source", "action": "deleted", "id": source_id})
    return {"deleted": source_id}


@router.post("/{source_id}/reindex")
def reindex_source(services: ServicesDep, source_id: str) -> dict[str, Any]:
    with services.db.session() as s:
        src = s.get(m.Source, source_id)
        if src is None:
            raise HTTPException(404, "source not found")
        services.knowledge.index_source(s, src)
    _reindex(services)
    return _detail(services, source_id)


@router.post("/reindex")
def reindex_all(services: ServicesDep) -> dict[str, Any]:
    t0 = time.perf_counter()
    n = services.knowledge.reindex_all()
    _reindex(services)
    return {"chunks": n, "seconds": round(time.perf_counter() - t0, 2)}
