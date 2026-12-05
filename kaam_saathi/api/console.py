"""Supervisor console data: metrics, live sessions and a Server-Sent Events feed."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from kaam_saathi import metrics
from kaam_saathi.api.deps import get_services
from kaam_saathi.services import Services

router = APIRouter(prefix="/api")
ServicesDep = Annotated[Services, Depends(get_services)]

HEARTBEAT_S = 15.0


@router.get("/metrics/summary")
def metrics_summary(services: ServicesDep, hours: int = Query(24, ge=1, le=24 * 90)) -> Any:
    with services.db.session() as s:
        out = metrics.summary(s, hours=hours)
    out["sessions"]["live_now"] = len(services.active_sessions)
    return out


@router.get("/sessions/active")
def active_sessions(services: ServicesDep) -> list[dict[str, Any]]:
    return list(services.active_sessions.values())


def _sse(message: dict[str, Any]) -> str:
    return f"data: {json.dumps(message, ensure_ascii=False, default=str)}\n\n"


@router.get("/console/stream")
async def console_stream(
    request: Request, services: ServicesDep, limit: int = Query(0, ge=0, le=1000)
) -> StreamingResponse:
    """Everything published on the `console` topic, as SSE. `limit` ends the stream early
    (tests); browsers reconnect on their own if the connection drops."""

    async def events() -> AsyncIterator[str]:
        async with services.bus.subscribe("console") as queue:
            yield "retry: 3000\n\n"
            yield _sse({"type": "hello", "live_now": len(services.active_sessions)})
            sent = 0
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), HEARTBEAT_S)
                except TimeoutError:
                    if await request.is_disconnected():
                        return
                    yield ": keep-alive\n\n"
                    continue
                yield _sse(message)
                sent += 1
                if limit and sent >= limit:
                    return

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
