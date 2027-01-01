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


def test_a_one_time_import_that_failed_doesnt_turn_into_a_finished_one(session):
    """healow's sign-in ends by itself after an hour, and the failure went with it: "Everything is up to date", with no records."""
    with_a_health_system(session.page, access_ended=True, last_sync_status="error", last_error="The source refused every request.", record_count=0)
    page = session.open("#/sources")
    says = page.locator("#view").inner_text()
    assert "The last import didn't work. Sign in again to try it again." in says and "Everything is up to date" not in says and "Imported" not in says
    assert "Updated" not in page.locator("#conn-con_made_up").inner_text()
    assert page.locator("#view .btn-primary:visible").all_inner_texts() == ["Sign in"]


def test_a_finished_import_stays_finished_when_its_access_ends_early(session):
    with_a_health_system(session.page, access_ended=True, status="needs_reauth", last_sync_status="error", record_count=435)
    page = session.open("#/sources")
    row = page.locator("#conn-con_made_up").inner_text()
    assert "Imported" in row and "didn't work" not in row and page.locator("#view .btn-primary:visible").count() == 0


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


def _held_back(page) -> list:
    """The first file sent stays on its way until it's let go: page.route's handler keeps the request here."""
    sent = []
    page.route("**/api/imports/file", lambda route: sent.append(route) if not sent else (sent.append(route), route.continue_()))
    return sent


def _asked(page) -> list[str]:
    """The browser's own "Leave site?", answered with staying."""
    asked = []
    page.on("dialog", lambda d: (asked.append(d.type), d.dismiss()))
    return asked


def _until(page, true) -> None:
    for _ in range(100):
        if true():
            return
        page.wait_for_timeout(50)
    raise AssertionError("It never came")


def _with_sam(server) -> tuple:
    """A second person here, who signs in with a password of their own."""
    c = seed(server, simulated=False)
    sam = c.post("/api/profiles", json={"name": "Sam", "relationship": "partner"}).json()["id"]
    code = c.post(f"/api/profiles/{sam}/invite").json()["code"]
    theirs = server.client()
    assert theirs.post("/api/invites/accept", json={"code": code, "password": SAMS, "accept_terms": True}).status_code == 200
    for seen in ("/api/onboarding/done", "/api/accounts/me/join-review/seen"):
        assert theirs.post(seen).status_code == 200
    return c, theirs


SAMS = "sam's own password"


def _session_of(browser, server, name: str, password: str) -> Session:
    s = Session(browser, server, sign_in=False)
    r = s.ctx.request.post(f"{server.url}/api/auth/login", data={"password": password, "account": name}, headers=CSRF)
    assert r.ok, r.text()
    s.signed_in = True
    return s


def _sign_in(page, name: str, password: str) -> None:
    if page.locator("[data-switch]").count():
        page.click("[data-switch]")
    if page.locator(".who-list").count():
        page.locator(".who-list [data-who]", has_text=name).click()
    page.fill("#l-pass", password)
    page.keyboard.press("Enter")
    page.wait_for_selector("#view:not([aria-busy]) h1")


