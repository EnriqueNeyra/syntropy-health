"""Sources and Settings: what's broken comes first, any file goes in one place, and Settings on a phone is a list of pages."""
from __future__ import annotations

import base64
import json
import re
import time

import pytest

from tests.e2e.conftest import CSRF, PASSWORD, Session, seed
from tests.e2e.test_bridge import STAND_IN, UA
from tests.e2e.test_lab_report import REPORT, drop_on
from tests.test_data import EXPORT_XML
from tests.test_lab_report import pdf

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
    page.locator(".src-row:not(.src-file) .src-name", has_text="records.json").wait_for()      # among the sources, so it's done
    assert page.locator(".modal").count() == 0
    # A page could be either: the person says which, and closing the question adds nothing.
    drop_on(page, "#view h1")
    assert page.locator(".modal [data-kind]").count() == 2
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    # What can't be read is said by name, on the page.
    drop_on(page, "#view h1", name="notes.txt", data=b"hello", kind="text/plain")
    page.locator("#imp-status", has_text="This file wasn't added").wait_for()
    assert "notes.txt" in page.locator("#imp-status").inner_text()
    # With a dialog open, the page behind it takes nothing.
    before = c.get("/api/connections").json()["connections"]
    page.locator("[data-action=pair]").first.click()
    page.wait_for_selector(".modal")
    drop_on(page, "#view h1", name="more.json", data=BUNDLE, kind="application/json")
    page.wait_for_timeout(500)       # as long as it would take to do it
    assert c.get("/api/connections").json()["connections"] == before and not page.locator(".src-name", has_text="more.json").count()
    assert s.errors == []
    s.close()
    c.close()


def test_a_phone_goes_by_its_own_name_and_the_iphone_app_is_a_link_away(session):
    with_a_health_system(session.page, kind="device", provider="healthkit", display_name="Apple Health · Test phone", sample_count=40)
    page = session.open("#/sources")
    row = page.locator("#conn-con_made_up")
    assert row.locator(".src-name").inner_text() == "Test phone"
    assert "Apple Health" in row.locator(".src-line").inner_text() and "·" not in row.inner_text()
    link = page.locator("#src-add a", has_text="Get the iPhone app")
    assert link.is_visible() and link.get_attribute("href").startswith("https://apps.apple.com/")


def _condition(name: str) -> bytes:
    return BUNDLE.replace(b'"c1"', json.dumps(name).encode()).replace(b"Asthma", name.encode())


def _drop(page, *files) -> None:
    """Several files let go together: (name, type, what's in it)."""
    page.evaluate("""(files) => {
      const dt = new DataTransfer();
      for (const [name, type, data] of files) dt.items.add(new File([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], name, { type }));
      for (const step of ["dragover", "drop"]) document.querySelector("#view h1").dispatchEvent(new DragEvent(step, { bubbles: true, cancelable: true, dataTransfer: dt }));
    }""", [[name, kind, base64.b64encode(data).decode()] for name, kind, data in files])


def _broke(s: Session) -> list[str]:
    """What went wrong in the page itself: the browser also notes each answer that refuses a file."""
    return [e for e in s.errors if e.startswith("page error")]


def _sources(c) -> set[str]:
    return {x["display_name"].removeprefix("Imported · ") for x in c.get("/api/connections").json()["connections"]}


