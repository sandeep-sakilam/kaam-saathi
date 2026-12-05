"""One phone call = one live session: the same bridge, tools, confirmations and approvals.

The call's audio goes into the bridge as PCM16 16 kHz; the agent's audio goes back to the
call. A caller cannot see cards or citations, so the system instruction gets a phone note
(say sources and action ids aloud, keep it short) and the keypad works as yes (1) / no (2).
Supervisor decisions reach the call the same way they reach the app: the agent says them.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
from typing import Any

from kaam_saathi.guards import CapDecision, client_key
from kaam_saathi.live.bridge import LiveBridge
from kaam_saathi.observability import METRICS, event
from kaam_saathi.phone.telephony import CallTransport
from kaam_saathi.services import Services

log = logging.getLogger(__name__)

PHONE_NOTE = """

## Phone call
This technician is on a phone call, not in the app: they cannot see cards, citations or buttons.
- Keep each reply to two or three short sentences; the line is narrow and the floor is loud.
- Say the source in a few words ("manual section 4.1 says", "ticket 1182").
- Read back every proposed action fully and say its action id slowly; wait for yes or no.
- The keypad works too: 1 means yes, 2 means no. Tell them once, in the greeting.
- Approvals and supervisor decisions arrive as notices: say them on the call at once."""

YES = {"en": "yes", "hi": "हाँ", "hi-en": "haan", "te": "అవును", "te-en": "avunu", "ta": "ஆம்",
       "ta-en": "aama"}  # fmt: skip
NO = {"en": "no", "hi": "नहीं", "hi-en": "nahi", "te": "కాదు", "te-en": "kaadu", "ta": "இல்லை",
      "ta-en": "illa"}  # fmt: skip


class PhoneSink:
    """Bridge output -> the call. Without an audio-playing transport (mock), whole replies are
    handed over as text, as a text-to-speech gateway would receive them."""

    def __init__(self, transport: CallTransport) -> None:
        self.transport = transport
        self.messages: list[dict[str, Any]] = []
        self._reply = ""
        self._language: str | None = None

    async def send_json(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if len(self.messages) < 2000:
            self.messages.append(message)
        if kind == "transcript" and message.get("role") == "agent":
            self._reply += message.get("text", "")
            self._language = message.get("language") or self._language
        elif kind == "interrupted":
            self._reply = ""
            await self.transport.clear()
        elif kind == "turn_complete":
            await self.flush()

    async def flush(self) -> None:
        text, self._reply = self._reply.strip(), ""
        if text and not self.transport.plays_audio:
            await self.transport.say(text, self._language)

    async def send_audio(self, pcm16: bytes, rate: int) -> None:
        await self.transport.play(pcm16, rate)


def _language(bridge: LiveBridge, default: str) -> str:
    return bridge.languages[-1] if bridge.languages else default


async def run_call(
    services: Services,
    transport: CallTransport,
    session_id: str,
    default_language: str = "hi-en",
    want_live: bool = True,
) -> dict[str, Any]:
    """Serve one call until the caller hangs up or the session ends; returns its summary."""
    first = await transport.receive()
    if first is None or first.kind != "start":
        await transport.hangup()
        return {"reason": "no start event"}
    caller = client_key(first.caller or first.call_id or session_id)
    adapter = services.live_adapter(want_live)
    if transport.plays_audio and adapter.is_mock:
        # A real call needs Gemini Live for speech; the webhook says so before connecting.
        await transport.hangup()
        return {"reason": "phone calls need a Gemini key"}
    limits = services.bridge_limits()
    reserved = False
    refusal: CapDecision | None = None
    if not adapter.is_mock:
        refusal = services.guard.check_and_start(session_id, caller)
        if refusal.allowed:
            reserved = True
            if refusal.max_seconds is not None:
                limits.max_session_s = refusal.max_seconds
            refusal = None
        else:
            METRICS.inc("ks_cap_refusals_total", {"cap": refusal.cap})
            event("live_cap_refused", cap=refusal.cap, session_id=session_id, client=caller)
            await transport.hangup()  # the TwiML after <Connect> says the line is busy
            return {"reason": f"cap: {refusal.cap}"}
    base = services.system_instruction
    ctx = dataclasses.replace(
        services.bridge_context(), system_instruction=lambda: base() + PHONE_NOTE
    )
    sink = PhoneSink(transport)
    bridge = LiveBridge(ctx, adapter, sink, session_id, channel="phone", limits=limits,
                        client_hash=caller)  # fmt: skip
    try:
        await bridge.start()
        await _greet(bridge, default_language)
        reader = asyncio.create_task(_read(transport, bridge, default_language))
        ended = asyncio.create_task(bridge.wait())
        await asyncio.wait({reader, ended}, return_when=asyncio.FIRST_COMPLETED)
        reason = "caller hung up" if reader.done() else (bridge.ended or "ended")
        for t in (reader, ended):
            t.cancel()
        await bridge.close(reason)
        await sink.flush()
        return bridge.summary()
    finally:
        if reserved:
            services.guard.end(session_id)
        with contextlib.suppress(Exception):
            await transport.hangup()


async def _greet(bridge: LiveBridge, language: str) -> None:
    live = bridge.live
    if live is None:
        return
    send_event = getattr(live, "send_event_notice", None)
    if send_event is not None:  # scripted agent
        await send_event({"type": "call_start", "language": language})
        return
    await live.send_notice(
        "A technician has just phoned Kaam-Saathi. Greet them in one short sentence in "
        f"{language} (switch to their language as soon as they speak), ask which machine and "
        "what it shows, and tell them 1 means yes and 2 means no on the keypad."
    )


async def _read(transport: CallTransport, bridge: LiveBridge, default_language: str) -> None:
    while True:
        ev = await transport.receive()
        if ev is None or ev.kind == "stop":
            return
        if ev.kind == "audio":
            await bridge.on_audio(ev.audio)
        elif ev.kind == "speech":
            await bridge.on_text(ev.text)
        elif ev.kind == "dtmf":
            lang = _language(bridge, default_language)
            if ev.digit == "1":
                await bridge.on_text(YES.get(lang, "yes"))
            elif ev.digit == "2":
                await bridge.on_text(NO.get(lang, "no"))
