"""Fresh data comes into a page without disturbing whoever is using it: where they'd scrolled to, what they'd opened, picked out or were
writing. And nothing old stays without the page finding out."""
from __future__ import annotations

import pytest

from tests.e2e.conftest import PASSWORD, Server, Session
from tests.e2e.test_from_before import AGAIN, MARK, READY, Answers, go, later, more_labs

REDRAW = "async () => (await import(document.querySelector('script[type=module]').src)).redrawPage()"
SCROLLED = "() => Math.round(document.scrollingElement.scrollTop)"
# Where the page is on every frame from here on.
WATCH = """() => { window.__at = new Set(); const look = () => { window.__at.add(Math.round(document.scrollingElement.scrollTop)); requestAnimationFrame(look); };
  look(); }"""


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    """A server with the sample person, whose record is long enough to scroll."""
    server = Server(tmp_path_factory.mktemp("full"))
    with server.client() as c:
        c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).raise_for_status()
        c.post("/api/onboarding/done").raise_for_status()
        c.post("/api/profiles/sample").raise_for_status()
    yield server
    server.stop()


@pytest.fixture
def s(browser, server):
    s = Session(browser, server)
    s.answers = Answers(s.page)
    yield s
    s.close()


def of_sample(browser, full, width):
    s = Session(browser, full, width)
    page = s.open("#/overview")
    page.evaluate("""async () => { const { profiles } = await (await fetch('/api/profiles')).json();
      localStorage.setItem('syntropy-profile', profiles.find((p) => p.name !== 'Alex').id); }""")
    page.reload()
    page.wait_for_selector(READY)
    s.answers = Answers(page)
    return s


@pytest.fixture
def phone(browser, full):
    s = of_sample(browser, full, "phone")
    yield s
    s.close()


@pytest.fixture
def desk(browser, full):
    s = of_sample(browser, full, "desktop")
    yield s
    s.close()


def scroll(page, to: int) -> None:
    page.evaluate("(y) => window.scrollTo(0, y)", to)
    page.wait_for_timeout(100)
    assert page.evaluate(SCROLLED) == to


# ---------------------------------------------------------------- where it's scrolled to
@pytest.mark.parametrize("where", ["overview", "trends?metric=sleep_duration", "workouts", "timeline"])
def test_drawn_again_in_place_a_page_stays_where_it_was_scrolled_to(phone, where):
    page = phone.open(f"#/{where}")
    scroll(page, 500)
    page.evaluate(WATCH)
    page.evaluate(MARK)
    page.evaluate(REDRAW)
    page.wait_for_selector(AGAIN)
    page.wait_for_timeout(600)
    assert page.evaluate("[...window.__at]") == [500]


def test_a_part_that_comes_late_does_not_move_what_is_being_read(phone):
    """It has no room of its own until it's known to have something in it, and may come above what's on screen."""
    s, page = phone, phone.page
    s.answers.hold = r"/api/(biometrics/workouts|biometrics/daily|insights)(\?|$)"
    page.goto(f"{s.server.url}/#/overview")
    page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
    page.locator(".dash-item[data-id=conditions]").evaluate("(el) => window.scrollTo(0, el.getBoundingClientRect().top - 120)")
    page.wait_for_timeout(300)
    before = page.locator(".dash-item[data-id=conditions]").bounding_box()["y"]
    assert page.evaluate(SCROLLED) > 200
    s.answers.let_go()
    page.locator(".dash-item[data-id=workouts] [data-action=workout]").first.wait_for()
    page.wait_for_timeout(700)
    assert abs(page.locator(".dash-item[data-id=conditions]").bounding_box()["y"] - before) <= 1


def test_a_section_that_may_be_empty_takes_no_room_until_it_is_known(s):
    s.answers.hold = r"/api/(new-records|biometrics/workouts|insights)"
    page = s.page
    page.goto(f"{s.server.url}/#/overview")
    page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
    assert not page.locator(".dash-item[data-id=new], .dash-item[data-id=workouts]").count()
    assert page.locator(".dash-item[data-id=insights] [aria-label=Loading]").count() == 1
    s.answers.let_go()
    page.locator(".dash-item[data-id=workouts] [data-action=workout]").first.wait_for()


