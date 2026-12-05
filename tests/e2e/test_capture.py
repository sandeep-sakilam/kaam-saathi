"""K10: capture a fix, approve it in the console, the technician's agent cites it (acceptance 9)."""

from __future__ import annotations

from typing import Any

import pytest
from playwright.sync_api import expect

from tests.e2e.test_accessibility import audit
from tests.e2e.test_console import console  # noqa: F401  (fixture)
from tests.e2e.test_technician import say

pytestmark = pytest.mark.e2e


def test_capture_review_and_cite(page: Any, console: Any, base_url: str) -> None:  # noqa: F811
    cap = page.context.new_page()
    cap.goto(base_url + "/capture")
    audit(cap, "capture page")
    cap.get_by_test_id("capture-sample").click()
    cap.get_by_test_id("capture-send").click()
    expect(cap.get_by_test_id("capture-status")).to_contain_text("Sent to the supervisor")
    expect(cap.get_by_test_id("capture-entry")).to_contain_text("Y-strainer")
    expect(cap.get_by_test_id("capture-entry")).to_contain_text("saaf karo")

    review = console.get_by_test_id("capture-review").first
    expect(review).to_contain_text("IM-4")
    expect(console.get_by_test_id("activity-feed")).to_contain_text("waits for review")
    review.get_by_test_id("capture-approve").click()
    expect(console.get_by_test_id("capture-review")).to_have_count(0)
    link = console.get_by_test_id("capture-card-link").first
    expect(link).to_contain_text("IM-4 M-220")

    say(page, "IM-4 pe M-220 aa raha hai, oil garam ho raha hai")
    reply = page.get_by_test_id("msg-agent").last
    expect(reply).to_contain_text("Captured fix by senior technician")
    expect(reply.get_by_test_id("citation").filter(has_text="Captured fix")).to_have_count(1)

    link.click()
    expect(console.get_by_test_id("fix-card")).to_contain_text("Safety first")
    expect(console.get_by_test_id("card-pdf")).to_be_visible()
    audit(console, "fix card")
    cap.close()
