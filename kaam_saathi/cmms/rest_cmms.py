"""REST adapter skeleton for a real CMMS (e.g. a plant's maintenance system with a JSON API).

Enable with `CMMS_ADAPTER=rest`, `CMMS_BASE_URL` and `CMMS_API_TOKEN`. The endpoint paths
below are a neutral convention; map them to your system's API in one place. The agent,
the business rules (`policy.py`) and the two-step confirmation stay unchanged.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from kaam_saathi.cmms.db_cmms import CmmsError
from kaam_saathi.cmms.interface import (
    OPEN_STATUSES,
    FaultRec,
    MachineRec,
    SpareRec,
    WorkOrderRec,
)


def _dt(value: Any) -> datetime:
    if not value:
        return datetime.now(UTC)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


class RestCmms:
    name = "rest"

    def __init__(self, base_url: str, token: str = "", timeout: float = 8.0) -> None:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.http = httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=timeout)

    def _req(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            r = self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise CmmsError(f"CMMS unreachable: {exc}") from exc
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise CmmsError(f"CMMS error {r.status_code}: {r.text[:200]}")
        return r.json() if r.content else {}

    @staticmethod
    def _machine(d: dict[str, Any]) -> MachineRec:
        return MachineRec(
            d["id"], d.get("name", d["id"]), d.get("type", ""), d.get("model", ""),
            d.get("oem", ""), d.get("line", ""), d.get("location", ""),
            d.get("criticality", "B"), d.get("error_codes", {}),
        )  # fmt: skip

    @staticmethod
    def _spare(d: dict[str, Any]) -> SpareRec:
        return SpareRec(
            d["id"], d["name"], d.get("machine_ids", []), int(d.get("stock", 0)),
            int(d.get("reserved", 0)), int(d.get("reorder_level", 0)), d.get("location", ""),
            int(d.get("lead_time_days", 0)), int(d.get("unit_price_paise", 0)),
        )  # fmt: skip

    @staticmethod
    def _wo(d: dict[str, Any]) -> WorkOrderRec:
        return WorkOrderRec(
            id=int(d["id"]), machine_id=d["machine_id"], fault_code=d.get("fault_code"),
            title=d.get("title", ""), status=d.get("status", "open"),
            priority=d.get("priority", "normal"), steps=d.get("steps", []),
            parts=d.get("parts", []), safety_critical=bool(d.get("safety_critical")),
            line_stop_min=int(d.get("line_stop_min") or 0), created_at=_dt(d.get("created_at")),
            closed_at=_dt(d["closed_at"]) if d.get("closed_at") else None,
            time_to_fix_min=d.get("time_to_fix_min"), notes=d.get("notes", ""),
        )  # fmt: skip

    def get_machine(self, machine_id: str) -> MachineRec | None:
        d = self._req("GET", f"/machines/{machine_id}")
        return self._machine(d) if d else None

    def list_machines(self) -> list[MachineRec]:
        return [self._machine(d) for d in self._req("GET", "/machines") or []]

    def recent_faults(self, machine_id: str, limit: int = 10) -> list[FaultRec]:
        rows = self._req("GET", "/faults", params={"machine_id": machine_id, "limit": limit}) or []
        return [
            FaultRec(int(d["id"]), d["machine_id"], d.get("code"), d.get("symptoms", ""),
                     _dt(d.get("created_at")))
            for d in rows
        ]  # fmt: skip

    def work_orders(
        self, machine_id: str | None = None, status: tuple[str, ...] | None = None, limit: int = 50
    ) -> list[WorkOrderRec]:
        params: dict[str, Any] = {"limit": limit}
        if machine_id:
            params["machine_id"] = machine_id
        if status:
            params["status"] = ",".join(status)
        return [self._wo(d) for d in self._req("GET", "/work-orders", params=params) or []]

    def get_work_order(self, wo_id: int) -> WorkOrderRec | None:
        d = self._req("GET", f"/work-orders/{wo_id}")
        return self._wo(d) if d else None

    def find_open_work_order(self, machine_id: str, fault_code: str | None) -> WorkOrderRec | None:
        for wo in self.work_orders(machine_id, OPEN_STATUSES):
            if wo.fault_code == fault_code:
                return wo
        return None

    def search_spares(self, terms: list[str], machine_id: str | None) -> list[SpareRec]:
        params = {"q": " ".join(terms), **({"machine_id": machine_id} if machine_id else {})}
        return [self._spare(d) for d in self._req("GET", "/spares", params=params) or []]

    def get_spare(self, part_id: str) -> SpareRec | None:
        d = self._req("GET", f"/spares/{part_id}")
        return self._spare(d) if d else None

    def log_fault(
        self, machine_id: str, code: str | None, symptoms: str, session_id: str | None
    ) -> FaultRec:
        d = self._req(
            "POST", "/faults", json={"machine_id": machine_id, "code": code, "symptoms": symptoms}
        )
        return FaultRec(int(d["id"]), machine_id, code, symptoms, _dt(d.get("created_at")))

    def delete_fault(self, fault_id: int) -> None:
        self._req("DELETE", f"/faults/{fault_id}")

    def create_work_order(self, data: dict[str, Any], session_id: str | None) -> WorkOrderRec:
        return self._wo(self._req("POST", "/work-orders", json=data))

    def update_work_order(self, wo_id: int, changes: dict[str, Any]) -> WorkOrderRec:
        body = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in changes.items()}
        return self._wo(self._req("PATCH", f"/work-orders/{wo_id}", json=body))

    def reserve_part(self, part_id: str, qty: int) -> SpareRec:
        return self._spare(self._req("POST", f"/spares/{part_id}/reserve", json={"qty": qty}))

    def release_part(self, part_id: str, qty: int) -> SpareRec:
        return self._spare(self._req("POST", f"/spares/{part_id}/release", json={"qty": qty}))