def test_sections_already_there_stay_while_they_are_asked_for_again(s):
    page = s.open("#/overview")
    page.locator(".dash-item[data-id=workouts] [data-action=workout]").first.wait_for()
    page.evaluate("""() => { window.__gone = false; const look = () => { if (!document.querySelector('.dash-item[data-id=workouts] [data-action=workout]')) window.__gone = true;
      requestAnimationFrame(look); }; look(); }""")
    s.answers.hold = r"/api/biometrics/workouts"
    page.evaluate(MARK)
    page.evaluate(REDRAW)
    page.wait_for_timeout(1700)
    s.answers.let_go()
    page.wait_for_selector(AGAIN)
    assert not page.evaluate("window.__gone")


# ---------------------------------------------------------------- what's being done on it
def test_a_press_is_not_cut_off_by_a_part_that_comes(desk):
    s = desk
    s.answers.hold = r"/api/(biometrics/workouts|insights)(\?|$)"
    page = s.page
    page.goto(f"{s.server.url}/#/overview")
    page.wait_for_selector(f"{READY} .dash-item[data-id=medications]")
    row = page.locator(".dash-item[data-id=medications] [data-action=record]").first
    row.scroll_into_view_if_needed()
    box = row.bounding_box()
    page.mouse.move(box["x"] + 30, box["y"] + box["height"] / 2)
    page.mouse.down()
    s.answers.let_go()
    page.wait_for_timeout(500)
    page.mouse.up()
    page.locator(".drawer, [role=dialog]").first.wait_for()


def test_what_is_being_written_is_kept_and_the_new_data_comes_after(s):
    page = s.open("#/timeline")
    box = page.locator("#tl-q")
    box.click()
    box.type("met", delay=20)
    page.wait_for_timeout(600)
    page.evaluate(MARK)
    page.evaluate(REDRAW)
    page.wait_for_timeout(700)
    assert page.locator("#view[data-old]").count() == 1 and box.input_value() == "met"
    assert page.evaluate("document.activeElement.id") == "tl-q"
    # Done writing: what's searched for is in the address, so the page drawn again has it too.
    page.locator("h1").click()
    page.wait_for_selector(AGAIN)
    assert page.locator("#tl-q").input_value() == "met"


def test_what_is_written_is_still_there_when_the_server_comes_back(s):
    page = s.open("#/prepare")
    s.open("#/journal")
    later(page, 5 * 60)
    s.page.route("**/api/**", lambda route: route.abort())
    go(page, "#/prepare")
    page.wait_for_selector(READY)
    field = page.locator("#prep-question")
    field.fill("Is the dose right?")
    page.locator(".toast").get_by_text("Can't reach Syntropy Health.").first.wait_for()
    s.page.unroute_all(behavior="ignoreErrors")
    page.wait_for_timeout(5000)
    assert field.input_value() == "Is the dose right?"


def test_words_being_picked_out_to_copy_stay_picked_out(s):
    page = s.open("#/overview")
    page.evaluate(MARK)
    page.locator(".dash-item[data-id=labs] h2").evaluate("(el) => getSelection().selectAllChildren(el)")
    page.evaluate(REDRAW)
    page.wait_for_timeout(600)
    assert page.evaluate("getSelection().toString()") == "Lab results" and page.locator("#view[data-old]").count()
    page.evaluate("getSelection().removeAllRanges()")
    page.wait_for_selector(AGAIN)


def test_a_day_opened_on_the_timeline_stays_open(desk):
    page = desk.open("#/timeline")
    fold = page.locator("[data-action=labs]").first
    day = fold.get_attribute("data-day")
    fold.click()
    page.wait_for_timeout(200)
    page.evaluate(MARK)
    page.evaluate(REDRAW)
    page.wait_for_selector(AGAIN)
    assert not page.locator(f"[data-action=labs][data-day='{day}']").count()


