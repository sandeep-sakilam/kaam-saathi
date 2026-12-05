"""The agent's tools: what Gemini may call, and the backend rules around every write.

Writes are two-step: `propose_action` validates and returns a read-back summary (nothing
is written); `confirm_action` executes a proposal from the same session, once, within 5
minutes, or files an approval request. `undo_action` reverses within 2 minutes when safe.
Every call is stored in `events` with its latency and outcome.
"""

from __future__ import annotations

import logging
import secrets
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from kaam_saathi import models as m
from kaam_saathi.bus import EventBus
from kaam_saathi.cmms.db_cmms import CmmsError
from kaam_saathi.cmms.interface import Cmms
from kaam_saathi.cmms.policy import ACTION_KINDS, PolicyEngine, ValidationError
from kaam_saathi.db import Database, as_utc, utcnow
from kaam_saathi.demo.plant import POLICY, Policy
from kaam_saathi.knowledge.service import KnowledgeService
from kaam_saathi.knowledge.untrusted import clean
from kaam_saathi.observability import METRICS, event
from kaam_saathi.timefmt import ist, rupees

log = logging.getLogger(__name__)

_ID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

# ----------------------------------------------------------------------------------------
# Tool declarations (JSON schema) for Gemini function calling and the ADK agent.
TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "search_knowledge",
        "description": (
            "Search the plant's manuals, SOPs, past tickets, maintenance wiki and team chats "
            "(any language). Call this before giving any repair step. Returns up to 6 passages "
            "with `cite` labels; safety passages come first and must be spoken first."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The question as the technician said it.",
                },
                "query_en": {
                    "type": "string",
                    "description": "English rewrite of the question, for cross-language search.",
                },
                "machine_id": {
                    "type": "string",
                    "description": "Machine id, e.g. P-301, if known.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_machine_history",
        "description": "Recent faults, work orders, parts changed and time-to-fix for a machine.",
        "parameters": {
            "type": "object",
            "properties": {"machine_id": {"type": "string"}},
            "required": ["machine_id"],
        },
    },
    {
        "name": "check_spares",
        "description": "Find spare parts with stock, store location, price and lead time.",
        "parameters": {
            "type": "object",
            "properties": {
                "part_query": {"type": "string", "description": "Part name or id, e.g. seal kit."},
                "machine_id": {"type": "string"},
            },
            "required": ["part_query"],
        },
    },
    {
        "name": "propose_action",
        "description": (
            "Propose a write in the maintenance system. Nothing is written: it returns an "
            "action_id and a one-line summary to read back. Then ask the technician to say yes. "
            "kind: log_fault {machine_id, code, symptoms}; create_work_order {machine_id, "
            "fault_code, title, steps[], parts[{part_id, qty}], safety_critical, line_stop_min}; "
            "update_work_order {work_order_id, status, note, add_parts[]}; reserve_part "
            "{part_id, qty, work_order_id}; close_work_order {work_order_id, time_to_fix_min, "
            "note}. A new proposal of the same kind replaces a pending one (corrections)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": list(ACTION_KINDS)},
                "details": {"type": "object", "description": "Fields for this kind."},
            },
            "required": ["kind", "details"],
        },
    },
    {
        "name": "confirm_action",
        "description": (
            "Execute a proposed action ONLY after the technician clearly said yes to the "
            "read-back. If it needs approval, it is sent to the supervisor instead."
        ),
        "parameters": {
            "type": "object",
            "properties": {"action_id": {"type": "string"}},
            "required": ["action_id"],
        },
    },
    {
        "name": "undo_action",
        "description": "Reverse a confirmed action (within 2 minutes) when it is safe to do so.",
        "parameters": {
            "type": "object",
            "properties": {"action_id": {"type": "string"}},
            "required": ["action_id"],
        },
    },
    {
        "name": "request_escalation",
        "description": (
            "Send the conversation summary to the senior engineer queue: unknown fault, "
            "nothing relevant found, unsafe situation, or the technician asks for help."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "summary": {"type": "string"},
                "machine_id": {"type": "string"},
            },
            "required": ["reason", "summary"],
        },
    },
    {
        "name": "get_approval_status",
        "description": "The supervisor's decision on an action waiting for approval.",
        "parameters": {
            "type": "object",
            "properties": {"action_id": {"type": "string"}},
            "required": ["action_id"],
        },
    },
]
TOOL_NAMES = tuple(spec["name"] for spec in TOOL_SPECS)


