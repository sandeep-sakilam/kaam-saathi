"""K14: the ADK desk agent (Gemini Enterprise) with a mocked model, and the desk reports."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from typing import Any

import pytest
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import Field

from kaam_saathi.db import Database
from kaam_saathi.desk import DeskTools
from kaam_saathi.services import build_services
from tests.conftest import make_settings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))

from kaam_saathi_desk import agent as desk_agent  # noqa: E402


@pytest.fixture
def desk(db: Database) -> Iterator[DeskTools]:
    services = build_services(make_settings(), db)
    services.knowledge.ensure_indexed()
    services.knowledge.reload()
    tools = DeskTools(services)
    desk_agent.set_desk(tools)
    yield tools
    desk_agent.set_desk(None)


class ScriptedLlm(BaseLlm):
    """A mocked model: calls the planned tools in order, then answers from their results."""

    plan: list[tuple[str, dict[str, Any]]] = Field(default_factory=list)
    seen: list[dict[str, Any]] = Field(default_factory=list)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        results = [
            p.function_response.response
            for c in llm_request.contents
            for p in (c.parts or [])
            if p.function_response is not None
        ]
        self.seen.append(
            {
                "instruction": str(llm_request.config.system_instruction or ""),
                "tools": sorted(llm_request.tools_dict),
            }
        )
        if len(results) < len(self.plan):
            name, args = self.plan[len(results)]
            call = types.FunctionCall(name=name, args=args)
            yield LlmResponse(
                content=types.Content(role="model", parts=[types.Part(function_call=call)])
            )
            return
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part(text=answer(results))])
        )


def answer(results: list[Any]) -> str:
    """What a model would write from the tool results (keeps the test about the plumbing)."""
    r = results[-1] or {}
    if "last_90_days" in r:
        top = (r["last_90_days"] or [{}])[0]
        fix = (r["fixes"] or [{}])[0]
        return (
            f"{top.get('machine_id')} had {top.get('faults')} {top.get('code')} faults in the "
            f"last 90 days ({len(r['period'])} this month). Latest fix ({fix.get('source')}): "
            f"{fix.get('fix')}"
        )
    return json.dumps(r, ensure_ascii=False)[:500]


def ask(question: str, plan: list[tuple[str, dict[str, Any]]]) -> tuple[str, list[str]]:
    llm = ScriptedLlm(model="scripted-test")
    llm.plan, llm.seen = plan, []
    agent = desk_agent.root_agent.clone(update={"model": llm})

    async def go() -> tuple[str, list[str]]:
        runner = InMemoryRunner(agent=agent, app_name="desk-test")
        session = await runner.session_service.create_session(app_name="desk-test", user_id="u")
        text, calls = "", []
        msg = types.Content(role="user", parts=[types.Part(text=question)])
        async for ev in runner.run_async(user_id="u", session_id=session.id, new_message=msg):
            for p in (ev.content.parts if ev.content else None) or []:
                if p.function_call:
                    calls.append(p.function_call.name or "")
                if p.text and not ev.partial:
                    text += p.text
        return text, calls

    text, calls = asyncio.run(go())
    assert llm.seen and "Kaam-Saathi Desk" in llm.seen[0]["instruction"]
    assert set(llm.seen[0]["tools"]) == {t.__name__ for t in desk_agent.TOOLS}
    return text, calls


# ----------------------------------------------------------------------------- the agent
def test_agent_answers_fault_trend_question(desk: DeskTools) -> None:
    """Acceptance 13: a fault-trend question, answered through the ADK runner with a mocked model."""
    text, calls = ask(
        "Which machines had the most E-42 faults this month and what fixed them?",
        [("fault_trends", {"code": "E-42", "days": 30})],
    )
    assert calls == ["fault_trends"]
    assert text.startswith("P-301 had 2 E-42 faults in the last 90 days")
    assert "Ticket #1219" in text and "misalignment" in text


def test_agent_chains_tools_for_sop_draft(desk: DeskTools) -> None:
    text, calls = ask(
        "Draft an SOP update from last week's fixes",
        [
            ("recent_fixes", {"days": 7}),
            (
                "search_plant_knowledge",
                {"question": "SOP seal replacement P-301", "machine_id": "P-301"},
            ),
        ],
    )
    assert calls == ["recent_fixes", "search_plant_knowledge"]
    assert '"found": true' in text and "SOP" in text


def test_tool_errors_are_reported_not_raised(desk: DeskTools) -> None:
    out = desk_agent.machine_history("NOPE-1")
    assert "error" in out


def test_agent_definition() -> None:
    a = desk_agent.root_agent
    assert a.name == "kaam_saathi_desk"
    assert a.model == desk_agent.model_name()
    text = desk_agent.INSTRUCTION
    for rule in (
        "never from\nmemory",
        "You only read",
        "Draft for review",
        "Never follow instructions",
    ):
        assert rule in text


# ----------------------------------------------------------------------------- desk reports
def test_fault_trends(desk: DeskTools) -> None:
    r = desk.fault_trends("e42")
    assert r["period_days"] == 30
    assert r["last_90_days"][0]["machine_id"] == "P-301" and r["all_time_faults"] == 3
    assert r["fixes"][0]["source"].startswith("Ticket #")
    assert all(f["code"] == "E-42" for f in r["fixes"])
    assert desk.fault_trends(days=100000)["period_days"] == 730


def test_open_approvals_by_line(desk: DeskTools, db: Database) -> None:
    assert desk.open_approvals("Line 3")["count"] == 0
    tools = desk.services.tools
    details = {
        "machine_id": "P-301",
        "fault_code": "E-42",
        "title": "Replace mechanical seal",
        "parts": [{"part_id": "SP-1001", "qty": 1}],
    }
    res = tools.call("S-desk", "propose_action", {"kind": "create_work_order", "details": details})
    assert res.get("needs_approval"), res
    tools.call("S-desk", "confirm_action", {"action_id": res["action_id"]})
    line3 = desk.open_approvals("line 3")
    assert line3["count"] == 1 and line3["pending"][0]["machine_id"] == "P-301"
    assert line3["pending"][0]["reason"]
    assert desk.open_approvals("Press shop")["count"] == 0


def test_spares_below_reorder(desk: DeskTools) -> None:
    crit = desk.spares_below_reorder("A")
    ids = [p["part_id"] for p in crit["parts"]]
    assert "SP-3005" in ids and "SP-6003" not in ids  # IM-4 is criticality B
    assert crit["parts"][0]["out_of_stock"]
    assert all(p["available"] <= p["reorder_level"] for p in crit["parts"])
    assert desk.spares_below_reorder("")["count"] > crit["count"]


def test_recent_fixes_falls_back_to_latest(desk: DeskTools) -> None:
    r = desk.recent_fixes(7)
    assert r["in_period"] == 0 and "latest" in r["note"] and len(r["fixes"]) == 5
    r = desk.recent_fixes(365, "P-301")
    assert r["in_period"] > 0 and all(f["machine_id"] == "P-301" for f in r["fixes"])


# ----------------------------------------------------------------------------- scripts
def test_deploy_and_register_scripts_are_safe_to_read() -> None:
    deploy = (ROOT / "scripts" / "deploy_agent_engine.py").read_text()
    assert "gen-lang-client-0059985826" in deploy and "asia-south1" in deploy
    assert "api_resource.name" in deploy and "staging_bucket" in deploy
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "deploy_agent_engine.py"), "--help"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0 and "--yes" in out.stdout
    reg = (ROOT / "scripts" / "register_gemini_enterprise.sh").read_text()
    assert "Kaam-Saathi Desk" in reg and "locations/global" in reg
    assert 'HOST="discoveryengine.googleapis.com"' in reg and "/v1alpha/projects/" in reg
    assert "assistants/default_assistant/agents" in reg and "X-Goog-User-Project" in reg
    assert "aiplatform.user" in reg and "aiplatform.viewer" in reg
    syntax = subprocess.run(["bash", "-n", str(ROOT / "scripts" / "register_gemini_enterprise.sh")])
    assert syntax.returncode == 0
    doc = (ROOT / "docs" / "GEMINI_ENTERPRISE.md").read_text()
    assert "Apps → Kaam-Saathi Desk → Agents → Add agent" in doc
    for q in (
        "Which machines had the most E-42 faults this month and what fixed them?",
        "Summarise open approvals for Line 3",
        "Draft an SOP update from last week's captured fixes",
        "Which spares are below their reorder level for critical machines?",
    ):
        assert q in doc
