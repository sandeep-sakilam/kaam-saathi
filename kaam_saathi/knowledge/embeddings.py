"""Text embeddings: Gemini (real) and a deterministic mock (tests, keyless mode).

Real: `gemini-embedding-2` (multilingual). It takes no `task_type`; the task is written
into the text (`task: search result | query: ...` for queries, `title: ... | text: ...`
for documents), per the current Gemini docs. Vectors are L2-normalised float32.
"""

from __future__ import annotations

import hashlib
import logging
import time
from typing import Protocol

import numpy as np

from kaam_saathi.gemini.client import VertexTarget, make_client
from kaam_saathi.knowledge.glossary import canonical_terms
from kaam_saathi.knowledge.text import normalise, tokenize

log = logging.getLogger(__name__)


class EmbeddingUnavailable(RuntimeError):
    """Embeddings are paused after a permanent error; callers fall back to lexical search."""


# HTTP codes that a retry cannot fix: bad request, key, billing (402: no credits), model.
PERMANENT_CODES = {400, 401, 402, 403, 404}


def is_permanent(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    if code in PERMANENT_CODES:
        return True
    text = str(exc).lower()
    return "credits are depleted" in text or ("billing" in text and "disabled" in text)


class Embedder(Protocol):
    name: str
    dim: int

    def embed_documents(self, texts: list[str], titles: list[str] | None = None) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


def _normalise_rows(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (mat / norms).astype(np.float32)


class MockEmbedder:
    """Deterministic hashed features: glossary concepts (cross-language), tokens, char trigrams.

    Not semantic in general, but it maps the plant glossary across Hindi, Telugu, Tamil and
    English, so cross-language tests behave like a multilingual model on core vocabulary.
    """

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim
        self.name = f"mock-hash-{dim}"

    def _bucket(self, feature: str) -> tuple[int, float]:
        h = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(h[:4], "little") % self.dim
        sign = 1.0 if h[4] & 1 else -1.0
        return idx, sign

    def _vector(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        for concept in canonical_terms(text):
            idx, sign = self._bucket("c:" + concept)
            vec[idx] += 3.0 * sign
        for tok in tokenize(text):
            idx, sign = self._bucket("t:" + tok)
            vec[idx] += 1.0 * sign
        norm = normalise(text)
        for i in range(0, max(len(norm) - 2, 0)):
            tri = norm[i : i + 3]
            if tri.strip():
                idx, sign = self._bucket("g:" + tri)
                vec[idx] += 0.15 * sign
        return vec

    def embed_documents(self, texts: list[str], titles: list[str] | None = None) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return _normalise_rows(np.stack([self._vector(t) for t in texts]))

    def embed_query(self, text: str) -> np.ndarray:
        return _normalise_rows(self._vector(text)[None, :])[0]


class GeminiEmbedder:
    """Gemini embeddings through `google-genai`, batched, with retries and backoff."""

    BATCH = 50
    COOLDOWN_S = 300

    def __init__(
        self, api_key: str, model: str, dim: int = 768, vertex: VertexTarget | None = None
    ) -> None:
        self.client = make_client(api_key, vertex)
        self.model = model
        self.dim = dim
        self.name = f"{model}@{dim}"
        self.uses_task_type = model.startswith(("gemini-embedding-001", "text-embedding"))
        self.calls = 0
        self._query_cache: dict[str, np.ndarray] = {}  # repeated queries cost no request
        # After a permanent error (no credits, bad key, unknown model) make no calls for a while,
        # so every search does not wait for a request that cannot succeed.
        self._down_until = 0.0
        self._down_reason = ""

    def _embed(self, texts: list[str], task_type: str | None) -> np.ndarray:
        from google.genai import types

        config = types.EmbedContentConfig(output_dimensionality=self.dim)
        if self.uses_task_type and task_type:
            config.task_type = task_type
        contents = [types.Content(parts=[types.Part.from_text(text=t)]) for t in texts]
        if time.monotonic() < self._down_until:
            raise EmbeddingUnavailable(self._down_reason)
        delay = 1.0
        for attempt in range(4):
            try:
                self.calls += 1
                resp = self.client.models.embed_content(
                    model=self.model,
                    contents=contents,
                    config=config,
                )
                vectors = [e.values or [] for e in resp.embeddings or []]
                return _normalise_rows(np.asarray(vectors, dtype=np.float32))
            except Exception as exc:  # retry transient errors, re-raise the last one
                if is_permanent(exc):
                    self._down_until = time.monotonic() + self.COOLDOWN_S
                    self._down_reason = str(exc)[:200]
                    log.warning("embedding unavailable for %ds: %s", self.COOLDOWN_S, exc)
                    raise
                if attempt == 3:
                    raise
                log.warning("embedding call failed (%s), retrying in %.1fs", exc, delay)
                time.sleep(delay)
                delay *= 2
        raise RuntimeError("unreachable")

    def embed_documents(self, texts: list[str], titles: list[str] | None = None) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        titles = titles or ["none"] * len(texts)
        prepared = (
            texts
            if self.uses_task_type
            else [f"title: {ti or 'none'} | text: {t}" for ti, t in zip(titles, texts, strict=True)]
        )
        out = [
            self._embed(prepared[i : i + self.BATCH], "RETRIEVAL_DOCUMENT")
            for i in range(0, len(prepared), self.BATCH)
        ]
        return np.concatenate(out, axis=0)

    def _prep_query(self, text: str) -> str:
        return text if self.uses_task_type else f"task: search result | query: {text}"

    def embed_query(self, text: str) -> np.ndarray:
        hit = self._query_cache.get(text)
        if hit is not None:
            return hit
        vec = self._embed([self._prep_query(text)], "RETRIEVAL_QUERY")[0]
        if len(self._query_cache) >= 1024:
            self._query_cache.pop(next(iter(self._query_cache)))
        self._query_cache[text] = vec
        return vec

    def prime_queries(self, texts: list[str]) -> int:
        """Embed many queries in batched requests (evaluation); returns requests made."""
        todo = list(dict.fromkeys(t for t in texts if t and t not in self._query_cache))
        before = self.calls
        for i in range(0, len(todo), self.BATCH):
            batch = todo[i : i + self.BATCH]
            vecs = self._embed([self._prep_query(t) for t in batch], "RETRIEVAL_QUERY")
            self._query_cache.update(zip(batch, vecs, strict=True))
        return self.calls - before


def to_bytes(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_bytes(data: bytes) -> np.ndarray:
    return np.frombuffer(data, dtype=np.float32)
