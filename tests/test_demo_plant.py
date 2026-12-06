from __future__ import annotations

import re
from collections import Counter

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from kaam_saathi import models as m
from kaam_saathi.db import Database
from kaam_saathi.demo import plant
from kaam_saathi.demo.content import load_demo_sources, load_tickets
from kaam_saathi.demo.seed import reset_demo, seed_if_empty


def test_plant_facts_match_spec() -> None:
    assert len(plant.MACHINES) >= 6
    assert {"P-301", "L-12", "AC-2", "CV-5", "HP-1", "IM-4"} <= set(plant.MACHINES_BY_ID)
    assert len(plant.SPARES) >= 25
    seal = plant.SPARES_BY_ID["SP-1001"]
    assert "seal kit" in seal.name.lower() and "P-301" in seal.machine_ids
    assert seal.location.startswith("Store B") and seal.unit_price_rupees == 6200
    assert "E-42" in plant.MACHINES_BY_ID["P-301"].error_codes
    assert plant.POLICY.approval_part_value_rupees == 5000


def test_sources_cover_every_type_and_language() -> None:
    docs = load_demo_sources()
    by_type = Counter(d.type for d in docs)
    assert by_type["manual"] >= 4
    assert by_type["sop"] >= 4
    assert by_type["ticket"] >= 25
    assert by_type["wiki"] >= 2
    assert by_type["chat"] >= 2
    manuals = [d for d in docs if d.type == "manual"]
    assert sum(1 for d in manuals if d.language == "en") >= 4
    assert any(d.mime == "application/pdf" and d.raw for d in manuals)
    sops = [d for d in docs if d.type == "sop"]
    assert any(d.language == "hi" for d in sops)
    loto_machines = {d.machine_id for d in sops if "safety" in d.tags and "loto" in d.tags}
    assert {x.id for x in plant.MACHINES} <= loto_machines
    wiki_langs = {d.language for d in docs if d.type == "wiki"}
    assert {"te", "hi"} <= wiki_langs
    chat_langs = {d.language for d in docs if d.type == "chat"}
    assert "hi-en" in chat_langs and "te-en" in chat_langs
    assert len({d.id for d in docs}) == len(docs), "source ids must be unique"


def test_markdown_sources_have_numbered_sections_and_error_tables() -> None:
    docs = {d.id: d for d in load_demo_sources()}
    p301 = docs["MAN-P301"]
    assert re.search(r"^###\s+4\.2\b", p301.text, re.M)
    assert "E-42" in p301.text
    for d in docs.values():
        if d.type == "manual" and d.mime == "text/markdown" and d.machine_id:
            codes = plant.MACHINES_BY_ID[d.machine_id].error_codes
            missing = [c for c in codes if c not in d.text]
            assert not missing, f"{d.id} misses error codes {missing}"


def test_tickets_reference_each_other_and_record_time_to_fix() -> None:
    tickets = {t["number"]: t for t in load_tickets()}
    assert len(tickets) >= 25
    t1182 = tickets[1182]
    assert t1182["machine_id"] == "P-301" and t1182["fault_code"] == "E-42"
    assert 1149 in t1182["references"]
    assert "impeller" in t1182["cause"].lower()
    for t in tickets.values():
        assert t["time_to_fix_min"] > 0
        assert t["machine_id"] in plant.MACHINES_BY_ID
        for part in t["parts_used"]:
            assert part in plant.SPARES_BY_ID, f"ticket {t['number']} uses unknown part {part}"
        for ref in t["references"]:
            assert ref in tickets, f"ticket {t['number']} references unknown #{ref}"


def test_chat_exports_use_whatsapp_format() -> None:
    line = re.compile(r"^\d{2}/\d{2}/\d{2}, \d{1,2}:\d{2}\s?[ap]m - ")
    for d in load_demo_sources():
        if d.type == "chat":
            lines = [ln for ln in d.text.splitlines() if ln.strip()]
            assert sum(1 for ln in lines if line.match(ln)) >= 20, d.id
            assert d.meta["roles"], d.id


def test_seed_only_when_empty_and_reset_restores(db: Database) -> None:
    assert seed_if_empty(db) is False  # fixture already seeded
    with db.session() as s:
        assert s.scalar(select(func.count()).select_from(m.Machine)) == len(plant.MACHINES)
        closed = s.scalar(
            select(func.count()).select_from(m.WorkOrder).where(m.WorkOrder.status == "closed")
        )
        assert closed is not None and closed >= 25
        seal = s.get(m.Spare, "SP-1001")
        assert seal is not None
        seal.stock = 0
        s.add(m.Escalation(reason="test", summary="test"))
    reset_demo(db)
    with db.session() as s:
        seal = s.get(m.Spare, "SP-1001")
        assert seal is not None and seal.stock == 2
        assert s.scalar(select(func.count()).select_from(m.Escalation)) == 0
        sources = s.scalar(select(func.count()).select_from(m.Source))
        assert sources == len(load_demo_sources())


def test_plant_api(client: TestClient) -> None:
    machines = client.get("/api/machines").json()
    assert {x["id"] for x in machines} >= {"P-301", "HP-1"}
    spares = client.get("/api/spares").json()
    seal = next(x for x in spares if x["id"] == "SP-1001")
    assert seal["unit_price_rupees"] == 6200
    assert client.post("/api/demo/reset").json() == {"status": "reset"}


def test_reset_after_a_photo_is_attached(client: TestClient) -> None:
    """Reset demo must also clear work-order photos (they reference work orders)."""
    from kaam_saathi.vision import DEMO_DIR

    wo = client.get("/api/work-orders").json()[0]
    photo = (DEMO_DIR / "error-display-p301.png").read_bytes()
    res = client.post(
        f"/api/work-orders/{wo['id']}/photos",
        params={"caption": "Photo: E-42 on P-301"},
        content=photo,
        headers={"Content-Type": "image/png"},
    )
    assert res.status_code == 201
    assert client.post("/api/demo/reset").json() == {"status": "reset"}
    assert all(not w["photos"] for w in client.get("/api/work-orders").json())
