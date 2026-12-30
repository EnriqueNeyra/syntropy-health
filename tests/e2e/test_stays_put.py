"""Fresh data comes into a page without disturbing whoever is using it: where they'd scrolled to, what they'd opened, picked out or were
writing. And nothing old stays without the page finding out."""
from __future__ import annotations

import re
from datetime import date

import pytest

from tests.e2e.conftest import Session, seed, sync_api
from tests.e2e.test_bridge import STAND_IN, UA, _sent
from tests.e2e.test_from_before import AGAIN, MARK, READY, Answers, go, later, more_labs

REDRAW = "async () => (await import(document.querySelector('script[type=module]').src)).redrawPage()"
SCROLLED = "() => Math.round(document.scrollingElement.scrollTop)"
# Where the page is on every frame from here on.
WATCH = """() => { window.__at = new Set(); const look = () => { window.__at.add(Math.round(document.scrollingElement.scrollTop)); requestAnimationFrame(look); };
  look(); }"""


@pytest.fixture
def s(browser, server):
    s = Session(browser, server)
    s.answers = Answers(s.page)
    yield s
    s.close()


def of_sample(browser, full, width, **how):
    s = Session(browser, full, width, **how)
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


# ---------------------------------------------------------------- with no server to ask, and while it's being asked
AWAY = r"/api/|/health"


class App(Session):
    """The page as a phone app has it, with a network that can be taken away."""

    def __init__(self, browser, server) -> None:
        super().__init__(browser, server, width="phone", user_agent=UA)
        self.ctx.add_init_script(STAND_IN)
        self.gone = False
        self.page.route(re.compile(AWAY), lambda route: route.abort() if self.gone else route.fallback())

    def refresh(self) -> None:
        self.page.evaluate("SyntropyShell.refresh()")

    def done(self, pages: int) -> None:
        """The app has been told of one more page than `pages`: whatever it asked for is over."""
        self.page.wait_for_function("(n) => window.__sent.filter((m) => m.type === 'page').length > n", arg=pages)


@pytest.fixture
def app(browser, server):
    a = App(browser, server)
    yield a
    a.close()


def test_the_person_before_is_not_left_under_the_name_of_the_next(app):
    """With no network the page of the person before stayed, under the new person's name."""
    page = app.open("#/overview")
    other = page.evaluate("""async () => (await (await fetch('/api/profiles', { method: 'POST', headers: { 'X-Requested-With': 'syntropy', 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Sam' }) })).json())""")
    assert other.get("id"), other
    page.reload()
    page.wait_for_selector(READY)
    try:
        assert page.locator("#dash").count()
        app.gone = True
        page.evaluate("(id) => { SyntropyShell.setProfile(id); SyntropyShell.refresh(); }", other["id"])
        page.wait_for_selector(".page-error")
        assert not page.locator("#dash").count()
        app.gone = False
        sync_api.expect(page.locator(".page-error")).to_have_count(0, timeout=15000)
    finally:
        app.gone = False
        page.evaluate("(id) => fetch(`/api/profiles/${id}`, { method: 'DELETE', headers: { 'X-Requested-With': 'syntropy' } })", other["id"])


@pytest.mark.parametrize("away", [False, True])
def test_someone_added_since_the_page_was_loaded_can_be_chosen(app, away):
    """It didn't know them and did nothing. The app loads such a page again, but not one that's still sending files: that one showed the
    last person's records under the new name."""
    page = app.open("#/records")
    page.evaluate("window.same = true")
    other = page.evaluate("""async () => (await (await fetch('/api/profiles', { method: 'POST', headers: { 'X-Requested-With': 'syntropy', 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Added since' }) })).json())""")
    try:
        app.gone = away
        page.evaluate("(id) => { SyntropyShell.setProfile(id); SyntropyShell.refresh(); }", other["id"])
        if away:
            page.wait_for_timeout(300)
            app.gone = False
            app.refresh()           # as the app does once the server answers again
        page.wait_for_function("(id) => window.__sent.filter((m) => m.type === 'profiles').at(-1).current === id", arg=other["id"])
        sync_api.expect(page.locator("#view")).to_contain_text("No records yet")
        assert page.evaluate("window.same")         # and what it was sending is still on its way
    finally:
        app.gone = False
        page.evaluate("(id) => fetch(`/api/profiles/${id}`, { method: 'DELETE', headers: { 'X-Requested-With': 'syntropy' } })", other["id"])


def test_a_page_that_cannot_be_had_is_not_the_one_before_under_its_address(app):
    page = app.open("#/records")
    app.gone = True
    page.evaluate("location.hash = '#/workouts'; setTimeout(() => SyntropyShell.refresh(), 60)")
    page.wait_for_selector(".page-error")
    assert not page.locator("#rec-list").count()


