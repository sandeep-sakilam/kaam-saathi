from __future__ import annotations

from fastapi.testclient import TestClient

from kaam_saathi.main import create_app
from kaam_saathi.settings import Settings


def test_health_reports_ok_and_sha() -> None:
    client = TestClient(create_app(Settings(gemini_api_key="")))
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["sha"]
    assert body["mode"] == "scripted"


def test_technician_page_shows_scripted_banner_without_key() -> None:
    client = TestClient(create_app(Settings(gemini_api_key="")))
    html = client.get("/").text
    assert "Gemini key not set: scripted demo" in html
    assert 'data-testid="build-sha"' in html


def test_placeholder_key_counts_as_not_set() -> None:
    assert Settings(gemini_api_key="placeholder").mode == "scripted"
    assert Settings(gemini_api_key="AIzaRealLookingKey").mode == "live"
