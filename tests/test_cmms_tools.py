from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from kaam_saathi import models as m
from kaam_saathi.bus import EventBus
from kaam_saathi.cmms.db_cmms import DbCmms
from kaam_saathi.cmms.tools import TOOL_NAMES, TOOL_SPECS, AgentTools
from kaam_saathi.db import Database, utcnow
from kaam_saathi.knowledge.service import KnowledgeService
from kaam_saathi.timefmt import rupees

SID = "sess-test-1"


class Clock:
    def __init__(self) -> None:
        self.now = utcnow()

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def tools(db: Database, clock: Clock) -> AgentTools:
    ks = KnowledgeService(db)
    ks.reload()
    return AgentTools(db, DbCmms(db), ks, EventBus(), clock=clock)


def seal_wo(tools: AgentTools, sid: str = SID) -> dict:  # type: ignore[type-arg]
    return tools.call(
        sid,
        "propose_action",
        {
            "kind": "create_work_order",
            "details": {
                "machine_id": "P-301",
                "fault_code": "E-42",
                "title": "Replace mechanical seal, check impeller",
                "parts": [{"part_id": "SP-1001", "qty": 1}],
            },
        },
    )


def spare(db: Database, part_id: str) -> m.Spare:
    with db.session() as s:
        row = s.get(m.Spare, part_id)
        assert row is not None
        return row


# ------------------------------------------------------------------- tool specs
def test_tool_specs_cover_the_spec() -> None:
    assert set(TOOL_NAMES) == {
        "search_knowledge",
        "get_machine_history",
        "check_spares",
        "propose_action",
        "confirm_action",
        "undo_action",
        "request_escalation",
        "get_approval_status",
    }
    for spec in TOOL_SPECS:
        assert spec["parameters"]["type"] == "object" and spec["description"]


# -------------------------------------------------------------------- reads
def test_check_spares_finds_seal_kit(tools: AgentTools) -> None:
    out = tools.call(SID, "check_spares", {"part_query": "seal kit", "machine_id": "P-301"})
    first = out["parts"][0]
    assert first["part_id"] == "SP-1001" and first["location"].startswith("Store B")
    assert first["unit_price"] == "₹6,200" and first["needs_approval"] is True


def test_check_spares_understands_hindi(tools: AgentTools) -> None:
    out = tools.call(SID, "check_spares", {"part_query": "पंप का सील", "machine_id": "P-301"})
    assert out["parts"][0]["part_id"] == "SP-1001"


def test_machine_history(tools: AgentTools) -> None:
    out = tools.call(SID, "get_machine_history", {"machine_id": "p301"})
    assert out["machine"]["id"] == "P-301"
    assert any(r["ticket"] == "#1219" for r in out["recent_repairs"])
    assert out["fault_counts"]["E-42"] >= 3
    assert out["mean_time_to_fix_min"]["E-42"] > 0


def test_unknown_machine_is_a_spoken_error(tools: AgentTools) -> None:
    out = tools.call(SID, "get_machine_history", {"machine_id": "Z-999"})
    assert out["ok"] is False and "not in this plant" in out["error"]


# ------------------------------------------------- confirm rules (acceptance 4)
def test_confirm_without_proposal_is_rejected(tools: AgentTools) -> None:
    out = tools.call(SID, "confirm_action", {"action_id": "A-NOPE"})
    assert out["ok"] is False and "Propose" in out["error"]


def test_confirm_twice_is_rejected(tools: AgentTools) -> None:
    p = tools.call(
        SID,
        "propose_action",
        {
            "kind": "log_fault",
            "details": {"machine_id": "P-301", "code": "e42", "symptoms": "vibration"},
        },
    )
    assert p["ok"] and p["needs_approval"] is False and "E-42" in p["summary"]
    assert tools.call(SID, "confirm_action", {"action_id": p["action_id"]})["status"] == "confirmed"
    again = tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
    assert again["ok"] is False and "already confirmed" in again["error"]


def test_confirm_after_expiry_is_rejected(tools: AgentTools, clock: Clock) -> None:
    p = tools.call(SID, "propose_action", {"kind": "log_fault", "details": {"machine_id": "AC-2"}})
    clock.advance(301)
    out = tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
    assert out["ok"] is False and "expired" in out["error"]
    with tools.db.session() as s:
        a = s.get(m.ProposedAction, p["action_id"])
        assert a is not None and a.status == "expired"


def test_confirm_from_another_session_is_rejected(tools: AgentTools) -> None:
    p = tools.call(SID, "propose_action", {"kind": "log_fault", "details": {"machine_id": "AC-2"}})
    out = tools.call("other-session", "confirm_action", {"action_id": p["action_id"]})
    assert out["ok"] is False


