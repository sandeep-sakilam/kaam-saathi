"""Console and benchmark metrics, computed from the database (events, actions, sessions)."""

from __future__ import annotations

import math
import statistics
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from kaam_saathi import models as m
from kaam_saathi.db import as_utc, utcnow
from kaam_saathi.knowledge.text import language_name
from kaam_saathi.timefmt import IST

EXECUTED = ("confirmed", "approved")


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile (q in 0..100); None for no data."""
    if not values:
        return None
    s = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(s)))
    return s[rank - 1]


def _utc(dt: datetime) -> datetime:
    out = as_utc(dt)
    assert out is not None
    return out


def ist_midnight(now: datetime) -> datetime:
    local = _utc(now).astimezone(IST)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def summary(s: Session, now: datetime | None = None, hours: int = 24) -> dict[str, Any]:
    """Headline numbers for the supervisor console over the last `hours`."""
    now = now or utcnow()
    since = now - timedelta(hours=hours)
    today = ist_midnight(now)

    turns = s.scalars(
        select(m.Event).where(m.Event.kind == "turn", m.Event.created_at >= since)
    ).all()
    lat = [float(e.latency_ms) for e in turns if e.latency_ms is not None]
    tools = [float((e.detail or {}).get("tools_ms") or 0) for e in turns]

    actions = s.scalars(select(m.ProposedAction).where(m.ProposedAction.created_at >= since)).all()
    by_status = Counter(a.status for a in actions)
    approvals = Counter(
        s.scalars(select(m.Approval.status).where(m.Approval.created_at >= since)).all()
    )
    pending_now = s.scalar(
        select(func.count()).select_from(m.Approval).where(m.Approval.status == "pending")
    )

    sessions = s.scalars(select(m.SessionRecord).where(m.SessionRecord.started_at >= since)).all()
    # Sessions per language: from turns (covers sessions still open) and closed sessions.
    pairs = {(e.session_id, (e.detail or {}).get("language")) for e in turns}
    for rec in sessions:
        pairs.update((rec.id, lang) for lang in rec.languages_seen or [])
    langs: Counter[str] = Counter(lang for _, lang in pairs if lang)
    sessions_today = sum(1 for rec in sessions if _utc(rec.started_at) >= today)

    faults = s.execute(
        select(m.Fault.machine_id, m.Fault.code, func.count())
        .group_by(m.Fault.machine_id, m.Fault.code)
        .order_by(func.count().desc(), m.Fault.machine_id)
        .limit(5)
    ).all()

    open_escalations = s.scalar(
        select(func.count()).select_from(m.Escalation).where(m.Escalation.status == "open")
    )
    interruptions = s.scalar(
        select(func.count())
        .select_from(m.Event)
        .where(m.Event.kind == "interruption", m.Event.created_at >= since)
    )

    return {
        "window_hours": hours,
        "generated_at": _utc(now).astimezone(IST).isoformat(timespec="seconds"),
        "latency": {
            "turns": len(lat),
            "median_ms": round(statistics.median(lat)) if lat else None,
            "p90_ms": round(percentile(lat, 90) or 0) if lat else None,
            "tools_median_ms": round(statistics.median(tools)) if tools else None,
        },
        "actions": {
            "completed": sum(by_status[st] for st in EXECUTED),
            "proposed": len(actions),
            "undone": by_status["undone"],
            "by_status": dict(by_status),
        },
        "approvals": {
            "pending": int(pending_now or 0),
            "approved": approvals["approved"],
            "rejected": approvals["rejected"],
        },
        "sessions": {
            "today": sessions_today,
            "window": len(sessions),
            "channels": dict(Counter(rec.channel for rec in sessions)),
        },
        "languages": [
            {"code": code, "name": language_name(code), "sessions": n}
            for code, n in langs.most_common()
        ],
        "top_faults": [
            {"machine_id": mid, "code": code or "none", "count": int(n)} for mid, code, n in faults
        ],
        "escalations_open": int(open_escalations or 0),
        "interruptions": int(interruptions or 0),
    }
