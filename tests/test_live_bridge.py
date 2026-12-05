"""K05: the live bridge over the WebSocket, with the scripted mock adapter."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from sqlalchemy import select

from kaam_saathi import models as m
from kaam_saathi.db import Database
from kaam_saathi.live import instructions
from kaam_saathi.live.bridge import BridgeLimits, LiveBridge
from kaam_saathi.live.events import (
    AudioOut,
    GoAway,
    InputTranscript,
    Interrupted,
    ResumptionHandle,
    TextOut,
    ToolCall,
    TurnComplete,
    Usage,
)
from kaam_saathi.live.gemini_live import GeminiLiveSession
from kaam_saathi.live.mock_live import MockLiveAdapter
from kaam_saathi.live.scripted import ScriptedBrain, reply_language
from kaam_saathi.main import create_app
from tests.conftest import make_settings


@pytest.fixture
def app_client(db: Database) -> Iterator[tuple[Any, TestClient]]:
    app = create_app(make_settings(scripted_word_delay=0.0), db=db)
    with TestClient(app) as c:
        yield app, c


def _start(ws: Any, **extra: Any) -> dict[str, Any]:
    ws.send_text(json.dumps({"type": "start", "mode": "live", **extra}))
    msg = json.loads(ws.receive_text())
    assert msg["type"] == "ready"
    return msg


def _collect(ws: Any) -> dict[str, Any]:
    """Read messages until the turn completes; return the reply and what happened."""
    out: dict[str, Any] = {"reply": "", "tools": [], "cites": [], "actions": [], "types": []}
    while True:
        msg = json.loads(ws.receive_text())
        out["types"].append(msg["type"])
        t = msg["type"]
        if t == "transcript" and msg["role"] == "agent":
            out["reply"] += msg["text"]
        elif t == "tool_call":
            out["tools"].append((msg["name"], msg["args"]))
        elif t == "citations":
            out["cites"] = [p["cite"] for p in msg["passages"]]
        elif t == "action":
            out["actions"].append(msg["action"])
        elif t == "latency":
            out["latency"] = msg
        elif t == "turn_complete":
            return out


def _say(ws: Any, text: str) -> dict[str, Any]:
    ws.send_text(json.dumps({"type": "text", "text": text}))
    return _collect(ws)


def test_ready_message_is_scripted_without_key(app_client: tuple[Any, TestClient]) -> None:
    _, c = app_client
    with c.websocket_connect("/ws/live") as ws:
        ready = _start(ws)
    assert ready["mode"] == "scripted"
    assert ready["model"] == "scripted-demo"
    assert ready["session_id"].startswith("S-")
    assert ready["limits"]["max_session_s"] == 600


def test_full_scripted_scenario(app_client: tuple[Any, TestClient]) -> None:
    """Acceptance 2-4: diagnose with safety first and citations, spares, a work order that
    needs approval, the supervisor's decision pushed back and announced, then undo."""
    app, c = app_client
    with c.websocket_connect("/ws/live") as ws:
        ready = _start(ws)
        sid = ready["session_id"]

        r = _say(ws, "Line 3 pump E-42 de raha hai, vibration bhi")
        assert r["tools"][0][0] == "search_knowledge"
        assert r["reply"].lstrip().startswith("Pehle safety")  # Hinglish in, Hinglish out
        assert any(ci.startswith("SOP LOTO P-301") for ci in r["cites"])
        assert any(ci.startswith("Manual P-301") for ci in r["cites"])
        assert "Ticket #1182" in r["cites"]
        assert "#1182" in r["reply"]
        assert r["latency"]["turns"] == 1

        r = _say(ws, "haan, seal kit check karo")
        assert r["tools"][0] == ("check_spares", {"part_query": "seal kit", "machine_id": "P-301"})
        assert "Store B" in r["reply"] and "₹6,200" in r["reply"]

        r = _say(ws, "haan, work order banao")
        assert r["tools"][0][0] == "propose_action"
        action = r["actions"][-1]
        assert action["status"] == "proposed"
        assert "supervisor approval" in r["reply"]  # read back with the approval reason

        r = _say(ws, "haan")
        assert r["tools"][0] == ("confirm_action", {"action_id": action["id"]})
        assert r["actions"][-1]["status"] == "waiting_approval"

        approvals = c.get("/api/approvals").json()
        pending = [a for a in approvals if a["status"] == "pending"]
        assert pending and pending[0]["action_id"] == action["id"]
        res = c.post(
            f"/api/approvals/{pending[0]['id']}/decision",
            json={"approve": True, "decided_by": "Anitha Rao", "note": "Go ahead"},
        )
        assert res.status_code == 200
        r = _collect(ws)
        assert "approval_decided" in r["types"]
        assert "Anitha Rao" in r["reply"] and "WO-" in r["reply"]

        r = _say(ws, "undo")
        assert r["tools"][0][0] == "undo_action"
        assert r["actions"][-1]["status"] == "undone"
        ws.send_text(json.dumps({"type": "stop"}))
        end = json.loads(ws.receive_text())
        assert end == {"type": "session_end", "reason": "ended by user"}

    with app.state.services.db.session() as s:
        rec = s.get(m.SessionRecord, sid)
        assert rec is not None and rec.end_reason == "ended by user"
        assert "hi-en" in rec.languages_seen
        kinds = [e.kind for e in s.scalars(select(m.Event).where(m.Event.session_id == sid))]
        assert kinds.count("turn") == 5
        assert "tool_call" in kinds and "utterance" in kinds and "session_end" in kinds
        turns = s.scalars(
            select(m.Event).where(m.Event.session_id == sid, m.Event.kind == "turn")
        ).all()
        assert all(t.latency_ms is not None for t in turns)


