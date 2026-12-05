"""Photos (K09): read a photo, and attach a photo to a work order.

Reading is stateless: the bytes are read in memory and dropped. Only a photo the technician
attaches to a work order is stored, re-encoded without metadata.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select

from kaam_saathi import models as m
from kaam_saathi.api.deps import get_services
from kaam_saathi.guards import client_key
from kaam_saathi.services import Services
from kaam_saathi.timefmt import ist
from kaam_saathi.vision import (
    ATTACH_MAX_PER_WO,
    MAX_IMAGE_BYTES,
    prepare_attachment,
    sniff_mime,
)

router = APIRouter(prefix="/api", tags=["vision"])
ServicesDep = Annotated[Services, Depends(get_services)]

READS_PER_IP_HOUR = 30
_reads: dict[str, deque[float]] = defaultdict(deque)


def _allow_read(key: str, now: float | None = None) -> bool:
    now = time.monotonic() if now is None else now
    q = _reads[key]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= READS_PER_IP_HOUR:
        return False
    q.append(now)
    return True


async def _image_body(request: Request) -> tuple[bytes, str]:
    data = await request.body()
    if not data:
        raise HTTPException(400, "send the photo as the request body")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "photo too large (max 6 MB)")
    mime = sniff_mime(data, request.headers.get("content-type", ""))
    if mime is None:
        raise HTTPException(415, "not a JPEG, PNG, WebP or HEIC photo")
    return data, mime


@router.post("/vision/read")
async def read_photo(request: Request, services: ServicesDep) -> dict[str, Any]:
    """Read an error display, nameplate or part from a photo (body: the image bytes)."""
    data, mime = await _image_body(request)
    if not services.text.is_mock:  # real Gemini calls cost money: cap per client
        key = client_key(request.client.host if request.client else None)
        if not _allow_read(key):
            raise HTTPException(429, f"at most {READS_PER_IP_HOUR} photo reads per hour")
    reading = await services.read_image(data, mime)
    return reading.to_json()


def photo_view(p: m.WorkOrderPhoto) -> dict[str, Any]:
    return {
        "id": p.id,
        "work_order_id": p.work_order_id,
        "url": f"/api/photos/{p.id}",
        "width": p.width,
        "height": p.height,
        "bytes": len(p.data),
        "caption": p.caption,
        "created_at": ist(p.created_at),
    }


@router.post("/work-orders/{wo_id}/photos", status_code=201)
async def attach_photo(
    wo_id: int,
    request: Request,
    services: ServicesDep,
    caption: str = "",
    session_id: str | None = None,
) -> dict[str, Any]:
    """Attach a photo to a work order (body: the image bytes). Stored without metadata."""
    data, _mime = await _image_body(request)
    try:
        jpeg, width, height = prepare_attachment(data)
    except ValueError as exc:
        raise HTTPException(415, str(exc)) from exc
    with services.db.session() as s:
        wo = s.get(m.WorkOrder, wo_id)
        if wo is None:
            raise HTTPException(404, f"work order WO-{wo_id} not found")
        if wo.status in ("closed", "cancelled"):
            raise HTTPException(409, f"WO-{wo_id} is {wo.status}")
        count = s.scalar(
            select(func.count()).where(m.WorkOrderPhoto.work_order_id == wo_id)
        )  # fmt: skip
        if (count or 0) >= ATTACH_MAX_PER_WO:
            raise HTTPException(409, f"at most {ATTACH_MAX_PER_WO} photos per work order")
        photo = m.WorkOrderPhoto(
            work_order_id=wo_id,
            data=jpeg,
            width=width,
            height=height,
            caption=caption.strip()[:300],
            session_id=(session_id or "")[:64] or None,
        )
        s.add(photo)
        s.add(m.Event(session_id=photo.session_id, kind="photo_attached",
                      detail={"work_order": f"WO-{wo_id}", "bytes": len(jpeg)}))  # fmt: skip
        s.commit()
        view = photo_view(photo)
    services.bus.publish("console", {"type": "photo_attached", "work_order": f"WO-{wo_id}"})
    return view


@router.get("/work-orders/{wo_id}/photos")
def list_photos(wo_id: int, services: ServicesDep) -> list[dict[str, Any]]:
    with services.db.session() as s:
        q = (
            select(m.WorkOrderPhoto)
            .where(m.WorkOrderPhoto.work_order_id == wo_id)
            .order_by(m.WorkOrderPhoto.id)
        )
        return [photo_view(p) for p in s.scalars(q)]


@router.get("/photos/{photo_id}")
def get_photo(photo_id: int, services: ServicesDep) -> Response:
    with services.db.session() as s:
        p = s.get(m.WorkOrderPhoto, photo_id)
        if p is None:
            raise HTTPException(404, "photo not found")
        return Response(
            p.data, media_type=p.mime, headers={"Cache-Control": "private, max-age=3600"}
        )
