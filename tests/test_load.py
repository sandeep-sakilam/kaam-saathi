"""K16: five concurrent live sessions (mock adapter) through a real server; latency and memory."""

from __future__ import annotations

import asyncio
import json
import socket
import statistics
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
import websockets

from kaam_saathi.db import Database
from kaam_saathi.demo.seed import seed_if_empty
from kaam_saathi.main import create_app
from tests.conftest import make_settings

SESSIONS = [
    ["Line 3 pump E-42 de raha hai, vibration bhi", "seal kit check karo", "history batao"],
    ["प्रेस HP-1 में H-45 आ रहा है", "spares check karo", "senior ko bulao"],
    ["కంప్రెసర్ AC-2 లో F-07 వస్తోంది", "stock check చేయండి", "history"],
    ["கன்வேயர் CV-5 E3 வருது", "spare stock check", "history"],
    ["CNC lathe L-12 shows alarm 2045", "check spares for the chuck seal", "history"],
]
TURN_P95_LIMIT_S = 2.0
RSS_GROWTH_LIMIT_MB = 150


def _rss_mb() -> float:
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    return 0.0


@pytest.fixture(params=["test-db", "sqlite-file"])
def server(
    request: pytest.FixtureRequest, db: Database, tmp_path: Path
) -> Iterator[tuple[str, Any]]:
    """The test database (in-memory SQLite, or PostgreSQL in CI) and the default file SQLite."""
    if request.param == "sqlite-file":
        db = Database(f"sqlite:///{tmp_path / 'load.db'}")
        db.create_all()
        seed_if_empty(db)
    app = create_app(make_settings(scripted_word_delay=0.0), db=db)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"ws://127.0.0.1:{port}/ws/live", app
    srv.should_exit = True
    thread.join(timeout=10)


async def _session(url: str, phrases: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {"turns": [], "server_ms": [], "replies": 0, "errors": []}
    async with websockets.connect(url, open_timeout=10) as ws:
        await ws.send(json.dumps({"type": "start", "mode": "live"}))
        ready = json.loads(await ws.recv())
        assert ready["type"] == "ready", ready
        for text in phrases:
            t0 = time.perf_counter()
            await ws.send(json.dumps({"type": "text", "text": text}))
            got_reply = False
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
                if msg["type"] == "transcript" and msg.get("role") == "agent":
                    got_reply = True
                elif msg["type"] == "latency" and msg.get("last_ms") is not None:
                    out["server_ms"].append(msg["last_ms"])
                elif msg["type"] == "error":
                    out["errors"].append(msg)
                elif msg["type"] == "turn_complete":
                    break
            out["turns"].append(time.perf_counter() - t0)
            out["replies"] += int(got_reply)
        await ws.send(json.dumps({"type": "stop"}))
    return out


def test_five_concurrent_sessions(server: tuple[str, Any]) -> None:
    url, app = server
    peak = {"active": 0}

    async def watch(stop: asyncio.Event) -> None:
        while not stop.is_set():
            peak["active"] = max(peak["active"], len(app.state.services.active_sessions))
            await asyncio.sleep(0.005)

    async def run() -> list[dict[str, Any]]:
        stop = asyncio.Event()
        watcher = asyncio.create_task(watch(stop))
        results = await asyncio.gather(*(_session(url, p) for p in SESSIONS))
        stop.set()
        await watcher
        return list(results)

    rss_before = _rss_mb()
    t0 = time.perf_counter()
    results = asyncio.run(run())
    wall = time.perf_counter() - t0
    rss_growth = _rss_mb() - rss_before

    turns = sorted(t for r in results for t in r["turns"])
    p95 = turns[max(0, round(0.95 * len(turns)) - 1)]
    assert len(turns) == sum(len(p) for p in SESSIONS)
    assert all(r["replies"] == len(p) for r, p in zip(results, SESSIONS, strict=True))
    assert not [e for r in results for e in r["errors"]]
    assert peak["active"] == len(SESSIONS), peak  # really concurrent
    assert p95 < TURN_P95_LIMIT_S, (p95, turns)
    assert rss_growth < RSS_GROWTH_LIMIT_MB, rss_growth
    print(f"\n5 sessions, {len(turns)} turns in {wall:.2f}s; turn median "
          f"{statistics.median(turns) * 1000:.0f} ms, p95 {p95 * 1000:.0f} ms; "
          f"RSS +{rss_growth:.1f} MB; peak active {peak['active']}")  # fmt: skip
