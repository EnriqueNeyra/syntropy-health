"""Sources and Settings: what's broken comes first, any file goes in one place, and Settings on a phone is a list of pages."""
from __future__ import annotations

import json
import re
import time

import pytest

from tests.e2e.conftest import Session, seed
from tests.e2e.test_bridge import STAND_IN, UA
from tests.e2e.test_lab_report import drop_on

SECTIONS = ["General", "People", "Wearables", "AI", "Security", "Your data", "Access log", "Developer"]
BUNDLE = json.dumps({"resourceType": "Bundle", "type": "collection", "entry": [{"resource": {
    "resourceType": "Condition", "id": "c1", "code": {"text": "Asthma"}, "recordedDate": "2024-01-01",
    "clinicalStatus": {"coding": [{"code": "active"}]}}}]}).encode()


def with_a_health_system(page, **changes) -> None:
    """A made-up health system among the sources, as the server would list it."""
    def answer(route):
        res = route.fetch()
        body = res.json()
        body["connections"].append({**body["connections"][0], "id": "con_made_up", "kind": "ehr", "provider": "epic", "platform": "epic",
                                    "display_name": "Lakeside Health", "mode": "production", "status": "active", "last_error": None,
                                    "last_sync_at": time.time() - 300, "last_sync_status": "success", "record_count": 12, **changes})
        route.fulfill(response=res, json=body)
    page.route("**/api/connections?*", answer)


# ---------------------------------------------------------------- Sources
@pytest.mark.parametrize("changes, action", [({"status": "needs_reauth"}, "Reconnect"),
                                             ({"status": "error", "last_error": "The portal didn't answer."}, "Try again")])
def test_a_source_that_needs_something_comes_first_with_the_one_thing_that_fixes_it(session, changes, action):
    with_a_health_system(session.page, **changes)
    page = session.open("#/sources")
    first = page.locator(".src-group").first
    assert "Lakeside Health" in first.inner_text()
    assert first.locator("h2, h3").first.inner_text() == "Needs attention"
    assert page.locator("#view .btn-primary:visible").all_inner_texts() == [action]
    assert "Everything is up to date" not in page.locator("#view").inner_text()


def test_when_everything_works_the_page_says_so_and_nothing_shouts(session):
    page = session.open("#/sources")
    says = page.locator("#view").inner_text()
    assert "Everything is up to date" in says and "Needs attention" not in says
    assert page.locator("#view .btn-primary:visible").count() == 0
    assert re.search(r"Updated (just now|\d+ \w+ ago)", page.locator(".src-connected").inner_text())


