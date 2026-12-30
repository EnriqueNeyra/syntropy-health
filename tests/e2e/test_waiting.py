"""What a page does while the server is slow, silent or away: it says so in time, comes back by itself, and never takes away what's
already on the screen. The clock is moved by hand, so no test really waits."""
from __future__ import annotations

import re

import pytest

from tests.e2e.conftest import Session, sync_api
from tests.e2e.test_bridge import STAND_IN, UA, _sent


class Silence:
    """A connection on which nothing comes back, for the addresses that match."""

    def __init__(self, page) -> None:
        self.page, self.held, self.pattern = page, [], None
        self.asked: list[str] = []
        page.route("**/*", self._answer)

    def _answer(self, route) -> None:
        self.asked.append(route.request.url)
        if self.pattern and re.search(self.pattern, route.request.url):
            self.held.append(route)     # neither answered nor refused
        else:
            route.fallback()

    def on(self, pattern: str) -> None:
        self.pattern = pattern

    def off(self) -> None:
        self.pattern = None

    def count(self, part: str) -> int:
        return sum(part in url for url in self.asked)


@pytest.fixture
def quiet(browser, server):
    """A browser window whose clock and network the test holds."""
    s = Session(browser, server)
    s.page.clock.install()
    s.silence = Silence(s.page)
    yield s
    s.close()


@pytest.fixture
def phone(browser, server):
    s = Session(browser, server, width="phone", user_agent=UA)
    s.ctx.add_init_script(STAND_IN)
    s.page.clock.install()
    s.silence = Silence(s.page)
    yield s
    s.close()


def pass_time(page, seconds: int) -> None:
    """A second at a time, with a moment of real time after each for the server to answer what it set off."""
    for _ in range(seconds):
        page.clock.run_for(1000)
        page.wait_for_timeout(40)


ERROR = ".page-error"


def test_one_silent_connection_is_passed_by(quiet):
    page = quiet.open("#/journal")
    quiet.silence.on(r"/api/biometrics/overview")
    page.evaluate("location.hash = '#/overview'")
    pass_time(page, 4)
    assert len(quiet.silence.held) == 1
    quiet.silence.off()         # only that first request stays without an answer
    pass_time(page, 3)
    sync_api.expect(page.locator("#dash")).to_be_visible()
    assert quiet.silence.count("/api/biometrics/overview") == 2
    assert page.locator(ERROR).count() == 0


def test_a_silent_server_is_said_to_be_out_of_reach_within_twenty_seconds_and_the_page_comes_by_itself_later(quiet):
    page = quiet.open("#/journal")
    quiet.silence.on(r"/api/|/health")
    page.evaluate("location.hash = '#/overview'")
    pass_time(page, 20)
    sync_api.expect(page.locator(ERROR)).to_contain_text("Can't reach Syntropy Health")
    quiet.silence.off()
    pass_time(page, 6)
    sync_api.expect(page.locator("#dash")).to_be_visible()
    assert page.locator(ERROR).count() == 0


def test_a_page_stays_while_fresh_data_is_on_its_way_and_if_it_cannot_be_had(phone):
    page = phone.open("#/overview")
    before = page.locator("#dash").inner_text()
    page.evaluate("document.querySelector('#dash').dataset.same = 'yes'")
    phone.silence.on(r"/api/|/health")
    pages = len(_sent(page, "page"))
    page.evaluate("SyntropyShell.refresh()")
    pass_time(page, 3)
    assert page.locator("#dash[data-same]").inner_text() == before      # not a placeholder in its place
    pass_time(page, 17)
    assert page.locator("#dash[data-same]").inner_text() == before      # nor an error
    sync_api.expect(page.locator(".toast")).to_contain_text("Can't reach Syntropy Health")
    assert not _sent(page, "unreachable"), "the app would put its own screen over a page that's fine"
    assert len(_sent(page, "page")) == pages + 1, "the app's pull to refresh waits for this"
    # What the page does still works: it wasn't let go of.
    page.evaluate("document.querySelector('.tile[data-action=metric]').click()")
    assert _sent(page, "visit") or "trends" in page.url
    phone.silence.off()
    page.evaluate("location.hash = '#/overview'")
    pass_time(page, 6)
    sync_api.expect(page.locator("#dash:not([data-same])")).to_be_visible()


