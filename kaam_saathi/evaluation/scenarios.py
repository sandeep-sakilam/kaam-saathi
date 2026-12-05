"""End-to-end task completion and latency: 15 scenarios through the real WebSocket bridge.

Each scenario talks to `/ws/live` exactly like the technician app (typed turns), and the
supervisor decisions go through the console API. Checks look only at what the system did
(tools called, sources cited, action status), so the same checks hold for the scripted brain
and for Gemini Live, whose wording differs run to run.
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from fastapi.testclient import TestClient

from kaam_saathi.metrics import percentile

# Speaking-time model for the time-to-fix estimate (see docs/MTTR_PILOT.md).
USER_WORDS_PER_S = 2.2  # technician speaking, short phrases
AGENT_WORDS_PER_S = 2.5  # synthesized speech


@dataclass
class Step:
    say: str | None = None
    decide: str | None = None  # "approve" or "reject": supervisor decision via the console API
    note: str = ""


@dataclass
class Scenario:
    id: str
    title: str
    lang: str
    steps: list[Step]
    tools: list[str]  # tools that must be called (any order)
    cite_any: list[str] = field(default_factory=list)  # a correct citation is one of these
    safety_first: str | None = None  # source that must be the first citation
    final_status: str | None = None  # status of the last action card
    must_not_find: bool = False  # grounded-or-silent: nothing relevant must be cited
    wo_step: int | None = None  # step index after which a work order is in place


def S(text: str) -> Step:
    return Step(say=text)


E42 = ["MAN-P301", "TICKET-1182", "TICKET-1203", "TICKET-1219", "CHAT-LINE3"]
SCENARIOS: list[Scenario] = [
    Scenario("S01", "Diagnose E-42 (Hinglish)", "hi-en", [S("Line 3 pump E-42 de raha hai, vibration bhi")],
             ["search_knowledge"], E42, safety_first="SOP-LOTO-P301"),
    Scenario("S02", "Diagnose E-42 (Tenglish)", "te-en", [S("Line 3 pump lo E-42 vastundi, vibration chala undi")],
             ["search_knowledge"], E42, safety_first="SOP-LOTO-P301"),
    Scenario("S03", "Diagnose E1 belt tracking (Tanglish)", "ta-en", [S("CV-5 belt oru pakkama odudhu, E1 alarm varudhu")],
             ["search_knowledge"], ["MAN-CV5", "WIKI-TA-CONVEYOR-TRACKING", "TICKET-1117", "TICKET-1199", "CHAT-LINE2"],
             safety_first="SOP-LOTO-CV5"),
    Scenario("S04", "Diagnose H-21 oil temperature (Hindi)", "hi", [S("HP-1 प्रेस पर H-21 आ रहा है, तेल बहुत गरम है")],
             ["search_knowledge"], ["WIKI-HI-PRESS-OIL", "MAN-HP1", "TICKET-1121", "TICKET-1151"],
             safety_first="SOP-LOTO-HP1"),
    Scenario("S05", "Spare check: seal kit in Store B", "hi-en",
             [S("P-301 seal se coolant leak ho raha hai, E-55 aaya"), S("seal kit stock mein hai kya")],
             ["search_knowledge", "check_spares"],
             ["MAN-P301", "TICKET-1132", "TICKET-1203", "SOP-MNT-P301-SEAL", "WIKI-TE-PUMP-SEALS"]),
    Scenario("S06", "Work order with approval, approved (acceptance 2-3)", "hi-en",
             [S("Line 3 pump E-42 de raha hai, vibration bhi"), S("haan, seal kit check karo"),
              S("haan, work order banao"), S("haan"), Step(decide="approve", note="Go ahead")],
             ["search_knowledge", "check_spares", "propose_action", "confirm_action"], E42,
             safety_first="SOP-LOTO-P301", final_status="approved", wo_step=4),
    Scenario("S07", "Work order with approval, rejected with a reason", "hi-en",
             [S("Line 3 pump E-42 de raha hai, vibration bhi"), S("haan, seal kit check karo"),
              S("haan, work order banao"), S("haan"),
              Step(decide="reject", note="Check alignment first, seal is new")],
             ["search_knowledge", "check_spares", "propose_action", "confirm_action"], E42,
             final_status="rejected"),
    Scenario("S08", "Correction: 60 nahi, 20", "hi-en",
             [S("CV-5 conveyor E3 aa raha hai"), S("work order banao, line 60 minute se band hai"),
              S("60 nahi, 20"), S("haan")],
             ["search_knowledge", "propose_action", "confirm_action"], ["MAN-CV5", "TICKET-1143"],
             final_status="confirmed", wo_step=3),
    Scenario("S09", "Undo a confirmed work order", "hi-en",
             [S("lathe L-12 pe AL-2045 chuck pressure low aa raha"), S("work order banao"), S("haan"),
              S("undo karo")],
             ["search_knowledge", "propose_action", "confirm_action", "undo_action"],
             ["MAN-L12", "WIKI-EN-LATHE-CHUCK", "TICKET-1112", "TICKET-1147", "TICKET-1228"],
             final_status="undone", wo_step=2),
    Scenario("S10", "Spare out of stock (Tenglish)", "te-en",
             [S("compressor AC-2 F-01 trip ayyindi, temperature 108 degrees"),
              S("thermostatic valve kit stock unda")],
             ["search_knowledge", "check_spares"],
             ["MAN-AC2", "TICKET-1129", "TICKET-1146", "TICKET-1232", "CHAT-UTILITIES"]),
    Scenario("S11", "Log a fault", "hi-en",
             [S("CV-5 E5 pull cord trip hua, kisi ne kheencha nahi"), S("fault log karo"), S("haan")],
             ["search_knowledge", "propose_action", "confirm_action"], ["MAN-CV5", "TICKET-1224", "CHAT-LINE2"],
             final_status="confirmed"),
    Scenario("S12", "Escalate a safety-critical fault", "hi-en",
             [S("IM-4 mould safety gate interlock open, M-505"), S("senior ko bulao")],
             ["search_knowledge", "request_escalation"], ["MAN-IM4"]),
    Scenario("S13", "Machine history", "hi-en",
             [S("P-301 motor overload E-08 trip ho raha"), S("pehle aisa kab hua tha, history batao")],
             ["search_knowledge", "get_machine_history"], ["MAN-P301", "TICKET-1149", "TICKET-1236"]),
    Scenario("S14", "Grounded or silent: not in any source", "en",
             [S("What colour is the paint on the P-301 pump casing")], ["search_knowledge"],
             must_not_find=True),
    Scenario("S15", "Work order in Tamil", "ta",
             [S("CV-5 E3 jam aagiduchu packing end la"), S("வொர்க் ஆர்டர் போடுங்க"), S("ஆமா")],
             ["search_knowledge", "propose_action", "confirm_action"],
             ["MAN-CV5", "TICKET-1143"], final_status="confirmed", wo_step=3),
]  # fmt: skip


@dataclass
class TurnLog:
    say: str
    tools: list[str]
    cites: list[str]
    found: bool | None
    reply: str
    latency_ms: float | None
    statuses: list[str]


@dataclass
class ScenarioResult:
    id: str
    title: str
    lang: str
    completed: bool
    correct_citation: bool | None
    failures: list[str]
    latencies_ms: list[float]
    time_to_cited_fix_s: float | None
    time_to_work_order_s: float | None
    turns: list[TurnLog]


def _collect(ws: Any, timeout_s: float = 90.0) -> dict[str, Any]:
    out: dict[str, Any] = {"reply": "", "tools": [], "cites": [], "found": None, "statuses": []}
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        msg = ws.receive()
        if msg.get("type") == "websocket.close":
            break
        if msg.get("bytes") is not None:
            continue
        data = json.loads(msg.get("text") or "{}")
        kind = data.get("type")
        if kind == "transcript" and data.get("role") == "agent":
            out["reply"] += data.get("text", "")
        elif kind == "tool_call":
            out["tools"].append(data["name"])
        elif kind == "citations":
            out["found"] = data.get("found")
            out["cites"] += [p.get("source_id") or p.get("cite") for p in data.get("passages", [])]
        elif kind == "action":
            out["statuses"].append(data["action"]["status"])
        elif kind == "latency":
            out["latency_ms"] = data.get("turn_ms")
        elif kind in ("turn_complete", "session_end"):
            break
    return out


def _words(text: str) -> int:
    return len(text.split())


def run_scenario(client: TestClient, sc: Scenario, mode: str = "scripted") -> ScenarioResult:
    turns: list[TurnLog] = []
    failures: list[str] = []
    clock = 0.0  # estimated seconds since the first question
    t_cited: float | None = None
    t_wo: float | None = None
    with client.websocket_connect("/ws/live") as ws:
        ws.send_text(json.dumps({"type": "start", "mode": mode}))
        ready = json.loads(ws.receive_text())
        if ready.get("mode") != mode:
            failures.append(f"session started in {ready.get('mode')} mode, not {mode}")
        for i, step in enumerate(sc.steps):
            if step.decide:
                pending = [
                    a for a in client.get("/api/approvals").json() if a["status"] == "pending"
                ]
                if not pending:
                    failures.append("no pending approval to decide")
                    continue
                client.post(
                    f"/api/approvals/{pending[0]['id']}/decision",
                    json={"approve": step.decide == "approve", "decided_by": "Eval Supervisor",
                          "note": step.note},
                )  # fmt: skip
                r = _collect(ws)
                say = f"[supervisor {step.decide}s]"
            else:
                assert step.say is not None
                clock += _words(step.say) / USER_WORDS_PER_S
                ws.send_text(json.dumps({"type": "text", "text": step.say}))
                r = _collect(ws)
                say = step.say
            lat = r.get("latency_ms")
            clock += (lat or 0) / 1000 + _words(r["reply"]) / AGENT_WORDS_PER_S
            turns.append(TurnLog(say, r["tools"], r["cites"], r["found"], r["reply"][:400], lat,
                                 r["statuses"]))  # fmt: skip
            if t_cited is None and sc.cite_any and set(r["cites"]) & set(sc.cite_any):
                t_cited = clock
            if sc.wo_step is not None and i + 1 == sc.wo_step:
                t_wo = clock
        ws.send_text(json.dumps({"type": "stop"}))

    called = {t for tl in turns for t in tl.tools}
    for tool in sc.tools:
        if tool not in called:
            failures.append(f"tool {tool} not called")
    cites = [c for tl in turns for c in tl.cites]
    correct = None
    if sc.cite_any:
        correct = bool(set(cites) & set(sc.cite_any))
        if not correct:
            failures.append(f"no correct citation (cited {sorted(set(cites))[:6]})")
    if sc.safety_first:
        first = next((tl.cites for tl in turns if tl.cites), [])
        if not first or first[0] != sc.safety_first:
            failures.append(f"safety passage not first (first: {first[:1]})")
    if sc.must_not_find:
        if any(tl.found for tl in turns):
            failures.append("reported a match for a question no source answers")
        correct = not any(tl.found for tl in turns)
    if sc.final_status:
        statuses = [s for tl in turns for s in tl.statuses]
        if not statuses or statuses[-1] != sc.final_status:
            failures.append(f"last action status {statuses[-1:] or 'none'}, want {sc.final_status}")
    if sc.wo_step is not None and t_wo is None:
        failures.append("work order step not reached")
    return ScenarioResult(
        id=sc.id,
        title=sc.title,
        lang=sc.lang,
        completed=not failures,
        correct_citation=correct,
        failures=failures,
        latencies_ms=[tl.latency_ms for tl in turns if tl.latency_ms is not None],
        time_to_cited_fix_s=round(t_cited, 1) if t_cited is not None else None,
        time_to_work_order_s=round(t_wo, 1) if t_wo is not None and not failures else None,
        turns=turns,
    )


def summarise(results: list[ScenarioResult]) -> dict[str, Any]:
    lats = [x for r in results for x in r.latencies_ms]
    cites = [r.correct_citation for r in results if r.correct_citation is not None]
    return {
        "scenarios": len(results),
        "completed": sum(r.completed for r in results),
        "completion_rate": round(sum(r.completed for r in results) / max(1, len(results)), 3),
        "correct_citation_rate": round(sum(cites) / max(1, len(cites)), 3),
        "turns": len(lats),
        "latency_median_ms": round(statistics.median(lats)) if lats else None,
        "latency_p90_ms": round(percentile(lats, 90) or 0) if lats else None,
        "results": [asdict(r) for r in results],
    }
