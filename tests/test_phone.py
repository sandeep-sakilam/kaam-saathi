"""K15: phone channel. Audio conversion, the mock call through the E-42 scenario (acceptance
14), the Twilio media stream, and the voice webhook. No real call is ever placed."""

from __future__ import annotations

import asyncio
import base64
import json
import math
import struct
from typing import Any
from urllib.parse import urlencode

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from kaam_saathi import models as m
from kaam_saathi.api.phone import stream_token, twilio_signature
from kaam_saathi.db import Database
from kaam_saathi.main import create_app
from kaam_saathi.phone.audio import live_to_phone, phone_to_live, ulaw_decode, ulaw_encode
from kaam_saathi.phone.session import run_call
from kaam_saathi.phone.telephony import MockCall, TwilioMediaStream
from kaam_saathi.services import build_services
from kaam_saathi.settings import Settings
from tests.conftest import make_settings

TOKEN = "test-auth-token"
PHONE = {"phone_provider": "twilio", "twilio_auth_token": TOKEN}


def _tone(rate: int, ms: int = 100) -> bytes:
    n = rate * ms // 1000
    return b"".join(
        struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate))) for i in range(n)
    )


def _samples(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype=np.int16)


def test_audio_conversion_round_trip() -> None:
    pcm = _samples(_tone(8000))
    back = ulaw_decode(ulaw_encode(pcm))
    assert back.shape == pcm.shape
    assert int(np.max(np.abs(back.astype(np.int32) - pcm))) < 300  # mu-law step size
    ulaw = ulaw_encode(_samples(_tone(8000, 20)))
    assert len(ulaw) == 160  # one 20 ms Twilio frame
    assert len(phone_to_live(ulaw)) == 640  # 320 samples at 16 kHz, 2 bytes each
    assert len(live_to_phone(_tone(24000, 20), 24000)) == 160


async def _wait(call: MockCall, n: int) -> str:
    """Wait until the agent has said at least n things; return the newest."""
    for _ in range(500):  # up to 10 s
        if len(call.heard) >= n:
            return call.heard[-1][0]
        await asyncio.sleep(0.02)
    raise AssertionError(f"agent said {len(call.heard)} things, waited for {n}: {call.heard}")


def test_mock_call_completes_the_e42_scenario(db: Database) -> None:
    """Acceptance 14: greeting, diagnosis with safety and sources, spares, a work order read
    back and confirmed on the keypad, the supervisor's approval announced on the call."""
    services = build_services(make_settings(), db)
    services.knowledge.ensure_indexed()  # the app does this at startup (PostgreSQL test DBs)

    async def scenario() -> tuple[dict[str, Any], MockCall]:
        call = MockCall()
        task = asyncio.create_task(run_call(services, call, "S-phone-test"))
        greeting = await _wait(call, 1)
        assert "1" in greeting and "2" in greeting and "Kaam-Saathi" in greeting

        call.speak("Line 3 pump E-42 de raha hai, vibration bhi")
        reply = await _wait(call, 2)
        assert reply.lstrip().startswith("Pehle safety") and "#1182" in reply

        call.speak("haan, seal kit check karo")
        reply = await _wait(call, 3)
        assert "Store B" in reply and "₹6,200" in reply

        call.speak("haan, work order banao")
        reply = await _wait(call, 4)
        assert "supervisor approval" in reply

        call.press("1")  # keypad yes
        await _wait(call, 5)
        with services.db.session() as s:
            pending = s.scalars(select(m.Approval).where(m.Approval.status == "pending")).all()
            ids = [a.id for a in pending]
        assert len(ids) == 1
        services.tools.decide_approval(ids[0], True, "Anitha Rao", "Go ahead")
        reply = await _wait(call, 6)
        assert "Anitha Rao" in reply and "WO-" in reply

        call.end()
        summary = await asyncio.wait_for(task, 10)
        return summary, call

    summary, call = asyncio.run(scenario())
    assert call.hung_up
    assert summary["reason"] == "caller hung up" and summary["channel"] == "phone"
    assert "hi-en" in summary["languages"]


def test_real_call_without_key_hangs_up(db: Database) -> None:
    services = build_services(make_settings(), db)

    class AudioCall(MockCall):
        plays_audio = True

    call = AudioCall()
    out = asyncio.run(run_call(services, call, "S-phone-nokey"))
    assert out["reason"] == "phone calls need a Gemini key" and call.hung_up