def test_what_is_being_typed_is_not_thrown_away_for_fresh_data(phone):
    page = phone.open("#/records")
    phone.silence.on(r"/api/record-filters")
    page.evaluate("SyntropyShell.refresh()")
    pass_time(page, 2)
    page.locator("#rec-q").fill("glucose")
    phone.silence.off()
    pass_time(page, 8)
    sync_api.expect(page.locator("#view:not([aria-busy]) #rec-q")).to_have_value("glucose")
    sync_api.expect(page.locator("#rec-list")).to_contain_text("Glucose")
    page.evaluate("SyntropyShell.refresh()")        # and the next one works as before
    pass_time(page, 2)
    sync_api.expect(page.locator("#view:not([aria-busy]) h1")).to_have_text("Records")


def test_a_start_without_an_answer_is_told_to_the_phone_app_which_hears_when_it_is_over(phone):
    page = phone.page
    phone.silence.on(r"/api/|/health")
    page.goto(f"{phone.server.url}/#/overview")
    pass_time(page, 20)
    kinds = [m["type"] for m in _sent(page)]
    assert kinds[-2:] == ["unreachable", "page"]        # the app takes its screen away at the page after this one
    phone.silence.off()
    pass_time(page, 6)
    sync_api.expect(page.locator("#dash")).to_be_visible()
    assert _sent(page, "page")[-1]["title"] != "Syntropy Health" and _sent(page, "booted")


def test_drawing_the_frame_again_adds_nothing_to_the_page(phone):
    page = phone.open("#/overview")
    count = "document.documentElement.children.length"
    before = page.evaluate(count)
    for theme in ("dark", "light", "dark"):
        page.evaluate("async (theme) => (await import(document.querySelector('script[type=module]').src)).setTheme(theme)", theme)
        page.wait_for_function("(theme) => document.documentElement.dataset.theme === theme", arg=theme)
    assert page.evaluate(count) == before


SAVE = """async () => { const { post } = await appModule('api.js'); window.__saved = 'waiting';
  post('/api/onboarding/done').then(() => { window.__saved = 'saved'; }, (err) => { window.__saved = err.message; }); }"""


def test_a_save_ends_when_the_server_is_gone_and_says_it_may_not_be_done(quiet):
    page = quiet.open("#/journal")
    quiet.silence.on(r"/api/onboarding/done|/health")
    page.evaluate(SAVE)
    pass_time(page, 20)
    assert "may not have been saved" in page.evaluate("window.__saved")
    assert quiet.silence.count("/api/onboarding/done") == 1       # never asked for twice: it may have been done


def test_a_save_that_takes_its_time_is_waited_for(quiet):
    page = quiet.open("#/journal")
    quiet.silence.on(r"/api/onboarding/done")
    page.evaluate(SAVE)
    pass_time(page, 45)
    assert page.evaluate("window.__saved") == "waiting"
    quiet.silence.held.pop().fallback()
    pass_time(page, 2)
    assert page.evaluate("window.__saved") == "saved"


