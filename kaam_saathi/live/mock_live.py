"""Mock live adapter: text in, scripted replies out, real tool calls through the bridge.

Used in tests and whenever no Gemini key is set (scripted demo). It behaves like a live
session: replies stream word by word, a new utterance (or a client barge-in) while a reply
is streaming produces an `Interrupted` event, and tool calls go out as `ToolCall` events
that the bridge executes with the real tools and answers with `send_tool_responses`.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
from collections.abc import AsyncIterator
from typing import Any

from kaam_saathi.live.adapter import LiveConfig
from kaam_saathi.live.events import (
    FunctionCall,
    Interrupted,
    LiveEvent,
    TextOut,
    ToolCall,
    TurnComplete,
)
from kaam_saathi.live.scripted import ScriptedBrain

_ids = itertools.count(1)


class MockLiveSession:
    output_rate = 0  # no audio: the browser speaks TextOut(speak=True) with speech synthesis

    def __init__(self, config: LiveConfig, word_delay_s: float) -> None:
        self.config = config
        self.word_delay_s = word_delay_s
        self.brain = ScriptedBrain()
        self._queue: asyncio.Queue[LiveEvent | None] = asyncio.Queue()
        self._turn: asyncio.Task[None] | None = None
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._streaming = False
        self._closed = False

    # ------------------------------------------------------------------ input
    async def send_audio(self, pcm16: bytes) -> None:
        return None  # the mock understands text only (browser speech recognition or typing)

    async def send_audio_end(self) -> None:
        return None

    async def send_image(self, data: bytes, mime_type: str) -> None:
        return None

    async def send_text(self, text: str) -> None:
        await self._barge_in()
        self._turn = asyncio.create_task(self._run_turn(text))

    async def send_notice(self, text: str) -> None:
        return None  # notices are handled through `send_event_notice`

    async def send_event_notice(self, message: dict[str, Any]) -> None:
        lines = self.brain.notice(message)
        if lines:
            await self._barge_in()
            self._turn = asyncio.create_task(self._speak(lines))

    async def interrupt(self) -> None:
        await self._barge_in()

    async def send_tool_responses(self, responses: list[tuple[str, str, dict[str, Any]]]) -> None:
        for call_id, _name, result in responses:
            fut = self._pending.pop(call_id, None)
            if fut is not None and not fut.done():
                fut.set_result(result)

    # ----------------------------------------------------------------- output
    async def events(self) -> AsyncIterator[LiveEvent]:
        while True:
            event = await self._queue.get()
            if event is None:
                return
            yield event

    async def close(self) -> None:
        self._closed = True
        await self._cancel_turn()
        await self._queue.put(None)

    # --------------------------------------------------------------- internals
    async def _barge_in(self) -> None:
        if self._turn is not None and not self._turn.done():
            was_streaming = self._streaming
            await self._cancel_turn()
            if was_streaming:
                await self._queue.put(Interrupted())

    async def _cancel_turn(self) -> None:
        if self._turn is not None and not self._turn.done():
            self._turn.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._turn
        self._streaming = False
        for fut in self._pending.values():
            fut.cancel()
        self._pending.clear()

    async def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        call_id = f"mock-{next(_ids)}"
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[call_id] = fut
        await self._queue.put(ToolCall([FunctionCall(call_id, name, args)]))
        return await fut

    async def _run_turn(self, text: str) -> None:
        lines = await self.brain.respond(text, self._call_tool)
        await self._speak(lines)

    async def _speak(self, lines: list[str]) -> None:
        lang = self.brain.state.language
        self._streaming = True
        try:
            for line in lines:
                words = line.split(" ")
                for i in range(0, len(words), 3):
                    chunk = " ".join(words[i : i + 3])
                    end = i + 3 >= len(words)
                    await self._queue.put(TextOut(chunk + (" " if not end else ""), True, lang))
                    if self.word_delay_s:
                        await asyncio.sleep(self.word_delay_s)
                await self._queue.put(TextOut("\n", True, lang))
        finally:
            self._streaming = False
        await self._queue.put(TurnComplete())


class MockLiveAdapter:
    name = "mock-live"
    model = "scripted-demo"
    is_mock = True

    def __init__(self, word_delay_s: float = 0.06) -> None:
        self.word_delay_s = word_delay_s

    async def connect(self, config: LiveConfig) -> MockLiveSession:
        return MockLiveSession(config, self.word_delay_s)
