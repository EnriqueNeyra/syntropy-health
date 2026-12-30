"""A page with one of its requests failing: it still comes, says what couldn't be loaded, and leaves nothing out without a word."""
from __future__ import annotations

import os
import re

import pytest

from tests.e2e.test_stays_put import of_sample

pytestmark = pytest.mark.skipif(bool(os.environ.get("E2E_ENGINE")), reason="what a page does with an answer is the same in every browser")
PAGES = ["overview", "trends/labs", "trends?metric=step_count", "trends?metric=sleep_duration", "workouts", "journal", "timeline", "sources", "scans", "report", "settings/ai", "settings/security",
         "settings/people"]
# About the app rather than the page: with these gone there's no page to look at, or the bell and the notice above it say so.
NOT_THE_PAGES = ("/api/status", "/api/auth", "/api/profiles?", "/api/preferences", "/api/simulated-data", "/api/summary/alerts")
SHOWN = """() => { const page = document.querySelector('#view'), there = (n) => n.getClientRects().length > 0; return {
  waiting: page.hasAttribute('aria-busy') || [...page.querySelectorAll('.skeleton')].some(there),
  names: [...page.querySelectorAll('h1, h2, h3')].filter(there).map((n) => n.textContent.trim()),
  says: /couldn.t|It broke/.test(page.innerText), odd: /undefined|NaN|\\[object/.test(page.innerText) }; }"""


def there(page) -> None:
    page.wait_for_selector("#view:not([aria-busy])", state="attached")
    page.wait_for_load_state("networkidle")
    page.wait_for_function("() => ![...document.querySelectorAll('#view .skeleton')].some((n) => n.getClientRects().length)")


@pytest.mark.parametrize("where", PAGES)
def test_a_page_says_what_it_could_not_load(browser, full, where):
    s = of_sample(browser, full, "desktop")
    try:
        page, broke = s.page, []
        page.on("pageerror", lambda e: broke.append(str(e)))
        asked: list[str] = []
        page.on("request", lambda r: asked.append(r.url.removeprefix(full.url)) if r.method == "GET" and "/api/" in r.url else None)
        s.open(f"#/{where}")
        asked.clear()
        page.reload()
        there(page)
        whole = page.evaluate(SHOWN)
        paths = list(dict.fromkeys(re.sub(r"\?.*", "", url) for url in asked if not url.startswith(NOT_THE_PAGES)))
        assert paths, "the page asks for something"
        wrong = {}
        for path in paths:
            def fails(url: str, path: str = path) -> bool:
                return re.sub(r"\?.*", "", url.removeprefix(full.url)) == path
            broke.clear()
            page.route(fails, lambda route: route.fulfill(status=500, json={"detail": "It broke."}))
            page.reload()
            there(page)
            now = page.evaluate(SHOWN)
            gone = [name for name in whole["names"] if name not in now["names"]]
            if now["waiting"] or now["odd"] or broke or (gone and not now["says"]):
                wrong[path] = {"gone": gone, "broke": list(broke), **now}
            page.unroute(fails)
        assert wrong == {}
    finally:
        s.close()


def test_a_chart_stays_when_only_what_to_compare_it_with_fails(browser, full):
    s = of_sample(browser, full, "desktop")
    try:
        page = s.open("#/trends?metric=step_count")
        page.route("**/api/insights/comparable?*", lambda route: route.fulfill(status=500, json={"detail": "It broke."}))
        page.reload()
        page.wait_for_selector(".compare-card [role=alert]")
        assert page.locator("#tr-chart svg").count() == 1
        page.unroute("**/api/insights/comparable?*")
        page.locator(".compare-card").get_by_role("button", name="Try again").click()
        page.wait_for_selector(".compare-card [data-compare]")
        assert page.locator(".compare-card").count() == 1 and page.locator("#tr-chart svg").count() == 1
    finally:
        s.close()


