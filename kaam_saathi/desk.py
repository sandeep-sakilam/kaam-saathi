"""Desk reports for engineers and managers (K14): the read side of the same plant data.

The ADK agent in `agent/kaam_saathi_desk/` exposes these as tools in Gemini Enterprise. They
only read: desk users see trends, approvals, spares and fixes; actions on the floor stay
with the technician's spoken two-step confirmation. Every result carries source labels
(work orders, tickets, manual passages) so the agent can cite them.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from kaam_saathi import models as m
from kaam_saathi.db import as_utc, utcnow
from kaam_saathi.knowledge.text import code_key
from kaam_saathi.knowledge.untrusted import clean
from kaam_saathi.services import Services
from kaam_saathi.timefmt import ist, rupees

MAX_DAYS = 730


def _days(days: int) -> int:
    return max(1, min(int(days or 30), MAX_DAYS))


def _same(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and code_key(a or "") == code_key(b or "")


def _line_ok(machine: m.Machine | None, line: str) -> bool:
    if not line:
        return True
    want = " ".join(line.lower().replace("-", " ").split())
    return machine is not None and want in " ".join(machine.line.lower().split())


class DeskTools:
    def __init__(self, services: Services) -> None:
        self.services = services

    # ----------------------------------------------------------------- knowledge
    def search_knowledge(self, question: str, machine_id: str = "") -> dict[str, Any]:
        """Same knowledge engine as the floor agent: manuals, SOPs, tickets, wiki, chats."""
        res = self.services.tools.call(
            "desk", "search_knowledge", {"query": question, "machine_id": machine_id or None}
        )
        return res

    def machine_history(self, machine_id: str) -> dict[str, Any]:
        return self.services.tools.call("desk", "get_machine_history", {"machine_id": machine_id})

    # ----------------------------------------------------------------- trends
    def fault_trends(self, code: str = "", machine_id: str = "", days: int = 30) -> dict[str, Any]:
        """Fault counts per machine and code in the last `days`, with a 90-day comparison
        and the fixes recorded on closed work orders for the same faults."""
        days = _days(days)
        now = utcnow()
        wide = max(days, 90)
        with self.services.db.session() as s:
            machines = {x.id: x for x in s.scalars(select(m.Machine))}
            faults = [
                f
                for f in s.scalars(select(m.Fault))
                if (not code or _same(f.code, code))
                and (not machine_id or _same(f.machine_id, machine_id))
            ]
            wos = [
                w
                for w in s.scalars(select(m.WorkOrder).order_by(m.WorkOrder.created_at.desc()))
                if (not code or _same(w.fault_code, code))
                and (not machine_id or _same(w.machine_id, machine_id))
            ]

            def count(window: int) -> list[dict[str, Any]]:
                since = now - timedelta(days=window)
                c: Counter[tuple[str, str]] = Counter(
                    (f.machine_id, f.code or "uncoded")
                    for f in faults
                    if (as_utc(f.created_at) or now) >= since
                )
                return [
                    {
                        "machine_id": mid,
                        "machine": machines[mid].name if mid in machines else mid,
                        "line": machines[mid].line if mid in machines else "",
                        "code": cd,
                        "faults": n,
                    }
                    for (mid, cd), n in c.most_common(10)
                ]

            closed = [w for w in wos if w.status == "closed"]
            fixes = [
                {
                    "source": f"Ticket #{w.ticket_number}" if w.ticket_number else f"WO-{w.id}",
                    "date": ist(w.created_at, False),
                    "machine_id": w.machine_id,
                    "code": w.fault_code,
                    "title": clean(w.title),
                    "fix": clean(w.notes[:300]),
                    "parts": [p.get("part_id") for p in w.parts],
                    "time_to_fix_min": w.time_to_fix_min,
                }
                for w in closed[:6]
            ]
            ttf = [w.time_to_fix_min for w in closed if w.time_to_fix_min]
            return {
                "filter": {"code": code or None, "machine_id": machine_id or None},
                "period_days": days,
                "period": count(days),
                f"last_{wide}_days": count(wide),
                "all_time_faults": len(faults),
                "open_work_orders": [
                    {
                        "id": f"WO-{w.id}",
                        "machine_id": w.machine_id,
                        "code": w.fault_code,
                        "status": w.status,
                        "title": w.title,
                    }
                    for w in wos
                    if w.status not in ("closed", "cancelled")
                ],
                "fixes": fixes,
                "mean_time_to_fix_min": round(sum(ttf) / len(ttf)) if ttf else None,
                "note": "Counts come from faults logged in the maintenance system; fixes from "
                "closed work orders and their tickets.",
            }

    # ----------------------------------------------------------------- approvals
    def open_approvals(self, line: str = "") -> dict[str, Any]:
        """Approvals waiting for a supervisor, optionally for one production line."""
        with self.services.db.session() as s:
            machines = {x.id: x for x in s.scalars(select(m.Machine))}
            out = []
            q = select(m.Approval).where(m.Approval.status == "pending").order_by(m.Approval.id)
            for ap in s.scalars(q):
                action = s.get(m.ProposedAction, ap.action_id)
                mid = (action.payload or {}).get("machine_id") if action else None
                machine = machines.get(mid or "")
                if not _line_ok(machine, line):
                    continue
                out.append(
                    {
                        "approval_id": ap.id,
                        "action_id": ap.action_id,
                        "machine_id": mid,
                        "line": machine.line if machine else "",
                        "summary": ap.summary,
                        "reason": ap.reason,
                        "requested": ist(ap.created_at),
                        "waiting_min": round(
                            (utcnow() - (as_utc(ap.created_at) or utcnow())).total_seconds() / 60
                        ),
                    }
                )
        return {"line": line or "all", "pending": out, "count": len(out)}

    # ----------------------------------------------------------------- spares
    def spares_below_reorder(self, criticality: str = "A") -> dict[str, Any]:
        """Spares whose available stock is at or below the reorder level, for machines of the
        given criticality (A = critical; empty = all machines)."""
        crit = (criticality or "").strip().upper()[:1]
        with self.services.db.session() as s:
            machines = {x.id: x for x in s.scalars(select(m.Machine))}
            keep = {mid for mid, x in machines.items() if not crit or x.criticality == crit}
            rows = []
            for p in s.scalars(select(m.Spare).order_by(m.Spare.id)):
                avail = p.stock - p.reserved
                if avail > p.reorder_level or not keep & set(p.machine_ids):
                    continue
                rows.append(
                    {
                        "part_id": p.id,
                        "name": p.name,
                        "machines": [x for x in p.machine_ids if x in keep],
                        "available": avail,
                        "in_stock": p.stock,
                        "reserved": p.reserved,
                        "reorder_level": p.reorder_level,
                        "lead_time_days": p.lead_time_days,
                        "unit_price": rupees(p.unit_price_paise),
                        "out_of_stock": avail <= 0,
                    }
                )
        rows.sort(key=lambda r: (not r["out_of_stock"], -int(str(r["lead_time_days"]))))
        return {"criticality": crit or "all", "parts": rows, "count": len(rows)}

    # ----------------------------------------------------------------- fixes
    def recent_fixes(self, days: int = 7, machine_id: str = "") -> dict[str, Any]:
        """Fixes recorded in the last `days` (closed work orders and their tickets), the raw
        material for an SOP update. If the period is empty, the latest fixes are returned."""
        days = _days(days)
        since = utcnow() - timedelta(days=days)
        with self.services.db.session() as s:
            q = select(m.WorkOrder).where(m.WorkOrder.status == "closed")
            q = q.order_by(m.WorkOrder.created_at.desc())
            closed = [w for w in s.scalars(q) if not machine_id or _same(w.machine_id, machine_id)]
            inside = [w for w in closed if (as_utc(w.closed_at or w.created_at) or since) >= since]
            chosen = inside or closed[:5]
            by_code: dict[str, list[str]] = defaultdict(list)
            items = []
            for w in chosen[:12]:
                src = f"Ticket #{w.ticket_number}" if w.ticket_number else f"WO-{w.id}"
                by_code[f"{w.machine_id} {w.fault_code or ''}".strip()].append(src)
                items.append(
                    {
                        "source": src,
                        "closed": ist(w.closed_at or w.created_at, False),
                        "machine_id": w.machine_id,
                        "code": w.fault_code,
                        "title": clean(w.title),
                        "fix": clean(w.notes[:400]),
                        "steps": [clean(x) for x in list(w.steps)[:8]],
                        "parts": [p.get("part_id") for p in w.parts],
                        "time_to_fix_min": w.time_to_fix_min,
                        "safety_critical": w.safety_critical,
                    }
                )
        return {
            "period_days": days,
            "in_period": len(inside),
            "note": ""
            if inside
            else f"No fixes closed in the last {days} days; these are the latest ones.",
            "fixes": items,
            "groups": dict(by_code),
        }
