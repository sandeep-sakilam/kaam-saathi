"""Gemini through Vertex AI: one setting switches every adapter from the API key to the
project's Cloud Billing account (service-account credentials). No real call is made."""

from __future__ import annotations

from typing import Any, ClassVar

import pytest

from kaam_saathi.gemini.client import VertexTarget, make_client
from kaam_saathi.services import build_services
from tests.conftest import make_settings


class FakeClient:
    made: ClassVar[list[dict[str, Any]]] = []

    def __init__(self, **kwargs: Any) -> None:
        FakeClient.made.append(kwargs)


@pytest.fixture
def fake_genai(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    from google import genai

    FakeClient.made = []
    monkeypatch.setattr(genai, "Client", FakeClient)
    return FakeClient.made


def test_make_client_chooses_vertex_or_key(fake_genai: list[dict[str, Any]]) -> None:
    make_client("k", VertexTarget("my-proj", "us-central1"))
    make_client("k", None, "v1beta")
    make_client("k")
    assert fake_genai == [
        {"vertexai": True, "project": "my-proj", "location": "us-central1"},
        {"api_key": "k", "http_options": {"api_version": "v1beta"}},
        {"api_key": "k"},
    ]


def test_vertex_project_turns_on_live_mode_without_a_key(
    db: Any, fake_genai: list[dict[str, Any]]
) -> None:
    s = make_settings(gemini_vertex_project="my-proj", gemini_live_location="us-central1")
    assert s.gemini_key_set and s.mode == "live" and s.retriever_name == "hybrid"
    assert s.gemini_vertex == VertexTarget("my-proj", "global")
    assert s.gemini_live_vertex == VertexTarget("my-proj", "us-central1")
    services = build_services(s, db)
    live = services.live_adapter(True)
    assert not live.is_mock
    assert all(c.get("vertexai") and "api_key" not in c for c in fake_genai)
    locations = sorted(c["location"] for c in fake_genai)
    assert locations == ["global", "global", "us-central1"]  # text, embeddings, live


def test_keyless_default_is_unchanged() -> None:
    s = make_settings()
    assert not s.gemini_key_set and s.gemini_vertex is None and s.mode == "scripted"
