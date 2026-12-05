"""K11: upload a manual in the browser, preview it, the agent cites it, then delete it."""

from __future__ import annotations

from typing import Any

import pytest
from playwright.sync_api import expect

from tests.e2e.test_accessibility import audit
from tests.e2e.test_technician import say

pytestmark = pytest.mark.e2e

NOTE = b"""# P-301 night-shift notes

## 1. E-42 after seal change
If E-42 vibration returns after a seal change on P-301, check the jaw coupling spider and
realign the motor with a dial gauge to 0.05 mm before replacing the seal again.
"""


def test_upload_preview_cite_delete(page: Any, base_url: str) -> None:
    admin = page.context.new_page()
    errors: list[str] = []
    admin.on("pageerror", lambda e: errors.append(str(e)))
    admin.goto(base_url + "/admin")
    admin.wait_for_function("document.body.dataset.loaded === '1'")
    expect(admin.get_by_test_id("source-row").first).to_be_visible()
    audit(admin, "knowledge admin")

    admin.get_by_test_id("upload-file").set_input_files(
        files=[{"name": "p301-night-notes.md", "mimeType": "text/markdown", "buffer": NOTE}]
    )
    admin.get_by_test_id("upload-type").select_option("wiki")
    admin.get_by_test_id("upload-machine").select_option("P-301")
    admin.get_by_test_id("upload-title").fill("P-301 night-shift notes")
    admin.get_by_test_id("upload-send").click()
    expect(admin.get_by_test_id("upload-status")).to_contain_text("searchable now")
    dialog = admin.get_by_test_id("source-preview")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_test_id("preview-passage").first).to_contain_text("jaw coupling spider")
    audit(admin, "knowledge admin, preview")
    dialog.get_by_role("button", name="Close").click()

    say(
        page, "P-301 pe seal change ke baad E-42 phir aa raha hai, coupling spider check karna hai?"
    )
    expect(
        page.get_by_test_id("msg-agent")
        .last.get_by_test_id("citation")
        .filter(has_text="P-301 night-shift notes")
    ).to_have_count(1)

    row = admin.locator("[data-testid=source-row]", has_text="P-301 night-shift notes")
    admin.once("dialog", lambda d: d.accept())
    row.get_by_test_id("source-delete").click()
    expect(row).to_have_count(0)
    assert not errors, errors
