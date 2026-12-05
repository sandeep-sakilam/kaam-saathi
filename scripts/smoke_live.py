#!/usr/bin/env python3
"""One real voice session through the app's WebSocket: a tool call, an interruption, latency.

Usage:
  uv run python scripts/smoke_live.py https://YOUR-SERVICE.run.app      # the deployed app
  GEMINI_API_KEY=... uv run python scripts/smoke_live.py                # a local app, started here
  uv run python scripts/smoke_live.py URL --mode scripted               # free check, no Gemini

What it does (about 4 real Gemini Live turns, well inside the build budget):
1. opens /ws/live in live mode and checks the server really chose Gemini Live;
2. asks about the E-42 fault on P-301 and waits for a tool call (search_knowledge) and the reply;
3. asks a second question and, as soon as the reply starts, talks over it to interrupt it
   (a WAV file of speech with --barge-in-wav, otherwise typed text), then checks for `interrupted`;
4. prints per-turn latency (end of question to first reply, measured by the server and here).

Exit code 0 only when the session was live, a tool was called and a reply arrived. The
interruption is reported; with typed text the Live API may not treat it as barge-in, so a
missed interruption is a warning unless --require-interrupt is given.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import sys
import threading
import time
import wave
from contextlib import suppress
from pathlib import Path
from typing import Any

import websockets

Q1 = "Line 3 pump P-301 is showing error E-42 and there is vibration. What should I check first?"
Q2 = "Tell me in detail every step to replace the mechanical seal on P-301."
BARGE = "Stop. Just tell me which spare part I need."


def ws_url(base: str) -> str:
    base = base.rstrip("/")
    if base.startswith("https://"):
        return "wss://" + base[len("https://") :] + "/ws/live"
    if base.startswith("http://"):
        return "ws://" + base[len("http://") :] + "/ws/live"
    return base


def start_local_server() -> str:
    """Start the app in this process (settings from the environment, e.g. GEMINI_API_KEY)."""
    import uvicorn

    from kaam_saathi.main import create_app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 30
    while not server.started and time.time() < deadline:
        time.sleep(0.1)
    if not server.started:
        sys.exit("local server did not start")
    return f"http://127.0.0.1:{port}"


def wav_frames(path: Path) -> list[bytes]:
    """16 kHz mono 16-bit WAV as 20 ms frames."""
    with wave.open(str(path)) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
            sys.exit("--barge-in-wav must be 16 kHz, mono, 16-bit PCM")
        data = w.readframes(w.getnframes())
    return [data[i : i + 640] for i in range(0, len(data), 640)]


class Turn:
    def __init__(self, question: str) -> None:
        self.question = question
        self.sent = time.monotonic()
        self.first_reply: float | None = None
        self.audio_bytes = 0
        self.text = ""
        self.tools: list[str] = []
        self.server_ms: float | None = None
        self.interrupted = False
        self.done = asyncio.Event()
        self.started = asyncio.Event()

    def mark_reply(self) -> None:
        if self.first_reply is None:
            self.first_reply = time.monotonic()
            self.started.set()

    def client_ms(self) -> float | None:
        return None if self.first_reply is None else (self.first_reply - self.sent) * 1000


async def run(args: argparse.Namespace) -> int:
    base = args.url or start_local_server()
    url = ws_url(base)
    print(f"connecting to {url} (mode {args.mode})")
    turns: list[Turn] = []
    errors: list[str] = []
    state: dict[str, Any] = {}
    async with websockets.connect(url, max_size=2**22, open_timeout=20) as ws:
        await ws.send(json.dumps({"type": "start", "mode": args.mode, "machine_id": "P-301"}))
        ready = json.loads(await asyncio.wait_for(ws.recv(), 30))
        state["ready"] = ready
        print(f"ready: mode={ready.get('mode')} model={ready.get('model', '')}")

        async def reader() -> None:
            async for raw in ws:
                turn = turns[-1] if turns else None
                if isinstance(raw, bytes):
                    if turn is not None:
                        turn.mark_reply()
                        turn.audio_bytes += len(raw)
                    continue
                msg = json.loads(raw)
                kind = msg.get("type")
                if kind in ("limit", "mode", "notice", "error"):
                    print(f"  [{kind}] {msg.get('message') or msg.get('text') or msg}")
                    if kind == "error":
                        errors.append(str(msg.get("message")))
                    if kind in ("limit", "mode"):
                        state["fell_back"] = True
                if turn is None:
                    continue
                if kind == "transcript" and msg.get("role") == "agent":
                    turn.mark_reply()
                    turn.text += msg.get("text", "")
                elif kind == "tool_call":
                    turn.tools.append(str(msg.get("name")))
                elif kind == "latency":
                    turn.server_ms = msg.get("turn_ms")
                elif kind == "interrupted":
                    turn.interrupted = True
                elif kind == "turn_complete":
                    turn.done.set()
                elif kind == "session_end":
                    turn.done.set()
                    return

        task = asyncio.create_task(reader())
        try:
            # Turn 1: fault question, expect a knowledge tool call.
            t1 = Turn(Q1)
            turns.append(t1)
            await ws.send(json.dumps({"type": "text", "text": Q1}))
            await asyncio.wait_for(t1.done.wait(), args.timeout)

            # Turn 2: long answer, interrupted as soon as it starts.
            t2 = Turn(Q2)
            turns.append(t2)
            await ws.send(json.dumps({"type": "text", "text": Q2}))
            with suppress(TimeoutError):
                await asyncio.wait_for(t2.started.wait(), args.timeout)
            await asyncio.sleep(0.6)  # let the reply get going
            t3 = Turn(BARGE)
            if args.barge_in_wav:
                for frame in wav_frames(Path(args.barge_in_wav)):
                    await ws.send(frame)
                    await asyncio.sleep(0.02)
                await ws.send(json.dumps({"type": "audio_end"}))
            else:
                await ws.send(json.dumps({"type": "interrupt"}))
                await ws.send(json.dumps({"type": "text", "text": BARGE}))
            with suppress(TimeoutError):
                await asyncio.wait_for(t2.done.wait(), args.timeout)
            turns.append(t3)
            with suppress(TimeoutError):
                await asyncio.wait_for(t3.done.wait(), args.timeout)
        except TimeoutError:
            errors.append(f"no turn_complete within {args.timeout:.0f} s")
        finally:
            with suppress(Exception):
                await ws.send(json.dumps({"type": "stop"}))
            with suppress(Exception):
                await asyncio.wait_for(task, 5)
            task.cancel()

    print()
    for i, t in enumerate(turns, 1):
        cm = t.client_ms()
        print(f"turn {i}: {t.question}")
        print(
            f"  tools={t.tools or '-'} server_latency_ms={t.server_ms} "
            f"client_first_reply_ms={round(cm) if cm is not None else None} "
            f"audio_kb={t.audio_bytes // 1024} interrupted={t.interrupted}"
        )
        if t.text:
            print(f"  reply: {t.text[:240]}")
    live = state.get("ready", {}).get("mode") == args.mode and not state.get("fell_back")
    tool_called = any(t.tools for t in turns)
    replied = bool(turns) and turns[0].first_reply is not None
    interrupted = len(turns) > 1 and turns[1].interrupted
    print()
    print(f"session in {args.mode} mode: {'yes' if live else 'NO'}")
    print(f"tool call: {'yes' if tool_called else 'NO'}")
    print(f"reply received: {'yes' if replied else 'NO'}")
    print(f"interruption reported: {'yes' if interrupted else 'no'}")
    for e in errors:
        print(f"error: {e}")
    ok = live and tool_called and replied and not errors
    if args.require_interrupt and not interrupted:
        ok = False
    print("SMOKE LIVE: PASS" if ok else "SMOKE LIVE: FAIL")
    return 0 if ok else 1


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("url", nargs="?", help="app base URL; omit to start the app locally")
    p.add_argument("--mode", choices=["live", "scripted"], default="live")
    p.add_argument("--barge-in-wav", help="16 kHz mono WAV of speech used to interrupt")
    p.add_argument("--require-interrupt", action="store_true")
    p.add_argument("--timeout", type=float, default=float(os.environ.get("SMOKE_TIMEOUT", 45)))
    sys.exit(asyncio.run(run(p.parse_args())))


if __name__ == "__main__":
    main()
