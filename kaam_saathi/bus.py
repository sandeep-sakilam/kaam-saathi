"""In-process publish/subscribe for live updates (supervisor console, technician sessions).

Thread-safe: tools run in worker threads and publish; subscribers are asyncio queues.
Topics: `console` (everything the supervisor sees) and `session:<id>` (one technician).
For several Cloud Run instances, swap this for Redis/PubSub behind the same two methods.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

Message = dict[str, Any]


class EventBus:
    def __init__(self, max_queue: int = 500) -> None:
        self._subs: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[Message]]]] = {}
        self._lock = threading.Lock()
        self.max_queue = max_queue

    def publish(self, topic: str, message: Message) -> int:
        with self._lock:
            subs = list(self._subs.get(topic, ()))
        for loop, queue in subs:

            def put(q: asyncio.Queue[Message] = queue) -> None:
                if q.qsize() < self.max_queue:
                    q.put_nowait(message)

            try:
                loop.call_soon_threadsafe(put)
            except RuntimeError:  # loop closed
                self._remove(topic, (loop, queue))
        return len(subs)

    def _remove(
        self, topic: str, sub: tuple[asyncio.AbstractEventLoop, asyncio.Queue[Message]]
    ) -> None:
        with self._lock:
            self._subs.get(topic, set()).discard(sub)

    @asynccontextmanager
    async def subscribe(self, *topics: str) -> AsyncIterator[asyncio.Queue[Message]]:
        queue: asyncio.Queue[Message] = asyncio.Queue()
        sub = (asyncio.get_running_loop(), queue)
        with self._lock:
            for t in topics:
                self._subs.setdefault(t, set()).add(sub)
        try:
            yield queue
        finally:
            for t in topics:
                self._remove(t, sub)

    def subscribers(self, topic: str) -> int:
        with self._lock:
            return len(self._subs.get(topic, ()))
