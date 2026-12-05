"""WebSocket endpoint for live voice sessions (browser <-> server <-> Gemini Live / mock).

Protocol. Client -> server: binary frames are PCM16 mono 16 kHz microphone audio; text
frames are JSON: `start` {mode, machine_id}, `text` {text}, `audio_end`, `image`
{data (base64), mime}, `interrupt`, `undo` {action_id} (card button), `machine`
{machine_id} (selector), `stop`, `ping`. Server -> client: binary frames are PCM16
reply audio at the `output_rate` announced in `ready`; JSON messages: ready, transcript,
citations, tool_call, tool_result, action, approval_decided, interrupted, latency,
turn_complete, mode, limit (a live cap was hit: scripted demo instead), notice,
session_end.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import logging
import uuid
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from kaam_saathi.guards import CapDecision, client_key
from kaam_saathi.live.bridge import LiveBridge
from kaam_saathi.observability import METRICS, event
from kaam_saathi.services import Services
from kaam_saathi.vision import MAX_IMAGE_BYTES

log = logging.getLogger(__name__)
router = APIRouter()


class WebSocketSink:
    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws

    async def send_json(self, message: dict[str, Any]) -> None:
        await self.ws.send_text(json.dumps(message, ensure_ascii=False, default=str))

    async def send_audio(self, pcm16: bytes, rate: int) -> None:
        await self.ws.send_bytes(pcm16)


def new_session_id() -> str:
    return "S-" + uuid.uuid4().hex[:10]


async def _reader(ws: WebSocket, bridge: LiveBridge) -> None:
    while True:
        msg = await ws.receive()
        if msg["type"] == "websocket.disconnect":
            return
        if msg.get("bytes") is not None:
            await bridge.on_audio(msg["bytes"])
            continue
        try:
            data = json.loads(msg.get("text") or "{}")
        except json.JSONDecodeError:
            continue
        kind = data.get("type")
        if kind == "text":
            await bridge.on_text(str(data.get("text", "")))
        elif kind == "audio_end":
            await bridge.on_audio_end()
        elif kind == "interrupt":
            await bridge.on_interrupt()
        elif kind == "undo":
            await bridge.on_undo(str(data.get("action_id", "")))
        elif kind == "machine":
            await bridge.on_machine(data.get("machine_id"))
        elif kind == "image":
            try:
                raw = base64.b64decode(str(data.get("data", "")), validate=True)
            except (binascii.Error, ValueError):
                continue
            if len(raw) <= MAX_IMAGE_BYTES:
                await bridge.on_image(raw, str(data.get("mime", "image/jpeg")))
            else:
                too_big = {"status": "error", "message": "Photo too large (max 6 MB)."}
                await ws.send_text(json.dumps({"type": "vision", "reading": too_big}))
        elif kind == "stop":
            await bridge.close("ended by user")
            return
        elif kind == "ping":
            await ws.send_text(json.dumps({"type": "pong"}))


@router.websocket("/ws/live")
async def live_ws(ws: WebSocket) -> None:
    services: Services = ws.app.state.services
    await ws.accept()
    try:
        start = json.loads(await ws.receive_text())
    except (WebSocketDisconnect, json.JSONDecodeError):
        return
    if start.get("type") != "start":
        await ws.close(code=1003)
        return
    want_live = start.get("mode", "live") == "live"
    adapter = services.live_adapter(want_live)
    session_id = new_session_id()
    client = client_key(ws.client.host if ws.client else None)
    limits = services.bridge_limits()
    refusal: CapDecision | None = None
    reserved = False
    if not adapter.is_mock:
        decision = services.guard.check_and_start(session_id, client)
        if decision.allowed:
            reserved = True
            if decision.max_seconds is not None:
                limits.max_session_s = decision.max_seconds
        else:
            refusal = decision
            adapter = services.mock_live()
            METRICS.inc("ks_cap_refusals_total", {"cap": decision.cap})
            event("live_cap_refused", cap=decision.cap, session_id=session_id, client=client)
    bridge = LiveBridge(
        services.bridge_context(),
        adapter,
        WebSocketSink(ws),
        session_id,
        channel="web",
        limits=limits,
        machine_id=start.get("machine_id") or None,
        client_hash=client,
    )
    try:
        try:
            await bridge.start()
        except Exception as exc:  # Gemini unreachable: fall back to the scripted mock
            log.warning("live connect failed, using scripted mode: %s", exc)
            bridge.adapter = services.mock_live()
            await bridge.start()
            await WebSocketSink(ws).send_json(
                {
                    "type": "mode",
                    "mode": "scripted",
                    "message": "Gemini Live unavailable: scripted demo.",
                }
            )
        if refusal is not None:
            await WebSocketSink(ws).send_json(
                {
                    "type": "limit",
                    "cap": refusal.cap,
                    "mode": "scripted",
                    "message": f"{refusal.message} You are in the scripted demo now: the same "
                    "tools, data and rules, with typed or browser voice input.",
                }
            )
        await _serve(ws, bridge)
    finally:
        if reserved:
            services.guard.end(session_id)


async def _serve(ws: WebSocket, bridge: LiveBridge) -> None:
    reader = asyncio.create_task(_reader(ws, bridge))
    ended = asyncio.create_task(bridge.wait())
    try:
        await asyncio.wait({reader, ended}, return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        await bridge.close("client closed" if reader.done() else bridge.ended or "closed")
        for t in (reader, ended):
            t.cancel()
        with contextlib.suppress(Exception):
            await ws.close()
