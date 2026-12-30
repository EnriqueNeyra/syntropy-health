"""Connecting a health system, from the button to the records: signing in at the built-in made-up portal."""
from __future__ import annotations

import re

import pytest


from tests.e2e.conftest import Session, seed, sync_api

expect = sync_api.expect

PORTAL = re.compile(r"/sim/oauth/authorize")


def _to_the_portal(page, *, search: str) -> None:
    page.locator("[data-action=add]:visible, [data-action=add-ehr]:visible").first.click()
    from_menu = page.get_by_role("menuitem", name="Connect a health system")
    expect(page.locator("#dir-q").or_(from_menu)).to_be_visible()
    if from_menu.count():
        from_menu.click()
    page.fill("#dir-q", search)
    page.locator("#dir-grid [data-action=choose]").first.click()
    page.locator("[data-action=go]").click()
    page.wait_for_url(PORTAL)


def _sign_in(page, person: str, decision: str) -> None:
    page.fill("#u", person)
    page.fill("#p", "syntropy")
    page.get_by_role("button", name="Sign in").click()
    page.locator(f"[name=decision][value={decision}]").click()


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_connecting_a_health_system_from_start_to_finish(browser, fresh_server, width):
    c = seed(fresh_server, simulated=False)
    assert c.put("/api/settings/developer", json={"enabled": True}).status_code == 200
    s = Session(browser, fresh_server, width=width)
    page = s.page
    s.open("#/sources")

    # Turned down at the portal: it says so, and nothing is added.
    _to_the_portal(page, search="mayo family healthcare")
    _sign_in(page, "alex.rivera", "deny")
    expect(page.locator("#src-banner")).to_contain_text("Access was not granted")
    assert not [x for x in c.get("/api/connections").json()["connections"] if x["kind"] == "ehr"]

    # Allowed: the records come in by themselves, and what came is counted in words.
    _to_the_portal(page, search="mayo family healthcare")
    _sign_in(page, "alex.rivera", "allow")
    expect(page.locator("#src-banner")).to_contain_text("See your Overview", timeout=30000)
    said = page.locator("#src-banner").inner_text()
    assert re.search(r"\d+ lab results", said) and not re.search(r"\b1 \w+s\b(?! (?:report|record))", said), said
    expect(page.locator(".src-row .src-from").first).to_be_visible()

    # Signing in to someone else's chart where Alex's records are: asked first, and leaving it changes nothing.
    mine, = [x for x in c.get("/api/connections").json()["connections"] if x["kind"] == "ehr"]
    assert c.delete(f"/api/connections/{mine['id']}").status_code == 200      # its records stay
    page.reload()
    page.locator("[data-action=reconnect]:visible").first.click()
    page.wait_for_url(PORTAL)
    _sign_in(page, "jordan.chen", "allow")
    expect(page.locator("h1")).to_have_text("This is Jordan Chen's chart")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name="Leave it as it was").click()
    page.wait_for_url(re.compile("#/sources"))
    expect(page.locator(".src-row .src-from").first).to_be_visible()
    after = [x for x in c.get("/api/connections", params={"include_disconnected": True}).json()["connections"] if x["kind"] == "ehr"]
    assert [x["id"] for x in after] == [mine["id"]]
    s.close()


@pytest.mark.parametrize("how", ["closed", "from the list"])
def test_nobody_is_sent_to_a_sign_in_theyve_walked_away_from(browser, fresh_server, how):
    """The dialog was closed while it was prepared, or another page opened, or in the phone apps another person chosen, which does both: the
    portal opened all the same."""
    c = seed(fresh_server, simulated=False)
    assert c.put("/api/settings/developer", json={"enabled": True}).status_code == 200
    s = Session(browser, fresh_server)
    page = s.page
    s.open("#/sources")
    if how == "from the list":
        _to_the_portal(page, search="mayo family healthcare")
        _sign_in(page, "alex.rivera", "allow")
        expect(page.locator("#src-banner")).to_contain_text("See your Overview", timeout=30000)
        mine, = [x for x in c.get("/api/connections").json()["connections"] if x["kind"] == "ehr"]
        assert c.delete(f"/api/connections/{mine['id']}").status_code == 200
        page.reload()
        start = page.locator("[data-action=reconnect]:visible").first
        asks = "**/api/connections/*/reconnect"
    else:
        page.locator("[data-action=add]:visible, [data-action=add-ehr]:visible").first.click()
        from_menu = page.get_by_role("menuitem", name="Connect a health system")
        expect(page.locator("#dir-q").or_(from_menu)).to_be_visible()
        if from_menu.count():
            from_menu.click()
        page.fill("#dir-q", "mayo family healthcare")
        page.locator("#dir-grid [data-action=choose]").first.click()
        start = page.locator("[data-action=go]")
        asks = "**/api/connections/ehr"
    held = []
    page.route(asks, lambda r: held.append(r))
    with page.expect_request(asks):
        start.click()
    if how == "closed":
        page.keyboard.press("Escape")
        expect(page.locator(".dir-modal")).to_have_count(0)
    else:
        page.evaluate("() => { location.hash = '#/journal'; }")
        page.locator("#jr-checkin .jr-mood").first.wait_for()
    at = page.url
    with page.expect_response(asks):
        held[0].continue_()
    page.wait_for_timeout(700)
    assert page.url == at and page.locator(".leaving").count() == 0
    s.close()
