"""Business rules: validation and approval policy for proposed actions.

Gemini proposes; these deterministic rules decide what is allowed and what needs a human.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from kaam_saathi.cmms.db_cmms import CmmsError
from kaam_saathi.cmms.interface import Cmms, MachineRec, SpareRec
from kaam_saathi.demo.plant import POLICY, Policy
from kaam_saathi.knowledge.text import code_key, find_codes, normalise_code
from kaam_saathi.timefmt import rupees

ACTION_KINDS = (
    "log_fault",
    "create_work_order",
    "update_work_order",
    "reserve_part",
    "close_work_order",
)
WO_STATUSES = ("open", "in_progress", "closed", "cancelled")


class ValidationError(ValueError):
    """The proposal is refused; the message is spoken to the technician."""


@dataclass
class Checked:
    kind: str
    payload: dict[str, Any]
    summary: str
    approval_reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def is_safety_critical_code(machine: MachineRec, code: str | None) -> bool:
    if not code:
        return False
    meaning = machine.error_codes.get(code, "")
    return "safety-critical" in meaning.lower()


def _int(value: Any, name: str, minimum: int = 0, maximum: int = 100_000) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{name} must be a number") from exc
    if n < minimum or n > maximum:
        raise ValidationError(f"{name} must be between {minimum} and {maximum}")
    return n


def _wo_id(value: Any) -> int:
    if isinstance(value, int):
        return value
    digits = "".join(ch for ch in str(value) if ch.isdigit())
    if not digits:
        raise ValidationError("work_order_id is required, for example WO-12")
    return int(digits)


class PolicyEngine:
    def __init__(self, cmms: Cmms, policy: Policy = POLICY) -> None:
        self.cmms = cmms
        self.policy = policy

    # ------------------------------------------------------------------ helpers
    def machine(self, value: Any) -> MachineRec:
        if not value:
            raise ValidationError("Which machine? machine_id is required (for example P-301).")
        rec = self.cmms.get_machine(str(value))
        if rec is None:
            raise ValidationError(f"Machine {value} is not in this plant.")
        return rec

    def code(self, machine: MachineRec, value: Any, warnings: list[str]) -> str | None:
        if not value:
            return None
        found = find_codes(str(value))
        code = found[0] if found else normalise_code(str(value))
        for known in machine.error_codes:
            if code_key(known) == code_key(code):
                return known
        warnings.append(f"{code} is not a documented error code for {machine.id}")
        return code

    def spare(self, part_id: Any) -> SpareRec:
        if not part_id:
            raise ValidationError("part_id is required (for example SP-1001)")
        rec = self.cmms.get_spare(str(part_id).strip().upper())
        if rec is None:
            raise ValidationError(f"Part {part_id} is not in the store catalogue.")
        return rec

    def parts(self, raw: Any) -> list[tuple[SpareRec, int]]:
        if not raw:
            return []
        items = raw if isinstance(raw, list) else [raw]
        out: list[tuple[SpareRec, int]] = []
        for item in items:
            part_id: Any
            if isinstance(item, str):
                part_id, qty = item, 1
            elif isinstance(item, dict):
                part_id, qty = item.get("part_id") or item.get("id"), item.get("qty", 1)
            else:
                raise ValidationError("parts must be a list of {part_id, qty}")
            out.append((self.spare(part_id), _int(qty, "qty", 1, 50)))
        return out

    def stock_check(self, parts: list[tuple[SpareRec, int]]) -> None:
        for spare, qty in parts:
            if spare.available < qty:
                raise ValidationError(
                    f"{spare.name} ({spare.id}) has only {spare.available} available in "
                    f"{spare.location}; lead time {spare.lead_time_days} days. "
                    "Propose without the part or ask the supervisor to order it."
                )

    def price_reasons(self, parts: list[tuple[SpareRec, int]]) -> list[str]:
        limit = self.policy.approval_part_value_rupees * 100
        return [
            f"{spare.name} ({spare.id}) costs {rupees(spare.unit_price_paise * qty)}, "
            f"over {rupees(limit)}"
            for spare, qty in parts
            if spare.unit_price_paise * qty > limit
        ]

    @staticmethod
    def parts_text(parts: list[tuple[SpareRec, int]]) -> str:
        return "; ".join(
            f"{s.name} {s.id} ×{q} ({rupees(s.unit_price_paise * q)}, {s.location})"
            for s, q in parts
        )

    # -------------------------------------------------------------------- check
    def check(self, kind: str, details: dict[str, Any]) -> Checked:
        if kind not in ACTION_KINDS:
            raise ValidationError(
                f"Unknown action kind {kind}; use one of {', '.join(ACTION_KINDS)}"
            )
        details = dict(details or {})
        checked: Checked = getattr(self, f"_check_{kind}")(details)
        return checked

    def _check_log_fault(self, d: dict[str, Any]) -> Checked:
        warnings: list[str] = []
        machine = self.machine(d.get("machine_id"))
        code = self.code(machine, d.get("code") or d.get("fault_code"), warnings)
        symptoms = str(d.get("symptoms") or "").strip()[:500]
        summary = f"Log fault on {machine.id} ({machine.name})"
        summary += f": {code}" if code else ""
        summary += f", {symptoms}" if symptoms else ""
        return Checked(
            "log_fault",
            {"machine_id": machine.id, "code": code, "symptoms": symptoms},
            summary + ".",
            warnings=warnings,
        )

    def _check_create_work_order(self, d: dict[str, Any]) -> Checked:
        warnings: list[str] = []
        machine = self.machine(d.get("machine_id"))
        code = self.code(machine, d.get("fault_code") or d.get("code"), warnings)
        existing = self.cmms.find_open_work_order(machine.id, code)
        if existing is not None:
            raise ValidationError(
                f"WO-{existing.id} is already open for {machine.id}"
                + (f" {code}" if code else "")
                + f" ({existing.title}). One open work order per machine and fault code: "
                "update that one instead."
            )
        parts = self.parts(d.get("parts"))
        self.stock_check(parts)
        line_stop = _int(d.get("line_stop_min") or 0, "line_stop_min", 0, 10_000)
        safety = bool(d.get("safety_critical")) or is_safety_critical_code(machine, code)
        title = str(d.get("title") or "").strip()[:200] or (
            f"{code}: {machine.error_codes.get(code or '', 'fault')}" if code else "Repair"
        )
        steps = [str(x)[:300] for x in (d.get("steps") or [])][:20]
        reasons = self.price_reasons(parts)
        if safety:
            reasons.append("safety-critical work needs supervisor sign-off")
        if line_stop > self.policy.approval_line_stop_minutes:
            reasons.append(
                f"line stop of {line_stop} min, over {self.policy.approval_line_stop_minutes} min"
            )
        summary = f"Create work order on {machine.id} ({machine.name})"
        summary += f" for {code}" if code else ""
        summary += f": {title}"
        if parts:
            summary += f", reserving {self.parts_text(parts)}"
        if line_stop:
            summary += f", line stop {line_stop} min"
        priority = str(d.get("priority") or ("high" if machine.criticality == "A" else "normal"))
        return Checked(
            "create_work_order",
            {
                "machine_id": machine.id,
                "fault_code": code,
                "title": title,
                "steps": steps,
                "parts": [{"part_id": s.id, "qty": q} for s, q in parts],
                "safety_critical": safety,
                "line_stop_min": line_stop,
                "priority": priority
                if priority in ("low", "normal", "high", "urgent")
                else "normal",
            },
            summary + ".",
            reasons,
            warnings,
        )

    def _open_wo(self, value: Any) -> tuple[int, Any]:
        wo_id = _wo_id(value)
        wo = self.cmms.get_work_order(wo_id)
        if wo is None:
            raise ValidationError(f"Work order WO-{wo_id} does not exist.")
        if wo.status in ("closed", "cancelled"):
            raise ValidationError(f"WO-{wo_id} is already {wo.status}.")
        return wo_id, wo

    def _check_update_work_order(self, d: dict[str, Any]) -> Checked:
        wo_id, wo = self._open_wo(d.get("work_order_id"))
        status = d.get("status")
        if status is not None and status not in ("open", "in_progress"):
            raise ValidationError(
                "status can be open or in_progress (use close_work_order to close)"
            )
        note = str(d.get("note") or "").strip()[:500]
        parts = self.parts(d.get("add_parts"))
        self.stock_check(parts)
        if not (status or note or parts):
            raise ValidationError("Nothing to update: give a status, a note or add_parts.")
        bits = []
        if status:
            bits.append(f"status {status}")
        if note:
            bits.append(f'note "{note}"')
        if parts:
            bits.append(f"add {self.parts_text(parts)}")
        return Checked(
            "update_work_order",
            {
                "work_order_id": wo_id,
                "status": status,
                "note": note,
                "add_parts": [{"part_id": s.id, "qty": q} for s, q in parts],
            },
            f"Update WO-{wo_id} on {wo.machine_id}: " + ", ".join(bits) + ".",
            self.price_reasons(parts),
        )

    def _check_reserve_part(self, d: dict[str, Any]) -> Checked:
        spare = self.spare(d.get("part_id"))
        qty = _int(d.get("qty", 1), "qty", 1, 50)
        self.stock_check([(spare, qty)])
        wo_id = _wo_id(d["work_order_id"]) if d.get("work_order_id") else None
        if wo_id is not None:
            self._open_wo(wo_id)
        machine_id = d.get("machine_id")
        if machine_id:
            machine_id = self.machine(machine_id).id
        summary = f"Reserve {self.parts_text([(spare, qty)])}"
        summary += f" for WO-{wo_id}" if wo_id else (f" for {machine_id}" if machine_id else "")
        return Checked(
            "reserve_part",
            {"part_id": spare.id, "qty": qty, "work_order_id": wo_id, "machine_id": machine_id},
            summary + ".",
            self.price_reasons([(spare, qty)]),
        )

    def _check_close_work_order(self, d: dict[str, Any]) -> Checked:
        wo_id, wo = self._open_wo(d.get("work_order_id"))
        ttf = d.get("time_to_fix_min")
        ttf_n = _int(ttf, "time_to_fix_min", 1, 10_000) if ttf not in (None, "") else None
        note = str(d.get("note") or "").strip()[:500]
        summary = f"Close WO-{wo_id} on {wo.machine_id} ({wo.title})"
        if ttf_n:
            summary += f", time to fix {ttf_n} min"
        if note:
            summary += f', note "{note}"'
        return Checked(
            "close_work_order",
            {"work_order_id": wo_id, "time_to_fix_min": ttf_n, "note": note},
            summary + ".",
        )


__all__ = ["ACTION_KINDS", "Checked", "CmmsError", "PolicyEngine", "ValidationError"]
