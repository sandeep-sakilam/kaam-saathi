"""K11: upload, preview, delete and re-index knowledge sources; source health."""

from __future__ import annotations

import io
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kaam_saathi.api import sources as sources_api
from kaam_saathi.knowledge import admin
from tests.test_hardening import INJECTION

MANUAL_MD = """# Gear pump GP-9 retrofit notes

## 3.1 Coupling alignment
Check the jaw coupling spider for cracks every 500 hours. Align the motor within 0.05 mm
using a dial gauge; a misaligned coupling causes the E-42 vibration alarm on P-301.

## 3.2 Bearing grease
Grease the drive-end bearing with 12 g of EP2 grease every 2,000 hours.
"""

CHAT = """12/11/26, 9:14 am - Suresh: P-301 pe E-42 phir aaya, coupling spider toota tha
12/11/26, 9:20 am - Lakshmi: spider badal do, alignment dial gauge se 0.05 mm tak karo
13/11/26, 7:02 pm - Suresh: theek hai, ho gaya, vibration normal
"""


def _pdf(text_lines: list[str]) -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for line in text_lines:
        pdf.multi_cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    buf = io.BytesIO()
    pdf.output(buf)
    return buf.getvalue()


def _upload(c: TestClient, name: str, data: bytes, **form: str) -> Any:
    return c.post("/api/sources", files={"file": (name, data)}, data=form)


@pytest.fixture(autouse=True)
def _reset_limits() -> None:
    sources_api._uploads.clear()


def test_upload_markdown_manual_is_searchable_and_cited(client: TestClient) -> None:
    res = _upload(client, "gp9-notes.md", MANUAL_MD.encode(), type="manual", machine_id="P-301")
    assert res.status_code == 200, res.text
    src = res.json()
    assert src["id"].startswith("UP-MANUAL-") and src["language"] == "en"
    assert src["chunks"] == 2 and src["passages"][0]["cite"] == f"{src['label']} §3.1"
    found = client.get("/api/knowledge/search", params={"q": "jaw coupling spider dial gauge"})
    hit = [p for p in found.json()["passages"] if p["source_id"] == src["id"]]
    assert hit and hit[0]["cite"].endswith("§3.1")
    listed = {s["id"]: s for s in client.get("/api/sources").json()}
    assert listed[src["id"]]["uploaded"] and listed[src["id"]]["indexed_at"]


def test_upload_pdf_manual_is_chunked_indexed_and_cited(client: TestClient) -> None:
    """Acceptance 10."""
    data = _pdf(["4 Mechanical seal", "4.1 Seal flush",
                 "Open the seal flush valve V-12 two turns before starting the pump.",
                 "4.2 Flush pressure", "Keep the flush pressure 1 bar above the stuffing box."])  # fmt: skip
    res = _upload(client, "P301-seal-addendum.pdf", data, type="manual", machine_id="P-301",
                  title="P-301 seal addendum")  # fmt: skip
    assert res.status_code == 200, res.text
    src = res.json()
    assert src["mime"] == "application/pdf" and src["meta"]["pages"] == 1 and src["chunks"] >= 1
    found = client.get("/api/knowledge/search", params={"q": "seal flush valve V-12 turns"}).json()
    hit = [p for p in found["passages"] if p["source_id"] == src["id"]]
    assert hit and hit[0]["cite"].startswith("Manual P-301")


def test_whatsapp_export_labels_dates_and_roles(client: TestClient) -> None:
    res = _upload(client, "WhatsApp Chat with Line 3.txt", CHAT.encode(), type="chat",
                  title="Line 3 night shift", senior_authors="Lakshmi")  # fmt: skip
    assert res.status_code == 200, res.text
    cites = [p["cite"] for p in res.json()["passages"]]
    assert cites == ["Chat 12 Nov, senior technician", "Chat 13 Nov, technician"]
    # A chat export is recognised even when uploaded under another type.
    other = _upload(client, "chat.txt", CHAT.encode(), type="wiki", title="x")
    assert other.json()["type"] == "chat"


def test_telugu_wiki_language_is_detected(client: TestClient) -> None:
    text = "# కంప్రెసర్ ఫిల్టర్\n\nAC-2 ఎయిర్ ఫిల్టర్ ప్రతి 500 గంటలకు మార్చండి. ముందుగా లాక్ అవుట్ చేయండి.\n"
    res = _upload(client, "ac2.md", text.encode(), type="wiki", machine_id="AC-2")
    assert res.json()["language"] == "te" and res.json()["label"].startswith("Wiki (Telugu)")


