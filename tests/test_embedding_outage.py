"""When Gemini embeddings fail for good (no credits, bad key), search still answers from BM25
at once: no retries, no waiting, and the scripted fallback keeps its grounded answers."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from kaam_saathi.knowledge.embeddings import EmbeddingUnavailable, GeminiEmbedder, is_permanent
from kaam_saathi.knowledge.retrieval import HybridRetriever, IndexedChunk, SearchQuery


class ApiError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"{code} {message}")
        self.code = code


NO_CREDITS = ApiError(402, "RESOURCE_EXHAUSTED. Your prepayment credits are depleted.")


def chunk(i: int, text: str) -> IndexedChunk:
    return IndexedChunk(
        id=f"c{i}", source_id="s", source_type="manual", title="Manual P-301", anchor="p1",
        label="Seal", language="en", machine_id="P-301", tags=[], text=text,
    )  # fmt: skip


CHUNKS = [
    chunk(0, "Error E-42 on pump P-301 means seal leakage and vibration."),
    chunk(1, "Clean the cooler fins of compressor AC-2."),
]


class DownEmbedder:
    name = "down"
    dim = 4

    def __init__(self) -> None:
        self.calls = 0

    def embed_documents(self, texts: list[str], titles: list[str] | None = None) -> np.ndarray:
        raise NO_CREDITS

    def embed_query(self, text: str) -> np.ndarray:
        self.calls += 1
        raise NO_CREDITS


def test_search_falls_back_to_lexical_when_query_embedding_fails() -> None:
    emb = DownEmbedder()
    r = HybridRetriever(CHUNKS, emb, np.ones((2, 4), dtype=np.float32))
    hits = r.search(SearchQuery("pump E-42 vibration", query_en="pump E-42 vibration fault"))
    assert hits and hits[0].chunk.id == "c0"
    assert emb.calls == 1  # gave up after the first failure, not once per variant


def test_no_query_embedding_while_no_chunk_is_embedded() -> None:
    emb = DownEmbedder()
    hits = HybridRetriever(CHUNKS, emb, None).search(SearchQuery("AC-2 cooler fins"))
    assert hits[0].chunk.id == "c1" and emb.calls == 0


class FakeModels:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc
        self.calls = 0

    def embed_content(self, **_: Any) -> Any:
        self.calls += 1
        raise self.exc


def test_permanent_error_is_not_retried_and_pauses_embeddings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("time.sleep", lambda s: pytest.fail("a permanent error was retried"))
    emb = GeminiEmbedder(api_key="test-not-a-key", model="gemini-embedding-2")
    models = FakeModels(NO_CREDITS)
    emb.client = type("C", (), {"models": models})()
    with pytest.raises(ApiError):
        emb.embed_query("E-42")
    with pytest.raises(EmbeddingUnavailable):
        emb.embed_query("something else")
    assert models.calls == 1


def test_which_errors_are_permanent() -> None:
    assert is_permanent(NO_CREDITS)
    assert is_permanent(ApiError(403, "PERMISSION_DENIED"))
    assert not is_permanent(ApiError(503, "UNAVAILABLE"))
    assert not is_permanent(ApiError(429, "RESOURCE_EXHAUSTED. Quota exceeded per minute"))
    assert is_permanent(RuntimeError("1011 None. Your prepayment credits are depleted."))