@pytest.mark.parametrize("where, needs", [
    ("trends?metric=step_count", ["/api/observations", "/api/biometrics/metrics", "/api/biometrics/daily", "/api/insights/baseline", "/api/goals", "/api/insights/markers"]),
    ("trends?metric=sleep_duration", ["/api/observations", "/api/biometrics/metrics", "/api/biometrics/sleep"]),
    ("ask", ["/api/ai/config", "/api/ai/chats"]),
    ("settings/general", ["/api/settings", "/api/settings/timezones"]),
    ("settings/security", ["/api/settings", "/api/auth/sessions", "/api/settings/encryption", "/api/screens"]),
    ("settings/ai", ["/api/settings", "/api/ai/config", "/api/agents/tokens", "/api/ai/agents"]),
])
def test_what_a_page_needs_is_asked_for_together(quiet, where, needs):
    """Far from home every answer takes a quarter of a second or more, so a page mustn't wait for one before asking for the next."""
    page = quiet.open("#/journal")
    page.evaluate("async () => (await appModule('api.js')).clearCache()")
    quiet.silence.asked.clear()
    if not where.startswith("settings/ai"):
        quiet.silence.on("/api/")
        page.evaluate("(to) => { location.hash = to; }", f"#/{where}")
        page.wait_for_timeout(600)
    else:       # its settings come first
        quiet.silence.on("/api/(?!settings$)")
        page.evaluate("(to) => { location.hash = to; }", f"#/{where}")
        page.wait_for_timeout(900)
    asked = {url.split("?")[0].split("/", 3)[-1] for url in quiet.silence.asked}
    assert {n.lstrip("/") for n in needs} <= asked


def test_a_page_still_waiting_for_a_slow_server_says_so_until_it_comes(quiet):
    page = quiet.open("#/journal")
    quiet.silence.on(r"/api/summary")
    page.evaluate("location.hash = '#/overview'")
    said = page.get_by_text("Still waiting…")
    pass_time(page, 4)
    assert said.count() == 0
    pass_time(page, 4)
    sync_api.expect(said).to_be_visible()
    held, quiet.silence.held = quiet.silence.held, []
    quiet.silence.off()
    for route in held:
        route.fallback()
    pass_time(page, 2)
    sync_api.expect(page.locator("#dash")).to_be_visible()
    assert said.count() == 0


AWAY = r"/(health|api/|js/views/)"


def _gone(s) -> None:
    """The server can't be reached at all, from now until the route is taken away again."""
    s.page.route(re.compile(AWAY), lambda route: route.abort())


@pytest.mark.parametrize("where", ["trends", "scans"])
def test_a_page_opened_for_the_first_time_without_a_server_comes_by_itself_later(quiet, where):
    """Its code is what didn't come, which a browser says less about than an answer that didn't."""
    page = quiet.page
    code = re.compile(rf"/js/views/{where}\.js")
    page.route(code, lambda route: route.abort())       # not here before the server is gone either
    quiet.open("#/overview")
    _gone(quiet)
    page.evaluate(f"() => {{ location.hash = '#/{where}'; }}")
    page.wait_for_selector(ERROR)
    page.unroute(code)
    page.unroute(re.compile(AWAY))
    pass_time(page, 7)
    page.wait_for_selector(f"#view h1:text-is('{where.capitalize()}')")
    assert not page.locator(ERROR).count()


def test_a_card_that_could_not_be_had_comes_by_itself_later(quiet):
    page = quiet.page
    lost = re.compile(r"/(health|api/insights|api/new-records)")
    page.route(lost, lambda route: route.abort())
    page.goto(f"{quiet.server.url}/#/overview")
    card = page.locator(".dash-item[data-id=insights]")
    sync_api.expect(card).to_contain_text("This couldn't be loaded")
    page.unroute(lost)
    pass_time(page, 7)
    sync_api.expect(page.get_by_text("This couldn't be loaded")).to_have_count(0)


def test_an_update_asked_for_without_a_server_does_not_say_updating_for_good(quiet):
    page = quiet.open("#/sources")
    row = page.locator(".src-row:has([data-action=sync])").first
    said = row.locator(".src-when").inner_text()
    _gone(quiet)
    row.locator("[data-action=sync]").click()
    sync_api.expect(page.locator(".toast")).to_have_count(1)
    sync_api.expect(row.locator(".src-when")).to_have_text(said)
    sync_api.expect(row.locator("[data-action=sync]")).to_be_enabled()
    page.wait_for_timeout(300)
    assert page.locator(".toast").count() == 1           # said once


def test_the_next_page_says_it_too_while_the_last_ones_still_waits(quiet):
    page = quiet.open("#/journal")
    quiet.silence.on(r"/api/(summary|timeline)")
    said = page.get_by_text("Still waiting…")
    for where in ("overview", "timeline"):
        page.evaluate("(to) => { location.hash = to; }", f"#/{where}")
        pass_time(page, 1)
        assert said.count() == 0
        pass_time(page, 7)
        sync_api.expect(said).to_have_count(1)


