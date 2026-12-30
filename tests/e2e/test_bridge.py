"""What the shipped phone apps rely on. An installed app can't be updated with the server, so removing or renaming anything
here breaks people's phones: add to these lists, never take away."""
from __future__ import annotations

import pytest

from tests.e2e.conftest import PASSWORD, ROOT, Session

UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 SyntropyHealthApp/2.1 SyntropyNav/1"
STAND_IN = """
window.__sent = [];
window.webkit = { messageHandlers: { syntropy: { postMessage: (m) => window.__sent.push(m) } } };
window.SyntropyApp = { capabilities: ["toolbar", "composer", "sections", "scroll", "haptics", "menu"] };
"""
SHELL_METHODS = {"visit", "setProfile", "refresh", "openAlerts", "setAccent", "action", "menuChosen", "composer", "back"}
# Each message the app handles, with the fields it reads.
MESSAGES = {
    "booted": set(),
    "sections": {"sections"},
    "preferences": {"units", "accent"},
    "page": {"route", "hash", "title", "label"},
    "profiles": {"current", "profiles"},
    "alerts": {"unread"},
}


@pytest.fixture
def app(browser, server):
    s = Session(browser, server, width="phone", user_agent=UA)
    s.ctx.add_init_script(STAND_IN)
    s.open("#/overview")
    yield s
    s.close()


def _sent(page, kind=None):
    sent = page.evaluate("window.__sent")
    return [m for m in sent if m["type"] == kind] if kind else sent


def test_the_shell_keeps_every_method_the_apps_call(app):
    methods = app.page.evaluate("Object.keys(window.SyntropyShell)")
    assert SHELL_METHODS <= set(methods), f"Gone: {SHELL_METHODS - set(methods)}"


def test_the_page_keeps_sending_what_the_apps_handle(app):
    for kind, fields in MESSAGES.items():
        found = _sent(app.page, kind)
        assert found, f"No {kind} message was sent"
        assert fields <= set(found[-1]), f"{kind} lost {fields - set(found[-1])}"
    section = _sent(app.page, "sections")[-1]["sections"][0]
    assert {"route", "label", "symbol", "tab"} <= set(section)
    person = _sent(app.page, "profiles")[-1]["profiles"][0]
    assert {"id", "name", "color"} <= set(person)
    assert {"overview", "trends", "ask", "records", "journal", "sources", "settings"} <= {s["route"] for s in _sent(app.page, "sections")[-1]["sections"]}


def test_visit_shows_a_section_and_says_so(app):
    page = app.page
    page.evaluate("SyntropyShell.visit('#/journal')")
    page.wait_for_selector("#view:not([aria-busy])")
    app.settle()
    assert _sent(page, "page")[-1]["route"] == "journal"
    assert page.evaluate("document.documentElement.hasAttribute('data-native-nav')")


def test_a_heading_too_long_for_the_apps_title_bar_stays_on_the_page(app, server):
    name = "Lisinopril 10 MG Oral Tablet, once daily"
    with server.client() as c:
        assert c.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
        r = c.post("/api/labs", json={"collected": "2026-02-03", "results": [{"test": name, "value": 1, "unit": "mg"}]})
        assert r.status_code == 200, r.text
        items = c.get("/api/records", params={"q": "Lisinopril"}).json()["items"]
        short = c.get("/api/records", params={"q": "Glucose"}).json()["items"]
    page = app.open(f"#/_record/{items[0]['id']}")
    assert _sent(page, "page")[-1]["title"] == "Record"
    assert page.locator(".page-head h1").is_visible()
    assert name in page.locator(".page-head h1").inner_text()
    # A short one is the title, and the page doesn't repeat it.
    page = app.open(f"#/_record/{short[0]['id']}")
    assert _sent(page, "page")[-1]["title"] == "Glucose"
    assert not page.locator(".page-head h1").is_visible()


def test_a_link_to_another_section_asks_the_app_to_open_it(app):
    page = app.page
    page.evaluate("""() => {
      const a = Object.assign(document.createElement('a'), { href: '#/records' });
      document.getElementById('view').appendChild(a);
      a.click();
    }""")
    assert _sent(page, "visit")[-1]["hash"] == "#/records"


def test_a_confirmation_goes_to_the_app_and_comes_back(app):
    page = app.page
    result = page.evaluate("""async () => {
      const { confirmDialog } = await appModule('ui.js');
      const answer = confirmDialog('Remove?', 'Gone for good.', { confirmLabel: 'Remove', danger: true });
      const sent = window.__sent.filter((m) => m.type === 'confirm').at(-1);
      window.SyntropyConfirm.resolve(sent.id, true);
      return { answer: await answer, sent };
    }""")
    assert result["answer"] is True
    assert {"id", "title", "message", "confirmLabel", "danger"} <= set(result["sent"])


def test_a_menu_goes_to_the_app_and_comes_back(app):
    page = app.page
    result = page.evaluate("""async () => {
      const { dropdown } = await appModule('ui.js');
      window.__chosen = null;
      dropdown(document.body, [{ label: 'One', run: () => { window.__chosen = 1; } }]);
      const sent = window.__sent.filter((m) => m.type === 'menu').at(-1);
      window.SyntropyShell.menuChosen(sent.id, 0);
      await new Promise((r) => setTimeout(r, 20));
      return { chosen: window.__chosen, sent };
    }""")
    assert result["chosen"] == 1
    assert {"id", "items", "rect"} <= set(result["sent"])


