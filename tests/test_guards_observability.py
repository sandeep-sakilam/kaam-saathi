"""K08: live-session caps, structured logs, /metrics and build identity."""

from __future__ import annotations

import contextlib
import json
import logging
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from kaam_saathi import models as m
from kaam_saathi.db import Database
from kaam_saathi.guards import LiveGuard, client_key
from kaam_saathi.live.mock_live import MockLiveAdapter
from kaam_saathi.main import create_app
from kaam_saathi.observability import METRICS, JsonFormatter, Registry
from tests.conftest import make_settings


class Clock:
    def __init__(self, t: float = 1_765_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


# ----------------------------------------------------------------------- guard units
def test_per_ip_cap_and_rolling_hour() -> None:
    clock = Clock()
    g = LiveGuard(max_concurrent=5, per_ip_per_hour=15, clock=clock)
    for i in range(15):
        d = g.check_and_start(f"S{i}", "ip-a")
        assert d.allowed, i
        g.end(f"S{i}")
        clock.t += 60
    d = g.check_and_start("S16", "ip-a")
    assert not d.allowed and d.cap == "per_ip_hour"
    assert "15 live sessions" in d.message and "minutes" in d.message
    assert g.check_and_start("other", "ip-b").allowed  # other devices are not affected
    clock.t += 3600
    assert g.check_and_start("S17", "ip-a").allowed


def test_concurrency_cap() -> None:
    g = LiveGuard(max_concurrent=2, clock=Clock())
    assert g.check_and_start("a", "1").allowed
    assert g.check_and_start("b", "2").allowed
    d = g.check_and_start("c", "3")
    assert not d.allowed and d.cap == "concurrent"
    g.end("a")
    assert g.check_and_start("c", "3").allowed


def test_daily_budget_shortens_and_stops_sessions() -> None:
    clock = Clock()
    g = LiveGuard(daily_minutes=12, session_max_seconds=600, clock=clock)
    d = g.check_and_start("a", "1")
    assert d.allowed and d.max_seconds == 600
    clock.t += 600
    g.end("a")
    d = g.check_and_start("b", "1")
    assert d.allowed and d.max_seconds == pytest.approx(120)  # only 2 minutes left today
    clock.t += 120
    g.end("b")
    d = g.check_and_start("c", "1")
    assert not d.allowed and d.cap == "daily_budget"
    assert g.used_seconds() == pytest.approx(720)
    clock.t += 24 * 3600  # next IST day
    assert g.check_and_start("d", "1").allowed


def test_client_key_hides_the_ip() -> None:
    key = client_key("203.0.113.9")
    assert key == client_key("203.0.113.9") and len(key) == 16
    assert "203" not in key and key != client_key("203.0.113.10")


# ----------------------------------------------------------------------- caps over the socket
class FakeLiveAdapter(MockLiveAdapter):
    """Behaves like the mock but counts as a real (capped) live adapter."""

    name = "fake-live"
    model = "fake-live-model"
    is_mock = False


@pytest.fixture
def capped(db: Database) -> Iterator[tuple[Any, TestClient]]:
    app = create_app(make_settings(scripted_word_delay=0.0, live_max_concurrent=3), db=db)
    app.state.services.live_adapter = lambda want_live=True: (
        FakeLiveAdapter(0.0) if want_live else MockLiveAdapter(0.0)
    )
    with TestClient(app) as c:
        yield app, c


def _open(
    c: TestClient, stack: contextlib.ExitStack, expect_limit: bool = False
) -> tuple[Any, list[dict[str, Any]]]:
    ws = stack.enter_context(c.websocket_connect("/ws/live"))
    ws.send_text(json.dumps({"type": "start", "mode": "live"}))
    msgs = [json.loads(ws.receive_text())]
    if expect_limit:
        msgs.append(json.loads(ws.receive_text()))
    return ws, msgs


def test_sixteenth_live_session_from_one_ip_is_refused(capped: tuple[Any, TestClient]) -> None:
    """Acceptance 12: refused with a scripted-demo offer (the session continues scripted)."""
    app, c = capped
    before = METRICS.value("ks_cap_refusals_total", {"cap": "per_ip_hour"})
    for i in range(15):
        with contextlib.ExitStack() as stack:
            ws, msgs = _open(c, stack)
            assert msgs[0]["mode"] == "live", i
            ws.send_text(json.dumps({"type": "stop"}))
            json.loads(ws.receive_text())
    with contextlib.ExitStack() as stack:
        ws, msgs = _open(c, stack, expect_limit=True)
        ready, limit = msgs
        assert ready["mode"] == "scripted"
        assert limit["type"] == "limit" and limit["cap"] == "per_ip_hour"
        assert "scripted demo" in limit["message"]
        ws.send_text(json.dumps({"type": "text", "text": "P-301 E-42"}))
        while json.loads(ws.receive_text())["type"] != "turn_complete":
            pass  # the scripted session still works
    assert METRICS.value("ks_cap_refusals_total", {"cap": "per_ip_hour"}) == before + 1
    with app.state.services.db.session() as s:
        hashes = set(s.scalars(select(m.SessionRecord.client_hash)))
    assert hashes == {client_key("testclient")}


def test_concurrent_live_sessions_capped(capped: tuple[Any, TestClient]) -> None:
    _app, c = capped
    with contextlib.ExitStack() as stack:
        for _ in range(3):
            _, msgs = _open(c, stack)
            assert msgs[0]["mode"] == "live"
        assert c.get("/api/status").json()["caps"]["live_active"] == 3
        _, msgs = _open(c, stack, expect_limit=True)
        assert msgs[0]["mode"] == "scripted" and msgs[1]["cap"] == "concurrent"
    status = c.get("/api/status").json()["caps"]
    assert status["live_active"] == 0
    assert status["live_max_concurrent"] == 3 and status["live_sessions_per_ip_hour"] == 15


def test_scripted_sessions_are_not_capped(db: Database) -> None:
    app = create_app(make_settings(scripted_word_delay=0.0, live_max_concurrent=1), db=db)
    with TestClient(app) as c, contextlib.ExitStack() as stack:
        for _ in range(3):
            _, msgs = _open(c, stack)
            assert msgs[0]["mode"] == "scripted"
        assert app.state.services.guard.active() == 0


# ----------------------------------------------------------------------- observability
def test_metrics_endpoint(client: TestClient) -> None:
    with client.websocket_connect("/ws/live") as ws:
        ws.send_text(json.dumps({"type": "start"}))
        json.loads(ws.receive_text())
        ws.send_text(json.dumps({"type": "text", "text": "P-301 E-42 vibration"}))
        while json.loads(ws.receive_text())["type"] != "turn_complete":
            pass
        res = client.get("/metrics")
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/plain")
    body = res.text
    assert "# TYPE ks_turn_latency_ms histogram" in body
    assert 'ks_turn_latency_ms_bucket{mode="scripted",le="+Inf"}' in body
    assert 'ks_tool_calls_total{ok="true",tool="search_knowledge"}' in body
    assert "ks_sessions_active 1" in body
    assert "# TYPE ks_live_minutes_today gauge" in body


def test_registry_render_escapes_labels() -> None:
    r = Registry()
    r.inc("x_total", {"q": 'say "hi"\n'})
    r.observe("lat_ms", 120.0)
    out = r.render()
    assert 'x_total{q="say \\"hi\\" "} 1' in out
    assert 'lat_ms_bucket{le="100"} 0' in out and 'lat_ms_bucket{le="250"} 1' in out
    assert "lat_ms_count 1" in out and "lat_ms_sum 120" in out


def test_json_log_lines() -> None:
    rec = logging.LogRecord("kaam_saathi.events", logging.WARNING, __file__, 1, "turn", None, None)
    rec.event = "turn"
    rec.latency_ms = 840
    rec.session_id = "S-1"
    line = json.loads(JsonFormatter().format(rec))
    assert line["severity"] == "WARNING" and line["message"] == "turn"
    assert line["latency_ms"] == 840 and line["session_id"] == "S-1" and "time" in line


def test_status_lists_adapters_and_caps_without_secrets(db: Database) -> None:
    secret = "AIzaSy-test-not-a-real-key-123"
    app = create_app(make_settings(gemini_api_key=secret), db=db)
    with TestClient(app) as c:
        status = c.get("/api/status")
        health = c.get("/health").json()
        page = c.get("/").text
    assert secret not in status.text and secret not in page
    data = status.json()
    assert data["adapters"]["gemini"]["status"] == "configured"
    assert data["caps"]["live_daily_minutes"] == 180
    assert health["sha"] == data["sha"] and 'data-testid="build-sha"' in page
