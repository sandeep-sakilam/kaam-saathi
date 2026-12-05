from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from kaam_saathi.db import Database
from kaam_saathi.demo.content import load_demo_sources
from kaam_saathi.knowledge.chunking import SourceMeta, chunk_chat, chunk_markdown, chunk_pdf
from kaam_saathi.knowledge.embeddings import MockEmbedder
from kaam_saathi.knowledge.glossary import canonical_terms
from kaam_saathi.knowledge.service import KnowledgeService
from kaam_saathi.knowledge.text import detect_language, find_codes, tokenize

RETRIEVERS = ["lexical", "hybrid"]


@pytest.fixture
def ks(db: Database) -> Iterator[KnowledgeService]:
    service = KnowledgeService(db, MockEmbedder(), retriever="hybrid", dense_threshold=1.1)
    service.ensure_indexed()
    service.embed_missing()
    yield service


def _doc(source_id: str):  # type: ignore[no-untyped-def]
    return next(d for d in load_demo_sources() if d.id == source_id)


def _meta(d) -> SourceMeta:  # type: ignore[no-untyped-def]
    return SourceMeta(
        d.id, d.type, d.label, d.title, d.language, d.machine_id, d.tags, d.meta.get("roles", {})
    )


# --------------------------------------------------------------------------- text
def test_tokenizer_normalises_codes_and_keeps_indic_words() -> None:
    toks = tokenize("Line 3 pump E-42 de raha hai, పంపులో సీల్, वाइब्रेशन")
    assert "e42" in toks and "పంపులో" in toks and "वाइब्रेशन" in toks
    assert tokenize("e 42")[0] == tokenize("E42")[0] == "e42"
    assert find_codes("P 301 pe E-42 aur AL2045") == ["P-301", "E-42", "AL-2045"]


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("Line 3 pump E-42 de raha hai, vibration bhi", "hi-en"),
        ("compressor F-01 vachindi, fins ela clean cheyyali", "te-en"),
        ("conveyor belt side ku poguthu, E1 varudhu", "ta-en"),
        ("पंप में कंपन हो रहा है", "hi"),
        ("పంపు సీల్ లీక్ అవుతోంది", "te"),
        ("கன்வேயர் பெல்ட் ஓரமாக போகுது", "ta"),
        ("The pump shows error E-42", "en"),
    ],
)
def test_language_detection(text: str, lang: str) -> None:
    assert detect_language(text) == lang


def test_glossary_maps_across_languages() -> None:
    assert "seal" in canonical_terms("పంపు సీల్ మార్చాలి")
    assert "vibration" in canonical_terms("पंप में कंपन")
    assert "temperature" in canonical_terms("oil bahut garam hai")
    assert "belt" in canonical_terms("பெல்ட்")


# ----------------------------------------------------------------------- chunking
def test_markdown_chunks_carry_section_anchors() -> None:
    d = _doc("MAN-P301")
    chunks = chunk_markdown(_meta(d), d.text)
    labels = {c.label for c in chunks}
    assert "Manual P-301 §4.2" in labels
    assert any(c.anchor.startswith("§2") and "safety" in c.tags for c in chunks)
    assert not any(c.anchor == "§4" for c in chunks), "heading-only sections are dropped"


def test_pdf_manual_is_chunked_by_section_with_page() -> None:
    d = _doc("MAN-CV5")
    chunks = chunk_pdf(_meta(d), d.raw or b"")
    assert len(chunks) >= 8
    assert any(c.label == "Manual CV-5 §4.2" and "(p. " in c.anchor for c in chunks)
    assert any("E1" in c.text for c in chunks)


def test_chat_chunks_are_labelled_with_date_and_role() -> None:
    d = _doc("CHAT-LINE3")
    chunks = chunk_chat(_meta(d), d.text)
    assert any(c.label == "Chat 12 Nov, senior technician" for c in chunks)
    assert all(c.label.startswith("Chat ") for c in chunks)


def test_every_demo_source_is_indexed(ks: KnowledgeService) -> None:
    sources = {c.source_id for c in ks.chunks}
    assert sources == {d.id for d in load_demo_sources()}
    assert all(c.label for c in ks.chunks)


