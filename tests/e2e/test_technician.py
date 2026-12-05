"""K06 technician app, end to end in Chromium (scripted demo mode, no key)."""

from __future__ import annotations

from typing import Any

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e

HINGLISH = "Line 3 pump E-42 de raha hai, vibration bhi"


def turns(page: Any) -> int:
    return int(page.evaluate("window.KS.events.filter(e => e === 'turn_complete').length"))


def say(page: Any, text: str) -> None:
    n = turns(page)
    page.get_by_test_id("text-input").fill(text)
    page.get_by_test_id("send").click()
    page.wait_for_function(f"window.KS.events.filter(e => e === 'turn_complete').length > {n}")


def click_and_wait(page: Any, locator: Any) -> None:
    n = turns(page)
    locator.click()
    page.wait_for_function(f"window.KS.events.filter(e => e === 'turn_complete').length > {n}")


def test_keyless_page(page: Any) -> None:
    expect(page.get_by_test_id("mode-banner")).to_contain_text("Gemini key not set: scripted demo")
    expect(page.get_by_test_id("mode-banner")).to_contain_text("Demo data")
    expect(page.get_by_test_id("build-sha")).not_to_be_empty()
    expect(page.locator("#machine option[value='P-301']")).to_have_count(1)
    expect(page.get_by_test_id("ptt")).to_be_visible()