def new_action_id() -> str:
    return "A-" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(4))


class AgentTools:
    def __init__(
        self,
        db: Database,
        cmms: Cmms,
        knowledge: KnowledgeService,
        bus: EventBus | None = None,
        policy: Policy = POLICY,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.db = db
        self.cmms = cmms
        self.knowledge = knowledge
        self.bus = bus or EventBus()
        self.policy = policy
        self.rules = PolicyEngine(cmms, policy)
        self.clock = clock

    # ------------------------------------------------------------------ dispatch
    def call(self, session_id: str, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
        """Run one tool call, store it in `events`, and return a JSON-safe result."""
        args = dict(args or {})
        t0 = time.perf_counter()
        fn = getattr(self, name, None) if name in TOOL_NAMES else None
        try:
            if fn is None:
                result: dict[str, Any] = {"ok": False, "error": f"Unknown tool {name}"}
            else:
                result = fn(session_id, **args)
        except ValidationError as exc:
            result = {"ok": False, "error": str(exc)}
        except CmmsError as exc:
            result = {"ok": False, "error": f"Maintenance system refused: {exc}"}
        except TypeError as exc:
            result = {"ok": False, "error": f"Bad arguments for {name}: {exc}"}
        except Exception as exc:  # never crash the voice session on a tool error
            log.exception("tool %s failed", name)
            result = {"ok": False, "error": f"{name} failed: {type(exc).__name__}"}
        latency = (time.perf_counter() - t0) * 1000
        ok = bool(result.get("ok", True))
        METRICS.inc("ks_tool_calls_total", {"tool": name, "ok": str(ok).lower()})
        METRICS.observe("ks_tool_latency_ms", latency, {"tool": name})
        event("tool_call", session_id=session_id, tool=name, ok=ok, latency_ms=round(latency, 1),
              error=result.get("error"), action_id=result.get("action_id"))  # fmt: skip
        self.record(
            session_id,
            "tool_call",
            {
                "tool": name,
                "args": _short(args),
                "ok": result.get("ok", True),
                "error": result.get("error"),
                "action_id": result.get("action_id"),
            },
            latency,
        )
        result.setdefault("ok", True)
        return result

    def record(
        self,
        session_id: str | None,
        kind: str,
        detail: dict[str, Any],
        latency_ms: float | None = None,
    ) -> None:
        with self.db.session() as s:
            s.add(
                m.Event(
                    session_id=session_id,
                    kind=kind,
                    detail=detail,
                    latency_ms=round(latency_ms, 2) if latency_ms is not None else None,
                )
            )

    def publish(self, session_id: str | None, message: dict[str, Any]) -> None:
        self.bus.publish("console", message)
        if session_id:
            self.bus.publish(f"session:{session_id}", message)

    # ------------------------------------------------------------- read tools
    def search_knowledge(
        self,
        session_id: str,
        query: str,
        query_en: str | None = None,
        machine_id: str | None = None,
    ) -> dict[str, Any]:
        result = self.knowledge.search(query, query_en, machine_id)
        out = result.to_tool()
        out["retrieval_ms"] = result.latency_ms
        return out

    def get_machine_history(self, session_id: str, machine_id: str) -> dict[str, Any]:
        machine = self.rules.machine(machine_id)
        faults = self.cmms.recent_faults(machine.id, limit=8)
        wos = self.cmms.work_orders(machine.id, limit=60)
        open_wos = [w for w in wos if w.status not in ("closed", "cancelled")]
        closed = [w for w in wos if w.status == "closed"]
        by_code: Counter[str] = Counter(w.fault_code or "uncoded" for w in closed)
        ttf: dict[str, list[int]] = {}
        for w in closed:
            if w.time_to_fix_min:
                ttf.setdefault(w.fault_code or "uncoded", []).append(w.time_to_fix_min)
        return {
            "machine": {
                "id": machine.id,
                "name": machine.name,
                "model": machine.model,
                "oem": machine.oem,
                "location": machine.location,
                "criticality": machine.criticality,
            },
            "open_work_orders": [
                {
                    "id": f"WO-{w.id}",
                    "title": w.title,
                    "status": w.status,
                    "fault_code": w.fault_code,
                }
                for w in open_wos
            ],
            "recent_faults": [
                {
                    "date": ist(f.created_at, False),
                    "code": f.code,
                    "symptoms": clean(f.symptoms[:160]),
                }
                for f in faults
            ],
            "recent_repairs": [
                {
                    "date": ist(w.created_at, False),
                    "ticket": f"#{w.ticket_number}" if w.ticket_number else f"WO-{w.id}",
                    "fault_code": w.fault_code,
                    "title": clean(w.title),
                    "parts": [p.get("part_id") for p in w.parts],
                    "time_to_fix_min": w.time_to_fix_min,
                    "cause": clean(w.notes[:200]),
                }
                for w in closed[:6]
            ],
            "fault_counts": dict(by_code.most_common()),
            "mean_time_to_fix_min": {
                code: round(sum(v) / len(v)) for code, v in sorted(ttf.items())
            },
        }

    def check_spares(
        self, session_id: str, part_query: str, machine_id: str | None = None
    ) -> dict[str, Any]:
        machine = self.rules.machine(machine_id).id if machine_id else None
        found = self.cmms.search_spares([part_query], machine)
        limit = self.policy.approval_part_value_rupees * 100
        return {
            "parts": [
                {
                    "part_id": p.id,
                    "name": p.name,
                    "available": p.available,
                    "in_stock": p.stock,
                    "reserved": p.reserved,
                    "location": p.location,
                    "unit_price": rupees(p.unit_price_paise),
                    "lead_time_days": p.lead_time_days,
                    "below_reorder_level": p.stock < p.reorder_level,
                    "needs_approval": p.unit_price_paise > limit,
                    "machines": p.machine_ids,
                }
                for p in found
            ],
            "note": "" if found else "No matching part in the store catalogue.",
        }

    # ----------------------------------------------------------- write: propose
    def propose_action(
        self, session_id: str, kind: str, details: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        details = dict(details or {})
        checked = self.rules.check(kind, details)
        if kind == "create_work_order":
            self._refuse_duplicate_pending(checked.payload)
        now = self.clock()
        replaced: list[str] = []
        replaced_cards: list[dict[str, Any]] = []
        with self.db.session() as s:
            pending = s.scalars(
                select(m.ProposedAction).where(
                    m.ProposedAction.session_id == session_id,
                    m.ProposedAction.kind == kind,
                    m.ProposedAction.status == "proposed",
                )
            ).all()
            for p in pending:
                p.status = "superseded"
                replaced.append(p.id)
                replaced_cards.append(self.card(p))
            action = m.ProposedAction(
                id=self._unique_id(s),
                session_id=session_id,
                kind=kind,
                payload=checked.payload,
                summary=checked.summary,
                needs_approval=bool(checked.approval_reasons),
                approval_reason="; ".join(checked.approval_reasons),
                status="proposed",
                created_at=now,
                result={"replaces": replaced} if replaced else {},
            )
            s.add(action)
            s.flush()
            card = self.card(action)
        self.record(session_id, "action_proposed", {"action_id": card["id"], "kind": kind})
        for old in replaced_cards:
            self.publish(session_id, {"type": "action", "action": old})
        self.publish(session_id, {"type": "action", "action": card})
        out: dict[str, Any] = {
            "action_id": card["id"],
            "kind": kind,
            "summary": checked.summary,
            "needs_approval": card["needs_approval"],
            "approval_reason": card["approval_reason"],
            "expires_in_s": self.policy.confirm_window_seconds,
            "instruction": (
                "Read this summary back in the technician's language and ask for a clear yes. "
                "Call confirm_action only after the yes."
            ),
        }
        if replaced:
            out["replaces"] = replaced
        if checked.warnings:
            out["warnings"] = checked.warnings
        return out

    def _refuse_duplicate_pending(self, payload: dict[str, Any]) -> None:
        with self.db.session() as s:
            waiting = s.scalars(
                select(m.ProposedAction).where(
                    m.ProposedAction.kind == "create_work_order",
                    m.ProposedAction.status == "waiting_approval",
                )
            ).all()
            for a in waiting:
                if a.payload.get("machine_id") == payload["machine_id"] and (
                    a.payload.get("fault_code") == payload.get("fault_code")
                ):
                    raise ValidationError(
                        f"A work order for {payload['machine_id']} "
                        f"{payload.get('fault_code') or ''} is already waiting for supervisor "
                        f"approval ({a.id})."
                    )

    @staticmethod
    def _unique_id(s: Any) -> str:
        for _ in range(20):
            candidate = new_action_id()
            if s.get(m.ProposedAction, candidate) is None:
                return candidate
        raise RuntimeError("could not allocate an action id")

    # ----------------------------------------------------------- write: confirm
    def confirm_action(self, session_id: str, action_id: str) -> dict[str, Any]:
        action_id = str(action_id).strip().upper()
        now = self.clock()
        with self.db.session() as s:
            a = s.get(m.ProposedAction, action_id)
            if a is None or a.session_id != session_id:
                raise ValidationError(
                    f"No proposal {action_id} in this session. Propose the action first."
                )
            if a.status != "proposed":
                raise ValidationError(f"{action_id} is already {a.status.replace('_', ' ')}.")
            created = as_utc(a.created_at)
            assert created is not None
            expired = now - created > timedelta(seconds=self.policy.confirm_window_seconds)
            if expired:
                a.status = "expired"
        if expired:
            raise ValidationError(
                f"{action_id} expired (older than "
                f"{self.policy.confirm_window_seconds // 60} minutes). Propose it again."
            )
        with self.db.session() as s:
            a = s.get(m.ProposedAction, action_id)
            assert a is not None
            # Re-validate against the current state (stock may have changed).
            self.rules.check(a.kind, a.payload)
            a.confirmed_at = now
            if a.needs_approval:
                a.status = "waiting_approval"
                approval = m.Approval(
                    action_id=a.id,
                    session_id=session_id,
                    reason=a.approval_reason,
                    summary=a.summary,
                    created_at=now,
                )
                s.add(approval)
                s.flush()
                approval_id = approval.id
                card = self.card(a)
            else:
                approval_id = None
        if approval_id is not None:
            self.record(session_id, "approval_requested", {"action_id": action_id})
            self.publish(session_id, {"type": "action", "action": card})
            self.publish(None, {"type": "approval", "approval": self.approval_view(approval_id)})
            return {
                "action_id": action_id,
                "status": "waiting_approval",
                "message": (
                    f"Sent to the supervisor for approval ({card['approval_reason']}). "
                    "Tell the technician; you will be told the decision."
                ),
            }
        result = self._execute(action_id)
        return {
            "action_id": action_id,
            "status": "confirmed",
            "result": result,
            "undo_within_s": self.policy.undo_window_seconds,
            "message": "Done. Offer undo if it was a mistake.",
        }

    def _execute(self, action_id: str) -> dict[str, Any]:
        with self.db.session() as s:
            a = s.get(m.ProposedAction, action_id)
            assert a is not None
            kind, payload, session_id = a.kind, dict(a.payload), a.session_id
        result = getattr(self, f"_do_{kind}")(payload, session_id)
        result["executed_at"] = self.clock().isoformat()
        with self.db.session() as s:
            a = s.get(m.ProposedAction, action_id)
            assert a is not None
            a.status = "confirmed" if a.status == "proposed" else "approved"
            a.result = {**(a.result or {}), **result}
            card = self.card(a)
        self.record(session_id, "action_executed", {"action_id": action_id, "kind": kind})
        self.publish(session_id, {"type": "action", "action": card})
        if kind in ("create_work_order", "update_work_order", "close_work_order"):
            self.publish(None, {"type": "work_order", "work_order_id": result.get("work_order_id")})
        if kind == "log_fault":
            self.publish(None, {"type": "fault", "fault_id": result.get("fault_id")})
        return result

    # ------------------------------------------------------------ executors
    def _do_log_fault(self, p: dict[str, Any], session_id: str) -> dict[str, Any]:
        f = self.cmms.log_fault(p["machine_id"], p.get("code"), p.get("symptoms", ""), session_id)
        return {"fault_id": f.id}

    def _reserve_all(self, parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        done: list[dict[str, Any]] = []
        try:
            for part in parts:
                self.cmms.reserve_part(part["part_id"], int(part["qty"]))
                done.append({**part, "reserved": True})
        except CmmsError:
            for part in done:
                self.cmms.release_part(part["part_id"], int(part["qty"]))
            raise
        return done

    def _do_create_work_order(self, p: dict[str, Any], session_id: str) -> dict[str, Any]:
        parts = self._reserve_all(p.get("parts") or [])
        wo = self.cmms.create_work_order({**p, "parts": parts}, session_id)
        return {"work_order_id": wo.id, "work_order": f"WO-{wo.id}", "reserved": parts}

    def _do_update_work_order(self, p: dict[str, Any], session_id: str) -> dict[str, Any]:
        wo = self.cmms.get_work_order(p["work_order_id"])
        assert wo is not None
        before = {"status": wo.status, "notes": wo.notes, "parts": wo.parts}
        added = self._reserve_all(p.get("add_parts") or [])
        changes: dict[str, Any] = {}
        if p.get("status"):
            changes["status"] = p["status"]
        if p.get("note"):
            stamp = ist(self.clock())
            changes["notes"] = (wo.notes + "\n" if wo.notes else "") + f"[{stamp}] {p['note']}"
        if added:
            changes["parts"] = [*wo.parts, *added]
        self.cmms.update_work_order(wo.id, changes)
        return {"work_order_id": wo.id, "work_order": f"WO-{wo.id}", "before": before}

    def _do_reserve_part(self, p: dict[str, Any], session_id: str) -> dict[str, Any]:
        spare = self.cmms.reserve_part(p["part_id"], int(p["qty"]))
        if p.get("work_order_id"):
            wo = self.cmms.get_work_order(int(p["work_order_id"]))
            if wo is not None:
                part = {"part_id": p["part_id"], "qty": int(p["qty"]), "reserved": True}
                self.cmms.update_work_order(wo.id, {"parts": [*wo.parts, part]})
        return {"part_id": spare.id, "qty": p["qty"], "location": spare.location}

    def _do_close_work_order(self, p: dict[str, Any], session_id: str) -> dict[str, Any]:
        wo = self.cmms.get_work_order(p["work_order_id"])
        assert wo is not None
        now = self.clock()
        ttf = p.get("time_to_fix_min") or max(1, int((now - wo.created_at).total_seconds() // 60))
        before = {
            "status": wo.status,
            "notes": wo.notes,
            "closed_at": None,
            "time_to_fix_min": None,
        }
        notes = wo.notes + (f"\n[{ist(now)}] {p['note']}" if p.get("note") else "")
        self.cmms.update_work_order(
            wo.id,
            {"status": "closed", "closed_at": now, "time_to_fix_min": ttf, "notes": notes},
        )
        return {"work_order_id": wo.id, "work_order": f"WO-{wo.id}", "before": before}

    # --------------------------------------------------------------------- undo
    def undo_action(self, session_id: str, action_id: str) -> dict[str, Any]:
        action_id = str(action_id).strip().upper()
        now = self.clock()
        with self.db.session() as s:
            a = s.get(m.ProposedAction, action_id)
            if a is None or a.session_id != session_id:
                raise ValidationError(f"No action {action_id} in this session.")
            status, kind, payload, result = a.status, a.kind, dict(a.payload), dict(a.result or {})
        if status == "proposed":
            self._set_status(action_id, "superseded")
            return {"action_id": action_id, "status": "cancelled", "message": "Proposal dropped."}
        if status == "waiting_approval":
            self._withdraw_approval(action_id)
            return {
                "action_id": action_id,
                "status": "undone",
                "message": "Approval request withdrawn; nothing was executed.",
            }
        if status not in ("confirmed", "approved"):
            raise ValidationError(f"{action_id} is {status}; there is nothing to undo.")
        executed_at = datetime.fromisoformat(result["executed_at"])
        if now - executed_at > timedelta(seconds=self.policy.undo_window_seconds):
            raise ValidationError(
                f"Undo is only possible within {self.policy.undo_window_seconds // 60} minutes; "
                f"{action_id} was done at {ist(executed_at)}. Ask the supervisor to correct it."
            )
        message = self._reverse(kind, payload, result)
        self._set_status(action_id, "undone", undone=True)
        self.record(session_id, "action_undone", {"action_id": action_id, "kind": kind})
        return {"action_id": action_id, "status": "undone", "message": message}

    def _reverse(self, kind: str, payload: dict[str, Any], result: dict[str, Any]) -> str:
        if kind == "log_fault":
            self.cmms.delete_fault(int(result["fault_id"]))
            return "Fault entry removed."
        if kind == "reserve_part":
            self.cmms.release_part(payload["part_id"], int(payload["qty"]))
            if payload.get("work_order_id"):
                wo = self.cmms.get_work_order(int(payload["work_order_id"]))
                if wo is not None:
                    parts = list(wo.parts)
                    for i in range(len(parts) - 1, -1, -1):
                        if parts[i].get("part_id") == payload["part_id"]:
                            parts.pop(i)
                            break
                    self.cmms.update_work_order(wo.id, {"parts": parts})
            return f"Reservation of {payload['part_id']} released."
        if kind == "create_work_order":
            wo = self.cmms.get_work_order(int(result["work_order_id"]))
            if wo is None or wo.status in ("closed",):
                raise ValidationError("The work order has moved on; it cannot be undone safely.")
            for part in result.get("reserved", []):
                self.cmms.release_part(part["part_id"], int(part["qty"]))
            self.cmms.update_work_order(wo.id, {"status": "cancelled"})
            return f"WO-{wo.id} cancelled and its parts released."
        if kind in ("update_work_order", "close_work_order"):
            wo_id = int(result["work_order_id"])
            wo = self.cmms.get_work_order(wo_id)
            before = dict(result.get("before") or {})
            if wo is not None and kind == "update_work_order":
                old_parts = before.get("parts") or []
                for part in wo.parts[len(old_parts) :]:
                    if part.get("reserved"):
                        self.cmms.release_part(part["part_id"], int(part["qty"]))
            self.cmms.update_work_order(wo_id, before)
            return f"WO-{wo_id} restored to how it was."
        raise ValidationError(f"{kind} cannot be undone.")

    def _set_status(self, action_id: str, status: str, undone: bool = False) -> None:
        with self.db.session() as s:
            a = s.get(m.ProposedAction, action_id)
            assert a is not None
            a.status = status
            if undone:
                a.undone_at = self.clock()
            card = self.card(a)
            sid = a.session_id
        self.publish(sid, {"type": "action", "action": card})

    def _withdraw_approval(self, action_id: str) -> None:
        with self.db.session() as s:
            for ap in s.scalars(
                select(m.Approval).where(
                    m.Approval.action_id == action_id, m.Approval.status == "pending"
                )
            ):
                ap.status = "withdrawn"
                ap.decided_at = self.clock()
        self._set_status(action_id, "undone", undone=True)
        self.publish(None, {"type": "approval_withdrawn", "action_id": action_id})

    # ---------------------------------------------------------------- escalation
    def request_escalation(
        self, session_id: str, reason: str, summary: str, machine_id: str | None = None
    ) -> dict[str, Any]:
        machine = None
        if machine_id:
            rec = self.cmms.get_machine(machine_id)
            machine = rec.id if rec else None
        with self.db.session() as s:
            e = m.Escalation(
                session_id=session_id,
                machine_id=machine,
                reason=str(reason)[:500],
                summary=str(summary)[:3000],
                created_at=self.clock(),
            )
            s.add(e)
            s.flush()
            view = self.escalation_view(e)
        self.publish(session_id, {"type": "escalation", "escalation": view})
        return {
            "escalation_id": view["id"],
            "status": "sent",
            "message": "Sent to the senior engineer queue. They will call back.",
        }

    @staticmethod
    def escalation_view(e: m.Escalation) -> dict[str, Any]:
        return {
            "id": e.id,
            "session_id": e.session_id,
            "machine_id": e.machine_id,
            "reason": e.reason,
            "summary": e.summary,
            "status": e.status,
            "created_at": ist(e.created_at),
        }

    # ------------------------------------------------------------------ approvals
    def get_approval_status(self, session_id: str, action_id: str) -> dict[str, Any]:
        action_id = str(action_id).strip().upper()
        with self.db.session() as s:
            a = s.get(m.ProposedAction, action_id)
            if a is None or a.session_id != session_id:
                raise ValidationError(f"No action {action_id} in this session.")
            ap = s.scalars(
                select(m.Approval)
                .where(m.Approval.action_id == action_id)
                .order_by(m.Approval.id.desc())
            ).first()
            return {
                "action_id": action_id,
                "action_status": a.status,
                "approval": None
                if ap is None
                else {
                    "status": ap.status,
                    "decided_by": ap.decided_by,
                    "note": ap.note,
                    "decided_at": ist(ap.decided_at) if ap.decided_at else None,
                },
            }

    def decide_approval(
        self, approval_id: int, approve: bool, decided_by: str, note: str = ""
    ) -> dict[str, Any]:
        """Supervisor decision. Approve executes the action; both are pushed to the session."""
        now = self.clock()
        with self.db.session() as s:
            ap = s.get(m.Approval, approval_id)
            if ap is None:
                raise ValidationError(f"No approval request {approval_id}.")
            if ap.status != "pending":
                raise ValidationError(f"Approval {approval_id} is already {ap.status}.")
            a = s.get(m.ProposedAction, ap.action_id)
            assert a is not None
            ap.status = "approved" if approve else "rejected"
            ap.decided_by = decided_by[:120] or "Supervisor"
            ap.note = note[:500]
            ap.decided_at = now
            if not approve:
                a.status = "rejected"
            action_id, session_id = a.id, a.session_id
        result: dict[str, Any] = {}
        error = None
        if approve:
            try:
                result = self._execute(action_id)
            except (CmmsError, ValidationError) as exc:
                error = str(exc)
                self._set_status(action_id, "failed")
        else:
            self._set_status(action_id, "rejected")
        self.record(
            session_id,
            "approval_decided",
            {
                "approval_id": approval_id,
                "action_id": action_id,
                "approved": approve,
                "error": error,
            },
        )
        view = self.approval_view(approval_id)
        message = {
            "type": "approval_decided",
            "approval": view,
            "result": result,
            "error": error,
        }
        self.publish(session_id, message)
        return {"approval": view, "result": result, "error": error}

    def approval_view(self, approval_id: int) -> dict[str, Any]:
        with self.db.session() as s:
            ap = s.get(m.Approval, approval_id)
            assert ap is not None
            a = s.get(m.ProposedAction, ap.action_id)
            return {
                "id": ap.id,
                "action_id": ap.action_id,
                "session_id": ap.session_id,
                "kind": a.kind if a else "",
                "summary": ap.summary,
                "reason": ap.reason,
                "status": ap.status,
                "decided_by": ap.decided_by,
                "note": ap.note,
                "created_at": ist(ap.created_at),
                "decided_at": ist(ap.decided_at) if ap.decided_at else None,
                "action_status": a.status if a else None,
            }

    def card(self, a: m.ProposedAction) -> dict[str, Any]:
        """Action card shown in the technician app and the console."""
        executed = (a.result or {}).get("executed_at")
        undo_until = None
        if executed and a.status in ("confirmed", "approved"):
            undo_until = (
                datetime.fromisoformat(executed)
                + timedelta(seconds=self.policy.undo_window_seconds)
            ).isoformat()
        return {
            "id": a.id,
            "session_id": a.session_id,
            "kind": a.kind,
            "summary": a.summary,
            "details": a.payload,
            "status": a.status,
            "needs_approval": a.needs_approval,
            "approval_reason": a.approval_reason,
            "created_at": ist(a.created_at),
            "result": {k: v for k, v in (a.result or {}).items() if k != "before"},
            "undo_until": undo_until,
        }


def _short(args: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in args.items():
        out[k] = v[:300] if isinstance(v, str) else v
    return out
