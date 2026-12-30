"""What every page does the same way, because one piece of code does it for all of them."""
from __future__ import annotations

import pytest

from tests.e2e.conftest import Session

COPIED = "() => [...document.querySelectorAll('#toasts .toast')].some((t) => t.textContent.trim() === 'Copied')"


def test_copying_works_where_the_browser_has_no_clipboard_to_ask(browser, server):
    """Opened at its plain home-network address: Settings said the text in a corner, or that copying isn't allowed."""
    s = Session(browser, server)
    s.ctx.add_init_script("Object.defineProperty(navigator, 'clipboard', { value: undefined })")
    page = s.open("#/settings/general")
    page.evaluate("() => { window.__copied = []; document.addEventListener('copy', () => window.__copied.push(document.activeElement.value)); }")
    button = page.locator("[data-action=copy-folder]")
    button.focus()
    page.keyboard.press("Enter")        # Safari gives no button the focus for a click
    page.wait_for_function(COPIED)
    assert page.evaluate("window.__copied") == [page.locator(".set-row:has([data-action=copy-folder]) code").inner_text()]
    assert button.evaluate("(b) => b === document.activeElement"), "the keyboard lost its place"
    s.close()


def test_a_page_that_could_not_be_had_leaves_nothing_behind(session):
    page = session.page
    session.open("#/overview")
    page.route("**/api/connections?*", lambda r: r.fulfill(status=500, json={"detail": "The disk is full."}))
    page.evaluate("location.hash = '#/sources'")
    page.locator(".page-error").wait_for()
    page.unroute("**/api/connections?*")
    session.open("#/journal")
    taken = page.evaluate("""() => { const files = new DataTransfer(); files.items.add(new File(['x'], 'x.txt'));
      return !document.dispatchEvent(new DragEvent('dragover', { dataTransfer: files, cancelable: true })); }""")
    assert not taken, "Sources still answers for the page after it"
    session.errors.clear()


def test_in_the_evening_today_is_still_today(browser, server):
    """Already tomorrow in Greenwich."""
    s = Session(browser, server, timezone_id="America/Los_Angeles")
    s.page.clock.set_fixed_time("2026-03-11T03:30:00Z")
    page = s.open("#/prepare")
    assert page.locator("#prep-date").get_attribute("max") == "2026-03-10"
    s.close()


@pytest.mark.parametrize("address, asks, part, then", [
    ("#/settings/general", "**/api/system/updates*", "#upd-panel", ".set-row"),
    ("#/settings/security", "**/api/system/network*", "#net-panel", ".net-panel"),
])
def test_a_part_that_could_not_be_had_can_be_asked_for_again(session, address, asks, part, then):
    page = session.page
    page.route(asks, lambda r: r.fulfill(status=500, json={"detail": "The disk is full."}))
    session.open(address)
    panel = page.locator(part)
    panel.get_by_text("The disk is full.").wait_for()
    page.unroute(asks)
    panel.get_by_role("button", name="Try again").click()
    panel.get_by_text("The disk is full.").wait_for(state="detached")
    panel.locator(then).first.wait_for()
    session.errors.clear()      # the browser itself notes the 500


def test_a_record_that_could_not_be_opened_can_be_tried_again(session):
    page = session.open("#/overview")
    record = page.evaluate("async () => (await (await fetch('/api/records?limit=1&category=labs', { headers: { 'X-Requested-With': 'syntropy' } })).json()).items[0].id")
    page.route("**/api/records/*", lambda r: r.fulfill(status=500, json={"detail": "The disk is full."}))
    session.open(f"#/_record/{record}")
    page.locator(".page-error").get_by_text("The disk is full.").wait_for()
    page.unroute("**/api/records/*")
    page.locator(".page-error").get_by_role("button", name="Try again").click()
    page.locator(".record-page").wait_for()
    session.errors.clear()