def test_fresh_data_asked_for_before_a_page_is_there_still_opens_it_at_its_top(phone):
    page = phone.open("#/timeline")
    scroll(page, 500)
    phone.answers.hold = r"/api/"
    page.evaluate("location.hash = '#/workouts'")
    page.wait_for_timeout(60)
    page.evaluate(REDRAW)
    phone.answers.let_go()
    page.wait_for_selector("#view:not([aria-busy]) h1:has-text('Workouts')")
    assert page.evaluate(SCROLLED) == 0


@pytest.mark.parametrize("where, there", [("records", "#rec-list [data-action=open]"), ("timeline", "#tl-body [data-action=open]"),
                                          ("journal", "#jr-body")])
def test_a_list_stays_when_fresh_data_cannot_be_had_and_follows_when_it_can(app, where, there):
    page = app.open(f"#/{where}")
    page.locator(there).first.wait_for()
    page.evaluate(MARK)
    pages = len(_sent(page, "page"))
    app.gone = True
    app.refresh()
    app.done(pages)
    assert page.locator("#view[data-old]").locator(there).count() and not page.locator(".page-error").count()
    assert not _sent(page, "unreachable")
    app.gone = False
    page.wait_for_selector(AGAIN, timeout=15000)
    assert page.locator(there).count()


@pytest.mark.parametrize("where", ["records", "timeline", "scans"])
def test_a_list_opened_with_no_server_says_so_to_the_app_and_comes_by_itself(app, where):
    page = app.open("#/prepare")
    app.gone = True
    page.evaluate("(h) => { location.hash = h; }", f"#/{where}")
    page.wait_for_selector(".page-error")
    page.wait_for_function("window.__sent.some((m) => m.type === 'unreachable')")
    app.gone = False
    sync_api.expect(page.locator(".page-error")).to_have_count(0, timeout=15000)


def test_what_is_pressed_while_fresh_data_is_on_its_way_is_not_undone(s):
    page = s.open("#/workouts")
    page.locator("[data-action=range]").first.wait_for()
    s.answers.hold = r"/api/biometrics/(workouts|training)"
    page.evaluate(MARK)
    later(page, 300)
    page.evaluate(REDRAW)
    page.wait_for_timeout(150)
    s.answers.hold = None
    other = page.locator("[data-action=range]:not(.active)").first
    name = other.inner_text()
    other.click()
    page.wait_for_function("(name) => [...document.querySelectorAll('[data-action=range].active')].some((b) => b.innerText === name)", arg=name)
    s.answers.let_go()
    page.wait_for_selector(AGAIN)
    assert page.locator("[data-action=range].active").first.inner_text() == name


def test_the_caret_stays_where_it_was(s):
    page = s.open("#/journal")
    page.locator("#jr-quick-note").evaluate("(f) => { f.value = 'Slept badly'; f.dispatchEvent(new Event('input', { bubbles: true })); f.focus(); f.setSelectionRange(5, 5); }")
    page.evaluate(MARK)
    page.evaluate(REDRAW)
    page.wait_for_selector(AGAIN)
    assert page.evaluate("[document.activeElement.id, document.activeElement.value, document.activeElement.selectionStart]") == ["jr-quick-note", "Slept badly", 5]


def test_simulated_data_is_still_said_to_be_when_fresh_data_cannot_be_had(app):
    page = app.page
    page.route("**/api/simulated-data*", lambda route: route.abort() if app.gone else route.fulfill(json={"simulated": True}))
    app.open("#/overview")
    page.wait_for_selector("#sim-note > *")
    pages = len(_sent(page, "page"))
    app.gone = True
    app.refresh()
    app.done(pages)
    page.wait_for_timeout(300)
    assert page.locator("#sim-note > *").count() == 1


def test_settings_for_developers_arrive_whole(s):
    page = s.page
    page.add_init_script("""new MutationObserver(() => { const v = document.querySelector('#view:not([aria-busy]) #dev-mode');
      if (v && window.__whole === undefined) window.__whole = Boolean(document.querySelector('#dev-upkeep > *')); }).observe(document, { childList: true, subtree: true, attributes: true });""")
    s.open("#/settings/developer")
    assert page.evaluate("window.__whole") is True


def test_a_page_whose_code_is_of_another_version_offers_a_reload(s):
    """After an update a page can come with the new version of one file and the old one of another: asking for it again can't help."""
    page = s.page
    page.route("**/views/journal.js*", lambda route: route.fulfill(content_type="text/javascript", body="import { notThere } from './workouts.js'; export const render = notThere;"))
    s.open("#/overview")
    page.evaluate("location.hash = '#/journal'")
    sync_api.expect(page.locator(".page-error button")).to_have_text("Reload")
    s.errors.clear()


