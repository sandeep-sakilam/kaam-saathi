"""K17: evaluation building blocks (noise mixing, WER, query set, report) and a mock run."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from kaam_saathi.evaluation import noise as nz
from kaam_saathi.evaluation import report
from kaam_saathi.evaluation import retrieval as rv
from kaam_saathi.evaluation.run import Budget
from kaam_saathi.evaluation.scenarios import SCENARIOS


def test_query_set_meets_the_spec() -> None:
    qs = rv.load_queries()
    pos = [q for q in qs if not q.negative]
    for g in ("hi", "te", "ta"):
        assert sum(q.group == g for q in pos) >= 20
    assert len(pos) >= 60 and sum(q.cross_only for q in pos) >= 6
    assert all(q.relevant for q in pos) and all(not q.relevant for q in qs if q.negative)
    assert all(q.review == "needs native-speaker review" for q in qs)
    assert any(not q.text.isascii() for q in qs if q.group == "te")


@pytest.mark.parametrize("snr", [20, 10, 5, 0])
def test_mix_at_snr_hits_the_target(snr: int) -> None:
    t = np.arange(16000 * 2) / 16000
    speech = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    mixed = nz.mix_at_snr(speech, nz.factory_noise(seconds=1.0), snr)
    assert nz.measured_snr(speech, mixed) == pytest.approx(snr, abs=0.05)


def test_noise_track_is_committed_and_matches_the_generator() -> None:
    audio, sr = nz.read_wav(nz.NOISE_WAV)
    assert sr == 16000 and len(audio) == 12 * 16000
    assert np.allclose(audio, nz.factory_noise(), atol=1 / 16000)


def test_wer() -> None:
    assert nz.wer("P-301 E-42 de raha hai", "p301 e42 de raha hai") == 0.0
    assert nz.wer("a b c d", "a x c") == pytest.approx(0.5)
    assert nz.wer("", "") == 0.0


def test_budget_stops_at_cap_and_on_quota() -> None:
    b = Budget(5)
    assert b.take("x", 3) and not b.take("y", 3) and b.stopped
    b2 = Budget(100)
    b2.check_error(RuntimeError("429 RESOURCE_EXHAUSTED"))
    assert b2.stopped and not b2.take("x")


def test_scenarios_cover_the_required_flows() -> None:
    assert len(SCENARIOS) == 15
    tools = {t for s in SCENARIOS for t in s.tools}
    assert {"check_spares", "propose_action", "confirm_action", "undo_action"} <= tools
    assert any(st.decide == "approve" for s in SCENARIOS for st in s.steps)
    assert any("nahi" in (st.say or "") for s in SCENARIOS for st in s.steps)  # correction


def test_report_says_mock_only_without_live(tmp_path: Path) -> None:
    mock = {"mode": "mock", "date": "2026-12-05", "sha": "abc", "models": {"live": "mock"},
            "requests": {"total": 0}}  # fmt: skip
    text = report.render(mock, None)
    assert "Mock only" in text and "make eval-live" in text
    live = {**mock, "mode": "live", "requests": {"total": 120, "stopped": None}}
    assert "Mock only" not in report.render(mock, live)


def test_mock_evaluation_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from kaam_saathi.evaluation import run

    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(run, "CALL_LOG", tmp_path / "CALL_LOG.md")
    assert run.main(["--skip", "scenarios"]) == 0
    data = json.loads((tmp_path / "mock.json").read_text())
    lexical = data["retrieval"]["runs"][0]
    assert lexical["status"] == "run" and lexical["overall"]["hit3"] >= 0.9
    assert (
        data["retrieval"]["grounded"]["negatives_silent"]
        == data["retrieval"]["grounded"]["negatives"]
    )
    assert data["requests"]["total"] == 0 and not (tmp_path / "CALL_LOG.md").exists()
    assert "Kaam-Saathi evaluation report" in (tmp_path / "REPORT.md").read_text()