def test_status_keeps_every_field_the_apps_read(server):
    with server.client() as c:
        assert c.post("/api/auth/login", json={"password": "correct horse battery"}).status_code == 200
        status = c.get("/api/status").json()
    assert {"version", "setup_complete", "auth_required", "authenticated", "profiles", "account", "preferences", "onboarding",
            "terms_accepted"} <= set(status)


def test_every_script_loads(session):
    page = session.open("#/overview")
    js = ROOT / "app" / "static" / "js"
    for path in sorted(js.rglob("*.js")):
        rel = path.relative_to(js).as_posix()
        page.evaluate("(name) => appModule(name)", rel)
    assert session.errors == []


def test_the_phones_back_closes_whats_open_before_anything_else(app):
    page = app.open("#/journal")
    assert page.evaluate("SyntropyShell.back()") is False
    page.locator("[data-action=new]").first.click()
    page.wait_for_selector(".overlay")
    assert page.evaluate("SyntropyShell.back()") is True
    page.wait_for_selector(".overlay", state="detached")
    assert page.evaluate("SyntropyShell.back()") is False


def test_a_page_that_fills_the_screen_has_a_height_when_the_app_gives_no_viewport_units(browser, server):
    """Android's web view measures 100vh as 0 in apps before 1.1. Ask was a blank screen there."""
    s = Session(browser, server, width="phone", user_agent=UA + " SyntropyAndroid/1")
    # What such a web view does to a measurement of viewport units.
    s.ctx.add_init_script("""
        window.webkit = { messageHandlers: { syntropy: { postMessage: () => {} } } };
        const real = Element.prototype.getBoundingClientRect;
        Element.prototype.getBoundingClientRect = function () {
          const r = real.call(this);
          return this.style?.height === "100vh" ? { ...r.toJSON(), height: 0 } : r;
        };
    """)
    s.ctx.route("**/api/ai/config*", lambda route: route.fulfill(json={"configured": True, "provider": "anthropic", "model": "test", "options": []}))
    page = s.open("#/ask")
    page.wait_for_selector("#chat-text")
    assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--fill-height')") == "800px"
    assert page.evaluate("document.querySelector('.main').getBoundingClientRect().height") == 800
    s.close()


def test_the_app_is_told_when_dialogs_open_and_close(app):
    page = app.open("#/journal")
    page.locator("[data-action=new]").first.click()
    page.wait_for_selector(".overlay")
    assert _sent(page, "dialog")[-1]["open"] is True
    page.keyboard.press("Escape")
    page.wait_for_selector(".overlay", state="detached")
    assert _sent(page, "dialog")[-1]["open"] is False


def test_a_screen_left_behind_doesnt_fade_through_the_other_appearance_in_an_app(app):
    """A view transition there showed the old colours for a third of a second as the screen came back: white, in dark mode."""
    page = app.page
    page.evaluate("document.startViewTransition = (f) => { window.__faded = true; f(); return { finished: Promise.resolve() }; }; 1")
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(100)
    assert page.evaluate("document.documentElement.getAttribute('data-theme')") == "dark"
    assert page.evaluate("window.__faded") is None


@pytest.mark.parametrize("asked", ["#/_alerts", "#/alerts"])
def test_the_apps_bell_opens_the_alerts_and_not_overview(browser, server, asked):
    """The first Android app asks for `#/alerts`, which isn't a page: its bell showed Overview in the sheet."""
    s = Session(browser, server, width="phone", user_agent=UA + " SyntropyAndroid/1")
    s.ctx.add_init_script(STAND_IN)
    page = s.open(asked)
    page.wait_for_selector("#view.alerts-page")
    assert page.evaluate("location.hash") == "#/_alerts"
    assert _sent(page, "page")[-1]["route"] == "_alerts"
    assert s.errors == []
    s.close()


def test_trends_topics_stay_where_they_are_in_the_app(app):
    """Only Labs has a button to upload a report. Above the topics, it moved them as it came and went."""
    page = app.open("#/trends/labs")
    tabs, at = page.locator("#tr-tabs"), "(n) => n.getBoundingClientRect().top"
    page.locator("#tr-add-report").wait_for()
    top = tabs.evaluate(at)
    tabs.locator("[data-topic=heart]").click()
    page.locator("#tr-add-report").wait_for(state="hidden")
    assert tabs.evaluate(at) == top
    tabs.locator("[data-topic=labs]").click()
    page.locator("#tr-add-report").wait_for()
    assert tabs.evaluate(at) == top


def test_alerts_says_theres_nothing_only_once_the_server_has_said_so(browser, server):
    s = Session(browser, server)
    page = s.open("#/settings")
    held, refused = [], []
    page.route("**/api/profiles/*/alerts", lambda route: refused.append(route.abort()) if refused else held.append(route))
    page.evaluate("location.reload()")
    page.wait_for_selector("#view:not([aria-busy])")
    page.wait_for_function("document.querySelector('.alerts-btn')")
    page.locator(".alerts-btn:visible").first.click()
    panel = page.locator(".popover-body")
    panel.get_by_text("Loading…").wait_for()
    assert "caught up" not in panel.inner_text()
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    refused.append("the second try is, too")
    for route in held:
        route.abort()
    panel.get_by_text("Your alerts couldn't be loaded.").wait_for()
    assert "caught up" not in panel.inner_text()
    s.close()