# ---------------------------------------------------------------- the page says what it is
def test_a_typed_setting_that_is_saved_is_no_longer_being_written(desk):
    """The page stayed as it was for good after a setting was typed: what it said of it, and what was chosen after it."""
    page = desk.open("#/settings/developer")
    epic = page.locator("details.set-fold").filter(has=page.locator("[data-action=save-cid]")).first
    epic.locator("summary").click()
    epic.locator("input.input").first.click()
    page.keyboard.type("made-up-client-1234")
    page.evaluate(MARK)
    epic.locator("[data-action=save-cid]").first.click()
    page.wait_for_selector(AGAIN)
    desk.open("#/settings/general")
    hours = page.locator("#g-ehr")
    hours.fill("9")
    page.keyboard.press("Tab")
    page.locator(".toast").first.wait_for()
    page.locator("[data-action=units]", has_text="Metric").click()
    page.locator("[data-action=units].active", has_text="Metric").wait_for()


def test_half_a_note_is_not_lost_to_something_else_being_saved(s):
    page = s.open("#/journal")
    page.locator("#jr-quick-note").fill("Slept badly")
    page.evaluate(MARK)
    page.evaluate("async () => { await (await appModule('api.js')).put('/api/preferences', { units: null }); }")
    page.evaluate(REDRAW)
    page.wait_for_timeout(500)
    assert page.locator("#jr-quick-note").input_value() == "Slept badly"


@pytest.mark.parametrize("where, what, asks", [
    ("workouts", "[data-type-filter]", r"/api/biometrics/workouts"), ("trends", None, r"/api/(biometrics/metric|biometrics/daily|observations)")])
def test_a_page_that_was_left_does_not_write_its_address_over_the_next(desk, where, what, asks):
    page = desk.page
    if what:
        desk.open(f"#/{where}")
    desk.answers.hold = asks
    if what:
        page.locator(what).select_option(index=2)
    else:
        go(page, f"#/{where}")
        page.wait_for_timeout(400)
    go(page, "#/journal")
    page.wait_for_selector(f"{READY} #jr-body")
    desk.answers.let_go()
    page.wait_for_timeout(700)
    assert page.evaluate("location.hash") == "#/journal"


def test_a_choice_made_as_fresh_data_comes_is_not_undone_by_it(desk):
    page = desk.open("#/workouts")
    desk.open("#/journal")
    later(page, 5 * 60)

    def another(body):
        body["summary"]["count"] = 987
    desk.answers.edit = (r"/api/biometrics/workouts\?", another)
    desk.answers.hold = r"/api/biometrics/(workouts|training)"
    go(page, "#/workouts")
    kinds = page.locator(f"{READY} [data-type-filter]")
    kinds.wait_for()
    kinds.select_option(index=2)
    chosen = kinds.input_value()
    page.wait_for_timeout(300)
    desk.answers.let_go()
    page.wait_for_timeout(1500)
    page.wait_for_selector(READY)
    assert page.locator("[data-type-filter]").input_value() == chosen
    assert "type=" in page.evaluate("location.hash")


def test_back_to_the_list_of_trends_is_the_list(phone):
    page = phone.open("#/trends/labs")
    assert "?" not in page.evaluate("location.hash")
    page.locator("#tr-list [data-action=pick]").first.click()
    page.locator(".split-back").wait_for()
    phone.open("#/journal")
    page.go_back()
    page.locator(".split-back:visible").wait_for()
    page.go_back()
    page.locator("#tr-list [data-action=pick]:visible").first.wait_for()
    assert not page.locator("#tr-detail").is_visible()


def test_what_a_list_is_narrowed_to_stays_and_does_not_keep_new_data_out(desk):
    """A filter typed in Trends counted as something being written: nothing on the page was updated any more."""
    page = desk.open("#/trends/labs")
    page.locator("#tr-filter").fill("chol")
    page.locator("#tr-filter").blur()
    listed = page.locator("#tr-list [data-action=pick]").count()
    page.evaluate(MARK)
    page.evaluate(REDRAW)
    page.wait_for_selector(AGAIN)
    assert page.locator("#tr-filter").input_value() == "chol" and page.locator("#tr-list [data-action=pick]").count() == listed
    desk.open("#/journal")
    page.locator("#jr-q").fill("head")
    page.locator("#jr-q").blur()
    page.wait_for_timeout(400)
    page.evaluate(MARK)
    page.evaluate(REDRAW)
    page.wait_for_selector(AGAIN)
    assert page.locator("#jr-q").input_value() == "head"