def test_correction_changes_line_stop_and_reapplies_policy(
    app_client: tuple[Any, TestClient],
) -> None:
    """Acceptance 3: "60 nahi, 20" fixes the proposal; the approval need is recomputed."""
    _, c = app_client
    with c.websocket_connect("/ws/live") as ws:
        _start(ws)
        _say(ws, "CV-5 conveyor E3 aa raha hai")
        r = _say(ws, "work order banao, line 60 minute se band hai")
        first = r["actions"][-1]
        assert first["needs_approval"] is True
        r = _say(ws, "60 nahi, 20")
        second = r["actions"][-1]
        assert second["id"] != first["id"]
        assert second["details"]["line_stop_min"] == 20
        assert second["needs_approval"] is False
        r = _say(ws, "haan")
        assert r["actions"][-1]["status"] == "confirmed"
        assert "WO-" in r["reply"]


def test_interruption_mid_reply(db: Database) -> None:
    app = create_app(make_settings(scripted_word_delay=0.05), db=db)
    with TestClient(app) as c, c.websocket_connect("/ws/live") as ws:
        _start(ws)
        ws.send_text(json.dumps({"type": "text", "text": "P-301 E-42 aa raha hai"}))
        # wait until the reply is streaming, then barge in
        while True:
            msg = json.loads(ws.receive_text())
            if msg["type"] == "transcript" and msg["role"] == "agent":
                break
        ws.send_text(json.dumps({"type": "interrupt"}))
        types = []
        while "interrupted" not in types:
            types.append(json.loads(ws.receive_text())["type"])
        assert "interrupted" in types


def test_ping_and_bad_messages_are_harmless(app_client: tuple[Any, TestClient]) -> None:
    _, c = app_client
    with c.websocket_connect("/ws/live") as ws:
        _start(ws)
        ws.send_text("not json")
        ws.send_text(json.dumps({"type": "image", "data": "%%%not-base64"}))
        ws.send_text(json.dumps({"type": "ping"}))
        assert json.loads(ws.receive_text()) == {"type": "pong"}


def test_first_message_must_be_start(app_client: tuple[Any, TestClient]) -> None:
    _, c = app_client
    with c.websocket_connect("/ws/live") as ws:
        ws.send_text(json.dumps({"type": "text", "text": "hi"}))
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_text()
    assert exc.value.code == 1003


# ------------------------------------------------------------------ bridge unit tests
class ListSink:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.audio: list[tuple[bytes, int]] = []

    async def send_json(self, message: dict[str, Any]) -> None:
        self.messages.append(message)

    async def send_audio(self, pcm16: bytes, rate: int) -> None:
        self.audio.append((pcm16, rate))


def _bridge(db: Database, adapter: Any, limits: BridgeLimits | None = None) -> LiveBridge:
    app = create_app(make_settings(scripted_word_delay=0.0), db=db)
    services = app.state.services
    return LiveBridge(services.bridge_context(), adapter, ListSink(), "S-test", limits=limits)


def test_idle_limit_ends_session(db: Database) -> None:
    async def run() -> LiveBridge:
        bridge = _bridge(db, MockLiveAdapter(0), BridgeLimits(max_session_s=600, idle_s=0.5))
        await bridge.start()
        await asyncio.wait_for(bridge.wait(), 5)
        return bridge

    bridge = asyncio.run(run())
    assert bridge.ended == "silence"
    sink = bridge.sink
    assert isinstance(sink, ListSink)
    assert sink.messages[-1] == {"type": "session_end", "reason": "silence"}


def test_time_limit_ends_session(db: Database) -> None:
    async def run() -> LiveBridge:
        bridge = _bridge(db, MockLiveAdapter(0), BridgeLimits(max_session_s=0.5, idle_s=60))
        await bridge.start()
        await asyncio.wait_for(bridge.wait(), 5)
        return bridge

    assert asyncio.run(run()).ended == "time limit"


