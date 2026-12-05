"""Maintenance data for the apps: work orders, faults, actions, approvals, escalations."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from kaam_saathi import models as m
from kaam_saathi.api.deps import get_services
from kaam_saathi.cmms.policy import ValidationError
from kaam_saathi.services import Services
from kaam_saathi.timefmt import ist

router = APIRouter(prefix="/api", tags=["cmms"])
ServicesDep = Annotated[Services, Depends(get_services)]


def wo_view(w: m.WorkOrder) -> dict[str, Any]:
    return {
        "id": w.id,
        "ref": f"WO-{w.id}",
        "machine_id": w.machine_id,
        "fault_code": w.fault_code,
        "title": w.title,
        "status": w.status,
        "priority": w.priority,
        "parts": w.parts,
        "safety_critical": w.safety_critical,
        "ticket": f"#{w.ticket_number}" if w.ticket_number else None,
        "created_at": ist(w.created_at),
        "closed_at": ist(w.closed_at) if w.closed_at else None,
        "time_to_fix_min": w.time_to_fix_min,
        "session_id": w.session_id,
    }


@router.get("/work-orders")
def work_orders(
    services: ServicesDep, status: str = "open", machine_id: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    with services.db.session() as s:
        q = select(m.WorkOrder)
        if status == "open":
            q = q.where(m.WorkOrder.status.in_(("open", "in_progress")))
        elif status != "all":
            q = q.where(m.WorkOrder.status == status)
        if machine_id:
            q = q.where(m.WorkOrder.machine_id == machine_id)
        q = q.order_by(m.WorkOrder.created_at.desc()).limit(min(limit, 200))
        rows = [wo_view(w) for w in s.scalars(q)]
        photos: dict[int, list[dict[str, Any]]] = {}
        if rows:
            ph = m.WorkOrderPhoto
            pq = (
                select(ph.id, ph.work_order_id, ph.caption)
                .where(ph.work_order_id.in_([r["id"] for r in rows]))
                .order_by(ph.id)
            )
            for pid, wid, caption in s.execute(pq):
                photos.setdefault(wid, []).append({"url": f"/api/photos/{pid}", "caption": caption})
        for r in rows:
            r["photos"] = photos.get(r["id"], [])
        return rows


@router.get("/faults")
def faults(services: ServicesDep, limit: int = 30) -> list[dict[str, Any]]:
    with services.db.session() as s:
        q = select(m.Fault).order_by(m.Fault.created_at.desc()).limit(min(limit, 200))
        return [
            {
                "id": f.id,
                "machine_id": f.machine_id,
                "code": f.code,
                "symptoms": f.symptoms,
                "session_id": f.session_id,
                "created_at": ist(f.created_at),
            }
            for f in s.scalars(q)
        ]


@router.get("/actions")
def actions(services: ServicesDep, session_id: str) -> list[dict[str, Any]]:
    with services.db.session() as s:
        q = (
            select(m.ProposedAction)
            .where(m.ProposedAction.session_id == session_id)
            .order_by(m.ProposedAction.created_at)
        )
        return [services.tools.card(a) for a in s.scalars(q)]


@router.get("/approvals")
def approvals(services: ServicesDep, status: str = "pending") -> list[dict[str, Any]]:
    with services.db.session() as s:
        q = select(m.Approval.id).order_by(m.Approval.created_at.desc()).limit(100)
        if status != "all":
            q = q.where(m.Approval.status == status)
        ids = list(s.scalars(q))
    return [services.tools.approval_view(i) for i in ids]


class Decision(BaseModel):
    approve: bool
    decided_by: str = Field(default="Shift supervisor", max_length=120)
    note: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def reason_for_rejection(self) -> Decision:
        if not self.approve and not self.note.strip():
            raise ValueError("A rejection needs a reason (note).")
        return self


@router.post("/approvals/{approval_id}/decision")
def decide(services: ServicesDep, approval_id: int, body: Decision) -> dict[str, Any]:
    try:
        return services.tools.decide_approval(approval_id, body.approve, body.decided_by, body.note)
    except ValidationError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/escalations")
def escalations(services: ServicesDep, status: str = "open") -> list[dict[str, Any]]:
    with services.db.session() as s:
        q = select(m.Escalation).order_by(m.Escalation.created_at.desc()).limit(100)
        if status != "all":
            q = q.where(m.Escalation.status == status)
        return [services.tools.escalation_view(e) for e in s.scalars(q)]


@router.post("/escalations/{escalation_id}/ack")
def ack_escalation(services: ServicesDep, escalation_id: int) -> dict[str, Any]:
    with services.db.session() as s:
        e = s.get(m.Escalation, escalation_id)
        if e is None:
            raise HTTPException(404, "escalation not found")
        e.status = "acknowledged"
        view = services.tools.escalation_view(e)
    services.tools.publish(view["session_id"], {"type": "escalation", "escalation": view})
    return view
