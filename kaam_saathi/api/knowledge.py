"""Knowledge search and passage lookup (citation chips)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from kaam_saathi.api.deps import get_services
from kaam_saathi.knowledge.text import detect_language, language_name
from kaam_saathi.services import Services

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


ServicesDep = Annotated[Services, Depends(get_services)]


@router.get("/search")
async def search(
    services: ServicesDep,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    q_en: Annotated[str | None, Query(max_length=500)] = None,
    machine_id: str | None = None,
    retriever: str | None = None,
    rewrite: bool = False,
) -> dict[str, Any]:
    if rewrite and not q_en:
        q_en = await services.text.rewrite_query_en(q)
    result = services.knowledge.search(q, q_en, machine_id, retriever=retriever)
    return {
        **result.to_tool(),
        "query": q,
        "query_en": q_en,
        "query_language": detect_language(q),
        "retriever": result.retriever,
        "latency_ms": result.latency_ms,
    }


@router.get("/passages/{chunk_id}")
async def passage(
    services: ServicesDep, chunk_id: str, translate_to: str | None = None
) -> dict[str, Any]:
    chunk = services.knowledge.chunk(chunk_id)
    if chunk is None:
        raise HTTPException(404, "passage not found")
    out: dict[str, Any] = {
        "id": chunk.id,
        "cite": chunk.label,
        "source_id": chunk.source_id,
        "type": chunk.source_type,
        "title": chunk.title,
        "anchor": chunk.anchor,
        "language": chunk.language,
        "language_name": language_name(chunk.language),
        "machine_id": chunk.machine_id,
        "safety": chunk.is_safety,
        "text": chunk.text,
    }
    if translate_to:
        out["translation"] = await services.text.translate(chunk.text, translate_to)
        out["translation_language"] = translate_to
    return out