def test_a_quiet_look_for_news_that_takes_long_says_nothing(quiet):
    page = quiet.open("#/overview")
    quiet.silence.on(r"/api/goals")
    page.evaluate("async () => { const { get } = await appModule('api.js'); get('/api/goals', { profile: 'x' }, { fresh: true }).catch(() => {}); }")
    pass_time(page, 9)
    assert quiet.silence.count("/api/goals") > 1 and page.locator(".toast").count() == 0


def test_an_upload_ends_when_the_server_is_gone(quiet):
    page = quiet.open("#/journal")
    quiet.silence.on(r"/api/onboarding/done|/health")
    page.evaluate("""async () => { const { api } = await appModule('api.js'); window.__saved = 'waiting';
      api('/api/onboarding/done', { method: 'POST', form: new FormData() }).then(() => { window.__saved = 'saved'; }, (err) => { window.__saved = err.message; }); }""")
    pass_time(page, 25)
    assert page.evaluate("window.__saved") == "waiting"         # it may only have taken the whole connection
    pass_time(page, 30)
    assert "may not have been saved" in page.evaluate("window.__saved")


# An answer that comes in lines: one, and then nothing for as long as it's held.
STREAM = """async () => { const { streamed } = await appModule('api.js'), asked = window.fetch, stop = new AbortController(); window.__lines = []; window.__end = 'waiting';
  window.fetch = (url, how) => (url !== '/api/ai/chat' ? asked(url, how) : Promise.resolve(new Response(new ReadableStream({ start(c) {
    window.__more = (text) => c.enqueue(new TextEncoder().encode(text)); window.__done = () => c.close();
    how.signal.addEventListener('abort', () => c.error(how.signal.reason)); window.__more('{"type":"delta","text":"One"}\\n{"type":'); } }))));
  window.__stop = () => stop.abort();
  streamed('/api/ai/chat', {}, (ev) => window.__lines.push(ev.text), { signal: stop.signal }).then(() => { window.__end = 'done'; }, (err) => { window.__end = err.name; }); }"""


def test_an_answer_under_way_is_waited_for_while_the_server_is_there_and_ends_when_it_is_gone(quiet):
    page = quiet.open("#/journal")
    page.evaluate(STREAM)
    pass_time(page, 45)
    assert page.evaluate("[window.__lines, window.__end]") == [["One"], "waiting"]
    page.evaluate("""() => window.__more('"delta","text":"Two"}\\n')""")
    pass_time(page, 1)
    assert page.evaluate("window.__lines") == ["One", "Two"]
    quiet.silence.on("/health")
    pass_time(page, 20)
    assert page.evaluate("window.__end") == "TypeError"


def test_an_answer_can_be_stopped_and_comes_to_its_end(quiet):
    page = quiet.open("#/journal")
    page.evaluate(STREAM)
    pass_time(page, 1)
    page.evaluate("window.__stop()")
    pass_time(page, 1)
    assert page.evaluate("window.__end") == "AbortError"
    page.reload()
    page.wait_for_selector("#view:not([aria-busy])")
    page.evaluate(STREAM)
    page.evaluate("""() => { window.__more('"delta","text":"Two"}\\n'); window.__done(); }""")
    pass_time(page, 1)
    assert page.evaluate("[window.__lines, window.__end]") == [["One", "Two"], "done"]


def test_paired_computers_that_cannot_be_had_are_not_taken_for_none(session):
    page = session.open("#/journal")
    page.route("**/api/screens", lambda route: route.fulfill(status=500, json={"detail": "It broke"}))
    page.evaluate("location.hash = '#/settings/security'")
    part = page.locator("#paired-screens")
    sync_api.expect(part).to_contain_text("It broke")
    page.unroute("**/api/screens")
    part.get_by_role("button", name="Try again").click()
    sync_api.expect(page.get_by_text("None yet.")).to_be_visible()
    session.errors.clear()
