"""A page opened again is there at once with what it had, and then with what's new. One part of Overview that's slow or broken doesn't
hold up the rest."""
from __future__ import annotations

import json
import re

import pytest

from tests.e2e.conftest import Session, sync_api

READY = "#view:not([aria-busy])"
MARK = "() => { document.querySelector('#view').dataset.old = 'yes'; }"
AGAIN = "#view:not([data-old]):not([aria-busy])"


class Answers:
    """What the server says to the reads that match: held back, changed on its way, or refused."""

    def __init__(self, page) -> None:
        self.page, self.held, self.asked = page, [], []
        self.hold = self.edit = self.refuse = None
        page.route("**/api/**", self._answer)

    def _answer(self, route) -> None:
        url = route.request.url
        self.asked.append(url)
        if self.hold and re.search(self.hold, url):
            self.held.append(route)
        elif self.refuse and re.search(self.refuse[0], url):
            route.fulfill(status=500, json={"detail": self.refuse[1]})
        elif self.edit and re.search(self.edit[0], url):
            try:
                got = route.fetch()
                body = got.json()
                self.edit[1](body)
                route.fulfill(response=got, body=json.dumps(body))
            except sync_api.Error:      # the test is over, and its window closed
                pass
        else:
            route.fallback()

    def let_go(self) -> None:
        self.hold, held, self.held = None, self.held, []
        for route in held:
            self._answer(route)


@pytest.fixture
def s(browser, server):
    s = Session(browser, server)
    s.answers = Answers(s.page)
    yield s
    s.close()


def later(page, seconds: int) -> None:
    """The page's clock says it's this much later."""
    page.evaluate("(ms) => { const now = Date.now; Date.now = () => now() + ms; }", seconds * 1000)


def go(page, hash_: str) -> None:
    page.evaluate("(h) => { location.hash = h; }", hash_)


def more_labs(body) -> None:
    body["lab_status"]["in_range"] = 987


def test_a_page_opened_again_is_there_before_the_server_answers(s):
    page = s.open("#/overview")
    page.wait_for_selector(".dash-item[data-id=labs]")
    s.open("#/journal")
    later(page, 5 * 60)
    s.answers.hold = r"/api/(summary|biometrics|insights|connections|goals|new-records|observations|profiles)"
    go(page, "#/overview")
    page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
    assert s.answers.held, "it's asked again meanwhile"
    # Nothing is different, so nothing is drawn again.
    page.evaluate(MARK)
    s.answers.let_go()
    s.settle()
    page.wait_for_timeout(500)
    assert page.locator("#view[data-old]").count() == 1
    assert not s.errors


def test_what_has_changed_meanwhile_comes_in_place(s):
    page = s.open("#/overview")
    s.open("#/journal")
    later(page, 5 * 60)
    s.answers.edit = (r"/api/summary(\?|$)", more_labs)
    s.answers.hold = r"/api/summary"
    go(page, "#/overview")
    page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
    assert "987" not in page.locator("#view").inner_text()
    s.answers.let_go()
    page.locator(".widget-lead", has_text="987").wait_for()
    page.wait_for_selector(READY)
    # Once: what came is what the next one is opened with.
    page.evaluate(MARK)
    page.wait_for_timeout(600)
    assert page.locator("#view[data-old]").count() == 1


@pytest.mark.parametrize("minutes, held", [(0.5, False), (45, True)])
def test_what_is_only_just_or_long_past_is_not_asked_twice(s, minutes, held):
    """Within a minute it's the same answer still, and nothing is asked. After half an hour it's too old to show."""
    page = s.open("#/timeline")
    s.open("#/journal")
    later(page, int(minutes * 60))
    s.answers.asked.clear()
    s.answers.hold = r"/api/timeline"
    go(page, "#/timeline")
    page.wait_for_timeout(300)
    assert bool(s.answers.held) is held
    assert bool(page.locator(READY).count()) is not held
    s.answers.let_go()
    page.wait_for_selector(READY)