def test_nothing_is_written_by_propose(tools: AgentTools, db: Database) -> None:
    with db.session() as s:
        before = s.scalar(select(func.count()).select_from(m.Fault))
    tools.call(SID, "propose_action", {"kind": "log_fault", "details": {"machine_id": "CV-5"}})
    with db.session() as s:
        assert s.scalar(select(func.count()).select_from(m.Fault)) == before


# ------------------------------------------------------------------- undo
def test_undo_releases_reserved_part_within_two_minutes(
    tools: AgentTools, db: Database, clock: Clock
) -> None:
    p = tools.call(
        SID, "propose_action", {"kind": "reserve_part", "details": {"part_id": "SP-1003", "qty": 2}}
    )
    assert p["needs_approval"] is False
    tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
    assert spare(db, "SP-1003").reserved == 2
    clock.advance(90)
    out = tools.call(SID, "undo_action", {"action_id": p["action_id"]})
    assert out["status"] == "undone"
    assert spare(db, "SP-1003").reserved == 0


def test_undo_after_two_minutes_is_refused(tools: AgentTools, db: Database, clock: Clock) -> None:
    p = tools.call(
        SID, "propose_action", {"kind": "reserve_part", "details": {"part_id": "SP-1003", "qty": 1}}
    )
    tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
    clock.advance(121)
    out = tools.call(SID, "undo_action", {"action_id": p["action_id"]})
    assert out["ok"] is False and "within 2 minutes" in out["error"]
    assert spare(db, "SP-1003").reserved == 1


def test_undo_work_order_cancels_and_releases(tools: AgentTools, db: Database) -> None:
    p = tools.call(
        SID,
        "propose_action",
        {
            "kind": "create_work_order",
            "details": {"machine_id": "CV-5", "fault_code": "E1", "parts": ["SP-4003"]},
        },
    )
    c = tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
    wo_id = c["result"]["work_order_id"]
    assert spare(db, "SP-4003").reserved == 1
    tools.call(SID, "undo_action", {"action_id": p["action_id"]})
    with db.session() as s:
        wo = s.get(m.WorkOrder, wo_id)
        assert wo is not None and wo.status == "cancelled"
    assert spare(db, "SP-4003").reserved == 0


# ------------------------------------------------------------- duplicates
def test_duplicate_work_order_is_refused(tools: AgentTools) -> None:
    # The seeded backlog already has an open WO for L-12 AL-3007.
    out = tools.call(
        SID,
        "propose_action",
        {"kind": "create_work_order", "details": {"machine_id": "L-12", "fault_code": "AL-3007"}},
    )
    assert out["ok"] is False and "already open" in out["error"]


def test_second_work_order_same_fault_is_refused(tools: AgentTools) -> None:
    p = tools.call(
        SID,
        "propose_action",
        {"kind": "create_work_order", "details": {"machine_id": "AC-2", "fault_code": "F-01"}},
    )
    tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
    again = tools.call(
        "another",
        "propose_action",
        {"kind": "create_work_order", "details": {"machine_id": "AC-2", "fault_code": "F-01"}},
    )
    assert again["ok"] is False and "already open" in again["error"]


def test_duplicate_while_waiting_for_approval_is_refused(tools: AgentTools) -> None:
    p = seal_wo(tools)
    tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
    again = seal_wo(tools, "another")
    assert again["ok"] is False and "waiting for supervisor" in again["error"]


# ----------------------------------------------------------------- policy
def test_out_of_stock_part_is_refused(tools: AgentTools) -> None:
    out = tools.call(
        SID, "propose_action", {"kind": "reserve_part", "details": {"part_id": "SP-2004"}}
    )
    assert out["ok"] is False and "only 0 available" in out["error"]


def test_safety_critical_code_and_long_line_stop_need_approval(tools: AgentTools) -> None:
    out = tools.call(
        SID,
        "propose_action",
        {"kind": "create_work_order", "details": {"machine_id": "HP-1", "fault_code": "H-45"}},
    )
    assert out["needs_approval"] and "safety-critical" in out["approval_reason"]
    out = tools.call(
        SID,
        "propose_action",
        {
            "kind": "create_work_order",
            "details": {"machine_id": "CV-5", "fault_code": "E3", "line_stop_min": 45},
        },
    )
    assert out["needs_approval"] and "45 min" in out["approval_reason"]


def test_correction_supersedes_pending_proposal(tools: AgentTools, db: Database) -> None:
    first = tools.call(
        SID,
        "propose_action",
        {
            "kind": "create_work_order",
            "details": {"machine_id": "CV-5", "fault_code": "E3", "line_stop_min": 60},
        },
    )
    second = tools.call(
        SID,
        "propose_action",
        {
            "kind": "create_work_order",
            "details": {"machine_id": "CV-5", "fault_code": "E3", "line_stop_min": 20},
        },
    )
    assert second["replaces"] == [first["action_id"]]
    assert second["needs_approval"] is False
    out = tools.call(SID, "confirm_action", {"action_id": first["action_id"]})
    assert out["ok"] is False and "superseded" in out["error"]


