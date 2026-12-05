"""Live session bridge: client (browser or phone) <-> live model (Gemini Live or mock).

The bridge owns one conversation:
- forwards client audio/text/images to the model and model audio/text to the client;
- executes tool calls with the real tools (in a worker thread) and answers the model;
- pushes action cards, citations, approvals and per-turn latency to the client;
- relays supervisor decisions into the model so it tells the technician by voice;
- enforces session limits (10 minutes, 90 s of silence) and reconnects with session
  resumption on `go_away`/drop, falling back to the scripted mock if Gemini fails.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import statistics
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from kaam_saathi import models as m
from kaam_saathi.db import utcnow
from kaam_saathi.knowledge.text import detect_language, language_name
from kaam_saathi.live.adapter import LiveAdapter, LiveConfig, LiveSession
from kaam_saathi.live.events import (
    AudioOut,
    GoAway,
    InputTranscript,
    Interrupted,
    LiveError,
    ResumptionHandle,
    TextOut,
    ToolCall,
    ToolCallCancelled,
    TurnComplete,
    Usage,
)
from kaam_saathi.observability import METRICS, event
from kaam_saathi.vision import Reading, reading_notice, sniff_mime

log = logging.getLogger(__name__)

SPEECH_RMS = 500  # PCM16 RMS above which a chunk counts as voice activity


class ClientSink(Protocol):
    async def send_json(self, message: dict[str, Any]) -> None: ...

    async def send_audio(self, pcm16: bytes, rate: int) -> None: ...


@dataclass
class TurnStats:
    user_end: float | None = None
    first_reply: float | None = None
    tools_ms: float = 0.0
    tool_calls: int = 0
    user_text: str = ""
    agent_text: str = ""
    language: str | None = None
    user_logged: bool = False


@dataclass
class BridgeLimits:
    max_session_s: float = 600
    idle_s: float = 90
    reconnect_attempts: int = 3


@dataclass
class BridgeContext:
    """What the bridge needs from the app (kept small so phone and web share it)."""

    tools_call: Callable[[str, str, dict[str, Any]], dict[str, Any]]
    db_session: Callable[[], Any]
    subscribe: Callable[..., Any]
    system_instruction: Callable[[], str]
    tool_specs: list[dict[str, Any]]
    fallback_adapter: Callable[[], LiveAdapter]
    on_end: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None
    # Console feed: publish(topic, message); active-session registry shared with the app.
    publish: Callable[[str, dict[str, Any]], Any] | None = None
    active: dict[str, dict[str, Any]] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    # Photo reader (K09): bytes + mime -> Reading. None means photos cannot be read.
    read_image: Callable[[bytes, str], Awaitable[Reading]] | None = None


MAX_PHOTOS_PER_SESSION = 20


class LiveBridge:
    def __init__(
        self,
        ctx: BridgeContext,
        adapter: LiveAdapter,
        sink: ClientSink,
        session_id: str,
        channel: str = "web",
        limits: BridgeLimits | None = None,
        machine_id: str | None = None,
        client_hash: str | None = None,
    ) -> None:
        self.ctx = ctx
        self.client_hash = client_hash
        self.adapter = adapter
        self.sink = sink
        self.session_id = session_id
        self.channel = channel
        self.limits = limits or BridgeLimits()
        self.machine_id = machine_id
        self.photos = 0
        self.live: LiveSession | None = None
        self.handle: str | None = None
        self.turn = TurnStats()
        self.latencies: list[float] = []
        self.languages: list[str] = []
        self.started = time.monotonic()
        self.last_activity = time.monotonic()
        self.tokens = 0
        self.ended: str | None = None
        self._tasks: list[asyncio.Task[Any]] = []
        self._send_lock = asyncio.Lock()
        self._done = asyncio.Event()

    @property
    def mode(self) -> str:
        return "scripted" if self.adapter.is_mock else "live"

    # ----------------------------------------------------------------- lifecycle
    async def start(self) -> None:
        with self.ctx.db_session() as s:
            if s.get(m.SessionRecord, self.session_id) is None:
                s.add(
                    m.SessionRecord(
                        id=self.session_id,
                        channel="scripted"
                        if self.adapter.is_mock and self.channel == "web"
                        else self.channel,
                        languages_seen=[],
                        client_hash=self.client_hash,
                    )
                )
        await self._connect()
        self._tasks = [
            asyncio.create_task(self._pump(), name="live-pump"),
            asyncio.create_task(self._bus(), name="live-bus"),
            asyncio.create_task(self._watchdog(), name="live-watchdog"),
        ]
        await self._send(
            {
                "type": "ready",
                "session_id": self.session_id,
                "mode": self.mode,
                "model": self.adapter.model,
                "output_rate": self.live.output_rate if self.live else 0,
                "limits": {
                    "max_session_s": self.limits.max_session_s,
                    "idle_s": self.limits.idle_s,
                },
            }
        )
        self.ctx.active[self.session_id] = self.info()
        self._console({"type": "session_start", "session": self.info()})
        METRICS.inc("ks_sessions_total", {"channel": self.channel, "mode": self.mode})
        event("session_start", session_id=self.session_id, channel=self.channel, mode=self.mode,
              model=self.adapter.model)  # fmt: skip

    def info(self) -> dict[str, Any]:
        """What the console shows for a live session."""
        return {
            "id": self.session_id,
            "channel": self.channel,
            "mode": self.mode,
            "machine_id": self.machine_id,
            "languages": sorted(set(self.languages)),
            "turns": len(self.latencies),
            "started_s_ago": round(time.monotonic() - self.started),
        }

    def _console(self, message: dict[str, Any]) -> None:
        if self.ctx.publish is not None:
            with contextlib.suppress(Exception):
                self.ctx.publish("console", message)

    async def _connect(self) -> None:
        instruction = self.ctx.system_instruction()
        if self.machine_id:
            instruction += f"\n\nThe technician selected machine {self.machine_id} in the app."
        config = LiveConfig(
            session_id=self.session_id,
            system_instruction=instruction,
            tools=self.ctx.tool_specs,
            resumption_handle=self.handle,
        )
        self.live = await self.adapter.connect(config)

    async def wait(self) -> None:
        await self._done.wait()

    async def close(self, reason: str = "closed") -> None:
        if self.ended:
            return
        self.ended = reason
        current = asyncio.current_task()
        for t in self._tasks:
            if t is not current:
                t.cancel()
        if self.live is not None:
            with contextlib.suppress(Exception):
                await self.live.close()
        with contextlib.suppress(Exception):
            await self._send({"type": "session_end", "reason": reason})
        summary = self.summary()
        with contextlib.suppress(Exception), self.ctx.db_session() as s:
            rec = s.get(m.SessionRecord, self.session_id)
            if rec is not None:
                rec.ended_at = utcnow()
                rec.end_reason = reason[:60]
                rec.languages_seen = sorted(set(rec.languages_seen or []) | set(self.languages))
            s.add(m.Event(session_id=self.session_id, kind="session_end", detail=summary))
        self.ctx.active.pop(self.session_id, None)
        self._console({"type": "session_end", "session_id": self.session_id, "summary": summary})
        event("session_end", session_id=self.session_id, **summary)
        if self.ctx.on_end is not None:
            with contextlib.suppress(Exception):
                await self.ctx.on_end(self.session_id, summary)
        self._done.set()

    def summary(self) -> dict[str, Any]:
        return {
            "reason": self.ended,
            "mode": self.mode,
            "channel": self.channel,
            "duration_s": round(time.monotonic() - self.started, 1),
            "turns": len(self.latencies),
            "median_latency_ms": round(statistics.median(self.latencies))
            if self.latencies
            else None,
            "languages": sorted(set(self.languages)),
            "tokens": self.tokens,
        }

    # ------------------------------------------------------------- client input
    async def on_audio(self, pcm16: bytes) -> None:
        if self.live is None or self.ended:
            return
        if _rms(pcm16) > SPEECH_RMS:
            self.last_activity = time.monotonic()
            self.turn.user_end = None  # still speaking
            self._last_voice = time.monotonic()
        await self.live.send_audio(pcm16)

    async def on_audio_end(self) -> None:
        self.turn.user_end = time.monotonic()
        self.last_activity = time.monotonic()
        if self.live is not None:
            await self.live.send_audio_end()

    async def on_text(self, text: str) -> None:
        text = text.strip()[:1000]
        if not text or self.live is None or self.ended:
            return
        self.last_activity = time.monotonic()
        self._new_turn()
        self.turn.user_end = time.monotonic()
        self.turn.user_text = text
        self.turn.user_logged = True
        lang = detect_language(text)
        self.turn.language = lang
        self._seen(lang)
        await self._send(
            {"type": "transcript", "role": "user", "text": text, "final": True, "language": lang,
             "language_name": language_name(lang)}
        )  # fmt: skip
        self._log_utterance("user", text, lang)
        await self.live.send_text(text)

    async def on_image(self, data: bytes, mime_type: str) -> Reading | None:
        """A photo from the camera or an upload (K09): read it, show the reading, and have the
        agent confirm it before searching. The image stays in memory and is not stored."""
        if self.live is None or self.ended:
            return None
        self.last_activity = time.monotonic()
        mime = sniff_mime(data, mime_type)
        self.photos += 1
        if mime is None:
            reading = Reading(status="error", message="That file is not a photo.")
        elif self.photos > MAX_PHOTOS_PER_SESSION:
            mime = None  # nothing goes to the model either
            reading = Reading(status="error", message="Photo limit for this session reached.")
        elif self.ctx.read_image is None:
            reading = Reading(status="unread", message="Photos cannot be read here.")
        else:
            reading = await self.ctx.read_image(data, mime)
        self._new_turn()
        self.turn.user_end = time.monotonic()
        await self._send({"type": "vision", "reading": reading.to_json()})
        self._record("photo", {"status": reading.status, "summary": reading.summary,
                               "source": reading.source, "bytes": len(data)})  # fmt: skip
        self._console({"type": "photo", "session_id": self.session_id,
                       "summary": reading.summary, "status": reading.status})  # fmt: skip
        send_event = getattr(self.live, "send_event_notice", None)
        if send_event is not None:
            await send_event({"type": "photo", "reading": reading.to_json()})
        else:
            if mime is not None:  # the Live model sees the frame too
                with contextlib.suppress(Exception):
                    await self.live.send_image(data, mime)
            await self.live.send_notice(reading_notice(reading))
        return reading

    async def on_interrupt(self) -> None:
        """Client barge-in (button or new speech in scripted mode)."""
        if self.live is not None:
            await self.live.interrupt()

    async def on_undo(self, action_id: str) -> dict[str, Any]:
        """The Undo button on an action card: undo now, then let the agent acknowledge it."""
        action_id = str(action_id).strip()[:20]
        if not action_id or self.ended:
            return {"ok": False, "error": "no session"}
        self.last_activity = time.monotonic()
        result = await asyncio.to_thread(
            self.ctx.tools_call, self.session_id, "undo_action", {"action_id": action_id}
        )
        await self._send(
            {"type": "tool_result", "name": "undo_action", "ok": result.get("ok", True),
             "error": result.get("error"), "source": "button"}
        )  # fmt: skip
        if self.live is not None:
            send_event = getattr(self.live, "send_event_notice", None)
            if send_event is not None:
                await send_event({"type": "undo_done", "action_id": action_id, "result": result})
            else:
                what = result.get("message") or result.get("error") or result.get("status")
                await self.live.send_notice(
                    f"The technician pressed Undo on action {action_id} in the app. Result: "
                    f"{what}. Do not call undo_action again; confirm briefly in their language."
                )
        return result

    async def on_machine(self, machine_id: str | None) -> None:
        """Machine picked in the app's selector: context for the agent, no reply needed."""
        self.machine_id = (machine_id or "").strip()[:20] or None
        if self.live is None or not self.machine_id:
            return
        send_event = getattr(self.live, "send_event_notice", None)
        if send_event is not None:
            await send_event({"type": "machine", "machine_id": self.machine_id})
        else:
            await self.live.send_notice(
                f"The technician selected machine {self.machine_id} in the app. "
                "Use it as the machine unless they say otherwise. Do not reply to this notice."
            )

    async def notify_model(self, text: str) -> None:
        if self.live is not None:
            await self.live.send_notice(text)

    # ---------------------------------------------------------------- model loop
    async def _pump(self) -> None:
        attempts = 0
        while not self.ended:
            assert self.live is not None
            reconnect = False
            try:
                async for event in self.live.events():
                    if isinstance(event, LiveError):
                        log.warning("live error (%s): %s", self.session_id, event.message)
                        reconnect = True
                        break
                    if isinstance(event, GoAway):
                        reconnect = True
                        break
                    await self._handle(event)
                    attempts = 0
                else:
                    if not self.ended and not self.adapter.is_mock:
                        reconnect = True
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("live pump failed")
                reconnect = True
                await self._send({"type": "notice", "level": "warn", "message": str(exc)[:200]})
            if self.ended:
                return
            if not reconnect:
                await self.close("model closed")
                return
            attempts += 1
            if attempts <= self.limits.reconnect_attempts and not self.adapter.is_mock:
                await self._send({"type": "notice", "level": "info", "message": "Reconnecting…"})
                with contextlib.suppress(Exception):
                    await self.live.close()
                try:
                    await asyncio.sleep(min(2**attempts * 0.25, 4))
                    await self._connect()
                    self._record(
                        "live_reconnect", {"attempt": attempts, "resumed": bool(self.handle)}
                    )
                    continue
                except Exception as exc:
                    log.warning("reconnect %d failed: %s", attempts, exc)
                    if attempts < self.limits.reconnect_attempts:
                        continue
            await self._fallback("Gemini Live is unavailable")
            if self.adapter.is_mock and self.ended is None:
                continue
            return

    async def _fallback(self, reason: str) -> None:
        """Switch to the scripted mock so the technician is never left without an agent."""
        if self.adapter.is_mock:
            await self.close(reason)
            return
        with contextlib.suppress(Exception):
            if self.live is not None:
                await self.live.close()
        self.adapter = self.ctx.fallback_adapter()
        self.handle = None
        await self._connect()
        self._record("live_fallback", {"reason": reason})
        METRICS.inc("ks_live_fallbacks_total")
        event("live_fallback", level=logging.WARNING, session_id=self.session_id, reason=reason)
        await self._send(
            {"type": "mode", "mode": "scripted", "model": self.adapter.model,
             "message": f"{reason}: switched to scripted demo mode."}
        )  # fmt: skip
        # Say it, in the technician's language, so nobody is left waiting in silence.
        send_event = getattr(self.live, "send_event_notice", None)
        if send_event is not None:
            lang = self.languages[-1] if self.languages else None
            with contextlib.suppress(Exception):
                await send_event({"type": "fallback", "reason": reason, "language": lang})

    async def _handle(self, event: Any) -> None:
        if isinstance(event, AudioOut):
            self._first_reply()
            self.last_activity = time.monotonic()
            await self.sink.send_audio(event.data, self.live.output_rate if self.live else 24000)
        elif isinstance(event, TextOut):
            self._first_reply()
            self.last_activity = time.monotonic()
            self.turn.agent_text += event.text
            msg: dict[str, Any] = {"type": "transcript", "role": "agent", "text": event.text,
                                   "final": False, "delta": True}  # fmt: skip
            if event.speak:
                msg["speak"] = True
                msg["language"] = event.language
            await self._send(msg)
        elif isinstance(event, InputTranscript):
            self.last_activity = time.monotonic()
            if self.turn.first_reply is not None:
                self._new_turn()
            self.turn.user_text += event.text
            lang = event.language or detect_language(self.turn.user_text)
            self.turn.language = lang
            await self._send(
                {"type": "transcript", "role": "user", "text": event.text, "final": event.final,
                 "delta": True, "language": lang, "language_name": language_name(lang)}
            )  # fmt: skip
        elif isinstance(event, ToolCall):
            await self._tool_call(event)
        elif isinstance(event, ToolCallCancelled):
            await self._send({"type": "tool_cancelled", "ids": event.ids})
        elif isinstance(event, Interrupted):
            self._record("interruption", {})
            METRICS.inc("ks_interruptions_total", {"mode": self.mode})
            await self._send({"type": "interrupted"})
            self._finish_turn(interrupted=True)
        elif isinstance(event, TurnComplete):
            await self._turn_complete()
        elif isinstance(event, ResumptionHandle):
            self.handle = event.handle
        elif isinstance(event, Usage):
            self.tokens = max(self.tokens, event.total_tokens)

    async def _tool_call(self, event: ToolCall) -> None:
        responses: list[tuple[str, str, dict[str, Any]]] = []
        for fc in event.calls:
            await self._send({"type": "tool_call", "name": fc.name, "args": fc.args})
            t0 = time.perf_counter()
            result = await asyncio.to_thread(self.ctx.tools_call, self.session_id, fc.name, fc.args)
            ms = (time.perf_counter() - t0) * 1000
            self.turn.tools_ms += ms
            self.turn.tool_calls += 1
            await self._send(
                {"type": "tool_result", "name": fc.name, "ok": result.get("ok", True),
                 "latency_ms": round(ms, 1), "error": result.get("error")}
            )  # fmt: skip
            if fc.name == "search_knowledge":
                await self._send(
                    {
                        "type": "citations",
                        "found": result.get("found", False),
                        "machine_id": result.get("machine_id"),
                        "passages": [
                            {
                                k: p.get(k)
                                for k in ("id", "source_id", "cite", "type", "language", "safety")
                            }
                            for p in result.get("passages", [])
                        ],
                    }
                )
                if result.get("machine_id"):
                    self.machine_id = result["machine_id"]
            responses.append((fc.id, fc.name, result))
        if self.live is not None:
            await self.live.send_tool_responses(responses)

    # -------------------------------------------------------------- turn metrics
    def _new_turn(self) -> None:
        if self.turn.first_reply is not None or self.turn.agent_text:
            self._finish_turn()
        self.turn = TurnStats()

    def _first_reply(self) -> None:
        if self.turn.first_reply is None:
            self.turn.first_reply = time.monotonic()
            if self.turn.user_end is None:
                self.turn.user_end = getattr(self, "_last_voice", None)

    async def _turn_complete(self) -> None:
        stats = self._finish_turn()
        if stats is not None:
            await self._send(stats)
        await self._send({"type": "turn_complete"})

    def _finish_turn(self, interrupted: bool = False) -> dict[str, Any] | None:
        t = self.turn
        out: dict[str, Any] | None = None
        if t.user_text.strip() and not t.user_logged:
            lang = t.language or detect_language(t.user_text)
            self._seen(lang)
            self._log_utterance("user", t.user_text.strip(), lang)
        if t.agent_text.strip():
            self._log_utterance("agent", t.agent_text.strip(), None)
        if t.first_reply is not None and t.user_end is not None:
            latency = max(0.0, (t.first_reply - t.user_end) * 1000)
            self.latencies.append(latency)
            out = {
                "type": "latency",
                "turn_ms": round(latency),
                "tools_ms": round(t.tools_ms),
                "tool_calls": t.tool_calls,
                "median_ms": round(statistics.median(self.latencies)),
                "turns": len(self.latencies),
                "interrupted": interrupted,
            }
            self._record(
                "turn",
                {"tools_ms": round(t.tools_ms, 1), "tool_calls": t.tool_calls, "mode": self.mode,
                 "language": t.language, "interrupted": interrupted, "channel": self.channel},
                latency,
            )  # fmt: skip
            if self.session_id in self.ctx.active:
                self.ctx.active[self.session_id] = self.info()
            METRICS.inc("ks_turns_total", {"mode": self.mode, "language": t.language or "unknown"})
            METRICS.observe("ks_turn_latency_ms", latency, {"mode": self.mode})
            event("turn", session_id=self.session_id, latency_ms=round(latency),
                  tools_ms=round(t.tools_ms), tool_calls=t.tool_calls, language=t.language,
                  mode=self.mode, interrupted=interrupted)  # fmt: skip
            self._console(
                {
                    "type": "turn",
                    "session_id": self.session_id,
                    "latency_ms": round(latency),
                    "language": t.language,
                    "user": t.user_text.strip()[:160],
                    "interrupted": interrupted,
                }
            )
        self.turn = TurnStats()
        return out

    def _seen(self, lang: str | None) -> None:
        if lang and lang not in self.languages:
            self.languages.append(lang)

    def _log_utterance(self, role: str, text: str, lang: str | None) -> None:
        self._record("utterance", {"role": role, "text": text[:2000], "language": lang})

    def _record(self, kind: str, detail: dict[str, Any], latency_ms: float | None = None) -> None:
        with contextlib.suppress(Exception), self.ctx.db_session() as s:
            s.add(
                m.Event(
                    session_id=self.session_id,
                    kind=kind,
                    detail=detail,
                    latency_ms=round(latency_ms, 1) if latency_ms is not None else None,
                )
            )

    # ------------------------------------------------------------- bus / limits
    async def _bus(self) -> None:
        async with self.ctx.subscribe(f"session:{self.session_id}") as queue:
            while not self.ended:
                message = await queue.get()
                await self._send(message)
                if message.get("type") == "approval_decided":
                    await self._relay_decision(message)

    async def _relay_decision(self, message: dict[str, Any]) -> None:
        if self.live is None:
            return
        send_event = getattr(self.live, "send_event_notice", None)
        if send_event is not None:
            await send_event(message)
            return
        ap = message.get("approval") or {}
        result = message.get("result") or {}
        text = (
            f"Supervisor {ap.get('decided_by') or ''} {ap.get('status')} action "
            f"{ap.get('action_id')} ({ap.get('summary')}). Note: {ap.get('note') or 'none'}. "
            f"Result: {result.get('work_order') or result or message.get('error') or 'none'}. "
            "Tell the technician now, briefly, in their language."
        )
        await self.live.send_notice(text)

    async def _watchdog(self) -> None:
        while not self.ended:
            await asyncio.sleep(1.0)
            now = time.monotonic()
            if now - self.started > self.limits.max_session_s:
                await self.close("time limit")
                return
            if now - self.last_activity > self.limits.idle_s:
                await self.close("silence")
                return

    async def _send(self, message: dict[str, Any]) -> None:
        async with self._send_lock:
            with contextlib.suppress(Exception):
                await self.sink.send_json(message)


def _rms(pcm16: bytes) -> float:
    if len(pcm16) < 2:
        return 0.0
    samples = np.frombuffer(pcm16[: len(pcm16) - len(pcm16) % 2], dtype=np.int16)
    return float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))) if samples.size else 0.0