def test_one_place_takes_any_file_and_only_asks_when_it_cant_tell(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/sources")
    assert page.locator("#view input[type=file]").count() == 1
    # Dropped anywhere on the page. Records are recognized, so there's nothing to answer.
    drop_on(page, "#view h1", name="records.json", data=BUNDLE, kind="application/json")
    page.locator(".src-name", has_text="records.json").wait_for()
    assert page.locator(".modal").count() == 0
    # A page could be either: the person says which, and closing the question adds nothing.
    drop_on(page, "#view h1")
    assert page.locator(".modal [data-kind]").count() == 2
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    # What can't be read is said by name, on the page.
    drop_on(page, "#view h1", name="notes.txt", data=b"hello", kind="text/plain")
    page.locator("#imp-status", has_text="notes.txt wasn't added").wait_for()
    # With a dialog open, the page behind it takes nothing.
    before = c.get("/api/connections").json()["connections"]
    page.locator("[data-action=pair]").first.click()
    page.wait_for_selector(".modal")
    drop_on(page, "#view h1", name="more.json", data=BUNDLE, kind="application/json")
    s.settle()
    assert c.get("/api/connections").json()["connections"] == before and not page.locator(".src-name", has_text="more.json").count()
    assert s.errors == []
    s.close()
    c.close()


# ---------------------------------------------------------------- Settings
def test_settings_on_a_phone_is_a_list_and_back_returns_to_it(browser, server):
    s = Session(browser, server, width="phone")
    s.open("#/overview")
    page = s.open("#/settings")
    rows = page.locator(".settings-nav a")
    assert [r.strip() for r in rows.all_inner_texts()] == SECTIONS
    lefts = {round(r.bounding_box()["x"]) for r in rows.all()}
    assert len(lefts) == 1 and all(r.bounding_box()["height"] >= 44 for r in rows.all())        # rows, not a strip
    assert not page.locator("#set-body").is_visible()
    rows.filter(has_text="People").click()
    page.wait_for_selector(".settings-back")
    s.settle()
    assert page.evaluate("location.hash") == "#/settings/people" and not page.locator(".settings-nav").is_visible()
    page.click(".settings-back")
    page.wait_for_selector(".settings-nav a:visible")
    page.go_back()              # the list wasn't added to the history a second time
    page.wait_for_function("location.hash === '#/overview'")
    # A link straight to a page opens it, and its way back is the list.
    page = s.open("#/settings/security")
    page.click(".settings-back")
    page.wait_for_selector(".settings-nav a:visible")
    assert page.evaluate("location.hash") == "#/settings"
    assert s.errors == []
    s.close()


def test_in_the_phone_apps_a_section_is_a_page_the_app_opens(browser, server):
    s = Session(browser, server, width="phone", user_agent=UA)
    s.ctx.add_init_script(STAND_IN)
    page = s.open("#/settings")
    page.locator(".settings-nav a", has_text="People").click()
    assert page.evaluate("window.__sent").pop() == {"type": "visit", "hash": "#/settings/people"}
    page = s.open("#/settings/people")
    said = [m for m in page.evaluate("window.__sent") if m["type"] == "page"][-1]
    assert (said["route"], said["hash"], said["title"]) == ("settings", "#/settings/people", "People")
    assert not page.locator(".settings-nav").is_visible() and not page.locator(".settings-back").is_visible()     # the app draws its own
    s.close()


def test_a_wide_window_shows_the_sections_beside_the_page(browser, server):
    s = Session(browser, server)
    page = s.open("#/settings")
    assert page.locator(".settings-nav a").count() == len(SECTIONS) and page.locator("#set-body").is_visible()
    page.set_viewport_size({"width": 390, "height": 800})
    page.set_viewport_size({"width": 1280, "height": 860})
    assert page.locator(".settings-nav").is_visible() and page.locator("#set-body").is_visible()
    s.close()


def _order(page) -> list[str]:
    return page.eval_on_selector_all("[data-key]:has([data-grip])", "els => els.map((e) => e.dataset.key)")


def test_devices_are_put_in_order_by_dragging_or_with_the_arrow_keys(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server, reduced_motion="no-preference")
    page = s.open("#/settings/wearables")

    def saved():
        return c.get("/api/settings").json()["source_order"]["orders"]["sleep"]
    was = _order(page)
    grips = page.locator("[data-key] [data-grip]")
    first, last = grips.first.bounding_box(), grips.last.bounding_box()
    with page.expect_response(lambda r: r.request.method == "PUT" and "/source-order" in r.url):
        page.mouse.move(first["x"] + 5, first["y"] + 5)
        page.mouse.down()
        page.mouse.move(first["x"] + 5, last["y"] + 16, steps=10)
        page.mouse.up()
    assert _order(page) == saved() == was[1:] + was[:1]
    grips.last.focus()
    with page.expect_response(lambda r: r.request.method == "PUT" and "/source-order" in r.url):
        for _ in was[1:]:
            page.keyboard.press("ArrowUp")
    assert page.evaluate("document.activeElement.closest('[data-key]').dataset.key") == was[0]      # the keyboard goes with the row
    assert _order(page) == saved() == was
    page.reload()
    page.wait_for_selector("[data-grip]")
    assert _order(page) == was and s.errors == []
    s.close()
    c.close()