# ------------------------------------------------- approvals (acceptance 3)
def test_seal_kit_approval_flow_pushes_decision_to_session(tools: AgentTools, db: Database) -> None:
    async def scenario() -> list[dict]:  # type: ignore[type-arg]
        async with tools.bus.subscribe(f"session:{SID}") as queue:
            p = seal_wo(tools)
            assert p["needs_approval"] and "₹6,200" in p["approval_reason"]
            c = tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
            assert c["status"] == "waiting_approval"
            assert spare(db, "SP-1001").reserved == 0  # nothing executed yet
            with db.session() as s:
                approval = s.scalars(select(m.Approval)).one()
                approval_id = approval.id
            await asyncio.to_thread(tools.decide_approval, approval_id, True, "Anitha Rao", "ok")
            await asyncio.sleep(0.05)
            msgs = []
            while not queue.empty():
                msgs.append(queue.get_nowait())
            return msgs

    msgs = asyncio.run(scenario())
    decided = [x for x in msgs if x["type"] == "approval_decided"]
    assert decided and decided[0]["approval"]["status"] == "approved"
    assert decided[0]["result"]["work_order"].startswith("WO-")
    assert spare(db, "SP-1001").reserved == 1


def test_rejection_executes_nothing(tools: AgentTools, db: Database) -> None:
    p = seal_wo(tools)
    tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
    with db.session() as s:
        approval_id = s.scalars(select(m.Approval.id)).one()
    out = tools.decide_approval(approval_id, False, "Anitha Rao", "use the spare from L-3")
    assert out["approval"]["status"] == "rejected"
    status = tools.call(SID, "get_approval_status", {"action_id": p["action_id"]})
    assert status["action_status"] == "rejected" and status["approval"]["note"]
    assert spare(db, "SP-1001").reserved == 0


def test_undo_while_waiting_withdraws_request(tools: AgentTools, db: Database) -> None:
    p = seal_wo(tools)
    tools.call(SID, "confirm_action", {"action_id": p["action_id"]})
    out = tools.call(SID, "undo_action", {"action_id": p["action_id"]})
    assert out["status"] == "undone"
    with db.session() as s:
        assert s.scalars(select(m.Approval.status)).one() == "withdrawn"


# ---------------------------------------------------------- audit and escalation
def test_every_tool_call_is_audited_with_latency(tools: AgentTools, db: Database) -> None:
    tools.call(SID, "check_spares", {"part_query": "bearing"})
    tools.call(SID, "confirm_action", {"action_id": "A-NONE"})
    with db.session() as s:
        events = s.scalars(select(m.Event).where(m.Event.kind == "tool_call")).all()
        assert len(events) == 2
        assert all(e.latency_ms is not None for e in events)
        assert events[1].detail["ok"] is False


def test_escalation_reaches_console(tools: AgentTools) -> None:
    out = tools.call(
        SID,
        "request_escalation",
        {
            "reason": "unknown noise",
            "summary": "IM-4 grinding noise, nothing in manuals",
            "machine_id": "IM-4",
        },
    )
    assert out["status"] == "sent" and out["escalation_id"]


def test_rupees_use_indian_grouping() -> None:
    assert rupees(620000) == "₹6,200"
    assert rupees(12300000) == "₹1,23,000"
    assert rupees(95000) == "₹950"


# ------------------------------------------------------------------ API
def test_approval_api(client: TestClient) -> None:
    tools: AgentTools = client.app.state.services.tools  # type: ignore[attr-defined]
    p = seal_wo(tools, "api-session")
    tools.call("api-session", "confirm_action", {"action_id": p["action_id"]})
    pending = client.get("/api/approvals").json()
    assert pending and pending[0]["action_id"] == p["action_id"]
    res = client.post(f"/api/approvals/{pending[0]['id']}/decision", json={"approve": True})
    assert res.status_code == 200 and res.json()["approval"]["status"] == "approved"
    again = client.post(
        f"/api/approvals/{pending[0]['id']}/decision", json={"approve": False, "note": "late"}
    )
    assert again.status_code == 409
    no_reason = client.post(f"/api/approvals/{pending[0]['id']}/decision", json={"approve": False})
    assert no_reason.status_code == 422
    wos = client.get("/api/work-orders").json()
    assert any(w["machine_id"] == "P-301" and w["fault_code"] == "E-42" for w in wos)
    cards = client.get("/api/actions", params={"session_id": "api-session"}).json()
    assert cards[0]["status"] == "approved" and cards[0]["undo_until"]