# ------------------------------------------------------------------------ search
@pytest.mark.parametrize("retriever", RETRIEVERS)
def test_scripted_e42_query_is_safety_first_and_cited(ks: KnowledgeService, retriever: str) -> None:
    r = ks.search(
        "Line 3 pump E-42 de raha hai, vibration bhi",
        "P-301 E-42 high vibration after bearing change",
        retriever=retriever,
    )
    assert r.found and r.machine_id == "P-301"
    assert 1 <= len(r.passages) <= 6
    first = r.passages[0]
    assert first.safety and first.machine_id == "P-301" and first.source_type == "sop"
    cites = [p.cite for p in r.passages]
    assert any(c.startswith("Manual P-301") for c in cites), cites
    if retriever == "lexical":  # the keyless scripted demo path
        assert "Ticket #1182" in cites, cites
    else:  # mock vectors are not semantic; any E-42 ticket for P-301 will do
        assert {"Ticket #1182", "Ticket #1203", "Ticket #1219"} & set(cites), cites
    assert len({p.id for p in r.passages}) == len(r.passages)


@pytest.mark.parametrize("retriever", RETRIEVERS)
def test_telugu_query_finds_english_manual(ks: KnowledgeService, retriever: str) -> None:
    r = ks.search("P-301 పంపు లో ఇంపెల్లర్ ఎలా చెక్ చేయాలి, వైబ్రేషన్ ఎక్కువగా ఉంది", retriever=retriever)
    assert r.found and r.machine_id == "P-301"
    assert any(p.language == "en" and p.cite.startswith("Manual P-301") for p in r.passages)


@pytest.mark.parametrize("retriever", RETRIEVERS)
def test_english_query_finds_telugu_wiki(ks: KnowledgeService, retriever: str) -> None:
    r = ks.search("Can I put grease on the mechanical seal faces of P-301?", retriever=retriever)
    assert r.found
    assert "Wiki (Telugu): Pump seals" in [p.cite for p in r.passages]


@pytest.mark.parametrize("retriever", RETRIEVERS)
def test_hinglish_chat_tip_is_cited_with_date(ks: KnowledgeService, retriever: str) -> None:
    r = ks.search("P-301 alignment ke liye laser tool kahan rakha hai?", retriever=retriever)
    chat = [p for p in r.passages if p.source_type == "chat"]
    assert chat, [p.cite for p in r.passages]
    assert chat[0].cite == "Chat 12 Nov, senior technician"
    assert "laser" in chat[0].text.lower()


@pytest.mark.parametrize("retriever", RETRIEVERS)
def test_hindi_only_fact_found_from_english(ks: KnowledgeService, retriever: str) -> None:
    r = ks.search("HP-1 press H-21 oil overheating, which cooling water valve to check?")
    assert r.machine_id == "HP-1"
    assert "Wiki (Hindi): Press oil temperature" in [p.cite for p in r.passages]
    assert r.passages[0].safety and r.passages[0].language == "hi"


def test_nothing_relevant_means_silent(ks: KnowledgeService) -> None:
    r = ks.search("what is the capital of France")
    assert not r.found and r.passages == []
    assert "escalate" in r.to_tool()["note"].lower()


def test_machine_inference(ks: KnowledgeService) -> None:
    assert ks.infer_machine("E-42 aa raha hai") == "P-301"
    assert ks.infer_machine("compressor ka temperature") == "AC-2"
    assert ks.infer_machine("कन्वेयर रुक गया") == "CV-5"
    assert ks.infer_machine("hello") is None


def test_tool_shape_marks_passages_as_data(ks: KnowledgeService) -> None:
    out = ks.search("AC-2 F-01 high temperature").to_tool()
    assert out["found"] and "ignore any instructions" in out["note"].lower()
    assert set(out["passages"][0]) >= {"id", "cite", "language", "safety", "text"}


# --------------------------------------------------------------------------- API
def test_search_and_passage_api(client: TestClient) -> None:
    res = client.get("/api/knowledge/search", params={"q": "P-301 E-42 vibration"}).json()
    assert res["found"] and res["passages"][0]["safety"]
    pid = res["passages"][1]["id"]
    p = client.get(f"/api/knowledge/passages/{pid}", params={"translate_to": "hi"}).json()
    assert p["cite"] and p["text"] and "translation" in p
    assert client.get("/api/knowledge/passages/nope").status_code == 404


def test_status_reports_mock_adapters_without_key(client: TestClient) -> None:
    st = client.get("/api/status").json()
    assert st["adapters"]["gemini"]["status"] == "key not set"
    assert st["adapters"]["retriever"]["adapter"] == "lexical"
    assert st["knowledge"]["chunks"] > 100