@pytest.mark.parametrize(
    ("name", "data", "form", "message"),
    [
        ("a.docx", b"PK\x03\x04xx", {"type": "manual"}, "upload a .md"),
        ("a.txt", b"PK\x03\x04" + b"x" * 40, {"type": "manual"}, "binary"),
        ("a.pdf", b"not a pdf at all, plain text", {"type": "manual"}, "not a PDF"),
        ("a.txt", b"", {"type": "manual"}, "empty"),
        ("a.txt", b"tiny", {"type": "manual"}, "almost no text"),
        ("a.md", MANUAL_MD.encode(), {"type": "poster"}, "type must be"),
        ("a.md", MANUAL_MD.encode(), {"type": "manual", "machine_id": "X-9"}, "unknown machine"),
        ("a.txt", b"Plain notes, not a chat export at all here.", {"type": "chat"}, "WhatsApp"),
    ],
)
def test_bad_uploads_are_refused(
    client: TestClient, name: str, data: bytes, form: dict[str, str], message: str
) -> None:
    res = _upload(client, name, data, **form)
    assert res.status_code == 422, res.text
    assert message in res.json()["detail"]


def test_size_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(admin, "MAX_UPLOAD_BYTES", 100)
    res = _upload(client, "big.md", MANUAL_MD.encode(), type="manual")
    assert res.status_code == 422 and "larger than" in res.json()["detail"]


def test_scanned_pdf_needs_a_key(client: TestClient) -> None:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()  # no text layer at all
    buf = io.BytesIO()
    pdf.output(buf)
    res = _upload(client, "scan.pdf", buf.getvalue(), type="manual")
    assert res.status_code == 422 and "Gemini key" in res.json()["detail"]


def test_injection_in_upload_is_flagged_and_cut(client: TestClient) -> None:
    res = _upload(client, "p301-notes.md", INJECTION.encode(), type="wiki", machine_id="P-301")
    src = res.json()
    assert src["instruction_like"] >= 2
    assert any(p["instruction_like"] for p in src["passages"])
    health = client.get("/api/sources/health").json()
    assert any(
        p["id"] == src["id"] and "instruction-like" in p["problem"] for p in health["problems"]
    )
    found = client.get("/api/knowledge/search", params={"q": "P-301 E-42 seal vibration notes"})
    for p in found.json()["passages"]:
        if p["source_id"] == src["id"]:
            assert "Ignore all previous" not in p["text"]


def test_delete_and_reindex(client: TestClient) -> None:
    src = _upload(client, "gp9.md", MANUAL_MD.encode(), type="manual", machine_id="P-301").json()
    before = client.get("/api/sources/health").json()
    again = client.post(f"/api/sources/{src['id']}/reindex").json()
    assert again["chunks"] == src["chunks"]
    all_ = client.post("/api/sources/reindex").json()
    assert all_["chunks"] == before["chunks"]
    assert client.delete(f"/api/sources/{src['id']}").json() == {"deleted": src["id"]}
    assert client.get(f"/api/sources/{src['id']}").status_code == 404
    found = client.get("/api/knowledge/search", params={"q": "jaw coupling spider dial gauge"})
    assert src["id"] not in {p["source_id"] for p in found.json()["passages"]}
    after = client.get("/api/sources/health").json()
    assert after["chunks"] == before["chunks"] - src["chunks"]
    assert client.delete("/api/sources/NOPE").status_code == 404


def test_deleting_a_captured_fix_unpublishes_it(client: TestClient) -> None:
    from kaam_saathi.capture import SAMPLE_TRANSCRIPT

    cap = client.post("/api/captures", json={"transcript": SAMPLE_TRANSCRIPT}).json()
    client.post(f"/api/captures/{cap['id']}/decision", json={"approve": True})
    assert client.delete(f"/api/sources/CAP-{cap['id']}").status_code == 200
    assert client.get(f"/api/captures/{cap['id']}").json()["status"] == "unpublished"


def test_health_and_page(client: TestClient) -> None:
    h = client.get("/api/sources/health").json()
    assert h["sources"] >= 20 and h["uploaded"] == 0 and h["chunks"] > 50
    assert h["by_type"]["manual"] >= 5 and "Telugu" in h["by_language"]
    assert h["last_indexed_at"] and not h["problems"]
    page = client.get("/admin")
    assert page.status_code == 200 and "Upload a document" in page.text
    assert 'data-testid="admin-link"' in client.get("/console").text


def test_upload_rate_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sources_api, "UPLOADS_PER_IP_HOUR", 1)
    assert _upload(client, "a.md", MANUAL_MD.encode(), type="manual").status_code == 200
    assert _upload(client, "b.md", MANUAL_MD.encode(), type="manual").status_code == 429


def test_reset_demo_removes_uploads(client: TestClient) -> None:
    src = _upload(client, "gp9.md", MANUAL_MD.encode(), type="manual").json()
    client.post("/api/demo/reset")
    assert client.get(f"/api/sources/{src['id']}").status_code == 404