def test_a_change_saved_is_never_hidden_behind_what_was_there_before(s):
    page = s.open("#/overview")
    s.open("#/journal")
    later(page, 5 * 60)
    page.evaluate("""async () => { const r = performance.getEntriesByType('resource').map((e) => e.name).find((n) => /js\\/api\\.js$/.test(n));
      await (await import(r)).post('/api/insights/hidden?profile=' + encodeURIComponent(localStorage.getItem('syntropy-profile') || ''), { ids: [] }); }""")
    s.answers.hold = r"/api/summary"
    go(page, "#/overview")
    page.wait_for_timeout(300)
    assert not page.locator(f"{READY} .dash-item[data-id=labs]").count()
    s.answers.let_go()
    page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")


def test_the_server_gone_is_said_and_the_page_stays(s):
    page = s.open("#/overview")
    s.open("#/journal")
    later(page, 5 * 60)
    s.page.route("**/*", lambda route: route.abort())
    go(page, "#/overview")
    page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
    page.locator(".toast").get_by_text("Can't reach Syntropy Health.").first.wait_for()
    assert page.locator(".dash-item[data-id=labs]").count() == 1
    assert not page.locator(".page-error").count()
    s.page.unroute_all(behavior="ignoreErrors")
    s.answers = Answers(page)
    s.answers.edit = (r"/api/summary(\?|$)", more_labs)
    page.locator(".widget-lead", has_text="987").wait_for(timeout=9000)       # by itself, once it answers again
    assert all("ERR_FAILED" in e for e in s.errors)


@pytest.mark.parametrize("what", ["dialog", "arranging"])
def test_what_is_open_is_finished_with_before_the_page_is_drawn_again(s, what):
    page = s.open("#/overview")
    if what == "dialog":
        page.locator("[data-action=workout]").first.click()
        page.wait_for_selector(".drawer, [role=dialog]")
    else:
        page.locator("[data-action=edit]").click()
        page.wait_for_selector("#dash.editing")
    page.evaluate(MARK)
    s.answers.edit = (r"/api/summary(\?|$)", more_labs)
    later(page, 5 * 60)
    page.evaluate("async () => (await import(document.querySelector('script[type=module]').src)).redrawPage()")
    s.settle()
    page.wait_for_timeout(500)
    assert page.locator("#view[data-old]").count() == 1
    if what == "dialog":
        page.keyboard.press("Escape")
    else:
        page.locator("[data-action=done]").click()
    page.locator(".widget-lead", has_text="987").wait_for()


def test_overview_come_back_to_after_a_while_is_how_things_are_now(s):
    page = s.open("#/overview")
    s.answers.edit = (r"/api/summary(\?|$)", more_labs)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_timeout(400)
    assert "987" not in page.locator("#view").inner_text(), "only just drawn"
    later(page, 10 * 60)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.locator(".widget-lead", has_text="987").wait_for()


# ---------------------------------------------------------------- Overview's parts
def test_a_part_that_cannot_be_had_says_so_in_its_own_place(s):
    s.answers.refuse = (r"/api/biometrics/workouts", "The disk is full.")
    page = s.open("#/overview")
    card = page.locator(".dash-item[data-id=workouts]")
    sync_api.expect(card).to_contain_text("This couldn't be loaded.")
    assert page.locator(".dash-item[data-id=labs]").count()
    s.answers.refuse = None
    card.get_by_role("button", name="Try again").click()
    card.locator("[data-action=workout]").first.wait_for()
    assert "couldn't" not in card.inner_text()


def test_a_slow_part_comes_when_it_is_ready(s):
    s.answers.hold = r"/api/biometrics/workouts"
    page = s.page
    page.goto(f"{s.server.url}/#/overview")
    page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
    card = page.locator(".dash-item[data-id=workouts]")
    assert card.locator("[aria-label=Loading]").count() == 1
    s.answers.let_go()
    card.locator("[data-action=workout]").first.wait_for()
    assert not s.errors


def test_what_overview_needs_is_asked_for_together(s):
    """Not one lot after another: the sections are asked for while the summary, the slowest, is still being worked out."""
    s.answers.hold = r"/api/(summary|biometrics/overview)"
    s.page.goto(f"{s.server.url}/#/overview")
    for part in ("biometrics/daily", "biometrics/workouts", "biometrics/events", "new-records", "goals", "insights", "connections"):
        for _ in range(50):
            if any(part in url for url in s.answers.asked):
                break
            s.page.wait_for_timeout(50)
        assert any(part in url for url in s.answers.asked), part
    s.answers.let_go()
    s.page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
