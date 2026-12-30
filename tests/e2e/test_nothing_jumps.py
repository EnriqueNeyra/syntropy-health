"""A page being used stays as it is: saving something, fresh data and an update under way change what's different and nothing else."""
from __future__ import annotations

import json

import pytest

from tests.e2e.conftest import Session, sync_api

AGAIN = "async () => (await import(document.querySelector('script[type=module]').src)).redrawPage()"
TOP = "(document.scrollingElement.scrollTop || document.querySelector('.main')?.scrollTop || 0)"


@pytest.fixture
def lively(browser, server):
    """With its animations, which the other tests do without."""
    s = Session(browser, server, reduced_motion="no-preference")
    yield s
    s.close()


@pytest.fixture
def phone(browser, server):
    s = Session(browser, server, width="phone")
    yield s
    s.close()


def _syncing(page) -> list[int]:
    """The first source is updating, and has more each time, as far as this page is told. Returns what it was told."""
    told: list[int] = []

    def answer(route) -> None:
        try:
            got = route.fetch()
            body = got.json()
            told.append(1000 + len(told))
            body["connections"][0].update(syncing=True, sample_count=told[-1], status="active")
            route.fulfill(response=got, body=json.dumps(body))
        except sync_api.Error:      # the test is over, and its window closed
            pass
    page.route("**/api/connections?*", answer)
    return told


def test_sources_changes_only_what_is_different_while_one_updates(session, server):
    page = session.page
    told = _syncing(page)
    session.open("#/sources")
    page.wait_for_selector(".src-row .spinner")
    page.evaluate("""() => { const row = document.querySelector('.src-row:has(.spinner)');
      Object.assign(window, { __row: row, __spinner: row.querySelector('.spinner'), __menu: row.querySelector('[data-action=menu]'), __said: row.querySelector('.src-line').textContent });
      window.__menu.focus(); }""")
    before = len(told)
    page.wait_for_function("() => document.querySelector('.src-row:has(.spinner) .src-line')?.textContent !== window.__said")
    assert len(told) > before
    assert page.evaluate("[window.__row, window.__spinner, window.__menu].map((e) => e.isConnected)") == [True, True, True], "the spinner started over"
    assert page.evaluate("document.activeElement === window.__menu")
    # A menu opened just before the next look at the server stays, with its button saying so.
    page.locator(".src-row:has(.spinner) [data-action=menu]").click()
    said = page.locator(".src-row:has(.spinner) .src-line").inner_text()
    page.wait_for_function("(said) => document.querySelector('.src-row:has(.spinner) .src-line').innerText !== said", arg=said)
    assert page.locator(".src-row:has(.spinner) [data-action=menu]").get_attribute("aria-expanded") == "true"
    assert page.get_by_role("menu").count() == 1


def test_a_file_chosen_after_the_page_was_drawn_again_is_taken_once(session):
    page = session.page
    _syncing(page)
    session.open("#/sources")
    page.wait_for_timeout(3500)      # drawn again twice
    sent: list[str] = []
    page.on("request", lambda r: sent.append(r.url) if r.method == "POST" and "/api/" in r.url else None)
    page.locator("#imp-file").set_input_files({"name": "steps.csv", "mimeType": "text/csv", "buffer": b"nothing,known\n1,2\n"})
    page.wait_for_selector("#imp-status [data-file]")
    page.wait_for_timeout(500)
    assert page.locator("#imp-status [data-file]").count() == 1
    assert len([u for u in sent if "import" in u or "upload" in u]) <= 1, sent


def test_saving_a_setting_leaves_the_page_where_it_is(phone):
    page = phone.open("#/settings/developer")
    page.evaluate("document.head.append(Object.assign(document.createElement('style'), { textContent: '#view { min-height: 3000px }' }))")
    page.evaluate("window.scrollBy(0, document.querySelector('#dev-mode').getBoundingClientRect().top - 60)")      # near the top, in view
    at = page.evaluate(TOP)
    assert at > 40
    for on in (True, False):        # the last leaves the server as it was for the other tests
        page.evaluate("document.querySelector('#view').dataset.old = 'yes'")
        page.evaluate("document.querySelector('#dev-mode').click()")
        page.wait_for_selector("#view:not([data-old]):not([aria-busy]) #dev-mode")
        assert page.locator("#dev-mode").is_checked() is on
        assert page.evaluate(TOP) == at


def test_charts_do_not_fade_in_again_for_fresh_data(lively):
    page = lively.open("#/trends")
    page.wait_for_selector(".chart svg")
    page.wait_for_timeout(400)
    page.evaluate("""() => { window.__faded = 0; document.addEventListener('animationstart', (e) => { if (e.target.closest('.chart, .spark')) window.__faded += 1; }, true); }""")
    page.evaluate(AGAIN)
    page.wait_for_timeout(200)
    page.wait_for_selector("#view:not([aria-busy]) .chart svg")
    page.wait_for_timeout(400)
    assert page.evaluate("window.__faded") == 0


