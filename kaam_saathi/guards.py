"""Public-link safety: caps on Gemini Live sessions (scripted sessions cost nothing).

- at most N concurrent live sessions;
- at most M live sessions per client IP per rolling hour;
- each live session ends after SESSION_MAX_SECONDS (enforced by the bridge);
- a daily budget of live minutes (IST day), which also shortens the last sessions.

When a cap is hit the session starts in scripted demo mode instead, with an explanation.
State is in memory: one Cloud Run instance serves the demo (see DECISIONS.md).
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from kaam_saathi.timefmt import IST


@dataclass
class CapDecision:
    allowed: bool
    cap: str | None = None
    message: str = ""
    max_seconds: float | None = None  # session length allowed by the daily budget


@dataclass
class LiveGuard:
    max_concurrent: int = 5
    per_ip_per_hour: int = 15
    daily_minutes: float = 180.0
    session_max_seconds: float = 600.0
    clock: Callable[[], float] = time.time
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _open: dict[str, float] = field(default_factory=dict, repr=False)  # session -> start
    _by_ip: dict[str, deque[float]] = field(default_factory=dict, repr=False)
    _day: str = ""
    _used_s: float = 0.0

    def _today(self) -> str:
        return datetime.fromtimestamp(self.clock(), IST).strftime("%Y-%m-%d")

    def _roll_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day, self._used_s = today, 0.0

    def used_seconds(self) -> float:
        with self._lock:
            self._roll_day()
            now = self.clock()
            return self._used_s + sum(now - t for t in self._open.values())

    def active(self) -> int:
        with self._lock:
            return len(self._open)

    def check_and_start(self, session_id: str, client: str) -> CapDecision:
        """Reserve a live session for this client, or say which cap stops it."""
        with self._lock:
            self._roll_day()
            now = self.clock()
            if len(self._open) >= self.max_concurrent:
                return CapDecision(
                    False,
                    "concurrent",
                    f"All {self.max_concurrent} live voice slots are in use right now.",
                )
            hits = self._by_ip.setdefault(client, deque())
            while hits and now - hits[0] > 3600:
                hits.popleft()
            if len(hits) >= self.per_ip_per_hour:
                wait_min = max(1, round((3600 - (now - hits[0])) / 60))
                return CapDecision(
                    False,
                    "per_ip_hour",
                    f"This device has used its {self.per_ip_per_hour} live sessions for this "
                    f"hour; live voice is available again in about {wait_min} minutes.",
                )
            used = self._used_s + sum(now - t for t in self._open.values())
            left = self.daily_minutes * 60 - used
            if left < 30:
                return CapDecision(
                    False,
                    "daily_budget",
                    f"Today's live voice budget ({self.daily_minutes:g} minutes) is used up.",
                )
            hits.append(now)
            self._open[session_id] = now
            return CapDecision(True, max_seconds=min(self.session_max_seconds, left))

    def end(self, session_id: str) -> None:
        with self._lock:
            start = self._open.pop(session_id, None)
            if start is not None:
                self._roll_day()
                self._used_s += max(0.0, self.clock() - start)


def client_key(host: str | None, salt: str = "kaam-saathi") -> str:
    """Stable, non-reversible client id for caps and the sessions table (no raw IPs stored)."""
    return hashlib.sha256(f"{salt}:{host or 'unknown'}".encode()).hexdigest()[:16]