def test_a_file_that_cant_be_read_doesnt_hold_up_the_others(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/sources")
    _drop(page, ("one.json", "application/json", _condition("one")), ("bad.csv", "text/csv", b"a,b\n1,2"),
          ("letter.docx", "", b"words"), ("three.json", "application/json", _condition("three")))
    page.locator("#imp-status h2", has_text="2 of 4 files weren't added").wait_for()
    assert {"one.json", "three.json"} <= _sources(c)
    why = page.locator("#imp-status .src-problem.bad")
    assert page.locator("#imp-status .src-file:has(.src-problem.bad) .src-name").all_inner_texts() == ["bad.csv", "letter.docx"]
    assert "couldn't be read" in why.nth(0).inner_text() and "Save it as a PDF" in why.nth(1).inner_text()
    # It's beside what's connected and on screen, not under the toasts, and stays until it's put away.
    page.locator(".src-connected .src-group .src-name", has_text="three.json").last.wait_for()
    box = page.locator("#imp-status").bounding_box()
    assert box["y"] >= 60 and box["y"] + box["height"] < 700
    page.click("[data-action=files-seen]")
    assert page.locator("#imp-status").inner_text() == ""
    assert _broke(s) == []
    s.close()
    c.close()


def test_files_dropped_during_an_import_are_taken_and_go_on_after_leaving(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.page
    held = {"on": True}

    def running(route):
        if route.request.method != "GET" or not held["on"]:
            return route.fallback()
        route.fulfill(json={"id": "made-up", "status": "running", "processed": 1500})
    page.route(re.compile(r".*/api/imports/[^/?]+$"), running)
    page = s.open("#/sources")
    _drop(page, ("export.xml", "text/xml", EXPORT_XML.encode()))
    page.locator("#imp-status", has_text="1,500 samples processed").wait_for()
    # A page is asked about at once, and a file of data waits its turn where it can be seen.
    _drop(page, ("letter.pdf", "application/pdf", REPORT))
    page.wait_for_selector(".modal [data-kind]")
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    _drop(page, ("later.json", "application/json", _condition("later")), ("bad.csv", "text/csv", b"a,b\n1,2"))
    assert "Waiting" in page.locator(".src-file", has_text="later.json").inner_text()
    # Leaving loses none of them, and the page says how each went when it's opened again.
    page.evaluate("location.hash = '#/records'")
    page.wait_for_selector("#view:not([aria-busy]) h1:has-text('Records')")
    held["on"] = False
    page.locator(".toast", has_text="bad.csv wasn't added").wait_for(timeout=20000)
    assert "later.json" in _sources(c) and "Apple Health export" in _sources(c)
    page = s.open("#/sources")
    page.locator("#imp-status h2", has_text="1 of 3 files wasn't added").wait_for()
    assert re.search(r"Imported \d+ new sample", page.locator("#imp-status .src-file", has_text="export.xml").inner_text())
    # Once it's been read, leaving puts it away.
    page.evaluate("location.hash = '#/records'")
    page.wait_for_selector("#view:not([aria-busy]) h1:has-text('Records')")
    page = s.open("#/sources")
    assert page.locator("#imp-status").inner_text() == "" and _broke(s) == []
    s.close()
    c.close()


def test_an_import_is_found_again_after_a_reload_and_one_cut_off_is_said(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.page
    held = {"on": True}

    def running(route):
        """Still under way, as far as this page knows: asked about by itself, and in the list a page starts from."""
        if route.request.method != "GET" or not held["on"]:
            return route.fallback()
        job = {"kind": "apple_health", "filename": "export.xml", "status": "running", "processed": 1500, "finished_at": None}
        if "?" in route.request.url:
            return route.fulfill(json={"imports": [{"id": held["id"], **job}]})
        held["id"] = route.request.url.rsplit("/", 1)[-1]
        return route.fulfill(json={"id": held["id"], **job})
    page = s.open("#/sources")
    page.route(re.compile(r".*/api/imports(/[^/?]+$|\?)"), running)
    _drop(page, ("export.xml", "text/xml", EXPORT_XML.encode()))
    page.locator("#imp-status", has_text="1,500 samples processed").wait_for()
    page.reload()
    page.locator("#imp-status .src-file", has_text="1,500 samples processed").wait_for()
    assert page.locator("#imp-status .src-name").all_inner_texts() == ["export.xml"]
    held["on"] = False
    page.locator("#imp-status", has_text="new sample").wait_for()
    job = {"id": "job_made_up", "kind": "apple_health", "filename": "export.zip", "status": "interrupted", "processed": 900, "finished_at": time.time() - 60,
           "error": "This import stopped when Syntropy Health was closed."}
    page.route("**/api/imports?*", lambda route: route.fulfill(json={"imports": [job]}))
    page.reload()
    page.locator("#imp-status h2", has_text="An import stopped partway").wait_for()
    assert "export.zip" in page.locator("#imp-status").inner_text() and job["error"] in page.locator("#imp-status").inner_text()
    assert _broke(s) == []
    s.close()
    c.close()


def test_closing_one_of_several_documents_goes_on_to_the_next(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/sources")

    def add_letters() -> None:
        # Each says something else: documents of one kind and day with the same words count as one.
        _drop(page, *[(f"letter {i}.pdf", "application/pdf", pdf([[(72, 720, f"This is letter number {i}.")]])) for i in (1, 2, 3)])
        page.click(".modal [data-kind=document]")

    def dialog(i: int):
        m = page.locator(".doc-modal", has_text=f"Add a document ({i} of 3)")
        m.locator(".doc-chosen", has_text=f"letter {i}.pdf").wait_for()
        return m
    add_letters()
    dialog(1).locator("[data-cancel]").click()
    for i in (2, 3):
        m = dialog(i)
        m.locator("[name=date]").fill("2026-01-05")
        m.locator("[name=kind]").select_option(index=1)
        m.locator("[data-save]").click()
    page.locator("#imp-status h2", has_text="1 of 3 files wasn't added").wait_for()
    assert "Closed before it was saved" in page.locator(".src-file", has_text="letter 1.pdf").inner_text()
    assert {r["title"] for r in c.get("/api/records", params={"category": "notes"}).json()["items"]} >= {"letter 2", "letter 3"}
    # Closing them all is one step, and there's nothing to report about that.
    page.click("[data-action=files-seen]")
    add_letters()
    dialog(1).locator("[data-cancel-all]").click()
    page.wait_for_selector(".modal", state="detached")
    page.wait_for_timeout(500)       # as long as it would take to do it
    assert page.locator(".modal").count() == 0 and page.locator("#imp-status").inner_text() == ""
    # Leaving with one open says what wasn't added, and doesn't open the next over another page.
    add_letters()
    dialog(1)
    page.evaluate("location.hash = '#/records'")
    page.locator(".toast", has_text="3 files weren't added").wait_for()
    assert page.locator(".modal:not(.closing *)").count() == 0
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
    page.wait_for_selector("#set-body", state="hidden")
    page.set_viewport_size({"width": 1280, "height": 860})
    page.wait_for_selector("#set-body")       # the page is drawn again for the new width
    assert page.locator(".settings-nav").is_visible()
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


def test_an_order_that_cant_be_saved_doesnt_pull_someone_back_to_it(session):
    page = session.page
    page.route("**/api/settings/source-order", lambda route: route.fulfill(status=500, json={"detail": "Something went wrong."}))
    page = session.open("#/settings/wearables")
    page.locator("[data-key] [data-grip]").first.focus()
    page.keyboard.press("ArrowDown")
    page.evaluate("location.hash = '#/settings/security'")       # before it's been sent
    page.locator(".toast", has_text="Your device priority wasn't saved").wait_for()
    page.locator("#set-body", has_text="Encryption").wait_for()     # the page left stays up until this one is ready
    page.wait_for_timeout(600)                                      # and long enough for the other to be drawn over it
    assert page.evaluate("location.hash") == "#/settings/security"
    assert page.locator("#set-body [data-grip]").count() == 0 and page.locator("#set-body", has_text="Encryption").is_visible()


def test_connecting_another_ai_starts_at_its_name_and_leaves_the_keyboard_where_it_is(session):
    page = session.page
    page.add_init_script("""{ const later = window.setTimeout;       // a page so slow that what was to happen in a moment comes in the middle of typing
      window.setTimeout = (run, ms, ...rest) => later(run, ms === 30 ? 700 : ms, ...rest); }""")
    page = session.open("#/settings/ai")
    page.click("[data-action=add-ai] >> nth=0")
    page.click("[data-id=custom]")
    page.click("#custom-url")
    page.keyboard.type("https://ai.example/v1", delay=60)
    assert page.input_value("#custom-url") == "https://ai.example/v1" and page.input_value("#ai-key") == ""
    page.keyboard.press("Escape")
    for provider, first in (("custom", "custom-label"), ("openai", "ai-key")):
        page = session.open("#/settings")
        page = session.open("#/settings/ai")
        page.click("[data-action=add-ai] >> nth=0")
        page.click(f"[data-id={provider}]")
        page.wait_for_timeout(900)
        assert page.evaluate("document.activeElement.id") == first


def test_no_page_goes_sideways_with_the_text_twice_as_large(browser, server):
    s = Session(browser, server, width="phone")
    # Signed in somewhere else too, so there's a button to sign that out.
    assert s.ctx.request.post(f"{server.url}/api/auth/login", data={"password": PASSWORD}, headers=CSRF).ok
    page = s.page
    for hash_ in ("#/sources", "#/settings/security", "#/settings/ai", "#/settings/data"):
        page = s.open(hash_)
        if hash_.endswith("security"):
            page.wait_for_selector("[data-action=end-others]")
        assert page.evaluate("""() => {
          const sizes = [...document.querySelectorAll("#view, #view *")].map((e) => [e, parseFloat(getComputedStyle(e).fontSize)]);
          for (const [e, size] of sizes) e.style.fontSize = `${size * 2}px`;
          return document.documentElement.scrollWidth <= innerWidth;
        }"""), hash_
    s.close()


def test_the_access_log_is_in_words(session):
    page = session.page
    said = [("terms.accepted", {"version": 1}, "Agreed to the terms", ""), ("account.role", {"account": "acc_1a2b3c", "role": "member"}, "Role changed", "Member"),
            ("sync.completed", {"connection": "con_1a2b3c", "status": "partial", "trigger": "manual", "removed": 0, "held": 2}, "Source updated", "in part, 2 records kept that the source no longer sends"),
            ("auth.login", {"ip": "127.0.0.1"}, "Signed in", "from 127.0.0.1"), ("updates.install", {"version": "2.0.0"}, "Update installed", "version 2.0.0"),
            ("ai.chat", {"provider": "openai", "model": "made-up-model", "mode": "tools", "tools": ["get_goals", "get_goals"], "seconds": 3.2}, "Asked the AI", "made-up-model, 2 lookups, 3 seconds"),
            ("mcp.get_lab_trend", {"test": "Made-up test", "outcome": "ok", "ms": 12, "chars": 900}, "AI app looked up lab trend", "test: Made-up test")]
    page.route("**/api/audit?*", lambda route: route.fulfill(json={"events": [
        {"at": time.time() - i, "actor": "user", "action": action, "detail": json.dumps(detail), "who": "Alex"} for i, (action, detail, _, _) in enumerate(said)]}))
    page = session.open("#/settings/log")
    assert page.locator(".log-what").all_inner_texts() == [what for _, _, what, _ in said]
    assert page.locator(".log-detail").all_inner_texts() == [detail for _, _, _, detail in said]