def test_a_moment_without_the_server_leaves_the_bell_as_it_was(browser, full):
    s = of_sample(browser, full, "desktop")
    try:
        page = s.open("#/trends")
        page.clock.install()
        page.reload()
        page.wait_for_selector(".count-badge:visible")
        count = page.locator(".count-badge:visible").first.inner_text()
        asked = []
        page.route("**/api/summary/alerts?*", lambda route: (asked.append(1), route.fulfill(status=500, json={"detail": "It broke."})))
        page.clock.run_for(5 * 60 * 1000 + 1000)      # it asks again every five minutes
        page.wait_for_timeout(300)
        assert asked and page.locator(".count-badge:visible").first.inner_text() == count
    finally:
        s.close()


def _failing(page, pattern: str) -> None:
    page.route(pattern, lambda route: route.fulfill(status=500, json={"detail": "It broke."}))


def test_a_goal_that_could_not_be_loaded_is_not_said_to_be_missing(session):
    page = session.open("#/trends")
    page.evaluate("async () => { const { put } = await appModule('api.js'); await put('/api/goals', { metric: 'step_count', target: 5000 }); }")
    session.open("#/trends?metric=step_count")
    page.get_by_role("button", name="Change goal").wait_for()
    _failing(page, "**/api/goals?*")
    page.reload()
    page.get_by_role("button", name="Goal", exact=True).wait_for()
    assert page.get_by_role("button", name="Set a goal").count() == 0
    page.unroute("**/api/goals?*")
    page.get_by_role("button", name="Goal", exact=True).click()
    page.wait_for_selector(".modal")
    assert page.locator(".trend-actions [data-action=goal]").inner_text() == "Change goal"
    session.errors.clear()      # the browser itself notes the 500


def test_home_readings_missing_from_a_chart_are_said_to_be(browser, full):
    s = of_sample(browser, full, "desktop")
    try:
        page = s.page
        _failing(page, "**/api/biometrics/daily?*metric=blood_pressure*")
        s.open("#/trends/vitals?code=85354-9")
        page.get_by_text("Your home readings couldn't be loaded.").wait_for()
        assert page.locator("#tr-chart svg").count() == 1
        page.unroute("**/api/biometrics/daily?*metric=blood_pressure*")
        page.locator("#tr-home").get_by_role("button", name="Try again").click()
        page.get_by_text("Your home readings couldn't be loaded.").wait_for(state="detached")
    finally:
        s.close()


def test_what_can_be_added_to_overview_can_be_asked_for_again(session):
    page = session.open("#/overview")
    _failing(page, "**/api/biometrics/metrics?*")
    page.locator("[data-action=edit]").click()
    page.locator("[data-action=add]").first.click()
    page.locator(".modal [role=alert]").wait_for()
    page.unroute("**/api/biometrics/metrics?*")
    page.locator(".modal").get_by_role("button", name="Try again").click()
    page.locator(".modal [data-add]").first.wait_for()
    session.errors.clear()      # the browser itself notes the 500


@pytest.mark.parametrize("where, field, tries", [("general", "#g-tz", ["America/Chicago", "Europe/Berlin"]), ("general", "#g-ehr", ["7", "9"]), ("people", "#adult-age", ["16", "20"])])
def test_a_setting_that_was_not_saved_goes_back_to_what_is(session, where, field, tries):
    page = session.open(f"#/settings/{where}")
    control = page.locator(field)

    def choose(value: str) -> None:
        if control.evaluate("(n) => n.localName") == "select":
            control.select_option(value)
        else:
            control.fill(value)
            control.press("Tab")
    choose(tries[0])
    page.get_by_text("Saved", exact=True).wait_for()
    _failing(page, "**/api/settings/general")
    choose(tries[1])
    page.get_by_text("It broke.").wait_for()
    assert control.input_value() == tries[0]
    session.errors.clear()      # the browser itself notes the 500
