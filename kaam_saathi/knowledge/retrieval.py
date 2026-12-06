"""Retrievers behind one interface: lexical (BM25), hybrid (BM25 + embeddings, RRF), Vertex."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from kaam_saathi.knowledge.bm25 import BM25
from kaam_saathi.knowledge.embeddings import Embedder
from kaam_saathi.knowledge.glossary import expand
from kaam_saathi.knowledge.text import STOPWORDS, code_key, find_codes, tokenize

log = logging.getLogger(__name__)

RRF_K = 60


@dataclass
class IndexedChunk:
    id: str
    source_id: str
    source_type: str
    title: str
    anchor: str
    label: str
    language: str
    machine_id: str | None
    tags: list[str]
    text: str
    ordinal: int = 0

    @property
    def is_safety(self) -> bool:
        return "safety" in self.tags


@dataclass
class SearchQuery:
    query: str
    query_en: str | None = None
    machine_id: str | None = None
    k: int = 6

    def variants(self) -> list[str]:
        out = [self.query]
        if self.query_en and self.query_en.strip() and self.query_en.strip() != self.query.strip():
            out.append(self.query_en)
        return out


@dataclass
class Hit:
    chunk: IndexedChunk
    score: float
    signals: dict[str, float] = field(default_factory=dict)


class Retriever(Protocol):
    name: str

    def search(self, q: SearchQuery, limit: int = 20) -> list[Hit]: ...


def content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(expand(text)) if t not in STOPWORDS]


def doc_tokens(chunk: IndexedChunk) -> list[str]:
    return content_tokens(f"{chunk.title}\n{chunk.label}\n{chunk.text}")


def query_tokens(text: str) -> list[str]:
    return content_tokens(text)


def code_weights(chunks: list[IndexedChunk], q: SearchQuery) -> np.ndarray:
    """Boost passages that contain an error code or machine id spoken in the query."""
    keys = {code_key(c) for v in q.variants() for c in find_codes(v)}
    out = np.ones(len(chunks), dtype=np.float32)
    if not keys:
        return out
    for i, c in enumerate(chunks):
        found = {code_key(x) for x in find_codes(c.text)}
        hits = len(keys & found)
        if hits:
            out[i] = 1.0 + 0.35 * hits
    return out


def machine_weight(chunk: IndexedChunk, machine_id: str | None) -> float:
    """Soft machine filter: other machines' passages are down-weighted, not removed."""
    if not machine_id or chunk.machine_id is None:
        return 1.0
    return 1.25 if chunk.machine_id == machine_id else 0.45


def rrf(rankings: list[list[int]], n: int) -> np.ndarray:
    fused = np.zeros(n, dtype=np.float32)
    for ranking in rankings:
        for rank, idx in enumerate(ranking):
            fused[idx] += 1.0 / (RRF_K + rank + 1)
    return fused


class LexicalRetriever:
    """BM25 over the query as spoken and its English rewrite (max of both)."""

    name = "lexical"

    def __init__(self, chunks: list[IndexedChunk]) -> None:
        self.chunks = chunks
        self.bm25 = BM25([doc_tokens(c) for c in chunks])

    def bm25_scores(self, q: SearchQuery) -> list[np.ndarray]:
        return [self.bm25.scores(query_tokens(v)) for v in q.variants()]

    def search(self, q: SearchQuery, limit: int = 20) -> list[Hit]:
        if not self.chunks:
            return []
        per_variant = self.bm25_scores(q)
        best = np.max(np.stack(per_variant), axis=0)
        weights = np.array([machine_weight(c, q.machine_id) for c in self.chunks])
        weights = weights * code_weights(self.chunks, q)
        scores = best * weights
        order = np.argsort(-scores)[:limit]
        return [
            Hit(self.chunks[i], float(scores[i]), {"bm25": float(best[i])})
            for i in order
            if scores[i] > 0
        ]


class HybridRetriever:
    """Reciprocal-rank fusion of BM25 and dense retrieval, each on query and English rewrite."""

    name = "hybrid"

    def __init__(
        self, chunks: list[IndexedChunk], embedder: Embedder, matrix: np.ndarray | None
    ) -> None:
        self.lexical = LexicalRetriever(chunks)
        self.chunks = chunks
        self.embedder = embedder
        # Rows for chunks without an embedding yet are zero (never retrieved densely).
        self.matrix = matrix if matrix is not None else np.zeros((len(chunks), embedder.dim))

    def search(self, q: SearchQuery, limit: int = 20) -> list[Hit]:
        n = len(self.chunks)
        if not n:
            return []
        weights = np.array([machine_weight(c, q.machine_id) for c in self.chunks])
        weights = weights * code_weights(self.chunks, q)
        rankings: list[list[int]] = []
        bm25_best = np.zeros(n, dtype=np.float32)
        for scores in self.lexical.bm25_scores(q):
            bm25_best = np.maximum(bm25_best, scores)
            s = scores * weights
            rankings.append([int(i) for i in np.argsort(-s)[:50] if s[i] > 0])
        dense_best = np.zeros(n, dtype=np.float32)
        # No chunk embedded yet (or embeddings down): lexical only, with no request made.
        variants = q.variants() if self.matrix.any() else []
        for variant in variants:
            try:
                qv = self.embedder.embed_query(variant)
            except Exception as exc:  # never fail a search because embeddings are down
                log.warning("query embedding failed, lexical results only: %s", exc)
                break
            sims = self.matrix @ qv
            dense_best = np.maximum(dense_best, sims)
            s = sims * weights
            rankings.append([int(i) for i in np.argsort(-s)[:50] if s[i] > 0])
        fused = rrf(rankings, n)
        order = np.argsort(-fused)[:limit]
        return [
            Hit(
                self.chunks[i],
                float(fused[i]),
                {"bm25": float(bm25_best[i]), "dense": float(dense_best[i])},
            )
            for i in order
            if fused[i] > 0
        ]
