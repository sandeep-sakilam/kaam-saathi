"""Run the evaluation and write `eval/results/<mode>.json` and `eval/results/REPORT.md`.

make eval        # mock adapters, no network, runs in CI
make eval-live   # real Gemini (key from GEMINI_API_KEY); prints the planned request count,
                 # stops at --max-requests and on quota or billing errors, logs to CALL_LOG.md
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
import zlib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from fastapi.testclient import TestClient

from kaam_saathi.buildinfo import git_sha
from kaam_saathi.db import Database
from kaam_saathi.demo.seed import seed_if_empty
from kaam_saathi.evaluation import noise as nz
from kaam_saathi.evaluation import retrieval as rv
from kaam_saathi.evaluation import scenarios as sc
from kaam_saathi.evaluation.report import write_report
from kaam_saathi.gemini.text import GeminiText, MockText, TextModel
from kaam_saathi.knowledge.embeddings import Embedder, GeminiEmbedder, MockEmbedder
from kaam_saathi.knowledge.service import KnowledgeService
from kaam_saathi.main import create_app
from kaam_saathi.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "eval" / "results"
CALL_LOG = ROOT / "eval" / "CALL_LOG.md"
T = TypeVar("T")


class Budget:
    """Counts real Gemini requests and stops live work at the cap or on quota/billing errors."""

    def __init__(self, cap: int) -> None:
        self.cap = cap
        self.used: dict[str, int] = {}
        self.stopped: str | None = None

    @property
    def total(self) -> int:
        return sum(self.used.values())

    def take(self, purpose: str, n: int = 1) -> bool:
        if self.stopped:
            return False
        if self.total + n > self.cap:
            self.stopped = f"request cap {self.cap} reached"
            return False
        self.used[purpose] = self.used.get(purpose, 0) + n
        return True

    def check_error(self, exc: Exception) -> None:
        text = str(exc).lower()
        if any(k in text for k in ("429", "resource_exhausted", "quota", "billing", "403")):
            self.stopped = f"stopped on {type(exc).__name__}: {str(exc)[:160]}"


def _knowledge(
    db: Database, embedder: Embedder | None, retriever: str, thr: float
) -> KnowledgeService:
    ks = KnowledgeService(db, embedder=embedder, retriever=retriever, dense_threshold=thr)
    ks.ensure_indexed()
    if embedder is not None:
        ks.embed_missing()
    ks.reload()
    return ks


def _fresh_db() -> Database:
    db = Database("sqlite://")
    db.create_all()
    seed_if_empty(db)
    return db


def _copy(template: Database) -> Database:
    """A new in-memory database with the template's rows (seed, chunks, embeddings)."""
    db = Database("sqlite://")
    src = template.engine.raw_connection()
    dst = db.engine.raw_connection()
    try:
        src.driver_connection.backup(dst.driver_connection)  # type: ignore[union-attr]
    finally:
        src.close()
        dst.close()
    return db


# ------------------------------------------------------------------ retrieval
def run_vertex(
    settings: Settings,
    rewrites: dict[str, str],
    positives: list[rv.Query],
    log: Callable[[str], None],
) -> rv.RetrieverRun:
    """Vertex AI Search over the exported passages (K13), when a data store is configured.
    Its calls are Discovery Engine searches, not Gemini requests."""
    label = "Vertex AI Search"
    if not settings.vertex_configured:
        return rv.RetrieverRun(
            "vertex", label, "not run: no Vertex AI Search data store configured"
        )
    from kaam_saathi.services import vertex_retriever

    ks = _knowledge(_fresh_db(), None, "vertex", settings.dense_threshold)
    ks.vertex = retriever = vertex_retriever(settings, ks)
    try:
        rows = rv.evaluate(ks, positives, "vertex", rewrites or None)
    except Exception as exc:
        return rv.RetrieverRun("vertex", label, f"not run: {exc}"[:200])
    if retriever.errors:
        log(f"Vertex AI Search failed {retriever.errors} times: {retriever.last_error}")
        return rv.RetrieverRun("vertex", label, f"not run: {retriever.last_error}"[:200])
    store = settings.vertex_search_data_store
    return rv.summarise("vertex", f"{label} (data store {store})", rows)