class FailingSession:
    output_rate = 24000

    def __init__(self) -> None:
        self.closed = False

    async def events(self) -> Any:
        from kaam_saathi.live.events import LiveError

        yield LiveError("quota", fatal=True)

    async def send_tool_responses(self, responses: Any) -> None:
        return None

    async def close(self) -> None:
        self.closed = True


class FailingAdapter:
    name = "gemini-live"
    model = "gemini-test"
    is_mock = False

    def __init__(self) -> None:
        self.connects = 0

    async def connect(self, config: Any) -> FailingSession:
        self.connects += 1
        return FailingSession()


def test_falls_back_to_scripted_when_live_keeps_failing(db: Database) -> None:
    async def run() -> tuple[LiveBridge, FailingAdapter]:
        adapter = FailingAdapter()
        bridge = _bridge(db, adapter, BridgeLimits(reconnect_attempts=1))
        await bridge.start()
        for _ in range(100):
            if bridge.adapter.is_mock:
                break
            await asyncio.sleep(0.05)
        await bridge.close("test")
        return bridge, adapter

    bridge, adapter = asyncio.run(run())
    assert adapter.connects == 2  # first connect plus one reconnect
    sink = bridge.sink
    assert isinstance(sink, ListSink)
    modes = [msg for msg in sink.messages if msg["type"] == "mode"]
    assert modes and modes[0]["mode"] == "scripted"


def test_live_connect_failure_falls_back_on_websocket(db: Database) -> None:
    app = create_app(make_settings(scripted_word_delay=0.0), db=db)
    services = app.state.services

    class Broken:
        name = "gemini-live"
        model = "x"
        is_mock = False

        async def connect(self, config: Any) -> Any:
            raise ConnectionError("unreachable")

    services.live_adapter = lambda want_live=True: Broken()
    with TestClient(app) as c, c.websocket_connect("/ws/live") as ws:
        ready = _start(ws)
        assert ready["mode"] == "scripted"
        msg = json.loads(ws.receive_text())
        assert msg["type"] == "mode" and msg["mode"] == "scripted"
        r = _say(ws, "P-301 E-42")
        assert r["tools"][0][0] == "search_knowledge"


def test_audio_turn_latency_and_transcripts(db: Database) -> None:
    """Gemini-style events: user transcript, audio out, turn complete -> one latency."""

    class Session:
        output_rate = 24000

        def __init__(self) -> None:
            self.queue: asyncio.Queue[Any] = asyncio.Queue()

        async def events(self) -> Any:
            while True:
                ev = await self.queue.get()
                if ev is None:
                    return
                yield ev

        async def send_audio(self, pcm16: bytes) -> None:
            return None

        async def send_tool_responses(self, responses: Any) -> None:
            return None

        async def close(self) -> None:
            await self.queue.put(None)

    class Adapter:
        name = "fake"
        model = "fake-live"
        is_mock = False

        def __init__(self) -> None:
            self.session = Session()

        async def connect(self, config: Any) -> Session:
            return self.session

    async def run() -> LiveBridge:
        adapter = Adapter()
        bridge = _bridge(db, adapter)
        await bridge.start()
        loud = b"\x00\x40" * 1600  # 0.1 s of loud audio
        await bridge.on_audio(loud)
        q = adapter.session.queue
        for ev in (
            InputTranscript("P-301 E-42 वाइब्रेशन", True, "hi"),
            ResumptionHandle("h1"),
            AudioOut(b"\x00\x00" * 240),
            TextOut("पहले सेफ्टी"),
            Usage(1234),
            TurnComplete(),
        ):
            await q.put(ev)
        for _ in range(100):
            if bridge.latencies:
                break
            await asyncio.sleep(0.02)
        await bridge.close("test")
        return bridge

    bridge = asyncio.run(run())
    sink = bridge.sink
    assert isinstance(sink, ListSink)
    assert bridge.handle == "h1" and bridge.tokens == 1234
    assert sink.audio and sink.audio[0][1] == 24000
    users = [msg for msg in sink.messages if msg.get("role") == "user"]
    assert users[0]["language"] == "hi" and users[0]["language_name"] == "Hindi"
    lat = [msg for msg in sink.messages if msg["type"] == "latency"]
    assert len(lat) == 1 and lat[0]["turn_ms"] >= 0
    assert bridge.summary()["languages"] == ["hi"]


# ------------------------------------------------------------------ Gemini mapping
def _ns(**kw: Any) -> SimpleNamespace:
    return SimpleNamespace(**kw)


