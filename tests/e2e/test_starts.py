"""What opening the app costs: a start after the first asks the server for the page and the data, and for none of its files."""
from __future__ import annotations

import os

import pytest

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
