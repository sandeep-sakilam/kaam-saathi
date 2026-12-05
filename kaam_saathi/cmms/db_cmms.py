"""Mock CMMS backed by the application database (the demo plant)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from kaam_saathi import models as m
from kaam_saathi.cmms.interface import (
    OPEN_STATUSES,
    FaultRec,
    MachineRec,
    SpareRec,
    WorkOrderRec,
)
from kaam_saathi.db import Database, as_utc, utcnow
from kaam_saathi.knowledge.glossary import canonical_terms
from kaam_saathi.knowledge.text import STOPWORDS, code_key, tokenize


class CmmsError(Exception):
    """A CMMS operation was refused (unknown id, no stock, ...)."""


def _machine(r: m.Machine) -> MachineRec:
    return MachineRec(
        r.id, r.name, r.type, r.model, r.oem, r.line, r.location, r.criticality, r.error_codes or {}
    )


def _spare(r: m.Spare) -> SpareRec:
    return SpareRec(
        r.id,
        r.name,
        list(r.machine_ids or []),
        r.stock,
        r.reserved,
        r.reorder_level,
        r.location,
        r.lead_time_days,
        r.unit_price_paise,
    )


def _wo(r: m.WorkOrder) -> WorkOrderRec:
    created = as_utc(r.created_at)
    assert created is not None
    return WorkOrderRec(
        id=r.id,
        machine_id=r.machine_id,
        fault_code=r.fault_code,
        title=r.title,
        status=r.status,
        priority=r.priority,
        steps=list(r.steps or []),
        parts=list(r.parts or []),
        safety_critical=r.safety_critical,
        line_stop_min=r.line_stop_min,
        created_at=created,
        closed_at=as_utc(r.closed_at),
        time_to_fix_min=r.time_to_fix_min,
        ticket_number=r.ticket_number,
        notes=r.notes,
        session_id=r.session_id,
    )


def _fault(r: m.Fault) -> FaultRec:
    created = as_utc(r.created_at)
    assert created is not None
    return FaultRec(r.id, r.machine_id, r.code, r.symptoms, created)


class DbCmms:
    name = "demo-db"

    def __init__(self, db: Database) -> None:
        self.db = db

    def get_machine(self, machine_id: str) -> MachineRec | None:
        with self.db.session() as s:
            r = s.get(m.Machine, machine_id)
            if r is None:
                key = code_key(machine_id)
                r = next(
                    (x for x in s.scalars(select(m.Machine)).all() if code_key(x.id) == key), None
                )
            return _machine(r) if r else None

    def list_machines(self) -> list[MachineRec]:
        with self.db.session() as s:
            return [_machine(r) for r in s.scalars(select(m.Machine).order_by(m.Machine.id))]

    def recent_faults(self, machine_id: str, limit: int = 10) -> list[FaultRec]:
        with self.db.session() as s:
            q = (
                select(m.Fault)
                .where(m.Fault.machine_id == machine_id)
                .order_by(m.Fault.created_at.desc())
                .limit(limit)
            )
            return [_fault(r) for r in s.scalars(q)]

    def work_orders(
        self, machine_id: str | None = None, status: tuple[str, ...] | None = None, limit: int = 50
    ) -> list[WorkOrderRec]:
        with self.db.session() as s:
            q = select(m.WorkOrder)
            if machine_id:
                q = q.where(m.WorkOrder.machine_id == machine_id)
            if status:
                q = q.where(m.WorkOrder.status.in_(status))
            q = q.order_by(m.WorkOrder.created_at.desc()).limit(limit)
            return [_wo(r) for r in s.scalars(q)]

    def get_work_order(self, wo_id: int) -> WorkOrderRec | None:
        with self.db.session() as s:
            r = s.get(m.WorkOrder, wo_id)
            return _wo(r) if r else None

    def find_open_work_order(self, machine_id: str, fault_code: str | None) -> WorkOrderRec | None:
        for wo in self.work_orders(machine_id, OPEN_STATUSES):
            if wo.fault_code and fault_code and code_key(wo.fault_code) == code_key(fault_code):
                return wo
            if not wo.fault_code and not fault_code:
                return wo
        return None

    def search_spares(self, terms: list[str], machine_id: str | None) -> list[SpareRec]:
        """Rank spares by id match, name tokens (with glossary terms) and machine."""
        query = " ".join(terms)
        q_tokens = {t for t in tokenize(query) if t not in STOPWORDS} | set(canonical_terms(query))
        q_keys = {code_key(t) for t in terms}
        scored: list[tuple[float, SpareRec]] = []
        with self.db.session() as s:
            for r in s.scalars(select(m.Spare)):
                rec = _spare(r)
                score = 0.0
                if code_key(r.id) in q_keys or code_key(r.id) in {code_key(t) for t in q_tokens}:
                    score += 10
                name_tokens = set(tokenize(r.name)) | set(canonical_terms(r.name))
                score += len(q_tokens & name_tokens) * 2
                if machine_id and machine_id in rec.machine_ids:
                    score = score * 1.5 + (0.5 if score else 0)
                elif machine_id and rec.machine_ids and score:
                    score *= 0.3
                if score > 0:
                    scored.append((score, rec))
        scored.sort(key=lambda x: (-x[0], x[1].id))
        return [rec for _, rec in scored[:5]]

    def get_spare(self, part_id: str) -> SpareRec | None:
        with self.db.session() as s:
            r = s.get(m.Spare, part_id.upper())
            return _spare(r) if r else None

    def log_fault(
        self, machine_id: str, code: str | None, symptoms: str, session_id: str | None
    ) -> FaultRec:
        with self.db.session() as s:
            if s.get(m.Machine, machine_id) is None:
                raise CmmsError(f"unknown machine {machine_id}")
            r = m.Fault(machine_id=machine_id, code=code, symptoms=symptoms, session_id=session_id)
            s.add(r)
            s.flush()
            return _fault(r)

    def delete_fault(self, fault_id: int) -> None:
        with self.db.session() as s:
            r = s.get(m.Fault, fault_id)
            if r is not None:
                s.delete(r)

    def create_work_order(self, data: dict[str, Any], session_id: str | None) -> WorkOrderRec:
        with self.db.session() as s:
            if s.get(m.Machine, data["machine_id"]) is None:
                raise CmmsError(f"unknown machine {data['machine_id']}")
            r = m.WorkOrder(
                machine_id=data["machine_id"],
                fault_code=data.get("fault_code"),
                title=data.get("title") or "Work order",
                status=data.get("status", "open"),
                priority=data.get("priority", "normal"),
                steps=list(data.get("steps") or []),
                parts=list(data.get("parts") or []),
                safety_critical=bool(data.get("safety_critical")),
                line_stop_min=int(data.get("line_stop_min") or 0),
                notes=data.get("notes", ""),
                session_id=session_id,
            )
            s.add(r)
            s.flush()
            return _wo(r)

    def update_work_order(self, wo_id: int, changes: dict[str, Any]) -> WorkOrderRec:
        with self.db.session() as s:
            r = s.get(m.WorkOrder, wo_id)
            if r is None:
                raise CmmsError(f"unknown work order WO-{wo_id}")
            for key, value in changes.items():
                if key == "closed_at" and value == "now":
                    value = utcnow()
                setattr(r, key, value)
            s.flush()
            return _wo(r)

    def reserve_part(self, part_id: str, qty: int) -> SpareRec:
        with self.db.session() as s:
            r = s.get(m.Spare, part_id)
            if r is None:
                raise CmmsError(f"unknown part {part_id}")
            if r.stock - r.reserved < qty:
                raise CmmsError(f"only {r.stock - r.reserved} of {part_id} available")
            r.reserved += qty
            s.flush()
            return _spare(r)

    def release_part(self, part_id: str, qty: int) -> SpareRec:
        with self.db.session() as s:
            r = s.get(m.Spare, part_id)
            if r is None:
                raise CmmsError(f"unknown part {part_id}")
            r.reserved = max(0, r.reserved - qty)
            s.flush()
            return _spare(r)
