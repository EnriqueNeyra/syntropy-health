"""First run → Look around with sample data: labelled on every page, nothing to add to it, and gone with one button."""
from __future__ import annotations

import pytest

from tests.e2e.conftest import CSRF, PASSWORD, Session

PAGES = ("overview", "trends", "trends/sleep?metric=sleep_duration", "scans", "workouts", "journal", "timeline", "records", "ask", "sources", "report", "prepare", "people", "settings/general")
ADDS = ", ".join(f'#view [data-action="{a}"]' for a in ("new", "add", "add-ehr", "add-labs", "add-report", "add-document", "add-own", "pair",
                                                        "wearable", "import", "sync", "reconnect", "menu",
                                                        "goal", "max-hr")) + ", #view [data-to-change]"


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_looking_around_with_sample_data_and_removing_it(browser, fresh_server, width):
    c = fresh_server.client()
    c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).raise_for_status()
    s = Session(browser, fresh_server, width=width)
    page = s.page
    page.goto(f"{fresh_server.url}/")
    page.locator("[data-action=next]").click()
    page.locator("[data-action=sample]").click()
    page.wait_for_selector("#view:not([aria-busy])")
    label = page.locator("#view-only")
    for name in PAGES:
        s.open(f"#/{name}")
        assert "Sample data about a made-up person" in label.inner_text(), name
        assert label.is_visible() and label.locator("[data-action=remove-sample]").is_visible(), name
        assert not [b for b in page.locator(ADDS).all() if b.is_visible()], name
        assert not page.locator("#sim-note").inner_text(), name        # said once
    s.open("#/report")
    assert "Sample data" in page.locator(".report-head").inner_text()      # and on the sheet that's printed or shown to someone
    s.open("#/settings/people")
    row = page.locator(".person-row", has_text="Sample person")
    assert "Sample data" in row.inner_text() and row.locator("button").all_inner_texts() == ["Remove"]
    s.open("#/trends")
    label.locator("[data-action=remove-sample]").click()
    page.wait_for_function("() => location.hash === '#/overview' && !document.querySelector('#view-only').textContent")
    page.wait_for_selector("#view:not([aria-busy])")
    s.settle()
    assert "Alex" in page.locator("#view h1").inner_text()
    left = page.request.get(f"{fresh_server.url}/api/profiles", headers=CSRF).json()["profiles"]
    assert [(p["name"], p["record_count"], p["connection_count"]) for p in left] == [("Alex", 0, 0)]
    assert s.errors == []
    s.close()
    c.close()


def test_someone_invited_isnt_offered_it(browser, fresh_server):
    """It's for looking around a new server, which is its owner's to do."""
    c = fresh_server.client()
    c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).raise_for_status()
    maria = c.post("/api/profiles", json={"name": "Maria", "relationship": "partner"}).json()["id"]
    code = c.post(f"/api/profiles/{maria}/invite").json()["code"]
    s = Session(browser, fresh_server, sign_in=False)
    r = s.ctx.request.post(f"{fresh_server.url}/api/invites/accept", data={"code": code, "password": PASSWORD, "accept_terms": True}, headers=CSRF)
    assert r.ok, r.text()
    s.page.goto(f"{fresh_server.url}/")
    s.page.wait_for_selector("[data-action=import]")
    assert s.page.locator("[data-action=sample]").count() == 0
    s.close()
    c.close()
