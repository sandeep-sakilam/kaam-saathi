"""K07: supervisor console data, metrics and the live feed."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kaam_saathi.db import Database
from kaam_saathi.main import create_app
from kaam_saathi.metrics import percentile
from tests.conftest import make_settings


@pytest.fixture
def app_client(db: Database) -> Iterator[tuple[Any, TestClient]]:
    app = create_app(make_settings(scripted_word_delay=0.0), db=db)
    with TestClient(app) as c:
        yield app, c


def _turn(ws: Any, text: str) -> list[dict[str, Any]]:
    ws.send_text(json.dumps({"type": "text", "text": text}))
    out = []
    while True:
        msg = json.loads(ws.receive_text())
        out.append(msg)
        if msg["type"] == "turn_complete":
            return out


def test_percentile_nearest_rank() -> None:
    assert percentile([], 90) is None
    assert percentile([5.0], 90) == 5.0
    assert percentile([float(x) for x in range(1, 11)], 90) == 9.0
    assert percentile([float(x) for x in range(1, 11)], 50) == 5.0
    assert percentile([1.0, 2.0, 3.0], 100) == 3.0


def test_metrics_empty_window(app_client: tuple[Any, TestClient]) -> None:
    _, c = app_client
    m = c.get("/api/metrics/summary").json()
    assert m["latency"] == {"turns": 0, "median_ms": None, "p90_ms": None, "tools_median_ms": None}
    assert m["sessions"]["live_now"] == 0
    # Seeded history from the CMMS export makes the top faults meaningful from the start.
    assert m["top_faults"] and m["top_faults"][0]["count"] >= 2


def test_metrics_after_a_session(app_client: tuple[Any, TestClient]) -> None:
    """Acceptance 7: the metrics panel shows median and p90 from real turns."""
    _, c = app_client
    with c.websocket_connect("/ws/live") as ws:
        ws.send_text(json.dumps({"type": "start", "mode": "live"}))
        ready = json.loads(ws.receive_text())
        active = c.get("/api/sessions/active").json()
        assert [s["id"] for s in active] == [ready["session_id"]]
        _turn(ws, "CV-5 conveyor E3 aa raha hai")
        _turn(ws, "work order banao")
        _turn(ws, "haan")
        live = c.get("/api/metrics/summary").json()
        assert live["sessions"]["live_now"] == 1
        ws.send_text(json.dumps({"type": "stop"}))
        json.loads(ws.receive_text())
    m = c.get("/api/metrics/summary").json()
    assert m["latency"]["turns"] == 3
    assert m["latency"]["median_ms"] is not None and m["latency"]["p90_ms"] is not None
    assert m["latency"]["p90_ms"] >= m["latency"]["median_ms"]
    assert m["actions"]["completed"] == 1
    assert m["sessions"]["today"] == 1 and m["sessions"]["live_now"] == 0
    assert m["sessions"]["channels"] == {"scripted": 1}
    assert {lang["code"] for lang in m["languages"]} == {"hi-en"}
    assert any(f["machine_id"] == "CV-5" for f in m["top_faults"])
    assert c.get("/api/sessions/active").json() == []


def test_console_stream_relays_bus_messages(app_client: tuple[Any, TestClient]) -> None:
    app, c = app_client
    bus = app.state.services.bus
    with c.stream("GET", "/api/console/stream", params={"limit": 1}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        lines = r.iter_lines()
        data: list[dict[str, Any]] = []
        for line in lines:
            if line.startswith("data:"):
                data.append(json.loads(line[5:]))
                if data[-1]["type"] == "hello":
                    bus.publish("console", {"type": "approval", "approval": {"id": 7}})
                else:
                    break
    assert [d["type"] for d in data] == ["hello", "approval"]
    assert data[1]["approval"]["id"] == 7


def test_console_page(app_client: tuple[Any, TestClient]) -> None:
    _, c = app_client
    html = c.get("/console").text
    assert "Supervisor console" in html
    assert "Approval queue" in html and "₹5,000" in html and "30 minutes" in html
    assert 'data-testid="build-sha"' in html
    assert "Gemini key not set: scripted demo" in html
    # The technician page links to the console.
    assert 'href="/console"' in c.get("/").text
