"""Structured JSON logs (Cloud Logging friendly) and Prometheus metrics, no extra dependencies.

Logs: one JSON object per line with `severity`, `message`, `time`, `logger` and the event's
fields, which Cloud Logging turns into `jsonPayload` with the right severity.
Metrics: a small thread-safe registry rendered in the Prometheus text format at `/metrics`.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

log = logging.getLogger("kaam_saathi.events")

# ------------------------------------------------------------------------ logging
_RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {
    "message",
    "asctime",
    "color_message",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "severity": record.levelname,
            "message": record.getMessage(),
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "logger": record.name,
        }
        for key, value in vars(record).items():
            if key not in _RESERVED and not key.startswith("_"):
                out[key] = value
        if record.exc_info:
            out["exception"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO", fmt: str = "json") -> None:
    """Root logging: JSON lines on stdout (or plain text for local development)."""
    handler = logging.StreamHandler(sys.stdout)
    if fmt == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "_kaam_saathi", False):
            root.removeHandler(h)
    handler._kaam_saathi = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level.upper())
    # uvicorn installs its own handlers before importing the app: send them through ours.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
    for noisy in ("httpx", "httpcore", "google_genai", "websockets"):
        logging.getLogger(noisy).setLevel(max(logging.WARNING, root.level))


def event(kind: str, level: int = logging.INFO, **fields: Any) -> None:
    """Log one structured event, e.g. event("tool_call", tool="check_spares", latency_ms=12)."""
    safe = {k if k not in _RESERVED else f"{k}_": v for k, v in fields.items()}
    log.log(level, kind, extra={"event": kind, **safe})


# ------------------------------------------------------------------------ metrics
Labels = tuple[tuple[str, str], ...]
LATENCY_BUCKETS_MS = (50, 100, 250, 500, 750, 1000, 1500, 2000, 3000, 5000, 10000)


def _labels(labels: dict[str, Any] | None) -> Labels:
    return tuple(sorted((k, str(v)) for k, v in (labels or {}).items()))


def _fmt_labels(labels: Labels, extra: tuple[tuple[str, str], ...] = ()) -> str:
    items = labels + extra
    if not items:
        return ""
    esc = (v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") for _, v in items)
    return "{" + ",".join(f'{k}="{v}"' for (k, _), v in zip(items, esc, strict=True)) + "}"


class Registry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._help: dict[str, tuple[str, str]] = {}  # name -> (type, help)
        self._counters: dict[str, dict[Labels, float]] = {}
        self._hist: dict[str, dict[Labels, list[float]]] = {}  # bucket counts + sum + count
        self._buckets: dict[str, tuple[float, ...]] = {}
        self._gauges: dict[str, Callable[[], float]] = {}

    def describe(self, name: str, kind: str, help_text: str) -> None:
        self._help[name] = (kind, help_text)

    def inc(self, name: str, labels: dict[str, Any] | None = None, value: float = 1.0) -> None:
        with self._lock:
            series = self._counters.setdefault(name, {})
            key = _labels(labels)
            series[key] = series.get(key, 0.0) + value

    def observe(self, name: str, value: float, labels: dict[str, Any] | None = None) -> None:
        buckets = self._buckets.setdefault(name, LATENCY_BUCKETS_MS)
        with self._lock:
            series = self._hist.setdefault(name, {})
            key = _labels(labels)
            row = series.setdefault(key, [0.0] * (len(buckets) + 2))
            for i, b in enumerate(buckets):
                if value <= b:
                    row[i] += 1
            row[-2] += value
            row[-1] += 1

    def gauge(self, name: str, fn: Callable[[], float]) -> None:
        self._gauges[name] = fn

    def value(self, name: str, labels: dict[str, Any] | None = None) -> float:
        with self._lock:
            if name in self._counters:
                return self._counters[name].get(_labels(labels), 0.0)
            row = self._hist.get(name, {}).get(_labels(labels))
            return row[-1] if row else 0.0

    def render(self) -> str:
        lines: list[str] = []

        def head(name: str, default: str) -> None:
            kind, text = self._help.get(name, (default, name))
            lines.append(f"# HELP {name} {text}")
            lines.append(f"# TYPE {name} {kind}")

        with self._lock:
            for name, series in sorted(self._counters.items()):
                head(name, "counter")
                for labels, v in sorted(series.items()):
                    lines.append(f"{name}{_fmt_labels(labels)} {v:g}")
            for name, hist in sorted(self._hist.items()):
                head(name, "histogram")
                buckets = self._buckets[name]
                for labels, row in sorted(hist.items()):
                    for i, b in enumerate(buckets):
                        le = _fmt_labels(labels, (("le", f"{b:g}"),))
                        lines.append(f"{name}_bucket{le} {row[i]:g}")
                    le = _fmt_labels(labels, (("le", "+Inf"),))
                    lines.append(f"{name}_bucket{le} {row[-1]:g}")
                    lines.append(f"{name}_sum{_fmt_labels(labels)} {row[-2]:g}")
                    lines.append(f"{name}_count{_fmt_labels(labels)} {row[-1]:g}")
        for name, fn in sorted(self._gauges.items()):
            head(name, "gauge")
            try:
                lines.append(f"{name} {float(fn()):g}")
            except Exception:
                lines.append(f"{name} NaN")
        return "\n".join(lines) + "\n"


METRICS = Registry()
for _name, _kind, _help in (
    ("ks_sessions_total", "counter", "Voice sessions started, by channel and mode."),
    ("ks_turns_total", "counter", "Agent replies (turns), by mode and language."),
    ("ks_turn_latency_ms", "histogram", "End of technician speech to first reply, milliseconds."),
    ("ks_tool_calls_total", "counter", "Tool calls by tool and outcome."),
    ("ks_tool_latency_ms", "histogram", "Tool call duration, milliseconds."),
    ("ks_interruptions_total", "counter", "Replies interrupted by the technician (barge-in)."),
    ("ks_live_fallbacks_total", "counter", "Sessions switched from Gemini Live to scripted mode."),
    ("ks_cap_refusals_total", "counter", "Live sessions refused by a cap, by cap."),
    ("ks_live_sessions_active", "gauge", "Gemini Live sessions open now."),
    ("ks_sessions_active", "gauge", "Voice sessions open now (live and scripted)."),
    ("ks_live_minutes_today", "gauge", "Gemini Live minutes used today (IST)."),
):
    METRICS.describe(_name, _kind, _help)
