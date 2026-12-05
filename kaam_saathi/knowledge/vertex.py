"""Vertex AI Search (Discovery Engine) behind the same retriever interface (K13).

Each knowledge passage is one document in a structured data store (see
`scripts/export_vertex.py` and `docs/VERTEX_SEARCH.md`). A search returns document ids that
map back to the same passages, so citations, the safety-first order and grounded-or-silent
work exactly as with the lexical and hybrid retrievers. The spoken query and its English
rewrite are both searched and fused (reciprocal rank). If Vertex AI Search fails or times
out, the call falls back to the local retriever and the failure is logged.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from typing import Any

from kaam_saathi.knowledge.retrieval import (
    RRF_K,
    Hit,
    IndexedChunk,
    Retriever,
    SearchQuery,
    code_weights,
    machine_weight,
)

log = logging.getLogger(__name__)

DOC_ID_RE = re.compile(r"[^A-Za-z0-9_-]")
TIMEOUT_S = 5.0


def doc_id(chunk_id: str) -> str:
    """Discovery Engine ids allow [A-Za-z0-9_-], at most 63 characters."""
    safe = DOC_ID_RE.sub("_", chunk_id.replace(":", "--"))
    if len(safe) > 63:
        import hashlib

        safe = safe[:50] + "_" + hashlib.sha1(chunk_id.encode()).hexdigest()[:12]
    return safe


def document(chunk: IndexedChunk) -> dict[str, Any]:
    """One JSONL line (`data_schema="document"`): structured data, no file content."""
    return {
        "id": doc_id(chunk.id),
        "structData": {
            "chunk_id": chunk.id,
            "source_id": chunk.source_id,
            "type": chunk.source_type,
            "title": chunk.title,
            "cite": chunk.label,
            "anchor": chunk.anchor,
            "language": chunk.language,
            "machine_id": chunk.machine_id or "",
            "safety": chunk.is_safety,
            "tags": chunk.tags,
            "text": chunk.text,
        },
    }


def serving_config(project: str, location: str, data_store: str, engine: str = "") -> str:
    base = f"projects/{project}/locations/{location}/collections/default_collection"
    if engine:
        return f"{base}/engines/{engine}/servingConfigs/default_config"
    return f"{base}/dataStores/{data_store}/servingConfigs/default_config"


SearchFn = Callable[[str, int], list[dict[str, Any]]]


class DiscoveryEngineSearch:
    """Calls the Discovery Engine SearchService; returns [{"id", "struct"}] per result.

    The client is created on the first search, so a missing library or credentials never
    stop the app from starting: the retriever falls back to the local index instead."""

    def __init__(self, project: str, location: str, data_store: str, engine: str = "") -> None:
        self.location = location
        self.serving_config = serving_config(project, location, data_store, engine)
        self.client: Any = None
        self.calls = 0

    def _client(self) -> Any:
        if self.client is None:
            from google.api_core.client_options import ClientOptions
            from google.cloud import discoveryengine_v1 as de

            opts = (
                ClientOptions(api_endpoint=f"{self.location}-discoveryengine.googleapis.com")
                if self.location != "global"
                else None
            )
            self.client = de.SearchServiceClient(client_options=opts)
        return self.client

    def __call__(self, query: str, page_size: int) -> list[dict[str, Any]]:
        from google.cloud import discoveryengine_v1 as de
        from google.protobuf.json_format import MessageToDict

        client = self._client()
        self.calls += 1
        request = de.SearchRequest(
            serving_config=self.serving_config,
            query=query,
            page_size=page_size,
            query_expansion_spec=de.SearchRequest.QueryExpansionSpec(
                condition=de.SearchRequest.QueryExpansionSpec.Condition.AUTO
            ),
            spell_correction_spec=de.SearchRequest.SpellCorrectionSpec(
                mode=de.SearchRequest.SpellCorrectionSpec.Mode.AUTO
            ),
        )
        response = client.search(request=request, timeout=TIMEOUT_S)
        out = []
        for result in response.results:  # first page only: page_size results
            doc = result.document
            out.append({"id": doc.id, "struct": MessageToDict(doc._pb.struct_data)})
        return out


class VertexSearchRetriever:
    name = "vertex"

    def __init__(
        self,
        search: SearchFn,
        chunks: Callable[[], list[IndexedChunk]],
        fallback: Callable[[], Retriever],
    ) -> None:
        self._search = search
        self._chunks = chunks
        self._fallback = fallback
        self.errors = 0
        self.last_error = ""
        self.last_ms = 0.0

    def _chunk(self, item: dict[str, Any], by_id: dict[str, IndexedChunk]) -> IndexedChunk:
        s = item.get("struct") or {}
        cid = str(s.get("chunk_id") or "")
        if cid in by_id:
            return by_id[cid]
        # Exported earlier than the local index: build the passage from the stored fields.
        return IndexedChunk(
            id=cid or str(item.get("id")),
            source_id=str(s.get("source_id") or ""),
            source_type=str(s.get("type") or "doc"),
            title=str(s.get("title") or ""),
            anchor=str(s.get("anchor") or ""),
            label=str(s.get("cite") or s.get("title") or item.get("id")),
            language=str(s.get("language") or "en"),
            machine_id=str(s.get("machine_id") or "") or None,
            tags=[str(t) for t in s.get("tags") or []],
            text=str(s.get("text") or ""),
        )

    def search(self, q: SearchQuery, limit: int = 20) -> list[Hit]:
        t0 = time.perf_counter()
        try:
            lists = [self._search(v, min(limit, 25)) for v in q.variants()]
        except Exception as exc:  # network, auth, quota: keep answering from the local index
            self.errors += 1
            self.last_error = f"{exc.__class__.__name__}: {exc}"[:300]
            log.warning("Vertex AI Search failed, using the local retriever: %s", self.last_error)
            return self._fallback().search(q, limit)
        finally:
            self.last_ms = round((time.perf_counter() - t0) * 1000, 1)
        chunks = self._chunks()
        by_id = {c.id: c for c in chunks}
        scores: dict[str, float] = {}
        picked: dict[str, IndexedChunk] = {}
        for results in lists:
            for rank, item in enumerate(results):
                c = self._chunk(item, by_id)
                if not c.text:
                    continue
                picked[c.id] = c
                scores[c.id] = scores.get(c.id, 0.0) + 1.0 / (RRF_K + rank + 1)
        if not picked:
            return []
        ordered = list(picked.values())
        weights = code_weights(ordered, q)
        hits = []
        for i, c in enumerate(ordered):
            w = float(weights[i]) * machine_weight(c, q.machine_id)  # as the local retrievers
            hits.append(Hit(c, scores[c.id] * w, {"vertex": scores[c.id], "bm25": 0.0}))
        hits.sort(key=lambda h: -h.score)
        return hits[:limit]