class FakeWs:
    def __init__(self, frames: list[dict[str, Any]]) -> None:
        self.frames = [json.dumps(f) for f in frames]
        self.sent: list[dict[str, Any]] = []
        self.closed = False

    async def receive_text(self) -> str:
        if not self.frames:
            raise RuntimeError("disconnected")
        return self.frames.pop(0)

    async def send_text(self, data: str) -> None:
        self.sent.append(json.loads(data))

    async def close(self, code: int = 1000) -> None:
        self.closed = True


def test_twilio_media_stream_protocol() -> None:
    payload = base64.b64encode(ulaw_encode(_samples(_tone(8000, 20)))).decode()
    ws = FakeWs([
        {"event": "connected", "protocol": "Call"},
        {"event": "start", "streamSid": "MZ1", "start": {"streamSid": "MZ1", "callSid": "CA1",
         "customParameters": {"caller": "abc", "token": "t"}}},
        {"event": "media", "media": {"track": "inbound", "payload": payload}},
        {"event": "media", "media": {"track": "inbound", "payload": "!!not base64"}},
        {"event": "dtmf", "dtmf": {"digit": "1"}},
        {"event": "stop"},
    ])  # fmt: skip
    t = TwilioMediaStream(ws)

    async def run() -> list[Any]:
        events = [await t.receive() for _ in range(5)]
        await t.play(_tone(24000, 1200), 24000)  # 1.2 s -> 9600 bytes -> 3 messages
        await t.clear()
        await t.hangup()
        return events

    events = asyncio.run(run())
    assert [e.kind if e else None for e in events] == ["start", "audio", "dtmf", "stop", None]
    assert events[0].call_id == "CA1" and events[0].caller == "abc"
    assert len(events[1].audio) == 640 and events[2].digit == "1"
    media = [m for m in ws.sent if m["event"] == "media"]
    assert len(media) == 3 and all(m["streamSid"] == "MZ1" for m in media)
    assert ws.sent[-1] == {"event": "clear", "streamSid": "MZ1"} and ws.closed


def _post_voice(c: TestClient, params: dict[str, str], token: str = TOKEN) -> Any:
    sig = twilio_signature(token, "http://testserver/phone/twilio/voice", params)
    return c.post(
        "/phone/twilio/voice",
        content=urlencode(params),
        headers={"content-type": "application/x-www-form-urlencoded", "x-twilio-signature": sig},
    )


CALL = {"CallSid": "CA123", "From": "+910000000000", "To": "+910000000001"}


def test_webhook_is_off_unless_configured(db: Database) -> None:
    with TestClient(create_app(make_settings(), db=db)) as c:
        assert _post_voice(c, CALL).status_code == 404


def test_webhook_checks_signature_and_needs_a_key(db: Database) -> None:
    with TestClient(create_app(make_settings(**PHONE), db=db)) as c:
        assert _post_voice(c, CALL, token="wrong").status_code == 403
        r = _post_voice(c, CALL)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert "Gemini key" in r.text and "<Hangup/>" in r.text and "<Stream" not in r.text


def test_webhook_connects_the_media_stream(db: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    with TestClient(create_app(make_settings(**PHONE), db=db)) as c:
        monkeypatch.setattr(Settings, "gemini_key_set", property(lambda self: True))
        r = _post_voice(c, CALL)
    assert r.status_code == 200
    assert '<Stream url="ws://testserver/ws/phone/twilio">' in r.text
    assert f'value="{stream_token(TOKEN, "CA123")}"' in r.text
    assert "+910000000000" not in r.text  # the caller's number is hashed, never echoed


def test_stream_websocket_checks_the_token(db: Database) -> None:
    start = {"event": "start", "start": {"streamSid": "MZ9", "callSid": "CA9",
             "customParameters": {"token": "forged"}}}  # fmt: skip
    with TestClient(create_app(make_settings(**PHONE), db=db)) as c:
        with c.websocket_connect("/ws/phone/twilio") as ws:
            ws.send_text(json.dumps({"event": "connected"}))
            ws.send_text(json.dumps(start))
            assert ws.receive()["type"] == "websocket.close"
        start["start"]["customParameters"] = {"token": stream_token(TOKEN, "CA9")}
        with c.websocket_connect("/ws/phone/twilio") as ws:
            ws.send_text(json.dumps(start))
            # Valid stream, but keyless: the call is ended (the TwiML says to try later).
            assert ws.receive()["type"] == "websocket.close"
