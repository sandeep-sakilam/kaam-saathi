"""Seed the demo plant (only when tables are empty) and reset it to the scripted state."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from kaam_saathi import models as m
from kaam_saathi.db import Database, utcnow
from kaam_saathi.demo import plant
from kaam_saathi.demo.content import load_demo_sources, load_tickets


def _parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)


def _machines() -> list[m.Machine]:
    return [
        m.Machine(
            id=x.id,
            name=x.name,
            type=x.type,
            model=x.model,
            oem=x.oem,
            line=x.line,
            location=x.location,
            criticality=x.criticality,
            installed_on=x.installed_on,
            aliases=list(x.aliases),
            error_codes=dict(x.error_codes),
        )
        for x in plant.MACHINES
    ]


def _spares() -> list[m.Spare]:
    return [
        m.Spare(
            id=s.id,
            name=s.name,
            machine_ids=list(s.machine_ids),
            stock=s.stock,
            reserved=0,
            reorder_level=s.reorder_level,
            location=s.location,
            lead_time_days=s.lead_time_days,
            unit_price_paise=s.unit_price_paise,
        )
        for s in plant.SPARES
    ]


def _history(tickets: list[dict[str, Any]]) -> tuple[list[m.WorkOrder], list[m.Fault]]:
    """Closed work orders and logged faults from the CMMS ticket export."""
    work_orders: list[m.WorkOrder] = []
    faults: list[m.Fault] = []
    for t in tickets:
        reported = _parse_ts(t["reported_at"])
        faults.append(
            m.Fault(
                machine_id=t["machine_id"],
                code=t.get("fault_code"),
                symptoms=t["symptoms"],
                created_at=reported,
            )
        )
        work_orders.append(
            m.WorkOrder(
                machine_id=t["machine_id"],
                fault_code=t.get("fault_code"),
                title=t["title"],
                status="closed",
                steps=[t["action"]],
                parts=[{"part_id": p, "qty": 1} for p in t.get("parts_used") or []],
                ticket_number=t["number"],
                notes=f"Cause: {t['cause']}",
                created_at=reported,
                closed_at=_parse_ts(t["closed_at"]),
                time_to_fix_min=t["time_to_fix_min"],
            )
        )
    return work_orders, faults


def _open_work_orders(now: datetime) -> list[m.WorkOrder]:
    """A realistic backlog for the supervisor console (none on P-301, the scripted demo)."""
    return [
        m.WorkOrder(
            machine_id="L-12",
            fault_code="AL-3007",
            title="Turret index timeout: replace indexing proximity sensor (waiting for part)",
            status="open",
            priority="high",
            steps=["Replace sensor SP-2004 when received", "Check turret clamp pressure"],
            parts=[{"part_id": "SP-2004", "qty": 1}],
            created_at=now - timedelta(days=2, hours=3),
        ),
        m.WorkOrder(
            machine_id="IM-4",
            fault_code="M-310",
            title="Zone 3 barrel heater: intermittent fault, check thermocouple then heater band",
            status="in_progress",
            priority="normal",
            steps=["Check thermocouple SP-6002 with multimeter", "Replace heater band if open"],
            parts=[{"part_id": "SP-6002", "qty": 1}],
            created_at=now - timedelta(hours=20),
        ),
    ]


def demo_source_rows() -> list[m.Source]:
    return [
        m.Source(
            id=d.id,
            type=d.type,
            label=d.label,
            title=d.title,
            language=d.language,
            machine_id=d.machine_id,
            uri=d.uri,
            owner=d.owner,
            tags=d.tags,
            mime=d.mime,
            text=d.text,
            raw=d.raw,
            meta=d.meta,
            is_demo=True,
        )
        for d in load_demo_sources()
    ]


def is_empty(session: Session) -> bool:
    return (session.scalar(select(func.count()).select_from(m.Machine)) or 0) == 0


def seed(session: Session) -> None:
    now = utcnow()
    session.add_all(_machines())
    session.add_all(_spares())
    session.flush()
    work_orders, faults = _history(load_tickets())
    session.add_all(faults)
    session.add_all(work_orders)
    session.add_all(_open_work_orders(now))
    session.add_all(demo_source_rows())


def seed_if_empty(db: Database) -> bool:
    """Seed the demo plant. Returns True if it seeded (tables were empty)."""
    with db.session() as s:
        if not is_empty(s):
            return False
        seed(s)
    return True


# Tables cleared by "Reset demo", children first. Sessions and events are kept for metrics.
RESET_TABLES: tuple[type[m.Base], ...] = (
    m.WorkOrderPhoto,
    m.Approval,
    m.ProposedAction,
    m.Escalation,
    m.CapturedFix,
    m.WorkOrder,
    m.Fault,
    m.Chunk,
    m.Source,
    m.Spare,
    m.Machine,
)


def reset_demo(db: Database) -> None:
    """Restore the scripted demo state: demo sources, spares stock, history, empty queues."""
    with db.session() as s:
        for table in RESET_TABLES:
            s.execute(delete(table))
        s.flush()
        seed(s)
