"""Read-only plant data and demo reset."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from kaam_saathi import models as m
from kaam_saathi.api.deps import get_services, get_session
from kaam_saathi.demo import plant
from kaam_saathi.demo.seed import reset_demo
from kaam_saathi.services import Services, start_indexing

router = APIRouter(prefix="/api", tags=["plant"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/plant")
def plant_info() -> dict[str, Any]:
    return {"name": plant.PLANT_NAME, "label": plant.DEMO_LABEL, "policy": vars(plant.POLICY)}


@router.get("/machines")
def machines(s: SessionDep) -> list[dict[str, Any]]:
    rows = s.scalars(select(m.Machine).order_by(m.Machine.id)).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "type": r.type,
            "model": r.model,
            "oem": r.oem,
            "line": r.line,
            "location": r.location,
            "criticality": r.criticality,
            "installed_on": r.installed_on.isoformat(),
            "error_codes": r.error_codes,
        }
        for r in rows
    ]


@router.get("/spares")
def spares(s: SessionDep) -> list[dict[str, Any]]:
    rows = s.scalars(select(m.Spare).order_by(m.Spare.id)).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "machine_ids": r.machine_ids,
            "stock": r.stock,
            "reserved": r.reserved,
            "available": r.stock - r.reserved,
            "reorder_level": r.reorder_level,
            "location": r.location,
            "lead_time_days": r.lead_time_days,
            "unit_price_rupees": r.unit_price_paise / 100,
        }
        for r in rows
    ]


@router.post("/demo/reset")
def demo_reset(services: Annotated[Services, Depends(get_services)]) -> dict[str, str]:
    reset_demo(services.db)
    start_indexing(services)
    return {"status": "reset"}