def test_asked_twice_for_fresh_data_the_title_bar_is_still_the_pages(app):
    """Its New Entry belonged to a drawing that never came to be: what was added didn't show."""
    page = app.page
    app.open("#/journal")
    page.wait_for_selector(READY)
    answers = Answers(page)
    answers.refuse = (r"/api/biometrics/events", "The disk is full.")
    answers.hold = answers.refuse[0]
    for _ in range(2):
        app.refresh()
        page.wait_for_timeout(300)
    answers.let_go()
    page.locator(".toast").get_by_text("The disk is full.").first.wait_for()
    page.wait_for_timeout(300)
    answers.refuse = None
    page.evaluate("() => SyntropyShell.action('new')")
    page.locator(".overlay [data-kind=other]").click()
    page.locator(".overlay [name=name]").fill("Allergy shot")
    page.locator(".overlay .btn-primary").click()
    page.locator("#view #jr-body").get_by_text("Allergy shot").first.wait_for(timeout=6000)


def test_the_other_pages_code_does_not_take_every_connection(s):
    """On a connection gone silent, what was being fetched ahead held all six: that it was back wasn't noticed for half a minute."""
    page, asked, started = s.page, [], []
    page.route("**/js/views/*.js", lambda route: asked.append(route.request.url) if started else route.fallback())
    s.open("#/overview")
    started.append(True)
    page.wait_for_timeout(2500)
    assert 0 < len(asked) < 6, asked


def test_a_result_said_to_be_wrong_is_no_alert_on_any_page(browser, fresh_server):
    """Overview's bell was made from the summary, which has it with the person's words."""
    c = seed(fresh_server, simulated=False)
    high = {"test": "Glucose", "loinc": "2345-7", "value": 250, "unit": "mg/dL", "ref_low": 70, "ref_high": 99, "flag": "H"}
    assert c.post("/api/labs", json={"collected": date.today().isoformat(), "results": [high]}).status_code == 200
    wrong = next(lab["id"] for lab in c.get("/api/summary/alerts").json()["flagged_labs"] if lab.get("value_num") == 250)
    in_bell = """async (id) => { const { renderPanel } = await appModule('alerts.js'), list = document.createElement('div'); renderPanel(list);
      return Boolean(list.querySelector(`[data-dismiss="lab:${id}"]`)); }"""
    s = Session(browser, fresh_server)
    try:
        page = s.open("#/overview")
        page.wait_for_timeout(600)
        assert page.evaluate(in_bell, wrong)
        assert c.put(f"/api/records/{wrong}/override", json={"state": "wrong"}).status_code == 200
        for where in ("#/journal", "#/overview"):
            page.reload()
            s.open(where)
            page.wait_for_timeout(600)
            assert not page.evaluate(in_bell, wrong), where
        page.locator(".dash-item[data-id=labs]").get_by_text("You said: Wrong or not this person").first.wait_for()
        # Taken back and said again from a page: the bell knows at once, wherever they are.
        page = s.open("#/journal")
        page.wait_for_timeout(1000)         # the alerts every page asks for when it opens
        for call, there in (("m.del(url)", True), ("m.put(url, { state: 'wrong' })", False)):
            page.evaluate(f"(url) => appModule('api.js').then((m) => {call})", f"/api/records/{wrong}/override")
            for _ in range(20):
                if page.evaluate(in_bell, wrong) is there:
                    break
                page.wait_for_timeout(200)
            assert page.evaluate(in_bell, wrong) is there
    finally:
        s.close()
        c.close()


@pytest.mark.parametrize("where, box", [("journal", "#jr-q"), ("records", "#rec-q"), ("timeline", "#tl-q")])
def test_the_last_letter_of_a_search_is_not_lost(desk, where, box):
    page = desk.open(f"#/{where}")
    page.evaluate(MARK)
    page.locator(box).fill("chol")
    page.locator(box).blur()
    page.evaluate(REDRAW)
    page.wait_for_selector(AGAIN)
    assert page.locator(box).input_value() == "chol"


def test_goals_a_little_late_come_with_their_numbers(session):
    """A goal is a line on its number's tile. Coming after the page it made the tiles taller, and moved all below them."""
    page = session.open("#/journal")
    page.evaluate("""async () => { const { put } = await appModule('api.js'); await put('/api/goals', { metric: 'step_count', target: 5000 }); }""")

    def slowly(route) -> None:
        page.wait_for_timeout(1600)
        route.continue_()
    page.route("**/api/goals?*", slowly)
    page.evaluate("""() => { window.__goals = []; const look = () => { if (document.querySelector('#dash .tile')) window.__goals.push(document.querySelectorAll('.tile-goal').length);
      requestAnimationFrame(look); }; look(); }""")
    page.evaluate("location.hash = '#/overview'")
    page.wait_for_selector("#dash .tile")
    page.wait_for_timeout(1000)
    seen = page.evaluate("window.__goals")
    assert seen[-1] > 0 and len(set(seen)) == 1
