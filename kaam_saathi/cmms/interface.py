"""The CMMS boundary. Tools talk to a `Cmms`; the demo uses `DbCmms`, a real plant plugs in
`RestCmms` (or another adapter) without changing the agent, the rules or the UI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


@dataclass
class MachineRec:
    id: str
    name: str
    type: str
    model: str
    oem: str
    line: str
    location: str
    criticality: str
    error_codes: dict[str, str] = field(default_factory=dict)


@dataclass
class SpareRec:
    id: str
    name: str
    machine_ids: list[str]
    stock: int
    reserved: int
    reorder_level: int
    location: str
    lead_time_days: int
    unit_price_paise: int

    @property
    def available(self) -> int:
        return self.stock - self.reserved


@dataclass
class WorkOrderRec:
    id: int
    machine_id: str
    fault_code: str | None
    title: str
    status: str
    priority: str
    steps: list[str]
    parts: list[dict[str, Any]]
    safety_critical: bool
    line_stop_min: int
    created_at: datetime
    closed_at: datetime | None
    time_to_fix_min: int | None
    ticket_number: int | None = None
    notes: str = ""
    session_id: str | None = None


@dataclass
class FaultRec:
    id: int
    machine_id: str
    code: str | None
    symptoms: str
    created_at: datetime


OPEN_STATUSES = ("open", "in_progress", "waiting_approval")


class Cmms(Protocol):
    """Operations the agent may perform in the maintenance system."""

    name: str

    def get_machine(self, machine_id: str) -> MachineRec | None: ...

    def list_machines(self) -> list[MachineRec]: ...

    def recent_faults(self, machine_id: str, limit: int = 10) -> list[FaultRec]: ...

    def work_orders(
        self, machine_id: str | None = None, status: tuple[str, ...] | None = None, limit: int = 50
    ) -> list[WorkOrderRec]: ...

    def get_work_order(self, wo_id: int) -> WorkOrderRec | None: ...

    def find_open_work_order(
        self, machine_id: str, fault_code: str | None
    ) -> WorkOrderRec | None: ...

    def search_spares(self, terms: list[str], machine_id: str | None) -> list[SpareRec]: ...

    def get_spare(self, part_id: str) -> SpareRec | None: ...

    def log_fault(
        self, machine_id: str, code: str | None, symptoms: str, session_id: str | None
    ) -> FaultRec: ...

    def delete_fault(self, fault_id: int) -> None: ...

    def create_work_order(self, data: dict[str, Any], session_id: str | None) -> WorkOrderRec: ...

    def update_work_order(self, wo_id: int, changes: dict[str, Any]) -> WorkOrderRec: ...

    def reserve_part(self, part_id: str, qty: int) -> SpareRec: ...

    def release_part(self, part_id: str, qty: int) -> SpareRec: ...