def test_a_link_that_opens_a_dialog_opens_it_once(s):
    page = s.open("#/sources?add=ehr")
    page.locator(".overlay").wait_for()
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.querySelector('.overlay')")
    page.evaluate(MARK)
    page.evaluate(REDRAW)
    page.wait_for_selector(AGAIN)
    page.wait_for_timeout(400)
    assert not page.locator(".overlay").count()


# ---------------------------------------------------------------- nothing old stays unnoticed
def test_a_page_left_before_its_answer_came_still_hears_it(s):
    page = s.open("#/overview")
    s.open("#/journal")
    later(page, 5 * 60)
    s.answers.edit = (r"/api/summary\?", more_labs)
    s.answers.hold = r"/api/summary\?"
    go(page, "#/overview")
    page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
    go(page, "#/journal")
    page.wait_for_selector(f"{READY} #jr-body")
    go(page, "#/overview")
    page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
    s.answers.let_go()
    page.locator(".widget-lead", has_text="987").wait_for()


def test_a_page_seen_before_does_not_wait_for_what_someone_else_asked_for(s):
    """The bell asks about the sources too, and first."""
    page = s.open("#/sources")
    s.open("#/journal")
    later(page, 5 * 60)
    s.answers.hold = r"/api/connections"
    page.evaluate("async () => { (await appModule('api.js')).get('/api/connections', { profile: localStorage.getItem('syntropy-profile') }); }")
    go(page, "#/sources")
    page.wait_for_selector(f"{READY} .src-row")
    s.answers.let_go()


def test_the_server_away_for_a_while_does_not_empty_what_was_seen(s):
    page = s.open("#/overview")
    s.open("#/journal")
    later(page, 5 * 60)
    s.page.route("**/api/**", lambda route: route.abort())
    for _ in range(2):          # the second time, what couldn't be had once was forgotten
        go(page, "#/overview")
        page.wait_for_selector(f"{READY} .dash-item[data-id=labs]")
        page.locator(".toast").get_by_text("Can't reach Syntropy Health.").first.wait_for()
        go(page, "#/journal")
        page.wait_for_timeout(200)


def test_an_overview_whose_layout_cannot_be_had_is_not_drawn_as_a_new_one(s):
    page = s.open("#/overview")
    s.answers.refuse = (r"/api/profiles/[^/]+/overview", "The disk is full.")
    later(page, 5 * 60)
    page.evaluate(MARK)
    page.evaluate(REDRAW)
    page.locator(".toast").get_by_text("The disk is full.").wait_for()
    assert page.locator("#view[data-old] .dash-item[data-id=labs]").count() == 1        # the one that was there stays
    page.reload()
    page.locator(".page-error").get_by_text("The disk is full.").wait_for()
    assert not page.locator(".dash-item").count()


def test_a_kind_of_workout_that_cannot_be_had_is_not_said_to_be_listed(s):
    page = s.open("#/workouts")
    kinds = page.locator("[data-type-filter]")
    first = kinds.input_value()
    s.answers.refuse = (r"/api/biometrics/workouts.*type=", "The disk is full.")
    kinds.select_option(index=1)
    page.locator(".toast").get_by_text("The disk is full.").wait_for()
    assert page.locator("[data-type-filter]").input_value() == first and "type=" not in page.evaluate("location.hash")


def test_after_trying_a_part_again_the_keyboard_goes_on_from_it(s):
    s.answers.refuse = (r"/api/biometrics/workouts", "The disk is full.")
    page = s.open("#/overview")
    card = page.locator(".dash-item[data-id=workouts]")
    s.answers.refuse = None
    card.get_by_role("button", name="Try again").press("Enter")
    card.locator("[data-action=workout]").first.wait_for()
    page.wait_for_timeout(100)
    assert page.evaluate("document.activeElement.closest('.dash-item')?.dataset.id") == "workouts"