def test_gemini_message_mapping() -> None:
    sc = _ns(
        model_turn=_ns(parts=[_ns(inline_data=_ns(data=b"\x01\x02"))]),
        input_transcription=_ns(text="E-42 aa raha", finished=True, language_code="hi-IN"),
        output_transcription=_ns(text="Pehle safety"),
        interrupted=True,
        turn_complete=True,
    )
    msg = _ns(
        server_content=sc,
        tool_call=_ns(function_calls=[_ns(id="c1", name="search_knowledge", args={"query": "x"})]),
        tool_call_cancellation=None,
        session_resumption_update=_ns(resumable=True, new_handle="abc"),
        go_away=_ns(time_left=timedelta(seconds=30)),
        usage_metadata=_ns(total_token_count=99),
    )
    events = GeminiLiveSession._map(msg)
    kinds = [type(e) for e in events]
    assert kinds == [
        AudioOut,
        InputTranscript,
        TextOut,
        Interrupted,
        TurnComplete,
        ToolCall,
        ResumptionHandle,
        GoAway,
        Usage,
    ]
    tc = events[5]
    assert isinstance(tc, ToolCall) and tc.calls[0].name == "search_knowledge"
    ga = events[7]
    assert isinstance(ga, GoAway) and ga.time_left_s == 30


def test_gemini_config_builds_with_tools() -> None:
    from kaam_saathi.cmms.tools import TOOL_SPECS
    from kaam_saathi.live.adapter import LiveConfig
    from kaam_saathi.live.gemini_live import build_config

    cfg = build_config(
        LiveConfig(session_id="S", system_instruction="x", tools=TOOL_SPECS),
        "Kore",
        "BLOCKING",
        "",
    )
    names = [d.name for d in cfg.tools[0].function_declarations]
    assert names == [s["name"] for s in TOOL_SPECS]
    assert cfg.input_audio_transcription is not None
    assert cfg.session_resumption is not None


# ------------------------------------------------------------------ instructions + brain
def test_system_instruction_renders(client: TestClient) -> None:
    services = client.app.state.services  # type: ignore[attr-defined]
    text = services.system_instruction()
    assert "P-301" in text and "E-42" in text and "HP-1" in text
    assert "{plant}" not in text and "{machines}" not in text and "<!--" not in text
    assert "search_knowledge" in text
    assert instructions.version() != "unknown"


def test_reply_language() -> None:
    assert reply_language("Line 3 pump E-42 de raha hai") == "hi-en"
    assert reply_language("పంప్ లో E-42 వస్తోంది") == "te"
    assert reply_language("undo", fallback="ta") == "ta"
    assert reply_language("The pump is vibrating with error E-42") == "en"


def test_brain_tamil_and_telugu_replies() -> None:
    async def fake_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
        return {"ok": True, "found": False, "passages": []}

    async def run(text: str) -> list[str]:
        return await ScriptedBrain().respond(text, fake_call)

    ta = asyncio.run(run("கன்வேயர் CV-5 E3 வருது"))
    te = asyncio.run(run("కంప్రెసర్ AC-2 లో F-07 వస్తోంది"))
    assert any("஀" <= ch <= "௿" for ch in " ".join(ta))
    assert any("ఀ" <= ch <= "౿" for ch in " ".join(te))


def test_status_reports_live_adapter(client: TestClient) -> None:
    status = client.get("/api/status").json()
    assert status["adapters"]["live"]["adapter"] == "mock-live"
    assert status["adapters"]["live"]["model"] == "scripted-demo"


def test_card_undo_button_and_machine_selector(app_client: tuple[Any, TestClient]) -> None:
    """`undo` from the card undoes at once and the agent acknowledges; `machine` sets context."""
    _, c = app_client
    with c.websocket_connect("/ws/live") as ws:
        _start(ws)
        ws.send_text(json.dumps({"type": "machine", "machine_id": "CV-5"}))
        r = _say(ws, "E3 aa raha hai, work order banao")  # machine comes from the selector
        action = r["actions"][-1]
        assert action["details"]["machine_id"] == "CV-5"
        r = _say(ws, "haan")
        assert r["actions"][-1]["status"] == "confirmed"
        ws.send_text(json.dumps({"type": "undo", "action_id": action["id"]}))
        r = _collect(ws)
        assert r["actions"][-1]["status"] == "undone"
        assert "tool_result" in r["types"]
        assert "cancelled" in r["reply"].lower() or "wapas" in r["reply"].lower()


def test_correction_publishes_replaced_card(app_client: tuple[Any, TestClient]) -> None:
    _, c = app_client
    with c.websocket_connect("/ws/live") as ws:
        _start(ws)
        _say(ws, "CV-5 conveyor E3 aa raha hai")
        first = _say(ws, "work order banao, line 60 minute se band hai")["actions"][-1]
        r = _say(ws, "60 nahi, 20")
        statuses = {a["id"]: a["status"] for a in r["actions"]}
        assert statuses[first["id"]] == "superseded"
