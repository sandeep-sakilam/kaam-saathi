"""Knowledge capture (K10): structure a spoken fix, review it, index it, share it as a card."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from kaam_saathi import capture
from kaam_saathi import models as m
from kaam_saathi.api.deps import get_services
from kaam_saathi.db import utcnow
from kaam_saathi.guards import client_key
from kaam_saathi.knowledge.text import detect_language
from kaam_saathi.services import Services, start_indexing

router = APIRouter(tags=["capture"])
ServicesDep = Annotated[Services, Depends(get_services)]

CALLS_PER_IP_HOUR = 20  # structuring and transcription are paid Gemini calls
_calls: dict[str, deque[float]] = defaultdict(deque)
AUDIO_TYPES = ("audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav")


def _allow(request: Request, services: Services) -> None:
    if services.text.is_mock:
        return
    key = client_key(request.client.host if request.client else None)
    q = _calls[key]
    now = time.monotonic()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= CALLS_PER_IP_HOUR:
        raise HTTPException(429, f"at most {CALLS_PER_IP_HOUR} captures per hour")
    q.append(now)


def _machines(services: Services) -> list[dict[str, Any]]:
    return [
        {"id": x.id, "name": x.name, "error_codes": dict(x.error_codes)}
        for x in services.cmms.list_machines()
    ]


class CaptureIn(BaseModel):
    transcript: str = Field(min_length=10, max_length=capture.MAX_TRANSCRIPT_CHARS)
    language: str | None = Field(default=None, max_length=16)
    machine_id: str | None = Field(default=None, max_length=32)
    speaker_role: str = Field(default="senior technician", min_length=2, max_length=60)
    session_id: str | None = Field(default=None, max_length=64)


class DecisionIn(BaseModel):
    approve: bool
    reviewed_by: str = Field(default="Shift supervisor", min_length=1, max_length=120)
    note: str = Field(default="", max_length=500)
    entry: dict[str, Any] | None = None  # reviewer's edits


@router.post("/api/captures/transcribe")
async def transcribe(request: Request, services: ServicesDep, language: str = "hi-en") -> Any:
    """Recorded explanation (body: audio bytes) -> transcript. Needs a Gemini key."""
    if services.text.is_mock:
        raise HTTPException(
            503, "Recording needs a Gemini key; use browser dictation or type the explanation."
        )
    data = await request.body()
    if not data:
        raise HTTPException(400, "send the recording as the request body")
    if len(data) > capture.MAX_AUDIO_BYTES:
        raise HTTPException(413, "recording too large (max 8 MB, about 5 minutes)")
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if mime not in AUDIO_TYPES:
        raise HTTPException(415, "send WebM, Ogg, MP4, MP3 or WAV audio")
    _allow(request, services)
    text = await services.text.transcribe_audio(data, mime, language[:16])
    return {"transcript": text[: capture.MAX_TRANSCRIPT_CHARS], "language": language}


@router.post("/api/captures")
async def create(body: CaptureIn, request: Request, services: ServicesDep) -> Any:
    _allow(request, services)
    transcript = body.transcript.strip()
    language = body.language or detect_language(transcript)
    machine_id = (body.machine_id or "").strip().upper() or services.knowledge.infer_machine(
        transcript
    )
    entry = await capture.structure(
        services.text, transcript, language, machine_id, _machines(services)
    )
    with services.db.session() as s:
        fix = m.CapturedFix(
            session_id=body.session_id,
            machine_id=entry.get("machine_id") or None,
            speaker_role=body.speaker_role.strip(),
            language=entry["language"],
            transcript=transcript,
            entry_json=entry,
        )
        s.add(fix)
        s.flush()
        out = capture.view(fix)
    services.bus.publish("console", {"type": "capture", "capture": out})
    return out


@router.get("/api/captures")
def list_captures(services: ServicesDep, status: str | None = None) -> list[dict[str, Any]]:
    with services.db.session() as s:
        q = select(m.CapturedFix).order_by(m.CapturedFix.id.desc())
        if status:
            q = q.where(m.CapturedFix.status == status)
        return [capture.view(x) for x in s.scalars(q.limit(100))]


def _get(services: Services, capture_id: int) -> dict[str, Any]:
    with services.db.session() as s:
        fix = s.get(m.CapturedFix, capture_id)
        if fix is None:
            raise HTTPException(404, "captured fix not found")
        return capture.view(fix)


@router.get("/api/captures/{capture_id}")
def get_capture(services: ServicesDep, capture_id: int) -> dict[str, Any]:
    return _get(services, capture_id)


@router.post("/api/captures/{capture_id}/decision")
def decide(services: ServicesDep, capture_id: int, body: DecisionIn) -> dict[str, Any]:
    if not body.approve and not body.note.strip():
        raise HTTPException(422, "give a reason to reject")
    machine_ids = {x.id for x in services.cmms.list_machines()}
    with services.db.session() as s:
        fix = s.get(m.CapturedFix, capture_id)
        if fix is None:
            raise HTTPException(404, "captured fix not found")
        if fix.status != "pending":
            raise HTTPException(409, f"already {fix.status}")
        if body.entry is not None:
            fix.entry_json = capture.normalise_entry(body.entry, fix.language, machine_ids)
        fix.reviewed_by = body.reviewed_by.strip()
        fix.reviewed_at = utcnow()
        if body.approve:
            if not fix.entry_json.get("machine_id"):
                raise HTTPException(422, "choose the machine before approving")
            if not fix.entry_json["en"]["steps"]:
                raise HTTPException(422, "the entry has no steps")
            fix.status = "approved"
            fix.machine_id = fix.entry_json["machine_id"]
            src = capture.to_source(fix)
            s.merge(src)
            fix.source_id = src.id
        else:
            fix.status = "rejected"
            fix.entry_json = {**fix.entry_json, "review_note": body.note.strip()}
        s.flush()
        out = capture.view(fix)
    if body.approve:
        # Searchable at once: chunk now; embeddings follow in the background.
        start_indexing(services, background=services.settings.app_env != "test")
    services.bus.publish("console", {"type": "capture_decided", "capture": out})
    return out


@router.get("/api/captures/{capture_id}/card.pdf")
def card_pdf(request: Request, services: ServicesDep, capture_id: int) -> Response:
    with services.db.session() as s:
        fix = s.get(m.CapturedFix, capture_id)
        if fix is None or fix.status != "approved":
            raise HTTPException(404, "no approved fix card with this id")
        url = str(request.base_url).rstrip("/") + f"/captures/{capture_id}/card"
        pdf = capture.card_pdf(fix, "Sri Venkateswara Precision Components (demo)", url)
    return Response(
        pdf.data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="fix-card-{capture_id}.pdf"'},
    )


def card_context(services: Services, capture_id: int) -> dict[str, Any]:
    return _get(services, capture_id)
