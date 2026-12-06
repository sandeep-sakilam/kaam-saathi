"""Hands-free on the floor: after a session times out, the app keeps listening and the next
question starts a new session without touching the phone; the screen is kept awake.

Scripted mode runs against the real server (with a 2 s silence limit) and a fake browser
speech recognizer. Live mode needs a Gemini key on the server, so its client side is tested
against a fake /ws/live and a synthetic microphone whose loudness the test controls.
"""

from __future__ import annotations

import json
import socket
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from playwright.sync_api import expect

from kaam_saathi.db import Database
from kaam_saathi.main import create_app
from tests.conftest import make_settings

pytestmark = pytest.mark.e2e

HINGLISH = "Line 3 pump E-42 de raha hai, vibration bhi"

FAKES = """
window.__wake = [];
Object.defineProperty(navigator, "wakeLock", { configurable: true, value: {
  request: async (type) => {
    window.__wake.push(type);
    const handlers = [];
    return { addEventListener: (_, h) => handlers.push(h),
             release: async () => { window.__wake.push("released"); handlers.forEach((h) => h()); } };
  },
}});
class FakeRecognition {
  start() { window.__rec = this; window.__recStarts = (window.__recStarts || 0) + 1; }
  stop() { if (window.__rec === this) window.__rec = null; setTimeout(() => this.onend && this.onend(), 0); }
}
window.SpeechRecognition = FakeRecognition;
window.webkitSpeechRecognition = FakeRecognition;
window.__say = (text) => {
  const result = [{ transcript: text }];
  result.isFinal = true;
  window.__rec.onresult({ resultIndex: 0, results: [result] });
};
window.__gain = 0;
navigator.mediaDevices.getUserMedia = async () => {
  const ctx = new AudioContext();
  await ctx.resume();
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  gain.gain.value = window.__gain;
  window.__setLoud = (on) => { window.__gain = on ? 0.5 : 0; gain.gain.value = window.__gain; };
  const dest = ctx.createMediaStreamDestination();
  osc.connect(gain).connect(dest);
  osc.start();
  return dest.stream;
};
"""


