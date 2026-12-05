"""K07 supervisor console with a technician session in a second tab (acceptance 3 and 7)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from playwright.sync_api import expect

from tests.e2e.test_technician import HINGLISH, say

pytestmark = pytest.mark.e2e


@pytest.fixture
def console(page: Any, base_url: str) -> Iterator[Any]:
    """The supervisor console in a second tab of the same browser context."""
    errors: list[str] = []
    pg = page.context.new_page()
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(base_url + "/console")
    expect(pg.get_by_test_id("feed-state")).to_have_text("Live updates on")
    yield pg
    assert not errors, errors


def _to_approval(page: Any) -> str:
    say(page, HINGLISH)
    say(page, "seal kit check karo")
    say(page, "work order banao")
    say(page, "haan")
    card = page.get_by_test_id("action-card").last
    expect(card.get_by_test_id("action-status")).to_have_text("Waiting for supervisor")
    return str(card.get_attribute("data-id"))


def test_approve_from_console_updates_technician(page: Any, console: Any) -> None:
    console.get_by_test_id("supervisor-name").fill("Anitha Rao")
    console.get_by_test_id("supervisor-name").press("Tab")
    action_id = _to_approval(page)

    approval = console.locator(f"[data-testid=approval][data-action='{action_id}']")
    expect(approval).to_contain_text("₹6,200")
    expect(console.get_by_test_id("live-session")).to_have_count(1)
    expect(console.get_by_test_id("activity-feed")).to_contain_text("Approval needed")

    approval.locator("textarea").fill("Go ahead, check the impeller too")
    approval.get_by_test_id("approve").click()
    expect(approval).to_have_count(0)

    card = page.locator(f"[data-testid=action-card][data-id='{action_id}']")
    expect(card.get_by_test_id("action-status")).to_have_text("Approved · done")
    expect(page.get_by_test_id("msg-agent").last).to_contain_text("Anitha Rao")
    expect(page.get_by_test_id("msg-agent").last).to_contain_text("impeller")

    wo = card.locator(".action-result").inner_text().split(" ")[0]
    expect(console.get_by_test_id("work-orders")).to_contain_text(wo)
    expect(console.get_by_test_id("metric-median")).not_to_have_text("–")
    expect(console.get_by_test_id("metric-p90")).not_to_have_text("–")
    expect(console.get_by_test_id("languages")).to_contain_text("Hinglish")
    expect(console.get_by_test_id("activity-feed")).to_contain_text("approved by Anitha Rao")


def test_reject_needs_a_reason(page: Any, console: Any) -> None:
    action_id = _to_approval(page)
    approval = console.locator(f"[data-testid=approval][data-action='{action_id}']")
    approval.get_by_test_id("reject").click()
    expect(approval.locator("textarea")).to_be_focused()
    expect(approval).to_have_count(1)
    approval.locator("textarea").fill("Use the kit from Line 2 store first")
    approval.get_by_test_id("reject").click()
    expect(approval).to_have_count(0)
    card = page.locator(f"[data-testid=action-card][data-id='{action_id}']")
    expect(card.get_by_test_id("action-status")).to_have_text("Rejected")
    expect(page.get_by_test_id("msg-agent").last).to_contain_text("Line 2")


def test_escalation_acknowledged(page: Any, console: Any) -> None:
    say(page, HINGLISH)
    say(page, "senior ko bulao")
    esc = console.get_by_test_id("escalation").last
    expect(esc).to_contain_text("P-301")
    esc.get_by_test_id("ack").click()
    expect(console.get_by_test_id("escalation")).to_have_count(0)
    expect(page.locator(".sys").last).to_contain_text("acknowledged")