def run_retrieval(
    settings: Settings, live: bool, budget: Budget, log: Callable[[str], None]
) -> dict[str, Any]:
    queries = rv.load_queries()
    positives = [q for q in queries if not q.negative]
    negatives = [q for q in queries if q.negative]
    db = _fresh_db()
    text: TextModel = MockText()
    embedder: Embedder = MockEmbedder()
    thr = 1.1
    label_dense = "mock hash embeddings (not semantic)"
    if live:
        text = GeminiText(
            settings.gemini_api_key, settings.gemini_text_model, settings.gemini_vertex
        )
        embedder = GeminiEmbedder(
            settings.gemini_api_key,
            settings.gemini_embedding_model,
            settings.embedding_dim,
            settings.gemini_vertex,
        )
        thr = settings.dense_threshold
        label_dense = f"Gemini embeddings ({settings.gemini_embedding_model})"
    lexical_ks = _knowledge(db, None, "lexical", thr)
    runs: list[rv.RetrieverRun] = []
    rows = rv.evaluate(lexical_ks, positives, "lexical")
    runs.append(rv.summarise("lexical", "BM25 + plant glossary (as spoken)", rows))

    rewrites: dict[str, str] = {}
    rewrite_label = "glossary rewrite (keyless)"
    if live:
        if budget.take("eval: query_en rewrite (batched)", 1):
            try:
                rewrites = rv.rewrite_all(text, positives)
                rewrite_label = f"Gemini rewrite ({settings.gemini_text_model})"
            except Exception as exc:
                budget.check_error(exc)
                log(f"rewrite failed: {exc}")
    else:
        rewrites = rv.rewrite_all(text, positives)
    if rewrites:
        rows = rv.evaluate(lexical_ks, positives, "lexical", rewrites)
        runs.append(rv.summarise("lexical+rewrite", f"BM25 + {rewrite_label}", rows))

    hybrid_status = "run"
    if live:
        n_chunks = len(lexical_ks.chunks)
        texts = [q.text for q in positives] + [t for t in rewrites.values() if t]
        need = -(-n_chunks // GeminiEmbedder.BATCH) + -(-len(set(texts)) // GeminiEmbedder.BATCH)
        if budget.take("eval: embeddings (batched documents and queries)", need):
            try:
                assert isinstance(embedder, GeminiEmbedder)
                embedder.prime_queries(texts)
                hybrid_ks = _knowledge(_fresh_db(), embedder, "hybrid", thr)
                rows = rv.evaluate(hybrid_ks, positives, "hybrid", rewrites or None)
                runs.append(rv.summarise("hybrid", f"BM25 + {label_dense}, RRF", rows))
            except Exception as exc:
                budget.check_error(exc)
                hybrid_status = f"not run: {exc}"[:200]
        else:
            hybrid_status = f"not run: {budget.stopped}"
    else:
        hybrid_ks = _knowledge(_fresh_db(), embedder, "hybrid", thr)
        rows = rv.evaluate(hybrid_ks, positives, "hybrid", rewrites)
        runs.append(rv.summarise("hybrid", f"BM25 + {label_dense}, RRF", rows))
    if hybrid_status != "run":
        runs.append(rv.RetrieverRun("hybrid", "hybrid", hybrid_status))
    runs.append(run_vertex(settings, rewrites, positives, log))

    silent = [lexical_ks.search(q.text).found is False for q in negatives]
    found_pos = [lexical_ks.search(q.text).found for q in positives]
    damage = []
    for rate in (0.0, 0.1, 0.2, 0.3):

        def damaged(q: rv.Query, r: float = rate) -> str:
            return rv.drop_words(q.text, r, seed=zlib.crc32(q.id.encode()))

        rows = rv.evaluate(lexical_ks, positives, "lexical", transform=damaged)
        s = rv.Summary.of(rows)
        damage.append({"drop_rate": rate, "hit1": s.hit1, "hit3": s.hit3, "mrr": s.mrr})
    by_lang: dict[str, int] = {}
    for q in queries:
        by_lang[q.lang] = by_lang.get(q.lang, 0) + 1
    return {
        "set": {
            "queries": len(queries),
            "positives": len(positives),
            "negatives": len(negatives),
            "cross_only": sum(q.cross_only for q in positives),
            "by_group": {g: sum(1 for q in positives if q.group == g) for g in rv.GROUP_NAMES},
            "by_lang": by_lang,
            "native_script": sum(1 for q in queries if not q.text.isascii()),
            "review": "needs native-speaker review",
        },
        "runs": [r.to_json() for r in runs],
        "grounded": {
            "negatives_silent": sum(silent),
            "negatives": len(negatives),
            "positives_found": sum(found_pos),
            "positives": len(positives),
        },
        "text_damage": damage,
    }


# ------------------------------------------------------------------ noise
def run_noise(
    settings: Settings, live: bool, budget: Budget, per_group: int, log: Callable[[str], None]
) -> dict[str, Any]:
    noise = nz.load_noise()
    out: dict[str, Any] = {
        "track": {
            "file": "eval/audio/factory_noise.wav",
            "seconds": round(len(noise) / nz.SR, 1),
            "parts": "50 Hz hum and harmonics, compressor hiss, impacts, rumble",
        },
        "snrs_db": list(nz.SNRS_DB),
    }
    if not live:
        out["status"] = (
            "not run (mock only): needs a Gemini key for text-to-speech and Live transcription. "
            "Run `make eval-live`."
        )
        return out
    from kaam_saathi.gemini.client import make_client

    client = make_client(settings.gemini_api_key, settings.gemini_vertex)
    queries = [q for q in rv.load_queries() if not q.negative and not q.cross_only]
    picked: list[rv.Query] = []
    for g in ("hi", "te", "ta"):
        picked += [q for q in queries if q.group == g][:per_group]
    ks = _knowledge(_fresh_db(), None, "lexical", 1.1)
    rows: list[dict[str, Any]] = []
    for q in picked:
        rec = ROOT / "eval" / "audio" / f"{q.id}.wav"
        try:
            if rec.exists():
                audio, sr = nz.read_wav(rec)
                speech, source = nz.resample(audio, sr), "recording"
            elif budget.take("eval: text-to-speech", 1):
                speech, source = nz.gemini_tts(client, settings.gemini_tts_model, q.text), "tts"
            else:
                break
        except Exception as exc:
            budget.check_error(exc)
            log(f"{q.id}: speech failed: {exc}")
            if budget.stopped:
                break
            continue
        for snr in (None, *nz.SNRS_DB):
            if not budget.take("eval: Live transcription (noise)", 1):
                break
            mixed = speech if snr is None else nz.mix_at_snr(speech, noise, snr)
            try:
                hyp = asyncio.run(nz.live_transcribe(client, settings.gemini_live_model, mixed))
            except Exception as exc:
                budget.check_error(exc)
                log(f"{q.id} @ {snr} dB: transcription failed: {exc}")
                if budget.stopped:
                    break
                continue

            def heard(_q: rv.Query, h: str = hyp) -> str:
                return h or ""

            res = rv.evaluate(ks, [q], "lexical", transform=heard)[0]
            label = snr if snr is not None else "clean"
            row = {
                "id": q.id,
                "group": q.group,
                "snr_db": label,
                "speech": source,
                "transcript": hyp,
                "wer": round(nz.wer(q.text, hyp), 3),
                "hit3": bool(res.rank and res.rank <= 3),
            }
            rows.append(row)
            log(f"{q.id} {label} dB: WER {row['wer']:.2f}, hit@3 {row['hit3']}")
        if budget.stopped:
            break
    table: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = f"{r['group']}|{r['snr_db']}"
        t = table.setdefault(
            key, {"group": r["group"], "snr_db": r["snr_db"], "n": 0, "wer": [], "hit3": 0}
        )
        t["n"] += 1
        t["wer"].append(r["wer"])
        t["hit3"] += r["hit3"]
    out["status"] = "run" if rows else f"not run: {budget.stopped or 'no audio'}"
    out["table"] = [
        {**t, "wer": round(statistics.fmean(t["wer"]), 3), "hit3": round(t["hit3"] / t["n"], 3)}
        for t in table.values()
    ]
    out["rows"] = rows
    return out


# ------------------------------------------------------------------ scenarios
def run_scenarios(
    settings: Settings, live: bool, budget: Budget, log: Callable[[str], None]
) -> dict[str, Any]:
    results: list[sc.ScenarioResult] = []
    mode = "live" if live else "scripted"
    template = _fresh_db()
    if live:  # embed the documents once; every scenario starts from a copy
        n = -(-238 // GeminiEmbedder.BATCH)
        if not budget.take("eval: embeddings for scenario index (batched)", n):
            return {"mode": mode, "status": f"not run: {budget.stopped}", "results": []}
        emb = GeminiEmbedder(
            settings.gemini_api_key,
            settings.gemini_embedding_model,
            settings.embedding_dim,
            settings.gemini_vertex,
        )
        _knowledge(template, emb, settings.retriever_name, settings.dense_threshold)
    for scen in sc.SCENARIOS:
        turns = sum(1 for s in scen.steps if s.say)
        # each live turn: the Live model, plus query embeddings for a knowledge search
        if live and not budget.take("eval: Live scenarios (turns and query embeddings)", turns * 3):
            log(f"{scen.id}: skipped ({budget.stopped})")
            continue
        db = _copy(template)
        app = create_app(
            settings.model_copy(update={"database_url": "sqlite://", "scripted_word_delay": 0.0}),
            db=db,
        )
        try:
            with TestClient(app) as client:
                r = sc.run_scenario(client, scen, mode=mode)
        except Exception as exc:
            budget.check_error(exc)
            log(f"{scen.id}: error {exc}")
            continue
        results.append(r)
        log(f"{r.id} {'PASS' if r.completed else 'FAIL'} {r.title} {'; '.join(r.failures)}")
    out = sc.summarise(results)
    out["mode"] = mode
    return out


# ------------------------------------------------------------------ time to fix
BASELINE_STEPS = [
    ("Find the right manual (shelf, cabinet or shared drive)", 10),
    ("Search the manual for the error code and procedure", 8),
    ("Call a senior technician and wait for help (average, including callbacks)", 20),
    ("Look up past tickets for the same fault in the CMMS", 7),
    ("Check spares: walk to the store or call the storekeeper", 10),
    ("Open a work order in the CMMS on the office PC", 6),
]
BASELINE_TO_FIX = 10 + 8 + 20  # manual + search + senior call -> a trusted fix
BASELINE_TO_WO = sum(m for _, m in BASELINE_STEPS)


def time_to_fix(scen: dict[str, Any]) -> dict[str, Any]:
    rows = [r for r in scen.get("results", [])]
    fix = [r["time_to_cited_fix_s"] for r in rows if r.get("time_to_cited_fix_s") is not None]
    wo = [r["time_to_work_order_s"] for r in rows if r.get("time_to_work_order_s") is not None]
    fix_min = round(statistics.median(fix) / 60, 1) if fix else None
    wo_min = round(statistics.median(wo) / 60, 1) if wo else None
    return {
        "speech_model": {
            "technician_words_per_s": sc.USER_WORDS_PER_S,
            "agent_words_per_s": sc.AGENT_WORDS_PER_S,
        },
        "kaam_saathi": {
            "to_cited_fix_min": fix_min,
            "to_work_order_min": wo_min,
            "scenarios_fix": len(fix),
            "scenarios_wo": len(wo),
        },
        "baseline": {
            "steps": BASELINE_STEPS,
            "to_fix_min": BASELINE_TO_FIX,
            "to_work_order_min": BASELINE_TO_WO,
        },
        "saving_to_fix_min": round(BASELINE_TO_FIX - fix_min, 1) if fix_min else None,
        "saving_to_work_order_min": round(BASELINE_TO_WO - wo_min, 1) if wo_min else None,
    }


# ------------------------------------------------------------------ main
def _call_log(budget: Budget) -> None:
    if not budget.total:
        return
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    lines = [f"| {today} | {purpose} | {n} |" for purpose, n in budget.used.items()]
    if not CALL_LOG.exists():
        CALL_LOG.write_text(
            "# Real Gemini call log\n\n| Date | Purpose | Requests |\n| --- | --- | --- |\n"
        )
    with CALL_LOG.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--live", action="store_true", help="use real Gemini (GEMINI_API_KEY)")
    p.add_argument("--max-requests", type=int, default=200)
    p.add_argument("--noise-per-language", type=int, default=4)
    p.add_argument("--skip", nargs="*", default=[], choices=["retrieval", "noise", "scenarios"])
    p.add_argument("--yes", action="store_true", help="do not ask before live calls")
    args = p.parse_args(argv)
    settings = Settings(app_env="test", log_format="text")
    if not args.live:
        settings = settings.model_copy(update={"gemini_api_key": "", "gemini_vertex_project": ""})
    elif not settings.gemini_key_set:
        print("make eval-live needs GEMINI_API_KEY (environment or .env).")
        return 2
    budget = Budget(args.max_requests if args.live else 0)

    def log(msg: str) -> None:
        print(msg, flush=True)

    if args.live:
        turns = sum(1 for scen in sc.SCENARIOS for st in scen.steps if st.say)
        planned = (
            1  # batched English rewrite
            + 5
            + 4  # document and query embeddings, batched
            + args.noise_per_language * 3 * (1 + 1 + len(nz.SNRS_DB))  # TTS + clean + 4 SNRs
            + 5
            + turns * 3  # scenario index; each turn: Live + query embeddings (upper bound)
        )
        print(f"Live evaluation: about {planned} Gemini requests (cap {args.max_requests}).")
        if not args.yes and input("Continue? [y/N] ").strip().lower() != "y":
            return 1
    started = time.time()
    mode = "live" if args.live else "mock"
    out: dict[str, Any] = {
        "mode": mode,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "sha": git_sha(),
        "models": (
            {
                "live": settings.gemini_live_model,
                "text": settings.gemini_text_model,
                "embeddings": settings.gemini_embedding_model,
                "tts": settings.gemini_tts_model,
            }
            if args.live
            else {"live": "mock (scripted brain)", "text": "mock", "embeddings": "mock hash"}
        ),
    }
    if "retrieval" not in args.skip:
        log("retrieval …")
        out["retrieval"] = run_retrieval(settings, args.live, budget, log)
    if "noise" not in args.skip:
        log("factory noise …")
        out["noise"] = run_noise(settings, args.live, budget, args.noise_per_language, log)
    if "scenarios" not in args.skip:
        log("scenarios …")
        out["scenarios"] = run_scenarios(settings, args.live, budget, log)
        out["time_to_fix"] = time_to_fix(out["scenarios"])
    out["requests"] = {"total": budget.total, "by_purpose": budget.used, "stopped": budget.stopped}
    out["seconds"] = round(time.time() - started, 1)
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{mode}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    _call_log(budget)
    report = write_report(RESULTS)
    log(f"wrote {RESULTS / (mode + '.json')} and {report}")
    if budget.stopped:
        log(f"live work stopped: {budget.stopped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