def test_e42_scenario_with_approval_and_undo(page: Any, base_url: str) -> None:
    """Acceptance 2, 3 and 7 in the browser."""
    click_and_wait(page, page.get_by_role("button", name=HINGLISH))
    agent = page.get_by_test_id("msg-agent").last
    expect(agent).to_contain_text("Pehle safety")
    chips = agent.get_by_test_id("citation")
    expect(chips.first).to_contain_text("SOP LOTO P-301")  # safety source first
    expect(agent.get_by_test_id("citation").filter(has_text="Ticket #1182")).to_have_count(1)
    expect(agent.get_by_test_id("citation").filter(has_text="Manual P-301")).to_have_count(1)
    expect(agent.get_by_test_id("latency-badge")).to_be_visible()
    expect(page.get_by_test_id("latency-median")).to_contain_text("Median")
    expect(page.get_by_test_id("msg-user").last).to_contain_text("Hinglish")

    # Citation chip opens the passage, with an on-demand translation.
    agent.get_by_test_id("citation").filter(has_text="Ticket #1182").click()
    dialog = page.get_by_test_id("passage-dialog")
    expect(dialog).to_be_visible()
    expect(dialog).to_contain_text("Impeller")
    page.get_by_test_id("translate").click()
    expect(page.locator("#passage-translation")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()

    click_and_wait(page, page.get_by_role("button", name="Check spares"))
    expect(page.get_by_test_id("msg-agent").last).to_contain_text("Store B")

    click_and_wait(page, page.get_by_role("button", name="Work order", exact=True))
    card = page.get_by_test_id("action-card").last
    expect(card.get_by_test_id("action-status")).to_have_text("Proposed")
    expect(card).to_contain_text("Needs supervisor approval")

    click_and_wait(page, page.get_by_test_id("quick-yes"))
    expect(card.get_by_test_id("action-status")).to_have_text("Waiting for supervisor")

    action_id = card.get_attribute("data-id")
    approvals = page.request.get(f"{base_url}/api/approvals").json()
    approval = next(a for a in approvals if a["action_id"] == action_id)
    n = turns(page)
    page.request.post(
        f"{base_url}/api/approvals/{approval['id']}/decision",
        data={"approve": True, "decided_by": "Anitha Rao", "note": "Go ahead"},
    )
    expect(card.get_by_test_id("action-status")).to_have_text("Approved · done")
    expect(card).to_contain_text("WO-")
    page.wait_for_function(f"window.KS.events.filter(e => e === 'turn_complete').length > {n}")
    expect(page.get_by_test_id("msg-agent").last).to_contain_text("Anitha Rao")

    card.get_by_test_id("undo").click()
    expect(card.get_by_test_id("action-status")).to_have_text("Undone")


def test_rejection_updates_card(page: Any, base_url: str) -> None:
    say(page, HINGLISH)
    say(page, "seal kit check karo")
    say(page, "work order banao")
    say(page, "haan")
    card = page.get_by_test_id("action-card").last
    expect(card.get_by_test_id("action-status")).to_have_text("Waiting for supervisor")
    approval = next(
        a
        for a in page.request.get(f"{base_url}/api/approvals").json()
        if a["action_id"] == card.get_attribute("data-id")
    )
    page.request.post(
        f"{base_url}/api/approvals/{approval['id']}/decision",
        data={"approve": False, "decided_by": "Anitha Rao", "note": "Use the spare from Line 2"},
    )
    expect(card.get_by_test_id("action-status")).to_have_text("Rejected")
    expect(page.get_by_test_id("msg-agent").last).to_contain_text("reject")


def test_interruption_stops_playback(page: Any) -> None:
    """Acceptance 6: a new utterance mid-reply interrupts; the browser stops playback."""
    page.get_by_role("button", name=HINGLISH).click()
    page.wait_for_function(
        "document.querySelector('[data-testid=msg-agent] .text')?.textContent.length > 10"
    )
    before = page.evaluate("window.KS.stops")
    page.get_by_test_id("text-input").fill("CNC lathe L-12 shows alarm 2045")
    page.get_by_test_id("send").click()
    expect(page.get_by_test_id("interrupted")).to_have_count(1)
    assert page.evaluate("window.KS.stops") > before
    page.wait_for_function("window.KS.events.includes('interrupted')")
    expect(page.get_by_test_id("msg-agent").last).to_contain_text("Safety first", timeout=10000)


def test_correction_and_card_buttons(page: Any) -> None:
    say(page, "CV-5 conveyor E3 aa raha hai")
    say(page, "work order banao, line 60 minute se band hai")
    first_id = page.get_by_test_id("action-card").last.get_attribute("data-id")
    first = page.locator(f"[data-testid=action-card][data-id='{first_id}']")
    expect(first).to_contain_text("Needs supervisor approval")
    say(page, "60 nahi, 20")
    expect(first.get_by_test_id("action-status")).to_have_text("Replaced")
    second_id = page.get_by_test_id("action-card").last.get_attribute("data-id")
    assert second_id != first_id
    second = page.locator(f"[data-testid=action-card][data-id='{second_id}']")
    expect(second.get_by_test_id("action-status")).to_have_text("Proposed")
    click_and_wait(page, second.get_by_role("button", name="Yes, confirm"))
    expect(second.get_by_test_id("action-status")).to_have_text("Done")
    expect(second.get_by_test_id("undo")).to_contain_text("Undo (")


def test_reset_demo_clears_conversation(page: Any) -> None:
    say(page, HINGLISH)
    expect(page.get_by_test_id("msg-agent")).to_have_count(1)
    page.get_by_test_id("reset-demo").click()
    expect(page.get_by_test_id("msg-agent")).to_have_count(0)


def test_phone_layout(browser: Any, base_url: str) -> None:
    ctx = browser.new_context(
        viewport={"width": 393, "height": 851},
        device_scale_factor=2,
        is_mobile=True,
        has_touch=True,
    )
    pg = ctx.new_page()
    pg.goto(base_url + "/")
    say(pg, HINGLISH)
    assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    for tid in ("ptt", "text-input"):
        box = pg.get_by_test_id(tid).bounding_box()
        assert box and box["y"] >= 0 and box["y"] + box["height"] <= 851, (tid, box)
    reply = pg.get_by_test_id("msg-agent").last.bounding_box()
    convo = pg.get_by_test_id("conversation").bounding_box()
    assert reply and convo and convo["height"] >= 250, convo  # room to read on a phone
    assert reply["y"] + reply["height"] <= convo["y"] + convo["height"] + 2  # scrolled to the end
    ptt = pg.get_by_test_id("ptt").bounding_box()
    assert ptt and ptt["width"] >= 44 and ptt["height"] >= 44
    ctx.close()


def test_photo_confirmed_before_search_and_attached(page: Any, base_url: str) -> None:
    """K09 / acceptance 8: a sample photo of the error display is read, confirmed, searched,
    and attached to the work order that follows."""
    click_and_wait(page, page.get_by_test_id("sample-photo-p301"))
    expect(page.get_by_test_id("photo-thumb").last).to_be_visible()
    vision = page.get_by_test_id("vision-card").last
    expect(vision).to_contain_text("E-42")
    expect(vision).to_contain_text("P-301")
    agent = page.get_by_test_id("msg-agent").last
    expect(agent).to_contain_text("I see error E-42 on P-301, right?")
    expect(agent.get_by_test_id("citation")).to_have_count(0)  # nothing searched yet

    click_and_wait(page, page.get_by_test_id("quick-yes"))
    agent = page.get_by_test_id("msg-agent").last
    expect(agent).to_contain_text("safety")
    expect(agent.get_by_test_id("citation").filter(has_text="Manual P-301")).to_have_count(1)

    click_and_wait(page, page.get_by_role("button", name="Work order", exact=True))
    click_and_wait(page, page.get_by_test_id("quick-yes"))
    card = page.get_by_test_id("action-card").last
    expect(card.get_by_test_id("action-status")).to_have_text("Done")  # no costly part
    attach = card.get_by_test_id("attach-photo")
    expect(attach).to_be_visible()
    wo_ref = attach.inner_text().rsplit(" ", 1)[-1]
    attach.click()
    expect(card.get_by_test_id("photo-attached")).to_contain_text(wo_ref)
    wos = page.request.get(f"{base_url}/api/work-orders").json()
    wo = next(w for w in wos if w["ref"] == wo_ref)
    assert wo["photos"] and wo["photos"][0]["caption"] == "Photo: E-42 on P-301"


def test_photo_upload_from_camera_input(page: Any) -> None:
    from kaam_saathi.vision import DEMO_DIR

    n = turns(page)
    page.get_by_test_id("photo-input").set_input_files(str(DEMO_DIR / "error-display-hp1.png"))
    page.wait_for_function(f"window.KS.events.filter(e => e === 'turn_complete').length > {n}")
    expect(page.get_by_test_id("vision-card").last).to_contain_text("H-21")
    expect(page.get_by_test_id("msg-agent").last).to_contain_text("H-21 on HP-1")
