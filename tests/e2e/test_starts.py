"""What opening the app costs: a start after the first asks the server for the page and the data, and for none of its files."""
from __future__ import annotations

import os

import pytest

from tests.e2e.conftest import PASSWORD, Session

FETCHED = """performance.getEntriesByType('resource').filter((e) => new URL(e.name).pathname.startsWith('/static/') && e.transferSize > 0)
             .map((e) => new URL(e.name).pathname)"""


@pytest.mark.skipif(os.environ.get("E2E_ENGINE") == "webkit", reason="Safari's engine keeps nothing from one page to the next in a test's private window")
def test_the_files_are_fetched_once_and_never_asked_about_again(session):
    # The guard that keeps tests on this computer turns the browser's cache off, so here what's asked for is looked at instead.
    session.ctx.unroute_all()
    asked: list[str] = []
    session.page.on("request", lambda r: asked.append(r.url))
    page = session.open("#/overview")
    first = page.evaluate(FETCHED)
    assert any(name.endswith("/js/app.js") for name in first) and len(first) == len(set(first)), "a file was fetched twice"
    page.goto("about:blank")
    page.goto(f"{session.server.url}/#/overview")
    page.wait_for_selector("#dash")
    assert page.evaluate(FETCHED) == []
    assert all(url.startswith((session.server.url, "about:", "data:", "blob:")) for url in asked), asked


@pytest.mark.parametrize("sign_in", [True, False])
def test_the_macs_window_is_told_there_is_something_to_see(browser, server, sign_in):
    """It stays hidden until then, and a hidden window draws no frames: waiting for one kept every start waiting for four seconds."""
    s = Session(browser, server, sign_in=sign_in, user_agent="Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 SyntropyHealthDesktop/9.9.9 (Mac)")
    s.ctx.add_init_script("""window.requestAnimationFrame = () => 0;
      window.webkit = { messageHandlers: { syntropyDesktop: { postMessage: (m) => { if (JSON.parse(m).type === 'ready')
        (window.__told ||= []).push(Boolean(document.querySelector('#view:not([aria-busy]), form'))); } } } };""")
    page = s.page
    page.goto(f"{server.url}/#/journal")
    page.wait_for_function("() => window.__told", polling=50)
    page.wait_for_timeout(900)
    assert page.evaluate("window.__told") == [True], "told once, with something to see"
    s.close()


def test_a_wrong_passwords_message_goes_once_the_right_one_is_in(browser, server):
    """It stayed for seven seconds, over the page's own buttons."""
    s = Session(browser, server, sign_in=False)
    page = s.page
    page.goto(f"{server.url}/#/ask")
    page.fill("#l-pass", "not the password")
    page.keyboard.press("Enter")
    page.wait_for_selector("#toasts .bad")
    page.fill("#l-pass", PASSWORD)
    page.keyboard.press("Enter")
    page.wait_for_selector("#view:not([aria-busy])")
    assert page.locator("#toasts .bad").count() == 0
    s.close()
