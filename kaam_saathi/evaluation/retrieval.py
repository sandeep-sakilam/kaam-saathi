"""Cross-language retrieval accuracy: hit@1, hit@3 and MRR per language and retriever.

Ranking unit is the source (a manual, ticket, wiki page or chat): the hits of a retriever are
de-duplicated by source, after the same ticket cross-reference boost the agent uses. A query
counts as a hit@k when any of its labelled sources is in the first k. "Answer set" checks the
passages actually handed to the agent (`search_knowledge`, k=6, safety passage first).
"""

from __future__ import annotations

import asyncio
import json
import statistics
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from kaam_saathi.gemini.text import MockText, TextModel
from kaam_saathi.knowledge.retrieval import SearchQuery
from kaam_saathi.knowledge.service import KnowledgeService

ROOT = Path(__file__).resolve().parents[2]
QUERIES = ROOT / "eval" / "queries.jsonl"
GROUP_NAMES = {
    "hi": "Hindi / Hinglish",
    "te": "Telugu / Tenglish",
    "ta": "Tamil / Tanglish",
    "en": "English",
}


@dataclass
class Query:
    id: str
    group: str
    lang: str
    text: str
    machine: str | None
    code: str | None
    relevant: list[str]
    cross_only: bool = False
    negative: bool = False  # no source answers it: the agent must say so
    review: str = ""


def load_queries(path: Path = QUERIES) -> list[Query]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(Query(**json.loads(line)))
    return out


@dataclass
class QueryResult:
    id: str
    group: str
    lang: str
    cross_only: bool
    rank: int | None  # 1-based rank of the first relevant source, None if not in the top 10
    top: list[str]
    in_answer_set: bool
    found: bool
    machine_ok: bool

    @property
    def rr(self) -> float:
        return 1.0 / self.rank if self.rank else 0.0


@dataclass
class Summary:
    n: int
    hit1: float
    hit3: float
    mrr: float
    answer_set: float
    machine: float

    @classmethod
    def of(cls, rows: list[QueryResult]) -> Summary:
        n = len(rows)
        if not n:
            return cls(0, 0.0, 0.0, 0.0, 0.0, 0.0)
        return cls(
            n=n,
            hit1=round(sum(1 for r in rows if r.rank == 1) / n, 3),
            hit3=round(sum(1 for r in rows if r.rank and r.rank <= 3) / n, 3),
            mrr=round(statistics.fmean(r.rr for r in rows), 3),
            answer_set=round(sum(r.in_answer_set for r in rows) / n, 3),
            machine=round(sum(r.machine_ok for r in rows) / n, 3),
        )


@dataclass
class RetrieverRun:
    name: str
    label: str
    status: str  # "run" or "not run: <reason>"
    overall: Summary | None = None
    by_group: dict[str, Summary] = field(default_factory=dict)
    cross_only: Summary | None = None
    rows: list[QueryResult] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "status": self.status,
            "overall": asdict(self.overall) if self.overall else None,
            "by_group": {k: asdict(v) for k, v in self.by_group.items()},
            "cross_only": asdict(self.cross_only) if self.cross_only else None,
            "failures": [asdict(r) for r in self.rows if not (r.rank and r.rank <= 3)],
        }


def rewrite_all(text_model: TextModel, queries: list[Query]) -> dict[str, str]:
    """English rewrites (`query_en`), as the live model passes them to search_knowledge.

    Mock: glossary terms and codes. Gemini: one batched JSON call for all queries."""
    if isinstance(text_model, MockText) or getattr(text_model, "is_mock", False):

        async def one(q: Query) -> str:
            return await text_model.rewrite_query_en(q.text)

        async def run_all() -> list[str]:
            return [await one(q) for q in queries]

        return dict(zip([q.id for q in queries], asyncio.run(run_all()), strict=True))
    prompt = (
        "Rewrite each maintenance technician query into a short English search query for "
        "plant manuals, tickets and chats. Keep machine ids and error codes exactly. "
        "Queries may be Hindi, Telugu or Tamil in native or Roman script, mixed with English.\n"
        + "\n".join(f"{q.id}: {q.text}" for q in queries)
    )
    schema = {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"id": {"type": "string"}, "query_en": {"type": "string"}},
                    "required": ["id", "query_en"],
                },
            }
        },
        "required": ["items"],
    }
    data = asyncio.run(text_model.generate_json(prompt, schema))
    out = {str(i.get("id")): str(i.get("query_en", "")) for i in data.get("items", [])}
    return {q.id: out.get(q.id, "") for q in queries}


def rank_sources(ks: KnowledgeService, q: SearchQuery, retriever: str) -> list[str]:
    hits = ks._boost_referenced_tickets(ks.retriever(retriever).search(q, limit=40))
    seen: list[str] = []
    for h in hits:
        if h.chunk.source_id not in seen:
            seen.append(h.chunk.source_id)
    return seen


def evaluate(
    ks: KnowledgeService,
    queries: list[Query],
    retriever: str,
    rewrites: dict[str, str] | None = None,
    transform: Callable[[Query], str] | None = None,
) -> list[QueryResult]:
    rows = []
    for qq in queries:
        text = transform(qq) if transform else qq.text
        query_en = (rewrites or {}).get(qq.id) or None
        machine = ks.infer_machine(text, query_en)
        sq = SearchQuery(query=text, query_en=query_en, machine_id=machine, k=6)
        ranked = rank_sources(ks, sq, retriever)[:10]
        rank = next((i + 1 for i, s in enumerate(ranked) if s in qq.relevant), None)
        res = ks.search(text, query_en=query_en, retriever=retriever, k=6)
        rows.append(
            QueryResult(
                id=qq.id,
                group=qq.group,
                lang=qq.lang,
                cross_only=qq.cross_only,
                rank=rank,
                top=ranked[:3],
                in_answer_set=any(p.source_id in qq.relevant for p in res.passages),
                found=res.found,
                machine_ok=(qq.machine is None or res.machine_id == qq.machine),
            )
        )
    return rows


def summarise(name: str, label: str, rows: list[QueryResult]) -> RetrieverRun:
    groups = sorted({r.group for r in rows}, key=list(GROUP_NAMES).index)
    return RetrieverRun(
        name=name,
        label=label,
        status="run",
        overall=Summary.of(rows),
        by_group={g: Summary.of([r for r in rows if r.group == g]) for g in groups},
        cross_only=Summary.of([r for r in rows if r.cross_only]),
        rows=rows,
    )


def drop_words(text: str, rate: float, seed: int) -> str:
    """Simulated transcription damage: drop a share of words (codes included), deterministic."""
    rng = np.random.default_rng(seed)
    words = text.split()
    kept = [w for w in words if rng.random() >= rate]
    return " ".join(kept or words[:1])
