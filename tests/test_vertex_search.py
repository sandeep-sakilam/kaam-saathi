"""K13: Vertex AI Search retriever (mocked Discovery Engine), export, configuration switch."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kaam_saathi.db import Database
from kaam_saathi.knowledge.retrieval import SearchQuery
from kaam_saathi.knowledge.service import KnowledgeService
from kaam_saathi.knowledge.vertex import (
    DiscoveryEngineSearch,
    VertexSearchRetriever,
    doc_id,
    document,
    serving_config,
)
from kaam_saathi.main import create_app
from kaam_saathi.services import build_services
from tests.conftest import make_settings

VERTEX = {
    "retriever": "vertex",
    "vertex_search_project": "demo-project",
    "vertex_search_data_store": "kaam-saathi-passages",
}


class FakeSearch:
    """Stands in for Discovery Engine: ranks exported documents by shared words."""

    def __init__(self, ks: KnowledgeService, fail: bool = False) -> None:
        self.docs = [document(c) for c in ks.chunks]
        self.queries: list[str] = []
        self.fail = fail

    def __call__(self, query: str, page_size: int) -> list[dict[str, Any]]:
        self.queries.append(query)
        if self.fail:
            raise TimeoutError("deadline exceeded")
        words = {w for w in query.lower().replace(",", " ").split() if len(w) > 2}
        scored = []
        for d in self.docs:
            text = (d["structData"]["text"] + " " + d["structData"]["title"]).lower()
            n = sum(1 for w in words if w in text)
            if n:
                scored.append((n, d))
        scored.sort(key=lambda x: -x[0])
        return [{"id": d["id"], "struct": d["structData"]} for _, d in scored[:page_size]]


@pytest.fixture
def ks(db: Database) -> KnowledgeService:
    k = KnowledgeService(db, retriever="vertex")
    k.ensure_indexed()
    return k


def _attach(ks: KnowledgeService, fake: FakeSearch) -> VertexSearchRetriever:
    r = VertexSearchRetriever(
        fake, chunks=lambda: ks.chunks, fallback=lambda: ks.retriever("lexical")
    )
    ks.vertex = r
    return r


def test_document_ids_and_shape(ks: KnowledgeService) -> None:
    ids = [doc_id(c.id) for c in ks.chunks]
    assert len(set(ids)) == len(ids)
    assert all(len(i) <= 63 and all(ch.isalnum() or ch in "-_" for ch in i) for i in ids)
    assert len(doc_id("X" * 200 + ":1")) <= 63
    d = document(ks.chunks[0])
    assert set(d["structData"]) >= {"chunk_id", "cite", "text", "machine_id", "safety", "type"}
    assert serving_config("p", "global", "ds").endswith(
        "/dataStores/ds/servingConfigs/default_config"
    )
    assert "/engines/app/" in serving_config("p", "eu", "ds", "app")


def test_vertex_results_keep_citations_and_safety_first(ks: KnowledgeService) -> None:
    fake = FakeSearch(ks)
    _attach(ks, fake)
    res = ks.search("P-301 E-42 vibration seal", query_en="pump E-42 vibration mechanical seal")
    assert res.retriever == "vertex" and res.found
    assert fake.queries == ["P-301 E-42 vibration seal", "pump E-42 vibration mechanical seal"]
    assert res.passages[0].safety and res.passages[0].machine_id == "P-301"
    assert {"MAN-P301", "TICKET-1182"} & {p.source_id for p in res.passages}
    assert all(p.cite for p in res.passages)


def test_grounded_or_silent_still_applies(ks: KnowledgeService) -> None:
    _attach(ks, FakeSearch(ks))
    res = ks.search("what is the canteen menu for diwali lunch")
    assert not res.found and res.passages == []


def test_stale_documents_are_rebuilt_from_stored_fields(ks: KnowledgeService) -> None:
    def search(query: str, size: int) -> list[dict[str, Any]]:
        return [{"id": "OLD--0", "struct": {"chunk_id": "OLD:0", "source_id": "OLD", "type": "wiki",
                 "cite": "Wiki: old page", "text": "E-42 on P-301: check the seal", "machine_id": "P-301"}}]  # fmt: skip

    r = VertexSearchRetriever(search, chunks=lambda: ks.chunks, fallback=lambda: ks.retriever())
    hits = r.search(SearchQuery("P-301 E-42"))
    assert hits[0].chunk.label == "Wiki: old page" and hits[0].chunk.machine_id == "P-301"


def test_failure_falls_back_to_the_local_retriever(ks: KnowledgeService) -> None:
    r = _attach(ks, FakeSearch(ks, fail=True))
    res = ks.search("P-301 E-42 vibration")
    assert res.found and res.retriever == "vertex"
    assert r.errors == 1 and "deadline" in r.last_error
    assert res.passages[0].safety


def test_discovery_engine_request_and_response(monkeypatch: pytest.MonkeyPatch) -> None:
    from google.cloud import discoveryengine_v1 as de

    sent: list[Any] = []

    class Client:
        def search(self, request: Any, timeout: float) -> Any:
            sent.append((request, timeout))
            doc = de.Document(id="MAN-P301--3", struct_data={"chunk_id": "MAN-P301:3",
                              "tags": ["safety"], "safety": True})  # fmt: skip
            return de.SearchResponse(results=[de.SearchResponse.SearchResult(document=doc)])

    s = DiscoveryEngineSearch("proj", "global", "ds")
    s.client = Client()
    out = s("E-42 vibration", 10)
    req, timeout = sent[0]
    assert req.serving_config.endswith("dataStores/ds/servingConfigs/default_config")
    assert req.query == "E-42 vibration" and req.page_size == 10 and timeout == 5.0
    assert out == [{"id": "MAN-P301--3",
                    "struct": {"chunk_id": "MAN-P301:3", "tags": ["safety"], "safety": True}}]  # fmt: skip


def test_configuration_switch(db: Database) -> None:
    plain = make_settings(retriever="vertex")
    assert plain.retriever_name == "lexical"  # not configured: falls back
    s = make_settings(**VERTEX)
    assert s.vertex_configured and s.retriever_name == "vertex"
    services = build_services(s, db)
    assert isinstance(services.knowledge.vertex, VertexSearchRetriever)
    assert services.adapters()["retriever"] == {
        "adapter": "vertex", "vertex": "data store kaam-saathi-passages (global)"}  # fmt: skip
    # The app starts without credentials or network: the client is created on first search.
    app = create_app(s, db=db)
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
        st = c.get("/api/status").json()["adapters"]["retriever"]
        assert st["adapter"] == "vertex"


def test_search_api_can_compare_retrievers(db: Database) -> None:
    app = create_app(make_settings(**VERTEX), db=db)
    with TestClient(app) as c:
        ks = app.state.services.knowledge
        _attach(ks, FakeSearch(ks))
        v = c.get(
            "/api/knowledge/search", params={"q": "P-301 E-42 vibration", "retriever": "vertex"}
        )
        lx = c.get(
            "/api/knowledge/search", params={"q": "P-301 E-42 vibration", "retriever": "lexical"}
        )
    assert v.json()["retriever"] == "vertex" and lx.json()["retriever"] == "lexical"
    assert v.json()["passages"][0]["safety"] and lx.json()["passages"][0]["safety"]


def test_export_script(tmp_path: Path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "export_vertex", Path(__file__).resolve().parents[1] / "scripts" / "export_vertex.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path / "p.jsonl"
    stats = mod.export("sqlite://", out)
    lines = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert stats["documents"] == len(lines) > 200 and stats["sources"] >= 50
    assert len({x["id"] for x in lines}) == len(lines)
    assert any(x["structData"]["language"] == "te" for x in lines)
    assert all(x["structData"]["text"] and x["structData"]["cite"] for x in lines)


def test_evaluation_compares_vertex_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    from kaam_saathi import services as svc
    from kaam_saathi.evaluation import retrieval as rv
    from kaam_saathi.evaluation import run

    not_run = run.run_vertex(make_settings(), {}, [], print)
    assert not_run.status.startswith("not run: no Vertex")

    def fake_retriever(settings: Any, ks: KnowledgeService) -> VertexSearchRetriever:
        return VertexSearchRetriever(
            FakeSearch(ks), lambda: ks.chunks, lambda: ks.retriever("lexical")
        )

    monkeypatch.setattr(svc, "vertex_retriever", fake_retriever)
    queries = [q for q in rv.load_queries() if not q.negative][:10]
    out = run.run_vertex(make_settings(**VERTEX), {}, queries, print)
    assert out.status == "run" and out.overall is not None and out.overall.n == 10