def test_files_go_to_the_person_they_were_added_for_and_are_said_to_be_theirs(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    robin = c.post("/api/profiles", json={"name": "Robin", "relationship": "child"}).json()["id"]
    alex = next(x["id"] for x in c.get("/api/profiles").json()["profiles"] if x["name"] == "Alex")
    s = Session(browser, fresh_server)
    page = s.open("#/sources")
    sent = _held_back(page)
    _drop(page, ("one.json", "application/json", _condition("one")), ("bad.csv", "text/csv", b"a,b\n1,2"), ("three.json", "application/json", _condition("three")))
    _until(page, lambda: sent)
    page.click(".sidebar [data-action=profile]")
    page.click(f".popover [data-profile='{robin}']")
    page.wait_for_function("(id) => localStorage.getItem('syntropy-profile') === id", arg=robin)
    page.wait_for_selector("#view:not([aria-busy]) h1")
    sent[0].continue_()
    # Someone else's Sources is open, and says nothing of them: whose they were is said.
    page.locator(".toast", has_text="bad.csv wasn't added to Alex's records. Alex's Sources says why.").wait_for()
    assert page.locator("#imp-status").inner_text() == ""

    def theirs(who: str) -> set[str]:
        found = c.get("/api/connections", params={"profile": who}).json()["connections"]
        return {x["display_name"].removeprefix("Imported · ") for x in found} & {"one.json", "three.json"}
    assert theirs(alex) == {"one.json", "three.json"} and theirs(robin) == set()
    page.click(".sidebar [data-action=profile]")
    page.click(f".popover [data-profile='{alex}']")
    page.locator("#imp-status h2", has_text="1 of 3 files wasn't added").wait_for()
    s.close()
    c.close()


def test_locking_with_files_waiting_is_never_held_up_and_sends_no_more(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/sources")
    asked, sent = _asked(page), _held_back(page)
    page.click("#view h1")            # a browser only asks on a page someone has used
    _drop(page, *[(f"{n}.json", "application/json", _condition(n)) for n in ("one", "two", "three")])
    _until(page, lambda: sent)
    # Reloading by hand would lose them, so the browser asks.
    page.evaluate("setTimeout(() => location.reload())")
    _until(page, lambda: asked)
    assert asked == ["beforeunload"] and page.locator("#imp-status .src-file").count() == 3
    page.click("[data-action=logout]")
    page.wait_for_selector("#login-form")
    assert asked == ["beforeunload"] and page.locator("#view").count() == 0 and "one.json" not in page.inner_text("body")
    page.wait_for_timeout(500)
    assert len(sent) == 1
    _sign_in(page, "Alex", PASSWORD)
    page.wait_for_timeout(500)
    assert len(sent) == 1 and not {"two.json", "three.json"} & _sources(c)
    s.close()
    c.close()


def test_a_session_that_ends_takes_its_waiting_files_and_their_names_with_it(browser, fresh_server):
    c, theirs = _with_sam(fresh_server)
    s = _session_of(browser, fresh_server, "Alex", PASSWORD)
    page = s.page
    sent = []
    page.on("request", lambda r: sent.append(r.url) if r.url.endswith("/api/imports/file") else None)
    held = {"on": True}
    page.route(re.compile(r".*/api/imports/[^/?]+$"), lambda route: route.fulfill(json={"id": "made-up", "status": "running", "processed": 1500})
               if route.request.method == "GET" and held["on"] else route.fallback())
    page = s.open("#/sources")
    asked = _asked(page)
    page.click("#view h1")
    _drop(page, ("export.xml", "text/xml", EXPORT_XML.encode()), ("later.json", "application/json", _condition("later")))
    page.locator("#imp-status", has_text="1,500 samples processed").wait_for()
    # Signed out somewhere else while one waits. The next request finds out.
    s.ctx.clear_cookies()
    held["on"] = False
    page.wait_for_selector(".who-list, #login-form")
    page.evaluate("setTimeout(() => location.reload())")      # as the phone apps do, to sign in again
    page.wait_for_load_state("load")
    page.wait_for_selector(".who-list, #login-form")
    assert asked == [] and len(sent) == 1       # the export, before
    # And without a reload: whoever signs in next isn't told of someone else's files, nor sends them.
    _sign_in(page, "Alex", PASSWORD)
    page = s.open("#/sources")
    held["on"] = True
    _drop(page, ("export.xml", "text/xml", EXPORT_XML.replace("72", "73").encode()), ("private.json", "application/json", _condition("private")))
    page.locator("#imp-status", has_text="1,500 samples processed").wait_for()
    before = len(sent)
    s.ctx.clear_cookies()
    held["on"] = False
    page.wait_for_selector(".who-list, #login-form")
    page.wait_for_timeout(300)
    _sign_in(page, "Sam", SAMS)
    page.wait_for_timeout(1500)
    assert "private.json" not in page.inner_text("body") and len(sent) == before
    # The one who added them is told, once they're back.
    s.ctx.clear_cookies()
    page.evaluate("location.hash = '#/records'")
    page.wait_for_selector(".who-list, #login-form")
    _sign_in(page, "Alex", PASSWORD)
    page.locator(".toast", has_text="private.json wasn't added. Sources says why.").wait_for()
    page = s.open("#/sources")
    assert "You were signed out before it was added" in page.locator("#imp-status").inner_text()
    page.wait_for_timeout(500)
    assert len(sent) == before and "private.json" not in _sources(c)
    s.close()
    theirs.close()
    c.close()


def test_a_session_found_to_have_ended_by_another_page_holds_nothing_up(browser, fresh_server):
    seed(fresh_server, simulated=False).close()
    s = Session(browser, fresh_server)
    page = s.open("#/sources")
    asked, sent = _asked(page), _held_back(page)
    page.click("#view h1")
    _drop(page, *[(f"{n}.json", "application/json", _condition(n)) for n in ("one", "two")])
    _until(page, lambda: sent)
    s.ctx.clear_cookies()
    page.evaluate("location.hash = '#/records'")          # while the first file is still on its way
    page.wait_for_selector("#login-form")
    page.evaluate("window.__before = true; setTimeout(() => location.reload())")
    page.wait_for_function("() => !window.__before && document.querySelector('#login-form')")
    assert asked == [] and len(sent) == 1
    s.close()


def test_deleting_an_account_with_files_waiting_asks_nothing(browser, fresh_server):
    c, theirs = _with_sam(fresh_server)
    s = _session_of(browser, fresh_server, "Sam", SAMS)
    page = s.open("#/sources")
    asked, sent = _asked(page), _held_back(page)
    page.click("#view h1")
    _drop(page, *[(f"{n}.json", "application/json", _condition(n)) for n in ("one", "two")])
    _until(page, lambda: sent)
    page = s.open("#/settings/people")
    page.click("[data-action=delete-me]")
    page.fill("#del-pass", SAMS)
    page.click(".modal [data-save]")
    page.wait_for_selector(".who-list, #login-form")
    assert asked == [] and page.locator("#view").count() == 0 and len(sent) == 1
    s.close()
    theirs.close()
    c.close()


def test_a_phone_app_says_to_stay_while_files_are_on_their_way(browser, fresh_server):
    """Each of its pages opened from the menu ends when it's closed. In a browser they go on, so there's nothing to say."""
    c = seed(fresh_server, simulated=False)
    for agent, says in ((UA, 1), (None, 0)):
        s = Session(browser, fresh_server, width="phone", **({"user_agent": agent} if agent else {}))
        s.ctx.add_init_script(STAND_IN if agent else "")
        page = s.open("#/sources")
        sent = _held_back(page)
        _drop(page, (f"{says}.json", "application/json", _condition(f"n{says}")), ("bad.csv", "text/csv", b"a,b\n1,2"))
        _until(page, lambda sent=sent: sent)
        assert page.locator("#imp-status .src-stay").count() == says
        sent[0].continue_()
        page.locator("#imp-status h2", has_text="1 of 2 files wasn't added").wait_for()
        assert page.locator("#imp-status .src-stay").count() == 0
        s.close()
    c.close()


def test_an_app_that_keeps_the_page_is_told_how_many_files_are_left(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server, width="phone", user_agent=UA)
    s.ctx.add_init_script(STAND_IN.replace('"menu"]', '"menu", "unsent"]'))
    page = s.open("#/sources")
    told = lambda: [m for m in page.evaluate("window.__sent") if m["type"] == "unsent"]      # noqa: E731
    assert told() == []
    sent = _held_back(page)
    _drop(page, ("one.json", "application/json", _condition("n1")), ("bad.csv", "text/csv", b"a,b\n1,2"))
    _until(page, lambda: sent)
    assert [m["count"] for m in told()] == [2] and page.locator("#imp-status .src-stay").count() == 0
    sent[0].continue_()
    page.locator("#imp-status h2", has_text="1 of 2 files wasn't added").wait_for()
    assert [m["count"] for m in told()] == [2, 1, 0]
    assert [m.get("problem", "") for m in told()][:2] == ["", ""] and told()[-1]["problem"].startswith("bad.csv wasn't added to ")
    s.close()
    c.close()


def test_the_first_screens_keep_the_ticks_in_their_lists(browser, fresh_server):
    s = Session(browser, fresh_server, sign_in=False)
    page = s.open("#/")
    page.wait_for_selector("#s-name")
    ticks = page.locator(".check-list li").evaluate_all("(rows) => rows.map((r) => [getComputedStyle(r, '::before').content, getComputedStyle(r).listStyleType])")
    assert ticks == [['""', "none"]] * 3
    s.close()


# ---------------------------------------------------------------- Settings
def test_the_spreadsheet_is_the_one_chosen(session):
    page = session.open("#/settings/data")
    for name, kind in (("Workouts", "workouts"), ("Health journal", "events"), ("Records", "records")):
        page.select_option("#csv-kind", label=name)
        assert f"/api/export/csv?kind={kind}&" in page.locator("#csv-kind + a[download]").get_attribute("href")


def test_an_update_thats_been_found_can_still_be_checked_for_and_says_when_it_was(session):
    """A newer one can come out before the next daily check, and there was no way to ask."""
    page, out = session.page, {"version": "9.1.0"}
    real = session.page.request.get(f"{session.server.url}/api/system/updates").json()

    def answer(route):
        if route.request.method == "POST":
            out["version"] = "9.2.0"
        route.fulfill(json={**real, "available": True, "checked_at": time.time() - (5 * 3600 if out["version"] == "9.1.0" else 0),
                            "latest": {"version": out["version"], "url": "https://example.org", "notes": "", "published_at": None},
                            "method": {"kind": "app", "installs": True, "automatic": True}})
    page.route("**/api/system/updates*", answer)
    page.route("**/api/system/updates/check", answer)
    session.open("#/settings/general/updates")
    panel = page.locator(".upd-panel")
    panel.get_by_text("Syntropy Health 9.1.0 is available").wait_for()
    assert "Checked 5 hours ago" in panel.inner_text()
    assert panel.get_by_role("button").all_inner_texts() == ["Check now", "Install and restart"]
    panel.get_by_role("button", name="Check now").click()
    panel.get_by_text("Syntropy Health 9.2.0 is available").wait_for()
    assert "just now" in panel.inner_text() and session.errors == []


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


def test_a_records_request_asks_for_what_the_rule_gives_and_stays_on_the_page(browser, server):
    """Also with the list of health systems out of reach, which is when it's needed."""
    s = Session(browser, server)
    s.page.route("**/api/directory/featured*", lambda route: route.fulfill(status=503, json={"detail": "Not now"}))
    s.page.add_init_script("window.print = () => { window.__printed = document.querySelector('.print-letter')?.textContent; };")
    page = s.open("#/sources")
    page.locator("[data-action=add-ehr]").first.click()
    page.wait_for_selector(".modal #dir-q")
    assert "No matches" not in page.locator(".modal").inner_text()
    for way in ("import", "custom", "records"):
        assert page.locator(f".modal [data-action={way}]").first.is_visible(), way
    page.locator(".modal [data-action=records]").first.click()
    page.wait_for_selector("#rr-letter")
    sent = []
    page.on("request", lambda r: sent.append(r.url))
    kept = "JSON.stringify([{ ...localStorage }, { ...sessionStorage }])"
    before = page.evaluate(kept)
    page.fill("#rr-facility", "Lakeside Clinic")
    page.fill("#rr-contact", "pat@example.com")
    letter = page.locator("#rr-letter").inner_text()
    for needed in ("Lakeside Clinic", "pat@example.com", "45 CFR 164.524", "designated record set", "within 30 days", "reasonable, cost-based fee", "in writing"):
        assert needed in letter
    page.click("[data-action=print-letter]")
    assert "Lakeside Clinic" in page.evaluate("window.__printed")
    page.wait_for_timeout(300)
    assert sent == [] and page.evaluate(kept) == before
    # The iPhone app doesn't say when it has printed: closing the dialog takes the letter away, or the next printout is this one.
    assert page.locator(".print-letter").count() == 1
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    assert page.locator(".print-letter").count() == 0 and page.evaluate("document.body.classList.contains('printing-letter')") is False
    s.close()


def test_a_search_says_how_many_have_no_location(browser, server):
    s = Session(browser, server)
    s.page.route("**/api/directory?*", lambda route: route.fulfill(json={"total": 9, "as_typed": 9, "no_state": 7, "states": {"NY": 2}, "results": [
        {"id": "example", "name": "Example Clinic", "platform": "epic", "location": "Albany, NY", "available": True}]}))
    page = s.open("#/sources")
    page.locator("[data-action=add-ehr]").first.click()
    page.fill("#dir-q", "example")
    page.wait_for_function("() => /\\b7\\b/.test(document.querySelector('#dir-said').textContent)")
    s.close()


def _alerts(page) -> str:
    page.reload()
    page.wait_for_selector("#view:not([aria-busy])")
    page.locator(".topbar .alerts-btn").click()
    page.wait_for_selector(".popover")
    text = page.locator(".popover").inner_text()
    page.keyboard.press("Escape")
    page.unroute("**/api/connections?*")
    return text


@pytest.mark.parametrize("kind, days, told", [("ehr", 6, False), ("ehr", 8, True), ("wearable", 2, False), ("wearable", 4, True)])
def test_a_source_gone_quiet_is_an_alert_sooner_for_a_wearable(browser, server, kind, days, told):
    s = Session(browser, server)
    page = s.open("#/timeline")
    with_a_health_system(page, kind=kind, last_sync_at=time.time() - days * 86400)
    assert ("Lakeside Health last synced" in _alerts(page)) is told
    s.close()


def test_dismissing_what_a_source_wont_give_lasts_until_it_says_something_else(browser, server):
    s = Session(browser, server)
    page = s.open("#/timeline")
    refused, title = {"last_sync_status": "partial", "last_warnings": ["Medications: not allowed."]}, "Lakeside Health synced in part"
    with_a_health_system(page, **refused)
    page.reload()
    page.locator(".topbar .alerts-btn").click()
    with page.expect_response(lambda r: r.url.endswith("/alerts") and r.request.method == "POST" and "dismissed" in (r.request.post_data or "")):
        page.locator(".alert-item", has_text=title).locator("[data-dismiss]").click()
    page.unroute("**/api/connections?*")
    with_a_health_system(page, **{**refused, "last_sync_at": time.time() + 86400})      # the next day's sync, refused the same
    assert title not in _alerts(page)
    with_a_health_system(page, **{**refused, "last_warnings": ["Allergies: not allowed."]})
    assert title in _alerts(page)
    s.close()
