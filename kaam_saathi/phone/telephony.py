"""Telephony adapters: a call's media stream as events, and a way to play audio back.

`MockCall` is an in-memory call for tests and local runs: the "caller" says things as text
(as if a speech recogniser had heard them) or presses keys, and everything the agent says is
recorded. `TwilioMediaStream` speaks the Twilio Media Streams WebSocket protocol (mu-law
8 kHz, 20 ms frames) and is used only when PHONE_PROVIDER=twilio.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from kaam_saathi.phone.audio import live_to_phone, phone_to_live


@dataclass
class CallEvent:
    """kind: start | audio (PCM16 16 kHz) | speech (text, mock only) | dtmf | stop."""

    kind: str
    audio: bytes = b""
    text: str = ""
    digit: str = ""
    call_id: str = ""
    caller: str = ""
    params: dict[str, str] = field(default_factory=dict)


class CallTransport(Protocol):
    provider: str
    plays_audio: bool  # False: the transport receives the agent's words as text

    async def receive(self) -> CallEvent | None: ...

    async def play(self, pcm16: bytes, rate: int) -> None: ...

    async def say(self, text: str, language: str | None) -> None: ...

    async def clear(self) -> None: ...

    async def hangup(self) -> None: ...


class MockCall:
    provider = "mock"
    plays_audio = False

    def __init__(self, caller: str = "+91-00000-00000", call_id: str = "CA-mock") -> None:
        self.caller = caller
        self.call_id = call_id
        self.inbox: asyncio.Queue[CallEvent | None] = asyncio.Queue()
        self.heard: list[tuple[str, str | None]] = []  # what the agent said, with language
        self.audio_bytes = 0
        self.cleared = 0
        self.hung_up = False
        self.inbox.put_nowait(CallEvent("start", call_id=call_id, caller=caller))

    # the caller's side
    def speak(self, text: str) -> None:
        self.inbox.put_nowait(CallEvent("speech", text=text))

    def press(self, digit: str) -> None:
        self.inbox.put_nowait(CallEvent("dtmf", digit=digit))

    def end(self) -> None:
        self.inbox.put_nowait(CallEvent("stop"))

    # the agent's side
    async def receive(self) -> CallEvent | None:
        return await self.inbox.get()

    async def play(self, pcm16: bytes, rate: int) -> None:
        self.audio_bytes += len(pcm16)

    async def say(self, text: str, language: str | None) -> None:
        self.heard.append((text, language))

    async def clear(self) -> None:
        self.cleared += 1

    async def hangup(self) -> None:
        self.hung_up = True
        self.inbox.put_nowait(None)

    @property
    def transcript(self) -> str:
        return " ".join(t for t, _ in self.heard)


class WebSocketLike(Protocol):
    async def receive_text(self) -> str: ...

    async def send_text(self, data: str) -> None: ...

    async def close(self, code: int = 1000) -> None: ...


class TwilioMediaStream:
    """Twilio Media Streams: JSON frames over the WebSocket opened by <Connect><Stream>."""

    provider = "twilio"
    plays_audio = True
    FRAME_BYTES = 160  # 20 ms of 8 kHz mu-law

    def __init__(self, ws: WebSocketLike) -> None:
        self.ws = ws
        self.stream_sid = ""
        self.call_sid = ""
        self.closed = False

    async def receive(self) -> CallEvent | None:
        while not self.closed:
            try:
                msg: dict[str, Any] = json.loads(await self.ws.receive_text())
            except json.JSONDecodeError:
                continue
            except Exception:
                return None
            kind = msg.get("event")
            if kind == "start":
                start = msg.get("start") or {}
                self.stream_sid = str(start.get("streamSid") or msg.get("streamSid") or "")
                self.call_sid = str(start.get("callSid") or "")
                params = {str(k): str(v) for k, v in (start.get("customParameters") or {}).items()}
                return CallEvent(
                    "start", call_id=self.call_sid, caller=params.get("caller", ""), params=params
                )
            if kind == "media":
                media = msg.get("media") or {}
                if media.get("track", "inbound") != "inbound":
                    continue
                try:
                    ulaw = base64.b64decode(str(media.get("payload", "")), validate=True)
                except (binascii.Error, ValueError):
                    continue
                return CallEvent("audio", audio=phone_to_live(ulaw))
            if kind == "dtmf":
                return CallEvent("dtmf", digit=str((msg.get("dtmf") or {}).get("digit", "")))
            if kind == "stop":
                return CallEvent("stop")
            # "connected" and "mark" need no action
        return None

    async def _send(self, message: dict[str, Any]) -> None:
        if not self.closed:
            await self.ws.send_text(json.dumps(message))

    async def play(self, pcm16: bytes, rate: int) -> None:
        ulaw = live_to_phone(pcm16, rate)
        for i in range(0, len(ulaw), self.FRAME_BYTES * 25):  # up to 0.5 s per message
            chunk = base64.b64encode(ulaw[i : i + self.FRAME_BYTES * 25]).decode()
            await self._send(
                {"event": "media", "streamSid": self.stream_sid, "media": {"payload": chunk}}
            )

    async def say(self, text: str, language: str | None) -> None:
        return None  # a live call already carries the agent's audio

    async def clear(self) -> None:
        """Barge-in: drop the audio Twilio has buffered but not played yet."""
        await self._send({"event": "clear", "streamSid": self.stream_sid})

    async def hangup(self) -> None:
        if not self.closed:
            self.closed = True
            with contextlib.suppress(Exception):
                await self.ws.close()