@pytest.mark.parametrize("answer", ["late", "broken"])
def test_records_can_be_opened_before_the_filters_know_their_numbers(session, answer):
    page = session.page
    page.route("**/api/record-filters?*", lambda route: None if answer == "late" else route.fulfill(status=500, json={"detail": "No."}))
    page.goto(f"{session.server.url}/#/records")
    row = page.locator("#rec-list [data-action=open]").first
    row.click()
    sync_api.expect(page.locator(".drawer, [role=dialog]").first).to_contain_text("Glucose")
    session.errors.clear() if answer == "broken" else None      # the browser itself notes the 500


def test_the_keyboard_stays_where_it_is_when_the_page_is_drawn_again(session):
    page = session.open("#/records")
    page.locator("[data-sort]").focus()
    page.evaluate("document.querySelector('#view').dataset.old = 'yes'")
    page.evaluate(AGAIN)
    page.wait_for_selector("#view:not([data-old]):not([aria-busy])")
    assert page.evaluate("document.activeElement.matches('[data-sort]')")


@pytest.mark.parametrize("tab, panel, asks", [("general", "#upd-panel", "**/api/system/updates*"), ("security", "#net-panel", "**/api/system/network*")])
def test_a_settings_panel_stays_while_the_page_is_drawn_again_around_it(session, tab, panel, asks):
    page = session.open(f"#/settings/{tab}")
    page.wait_for_selector(f"{panel} :not(.skeleton)")
    said, tall = page.locator(panel).inner_text(), page.locator(panel).bounding_box()["height"]
    held = []
    page.route(asks, lambda route: held.append(route))
    page.evaluate("document.querySelector('#view').dataset.old = 'yes'")
    page.evaluate(AGAIN)
    page.wait_for_selector("#view:not([data-old]):not([aria-busy])")
    assert held and page.locator(panel).inner_text() == said and page.locator(panel).bounding_box()["height"] == tall
    for route in held:
        route.fallback()
    session.settle()
    assert page.locator(panel).inner_text() == said


@pytest.mark.parametrize("tab, part", [("general", "#upd-panel"), ("security", "#net-panel")])
def test_a_page_arrives_with_the_parts_that_come_at_once(session, tab, part):
    """They came a moment after the page, and what's below moved down to make room."""
    page = session.open("#/journal")
    page.evaluate("""(part) => { window.__seen = []; new MutationObserver(() => { const el = document.querySelector('#view ' + part);
      if (el) window.__seen.push(Boolean(el.querySelector('.skeleton'))); }).observe(document.body, { childList: true, subtree: true }); }""", part)
    session.open(f"#/settings/{tab}")
    session.settle()
    seen = page.evaluate("window.__seen")
    assert seen and not any(seen), "shown before it was whole"


def test_the_line_above_a_slow_page_is_there_before_its_content(session):
    """A page slow enough to show grey boxes got its content first and "Includes simulated data" after, pushing it down."""
    page = session.open("#/journal")

    def slowly(route) -> None:
        page.wait_for_timeout(700)
        route.continue_()
    page.route("**/api/observations?*", slowly)
    page.route("**/api/goals?*", slowly)
    page.evaluate("""() => { window.__tops = []; const look = () => { const tabs = document.querySelector('#tr-tabs');
      if (tabs) window.__tops.push(Math.round(tabs.getBoundingClientRect().top)); requestAnimationFrame(look); }; look(); }""")
    session.open("#/trends")
    page.wait_for_selector(".sim-note")
    session.settle()
    assert len(set(page.evaluate("window.__tops"))) == 1


def test_alerts_that_could_not_be_had_can_be_asked_for_again(session):
    page = session.page
    page.route("**/api/profiles/*/alerts", lambda route: route.fulfill(status=500, json={"detail": "No."}))
    session.open("#/settings")
    page.locator(".alerts-btn:visible").first.click()
    panel = page.locator(".popover-body")
    panel.get_by_text("Your alerts couldn't be loaded.").wait_for()
    page.unroute("**/api/profiles/*/alerts")
    panel.get_by_role("button", name="Try again").click()
    panel.get_by_text("Your alerts couldn't be loaded.").wait_for(state="detached")
    assert "Loading" not in panel.inner_text() or panel.get_by_text("Loading…").wait_for(state="detached") is None
    session.errors.clear()      # the browser itself notes the 500


def test_the_bell_does_not_ask_for_the_whole_summary(session):
    """Every page asks for the alerts as it opens, on a phone each of its screens does, and the summary is the heaviest thing there is."""
    asked: list[str] = []
    session.page.on("request", lambda r: asked.append(r.url) if "/api/summary" in r.url else None)
    session.open("#/settings")
    assert [url.split("?")[0].rsplit("/api/", 1)[1] for url in asked] == ["summary/alerts"]