@pytest.fixture(scope="module")
def short_idle_url() -> Iterator[str]:
    """A server whose sessions end after 2 s of silence."""
    db_path = Path(tempfile.mkdtemp()) / "hands-free.db"
    settings = make_settings(
        database_url=f"sqlite:///{db_path}", scripted_word_delay=0.01, session_idle_seconds=2
    )
    app = create_app(settings, db=Database(settings.database_url))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not server.started:
        if time.time() > deadline:
            raise RuntimeError("server did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def fake_page(browser: Any) -> Iterator[Any]:
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.add_init_script(FAKES)
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    yield pg
    ctx.close()
    assert not errors, errors


def turns(page: Any) -> int:
    return int(page.evaluate("window.KS.events.filter(e => e === 'turn_complete').length"))


def test_scripted_hands_free_survives_the_silence_limit(
    fake_page: Any, short_idle_url: str
) -> None:
    pg = fake_page
    pg.goto(short_idle_url + "/")
    pg.get_by_test_id("hands-free").check()
    expect(pg.get_by_test_id("ptt")).to_contain_text("Hands-free on")
    expect(pg.locator("#ptt-hint")).to_contain_text("keeps listening between questions")
    pg.wait_for_function("window.__rec && window.__wake.includes('screen')")
    assert pg.evaluate("window.KS.wakeLock")

    n = turns(pg)
    pg.evaluate(f"window.__say({json.dumps(HINGLISH)})")
    pg.wait_for_function(f"window.KS.events.filter(e => e === 'turn_complete').length > {n}")
    expect(pg.get_by_test_id("msg-agent").last).to_contain_text("Pehle safety")
    first = pg.evaluate("window.KS.sessionId")

    # Nobody speaks for 2 s: the session ends, but hands-free keeps listening.
    expect(pg.locator(".sys").last).to_contain_text("Hands-free is still listening", timeout=10000)
    expect(pg.get_by_test_id("connection")).to_have_text("Hands-free: listening")
    expect(pg.get_by_test_id("hands-free")).to_be_checked()

    # The next question, without touching anything, opens a new session and is answered.
    n = turns(pg)
    pg.evaluate("window.__say('CNC lathe L-12 shows alarm 2045')")
    pg.wait_for_function(f"window.KS.events.filter(e => e === 'turn_complete').length > {n}")
    expect(pg.get_by_test_id("msg-agent").last).to_contain_text("Safety first")
    assert pg.evaluate("window.KS.sessionId") != first

    pg.get_by_test_id("hands-free").uncheck()
    expect(pg.locator("#ptt-hint")).to_contain_text("Hold the button")
    pg.wait_for_function("window.__wake.includes('released')")
    assert not pg.evaluate("window.KS.wakeLock")


def test_without_hands_free_the_note_asks_for_a_tap(fake_page: Any, short_idle_url: str) -> None:
    pg = fake_page
    pg.goto(short_idle_url + "/")
    pg.get_by_test_id("text-input").fill(HINGLISH)
    pg.get_by_test_id("send").click()
    expect(pg.locator(".sys").last).to_contain_text("Press talk or type", timeout=10000)
    expect(pg.get_by_test_id("connection")).to_have_text("Not connected")
    assert pg.evaluate("window.__wake.length") == 0


class FakeLive:
    """Stands in for /ws/live in live mode: records each connection and the audio it gets."""

    def __init__(self) -> None:
        self.conns: list[dict[str, Any]] = []

    def __call__(self, ws: Any) -> None:
        conn: dict[str, Any] = {"ws": ws, "frames": 0, "started": False}
        self.conns.append(conn)

        def on_message(message: Any) -> None:
            if isinstance(message, bytes):
                conn["frames"] += 1
                return
            msg = json.loads(message)
            if msg.get("type") == "start":
                conn["started"] = True
                ws.send(json.dumps({"type": "ready", "session_id": f"S-fake-{len(self.conns)}",
                                    "mode": "live", "model": "fake-live", "output_rate": 24000}))  # fmt: skip

        ws.on_message(on_message)

    def end(self, i: int, reason: str = "silence", turns: int = 0) -> None:
        ws = self.conns[i]["ws"]
        for _ in range(turns):
            ws.send(json.dumps({"type": "turn_complete"}))
        ws.send(json.dumps({"type": "session_end", "reason": reason}))


def wait_for(page: Any, cond: Any, what: str, timeout: float = 10.0) -> None:
    """Poll with page.wait_for_timeout: the sync API handles the fake socket only then."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"timed out waiting for {what}")


def test_live_hands_free_reconnects_on_speech(fake_page: Any, base_url: str) -> None:
    pg = fake_page
    fake = FakeLive()
    pg.route_web_socket("**/ws/live", fake)
    pg.goto(base_url + "/")
    pg.get_by_test_id("hands-free").check()
    expect(pg.get_by_test_id("connection")).to_have_text("Live · fake-live")
    wait_for(pg, lambda: fake.conns[0]["frames"] > 10, "audio streaming in the first session")

    # The session ends after a question was answered; the phone keeps listening, sends nothing.
    fake.end(0, turns=1)
    expect(pg.locator(".sys").last).to_contain_text("Hands-free is still listening")
    expect(pg.get_by_test_id("connection")).to_have_text("Hands-free: listening")
    pg.wait_for_timeout(800)  # silence does not reconnect
    assert len(fake.conns) == 1

    # Speaking opens a new session, and the audio kept while connecting is sent first.
    pg.evaluate("window.__setLoud(true)")
    wait_for(
        pg, lambda: len(fake.conns) == 2 and fake.conns[1]["started"], "a new session on speech"
    )
    wait_for(pg, lambda: fake.conns[1]["frames"] >= 10, "the buffered start of the question")
    expect(pg.get_by_test_id("connection")).to_have_text("Live · fake-live")
    assert pg.evaluate("window.KS.resumes") == 1

    # Three sessions in a row opened by noise with no question: hands-free switches itself off.
    for i in (1, 2, 3):
        wait_for(
            pg, lambda i=i: len(fake.conns) > i and fake.conns[i]["started"], f"session {i + 1}"
        )
        fake.end(i)
    expect(pg.get_by_test_id("hands-free")).not_to_be_checked()
    expect(pg.locator(".sys").last).to_contain_text("Hands-free is now off")
    pg.wait_for_function("window.__wake.includes('released')")
    pg.wait_for_timeout(800)
    assert len(fake.conns) == 4  # no more reconnects
