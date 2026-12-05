"""K16: WCAG 2.2 AA on every page and the main states, checked with axe-core in Chromium."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import axe_playwright_python
import pytest
from playwright.sync_api import expect

from tests.e2e.test_technician import HINGLISH, click_and_wait

pytestmark = pytest.mark.e2e

AXE_JS = Path(axe_playwright_python.__file__).parent / "axe.min.js"
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]


def audit(page: Any, where: str) -> None:
    page.add_script_tag(path=str(AXE_JS))
    result = page.evaluate(
        "async (tags) => await axe.run(document, {runOnly: {type: 'tag', values: tags}})", TAGS
    )
    problems = [
        f"{v['id']} ({v['impact']}): {v['help']} -> "
        + "; ".join(n["target"][0] if isinstance(n["target"][0], str) else str(n["target"])
                    for n in v["nodes"][:4])
        for v in result["violations"]
    ]  # fmt: skip
    assert not problems, f"{where}:\n" + "\n".join(problems)
    assert result["passes"], "axe ran no checks"


def test_technician_page_states(page: Any) -> None:
    audit(page, "technician, empty")
    click_and_wait(page, page.get_by_role("button", name=HINGLISH))
    click_and_wait(page, page.get_by_role("button", name="Work order", exact=True))
    expect(page.get_by_test_id("action-card").last).to_be_visible()
    click_and_wait(page, page.get_by_test_id("sample-photo-p301"))
    expect(page.get_by_test_id("vision-card").last).to_be_visible()
    audit(page, "technician, conversation with citations, action card and photo card")
    page.get_by_test_id("msg-agent").first.get_by_test_id("citation").first.click()
    expect(page.get_by_test_id("passage-dialog")).to_be_visible()
    audit(page, "technician, source dialog")


def test_console_page(page: Any, base_url: str) -> None:
    # An approval waiting, so the approvals panel has its buttons.
    click_and_wait(page, page.get_by_role("button", name=HINGLISH))
    click_and_wait(page, page.get_by_role("button", name="Check spares"))
    click_and_wait(page, page.get_by_role("button", name="Work order", exact=True))
    click_and_wait(page, page.get_by_test_id("quick-yes"))
    page.goto(base_url + "/console")
    page.wait_for_function("document.body.dataset.loaded === '1'")
    audit(page, "supervisor console")


def test_phone_page(browser: Any, base_url: str) -> None:
    ctx = browser.new_context(
        viewport={"width": 393, "height": 851}, is_mobile=True, has_touch=True
    )
    pg = ctx.new_page()
    pg.goto(base_url + "/")
    audit(pg, "technician on a phone")
    ctx.close()
