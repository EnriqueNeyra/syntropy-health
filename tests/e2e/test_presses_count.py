"""What someone presses, types or picks counts once, shows that it does, and is there again when they come back."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone

import pytest
from playwright.sync_api import expect

from tests import dicom_phantom as phantom
from tests.e2e.conftest import PASSWORD, Session, seed, sync_api
from tests.e2e.test_ask_browser import Model
from tests.e2e.test_scans_browser import BRIGHT
from tests.e2e.test_scans_page_browser import _add, open_scan, scans  # noqa: F401 - fixtures
from tests.e2e.test_stays_put import desk, of_sample, phone  # noqa: F401 - fixtures

expect = sync_api.expect


# ---------------------------------------------------------------- buttons

@pytest.mark.parametrize("where, button", [("#/records", "more"), ("#/timeline", "more")])
def test_a_button_is_held_while_what_it_started_is_on_its_way(desk, where, button):  # noqa: F811
    page = desk.open(where)
    press = page.locator(f"#view [data-action={button}]").first
    page.evaluate("""() => { const real = window.fetch; window.__asked = 0;
      window.fetch = async (u, o) => { if (/api\\/(records|timeline)/.test(String(u))) { window.__asked += 1; await new Promise((r) => setTimeout(r, 900)); } return real(u, o); }; }""")
    press.scroll_into_view_if_needed()
    press.evaluate("(b) => { b.click(); b.click(); }")
    assert press.evaluate("(b) => b.disabled && b.getAttribute('aria-busy') === 'true'")
    page.wait_for_timeout(1100)
    desk.settle()
    assert page.evaluate("window.__asked") == 1
    assert not desk.errors


def test_enter_is_the_dialogs_main_button_but_never_one_that_deletes(browser, fresh_server):
    seed(fresh_server).close()
    s = Session(browser, fresh_server)
    page = s.open("#/settings/people")
    page.get_by_role("button", name="Add a person").click()
    page.fill("#p-name", "Robin")
    page.press("#p-name", "Enter")
    expect(page.locator(".toast", has_text="Added Robin")).to_be_visible()
    s.open("#/settings/people")
    page.locator("[data-action=delete-me]").click()
    page.fill("#del-pass", PASSWORD)
    page.press("#del-pass", "Enter")
    page.wait_for_timeout(300)
    expect(page.locator("#del-pass")).to_be_visible()
    # The journal's own fields, which are in a form of their own.
    page.keyboard.press("Escape")
    s.open("#/journal")
    page.locator("#view [data-action=new]").first.click()
    page.get_by_text("Other", exact=True).last.click()
    page.fill(".modal [name=name]", "Haircut")
    page.press(".modal [name=name]", "Enter")
    expect(page.locator("#view").get_by_text("Haircut").first).to_be_visible()
    s.close()


# ---------------------------------------------------------------- dates and searches

def test_a_date_counts_once_it_is_whole(session):
    """A browser says a date changed at each digit of its year, starting with the year 2."""
    page = session.open("#/records")
    page.locator("[data-facet=date] .filter-btn").click()
    field = page.locator("[data-bound]").first
    field.wait_for()
    asked: list[str] = []
    page.on("request", lambda r: asked.append(r.url) if "/api/records" in r.url else None)
    for typed in ("0002-03-15", "0020-03-15", "0202-03-15", "2024-03-15"):
        field.evaluate("(f, v) => { f.focus(); f.dispatchEvent(new KeyboardEvent('keydown', { key: v.slice(-1), bubbles: true })); f.value = v; for (const e of ['input', 'change']) f.dispatchEvent(new Event(e, { bubbles: true })); }", typed)
    page.wait_for_timeout(300)
    assert not asked
    with page.expect_request("**/api/records*"):          # settled can be before it's asked
        field.evaluate("(f) => f.blur()")
    assert asked and all("2024-03-15" in u for u in asked if "00" in u and "03-15" in u)
    assert not session.errors


def test_every_search_finds_words_in_any_order_and_can_be_cleared(desk):  # noqa: F811
    page = desk.open("#/trends/labs")
    names = page.locator(".split-list .list-item")
    everything = names.count()
    page.fill("#tr-filter", "cholesterol ldl")
    found = names.all_inner_texts()
    assert found and all("LDL" in n for n in found), found
    page.locator(".split-list [data-clear-search], #tr-filter-wrap [data-clear-search]").first.click()
    assert names.count() == everything and page.input_value("#tr-filter") == ""
    assert not desk.errors


def test_a_search_that_finds_nothing_in_the_journal_offers_the_way_back(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    c.post("/api/journal", json={"start": f"{date.today()}T12:00:00-05:00", "event_type": "custom", "category": "other", "name": "Haircut"}).raise_for_status()
    c.close()
    session = Session(browser, fresh_server)
    page = session.open("#/journal?range=0")
    rows = page.locator("#view .jr-row")
    expect(rows).to_have_count(1)
    page.fill("#jr-q", "nothing like this")
    page.get_by_role("button", name="Clear filters").click()
    assert page.input_value("#jr-q") == ""
    expect(rows).to_have_count(1)
    assert not session.errors
    session.close()


# ---------------------------------------------------------------- the way back

def test_back_on_a_phone_is_to_the_list_as_it_was(phone):  # noqa: F811
    page = phone.open("#/trends/labs")
    page.fill("#tr-filter", "cholesterol")
    names = page.locator(".split-list .list-item").all_inner_texts()
    page.locator(".split-list .list-item").last.click()
    page.wait_for_timeout(300)
    page.go_back()
    page.wait_for_timeout(300)
    assert page.input_value("#tr-filter") == "cholesterol"
    assert page.locator(".split-list .list-item").all_inner_texts() == names


def test_a_journal_entry_on_the_timeline_opens_its_day(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    for day, name in (("2026-03-04", "Haircut"), ("2026-03-09", "Dentist")):
        c.post("/api/journal", json={"start": f"{day}T12:00:00-05:00", "event_type": "custom", "category": "other", "name": name}).raise_for_status()
    c.close()
    s = Session(browser, fresh_server)
    page = s.open("#/timeline")
    page.locator("#view").get_by_text("Haircut").first.click()
    expect(page).to_have_url(re.compile("#/journal"))
    expect(page.locator("#view .jr-row")).to_have_count(1)
    assert "from=2026-03-04&to=2026-03-04" in page.url and "Haircut" in page.locator("#view .jr-row").inner_text()
    assert not s.errors
    s.close()


def test_a_half_typed_question_is_there_on_the_way_back(browser, fresh_server):
    model = Model()
    c = seed(fresh_server, simulated=False)
    assert c.put("/api/ai/config", json={"provider": "local", "base_url": model.url, "model": "m"}).status_code == 200
    c.close()
    model.script += [{"text": "Fine."}, {"text": "Fine."}]
    s = Session(browser, fresh_server)
    page = s.open("#/ask")
    page.fill("#chat-text", "An earlier one")
    page.press("#chat-text", "Enter")
    page.locator("#chat-log").get_by_text("Fine.").first.wait_for()
    s.settle()
    page.click("#ask-new")
    page.fill("#chat-text", "How has my sleep")
    s.open("#/records")
    s.open("#/ask")
    assert page.input_value("#chat-text") == "How has my sleep" and page.locator("#chat-log").get_by_text("Fine.").count() == 0
    page.press("#chat-text", "Enter")
    page.locator("#chat-log").get_by_text("Fine.").first.wait_for()
    s.settle()
    s.open("#/records")
    s.open("#/ask")
    assert page.input_value("#chat-text") == ""
    assert not s.errors
    s.close()


def test_a_dialog_asked_for_in_the_address_doesnt_open_again_on_the_way_back(session):
    page = session.open("#/sources?add=ehr")
    page.locator(".modal, .drawer").first.wait_for()
    page.keyboard.press("Escape")
    page.locator(".overlay").wait_for(state="detached")
    session.open("#/records")
    page.go_back()
    expect(page).to_have_url(re.compile("#/sources"))
    session.settle()
    page.wait_for_timeout(300)
    assert not page.locator(".overlay").count()


# ---------------------------------------------------------------- dialogs over a page

def test_a_record_deleted_from_another_page_is_gone_from_that_page(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    assert c.post("/api/labs", json={"collected": "2026-09-12", "results": [{"test": "Zinc", "value": 80, "unit": "ug/dL"}]}).status_code == 200
    c.close()
    s = Session(browser, fresh_server)
    page = s.open("#/timeline")
    page.locator("#view").get_by_text("Zinc").first.click()
    page.locator(".drawer [data-delete]").click()
    page.locator(".modal [data-yes]").click()
    expect(page.locator("#view").get_by_text("Zinc")).to_have_count(0)
    assert not s.errors
    s.close()


def test_an_invitation_shows_on_the_person_however_its_dialog_is_closed(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    c.post("/api/profiles", json={"name": "Sam", "relationship": "child"}).raise_for_status()
    c.close()
    s = Session(browser, fresh_server)
    page = s.open("#/settings/people")
    page.get_by_role("button", name=re.compile("Sam")).last.click()
    page.get_by_role("menuitem", name="Invite").click()
    page.get_by_role("button", name="Create invitation").click()
    page.locator(".code-box").wait_for()
    page.keyboard.press("Escape")
    expect(page.locator(".person-row", has_text="Sam").get_by_text("Invited")).to_be_visible()
    assert page.url.endswith("#/settings/people")
    s.close()


def test_lab_results_can_be_typed_while_what_helps_with_them_is_out_of_reach(session):
    from tests.e2e.conftest import add_record
    page = session.open("#/records/labs")
    page.route("**/api/labs/catalog*", lambda r: r.abort())
    add_record(page, "Lab results")
    page.locator(".modal.lab-modal[data-loaded], .modal.lab-modal").first.wait_for()
    page.wait_for_timeout(500)
    assert page.locator(".modal.lab-modal").count() == 1
    page.fill("#lab-test-0", "Ferritin")
    assert page.input_value("#lab-test-0") == "Ferritin"
    session.errors.clear()          # the browser's own line about the request that failed


def test_only_an_address_that_was_checked_can_be_saved(browser, fresh_server):
    model = Model()
    c = seed(fresh_server, simulated=False)
    assert c.put("/api/ai/config", json={"provider": "local", "base_url": model.url, "model": "m"}).status_code == 200
    c.close()
    s = Session(browser, fresh_server)
    page = s.open("#/settings/ai")
    page.locator("[data-action=manage][data-id=local]").first.click()
    save = page.locator("[data-connect]")
    s.settle()
    if not page.locator("#local-url").is_visible():         # closed where this computer has an AI server of its own
        page.locator(".ai-more summary").click()
    expect(save).to_be_enabled()
    page.fill("#local-url", "http://192.0.2.1:9/v1")
    expect(save).to_be_disabled()
    page.fill("#local-url", model.url)
    page.press("#local-url", "Enter")
    expect(save).to_be_enabled()
    assert page.locator("#local-url").is_visible()          # and what was being filled in stays open
    # Changed again while it's being checked: what comes back is about the address before.
    held = []
    page.route("**/api/ai/local/check", lambda r: held.append(r))
    page.click("[data-check]")
    page.fill("#local-url", "http://192.0.2.1:9/v1")
    with page.expect_response("**/api/ai/local/check"):
        held[0].continue_()
    page.wait_for_timeout(200)
    expect(save).to_be_disabled()
    expect(page.locator("#local-status")).to_have_text("Check the address to see its models.")
    assert not s.errors
    s.close()


# ---------------------------------------------------------------- scans

def test_the_scans_someone_was_looking_through_are_there_on_the_way_back(open_scan):  # noqa: F811
    s = open_scan("head")
    page = s.open("#/scans?q=ct+chest")
    tiles = page.locator("#view a[href^='#/scans/']")
    assert tiles.count() == 1
    tiles.first.click()
    page.wait_for_selector(".scan-room")
    page.go_back()
    tiles.first.wait_for()
    s.settle()
    assert tiles.count() == 1 and page.url.endswith("#/scans?q=ct+chest")
    s.open("#/scans?q=nothing+like+it")
    page.get_by_role("button", name="Clear filters").click()
    assert tiles.count() == 5 and page.url.endswith("#/scans")


@pytest.mark.parametrize("address, says", [("kind=CT", "CT"), ("year=2024", "2024")])
def test_what_s_chosen_shows_however_few_scans_there_are(open_scan, address, says):  # noqa: F811
    """The address keeps it, and scans can have been deleted since: a list of one with no word that there are more."""
    def before(page):
        def few(route):
            answer = route.fetch()
            body = answer.json()
            route.fulfill(response=answer, json={**body, "studies": body["studies"][:3]})
        page.route(re.compile(r"/api/scans(\?|$)"), few)
    s = open_scan("head", before=before)
    page = s.open("#/scans")
    page.locator("#view a[href^='#/scans/']").first.wait_for()
    assert page.locator(".filters-row .filter-btn").count() == 0
    s.open(f"#/scans?{address}")
    expect(page.locator(".filters-row .filter-btn.on")).to_have_text(says)


def test_a_series_that_didn_t_come_can_be_asked_for_again(open_scan):  # noqa: F811
    broken = {"on": True}

    def before(page):
        page.route("**/volume*", lambda r: r.fulfill(status=500, body="{}") if broken["on"] else r.continue_())
        page.route("**/poster*", lambda r: r.abort() if broken["on"] else r.continue_())
    s = open_scan("chest", wait=False, before=before)
    again = s.page.locator(".scan-room").get_by_role("button", name="Try again")
    again.wait_for()
    broken["on"] = False
    again.click()
    expect(again).to_have_count(0)
    for _ in range(100):
        if s.page.evaluate(BRIGHT) > 1:
            break
        s.page.wait_for_timeout(100)
    assert s.page.evaluate(BRIGHT) > 1
    s.errors.clear()            # the browser's own lines about what failed at first


STOPS_PARTWAY = """() => { const real = window.fetch; window.fetch = (what, how) => String(what).includes('/volume')
  ? Promise.resolve(new Response(new ReadableStream({ start: (c) => c.enqueue(new Uint8Array(64)) }), { headers: { 'x-full-length': '100000' } }))
  : real(what, how); }"""


def test_a_download_that_stops_partway_says_so(open_scan):  # noqa: F811
    """The server goes on answering others, so nothing ends the wait but how long it is since anything came."""
    def before(page):
        page.clock.install()
        page.add_init_script(f"({STOPS_PARTWAY})()")
    s = open_scan("chest", wait=False, before=before)
    again = s.page.locator(".scan-room").get_by_role("button", name="Try again")
    waited = 0
    while not again.count() and waited < 60:
        s.page.clock.run_for(1_000)
        s.page.wait_for_timeout(40)         # for the rest of the page to be answered meanwhile
        waited += 1
    assert 25 <= waited <= 45
    s.errors.clear()


def test_a_deleted_scan_isn_t_what_back_leads_to(browser, fresh_server):
    c = seed(fresh_server)
    a, b = phantom.study("CT HEAD WO CONTRAST", "20240311", "A-1"), phantom.study("CT CHEST", "20240312", "A-2")
    _add(c, phantom.disc(phantom.ct_series(a, 2, "AXIAL", slices=4), phantom.ct_series(b, 2, "AXIAL", slices=4)))
    c.close()
    s = Session(browser, fresh_server)
    page = s.open("#/records")
    s.open("#/scans")
    page.locator("#view a[href^='#/scans/']").first.click()
    page.locator(".scan-room").wait_for()
    page.get_by_role("button", name="More").last.click()
    page.get_by_role("menuitem", name="Delete this scan").click()
    page.locator(".modal [data-yes]").click()
    tiles = page.locator("#view a[href^='#/scans/']")
    expect(tiles).to_have_count(1)
    page.go_back()
    s.settle()
    assert "deleted" not in page.locator("#view").inner_text() and not re.search(r"#/scans/.", page.url)
    s.close()


def test_a_bookmark_is_only_deleted_when_that_s_meant(open_scan):  # noqa: F811
    s = open_scan("chest")
    page = s.page
    page.locator("[data-action=mark]").first.click()
    page.locator(".modal [data-save]").click()
    mark = page.locator("[data-mark]")
    mark.first.wait_for()
    assert mark.count() == 1
    for sure, left in (("[data-no]", 1), ("[data-yes]", 0)):
        page.locator("[data-action=mark-more]").first.click()
        page.get_by_role("menuitem", name="Delete this bookmark").click()
        page.locator(f".modal {sure}").click()
        expect(mark).to_have_count(left)
    assert not s.errors


# ---------------------------------------------------------------- where the keyboard is, and what goes on without being looked at

def test_the_keyboard_stays_on_the_period_that_was_pressed(desk):  # noqa: F811
    for where in ("journal", "workouts"):
        page = desk.open(f"#/{where}")
        year = page.locator("[data-range='365']").first
        year.focus()
        page.keyboard.press("Enter")
        desk.settle()
        expect(page.locator("[data-range='365']").first).to_be_focused()


def test_the_test_that_was_open_is_in_view_on_the_way_back(desk):  # noqa: F811
    page = desk.open("#/trends/labs")
    rows = page.locator(".list-item[data-action=pick]")
    rows.last.click()
    desk.settle()
    chosen = rows.last.get_attribute("data-key")
    desk.open("#/records")
    page.go_back()
    desk.settle()
    row = page.locator(f'.list-item.selected[data-key="{chosen}"]')
    expect(row).to_be_in_viewport()


def test_one_look_without_an_answer_doesn_t_end_an_import(browser, server):
    s = Session(browser, server)
    page, looks = s.page, []

    def look(route):
        looks.append(1)
        if len(looks) == 1:
            route.abort()
        else:
            route.fulfill(json={"status": "completed", "result": {"clinical": {"inserted": 3}, "samples": 0, "workouts": 0, "journal": 0, "goals": 0, "chats": 0}})
    page.route("**/api/imports/archive", lambda r: r.fulfill(json={"job_id": "job1"}))
    page.route("**/api/imports/job1", look)
    s.open("#/settings/data")
    page.locator("#ar-file").set_input_files({"name": "everything.zip", "mimeType": "application/zip", "buffer": b"PK"})
    expect(page.locator("#ar-status")).to_contain_text("Added 3 records", timeout=15_000)
    assert len(looks) == 2
    s.close()


def test_an_archive_that_is_in_says_so_wherever_you_are_and_is_followed_on_the_way_back(browser, server):
    """Left while it came in, Your data never said how it went."""
    s = Session(browser, server)
    page, there = s.page, []
    page.route("**/api/imports/archive", lambda r: r.fulfill(json={"job_id": "job1"}))
    page.route("**/api/imports/job1", lambda r: r.fulfill(json={"status": "completed", "result": {"clinical": {"inserted": 3}, "samples": 0, "workouts": 0,
                                                               "journal": 0, "goals": 0, "chats": 0}} if there else {"status": "running"}))
    for back in (False, True):
        there.clear()
        s.open("#/settings/data")
        page.locator("#ar-file").set_input_files({"name": "everything.zip", "mimeType": "application/zip", "buffer": b"PK"})
        expect(page.locator("#ar-status")).to_contain_text("Importing everything.zip")
        page.evaluate("() => { location.hash = '#/journal'; }")
        page.locator("#jr-checkin .jr-mood").first.wait_for()
        if back:
            page.evaluate("() => { location.hash = '#/settings/data'; }")
            expect(page.locator("#ar-status")).to_contain_text("Importing everything.zip")
        there.append(1)
        if back:
            expect(page.locator("#ar-status")).to_contain_text("Added 3 records", timeout=15_000)
        else:
            expect(page.locator(".toast")).to_contain_text("everything.zip was imported", timeout=15_000)
    s.close()


def test_a_scan_being_deleted_says_so_and_stays_on_screen(open_scan):  # noqa: F811
    """The window went black without a word until thousands of files were gone."""
    s = open_scan("head")
    page, held = s.page, []
    page.route("**/api/scans/*", lambda r: held.append(r) if r.request.method == "DELETE" else r.continue_())
    page.get_by_role("button", name="More").last.click()
    page.get_by_role("menuitem", name="Delete this scan").click()
    page.locator(".modal [data-yes]").click()
    expect(page.locator("[role=status]:has-text('Deleting the scan…')")).to_be_visible()
    assert float(page.evaluate("() => getComputedStyle(document.querySelector('#view')).opacity")) > .4
    held[0].fulfill(status=500, json={"detail": "It couldn't be deleted."})
    expect(page.locator(".toast")).to_contain_text("It couldn't be deleted.")
    expect(page.locator(".scan-dark")).to_have_count(0)
    assert page.evaluate("() => { const v = document.querySelector('#view'); return !v.inert && !v.classList.contains('refreshing'); }")
    s.errors[:] = [e for e in s.errors if "500" not in e]


def test_a_page_left_while_its_scan_is_deleted_is_left(open_scan):  # noqa: F811
    """"Deleting the scan…" lay over the next page, and then that page was taken away for Scans."""
    s = open_scan("head")
    page, held = s.page, []
    page.route("**/api/scans/*", lambda r: held.append(r) if r.request.method == "DELETE" else r.continue_())
    page.get_by_role("button", name="More").last.click()
    page.get_by_role("menuitem", name="Delete this scan").click()
    page.locator(".modal [data-yes]").click()
    expect(page.locator("[role=status]:has-text('Deleting the scan…')")).to_be_visible()
    page.evaluate("() => { location.hash = '#/journal'; }")
    page.locator("#jr-checkin .jr-mood").first.wait_for()
    expect(page.locator(".scan-dark")).to_have_count(0)
    held[0].fulfill(json={"ok": True})
    expect(page.locator(".toast")).to_contain_text("Scan deleted")
    assert page.evaluate("location.hash").startswith("#/journal")


@pytest.mark.parametrize("reading", ["slow", "fails"])
def test_a_check_in_can_be_changed_again_right_after_its_saved(browser, fresh_server, reading):
    """What was pressed or typed while the entries were read again was lost, and if that failed the button stayed held for good."""
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page, held = s.page, []
    s.open("#/journal")
    page.locator(".jr-mood").nth(3).click()
    page.route("**/api/biometrics/events**", lambda r: held.append(r))
    page.click("[data-action='save-checkin']")
    expect(page.locator("#jr-checkin .card-head")).to_contain_text("Checked in at")
    page.locator(".jr-mood").nth(1).click()
    page.locator("#jr-quick-note").press_sequentially("A long walk")
    for r in held:
        r.continue_() if reading == "slow" else r.fulfill(status=500, json={"detail": "Not now."})
    page.unroute("**/api/biometrics/events**")
    page.wait_for_timeout(400)
    assert page.locator(".jr-mood[aria-checked=true]").inner_text() == page.locator(".jr-mood").nth(1).inner_text()
    assert page.locator("#jr-quick-note").input_value() == "A long walk"
    page.click("[data-action='save-checkin']:has-text('Update check-in')")
    expect(page.locator(".toast:has-text('Check-in updated')")).to_be_visible()
    expect(page.locator("[data-action='save-checkin']")).to_be_disabled()
    mine = [e for e in c.get("/api/biometrics/events", params={"view": "journal", "days": 1}).json()["events"] if e["event_type"] == "check_in"]
    assert [e["note"] for e in mine] == ["A long walk"]        # one check-in, changed
    c.close()
    s.close()


def test_a_check_in_can_be_begun_before_the_journal_is_here(browser, fresh_server):
    """The card waited for the entries, and the list below moved down once it came."""
    c = seed(fresh_server, simulated=False)
    c.post("/api/journal", json={"event_type": "check_in", "category": "stateOfMind", "name": "Check-in", "start": datetime.now(timezone.utc).isoformat(),
                                 "value": 1, "note": "Slept well", "details": {"energy": 3}}).raise_for_status()
    s = Session(browser, fresh_server)
    page, held = s.page, []
    page.route("**/api/biometrics/events**", lambda r: held.append(r))
    page.goto(f"{fresh_server.url}/#/journal")
    page.locator(".jr-mood").nth(1).click()
    save = page.locator("[data-action='save-checkin']")
    expect(page.locator(".jr-mood").nth(1)).to_have_attribute("aria-checked", "true")
    expect(save).to_be_disabled()           # not before it's known whether there is one today
    for r in held:
        r.continue_()
    page.unroute("**/api/biometrics/events**")
    expect(save).to_have_text("Update check-in")
    save.click()
    expect(page.locator(".toast:has-text('Check-in updated')")).to_be_visible()
    one, = [e for e in c.get("/api/biometrics/events", params={"view": "journal", "days": 1}).json()["events"] if e["event_type"] == "check_in"]
    assert (one["note"], one["metadata"]) == ("Slept well", {"energy": 3}) and one["value"] != 1      # the rest is as it was
    c.close()
    s.close()


CHECK_IN = {"event_type": "check_in", "category": "stateOfMind", "name": "Check-in", "value": 1, "note": "Slept well", "details": {"energy": 3, "stress": 2}}


def checkins(c):
    return [e for e in c.get("/api/biometrics/events", params={"view": "journal", "days": 1}).json()["events"] if e["event_type"] == "check_in"]


@pytest.mark.parametrize("away", ["another page", "reload", "changed elsewhere"])
def test_a_check_in_begun_early_keeps_the_rest_of_todays(browser, fresh_server, away):
    """Come back to, it held only what was picked: "Update check-in" then saved the day's energy, stress and note as empty."""
    c = seed(fresh_server, simulated=False)
    now = datetime.now(timezone.utc).isoformat()
    first = None if away == "changed elsewhere" else c.post("/api/journal", json={**CHECK_IN, "start": now}).raise_for_status()
    s = Session(browser, fresh_server)
    page, held = s.page, []
    page.route("**/api/biometrics/events**", lambda r: held.append(r) if first else r.continue_())
    page.goto(f"{fresh_server.url}/#/journal")
    page.locator(".jr-mood").nth(1).click()
    expect(page.locator(".jr-mood").nth(1)).to_have_attribute("aria-checked", "true")
    if not first:
        c.post("/api/journal", json={**CHECK_IN, "start": now}).raise_for_status()       # on their phone, say
    for r in held:
        r.continue_()
    page.unroute("**/api/biometrics/events**")
    if away == "another page":
        page.evaluate("() => { location.hash = '#/settings/general'; }")
        page.locator("#view h1:has-text('Settings')").wait_for()
        page.evaluate("() => { location.hash = '#/journal'; }")
    else:
        page.reload()
    expect(page.locator("#jr-quick-note")).to_have_value("Slept well")
    expect(page.locator(".jr-mood").nth(1)).to_have_attribute("aria-checked", "true")
    page.click("[data-action='save-checkin']:has-text('Update check-in')")
    expect(page.locator(".toast:has-text('Check-in updated')")).to_be_visible()
    one, = checkins(c)
    assert (one["note"], one["metadata"]) == ("Slept well", {"energy": 3, "stress": 2}) and one["value"] != 1
    # What was saved isn't laid over a later one.
    c.put(f"/api/journal/{one['id']}", json={**CHECK_IN, "start": now, "note": "Changed on the phone"}).raise_for_status()
    page.reload()
    expect(page.locator("#jr-quick-note")).to_have_value("Changed on the phone")
    c.close()
    s.close()


@pytest.mark.parametrize("mood", [0, 1])
def test_a_mood_and_a_note_from_before_the_journal_is_here_both_count(browser, fresh_server, mood):
    """Neutral, which is 0, went back to the saved one; and the note took the place of the saved one, which nobody had seen."""
    c = seed(fresh_server, simulated=False)
    c.post("/api/journal", json={**CHECK_IN, "start": datetime.now(timezone.utc).isoformat()}).raise_for_status()
    s = Session(browser, fresh_server)
    page, held = s.page, []
    page.route("**/api/biometrics/events**", lambda r: held.append(r))
    page.goto(f"{fresh_server.url}/#/journal")
    value = page.locator(".jr-mood").nth(2 if mood == 0 else 0).get_attribute("data-value")
    page.click(f".jr-mood[data-value='{value}']")
    page.locator("#jr-quick-note").press_sequentially("A long")
    for r in held:
        r.continue_()
    page.unroute("**/api/biometrics/events**")
    expect(page.locator("#jr-quick-note")).to_have_value("Slept well\nA long")
    page.keyboard.type(" walk")
    expect(page.locator("#jr-quick-note")).to_have_value("Slept well\nA long walk")
    expect(page.locator(f".jr-mood[data-value='{value}']")).to_have_attribute("aria-checked", "true")
    page.click("[data-action='save-checkin']")
    expect(page.locator(".toast:has-text('Check-in updated')")).to_be_visible()
    one, = checkins(c)
    assert (one["value"], one["note"], one["metadata"]) == (float(value), "Slept well\nA long walk", {"energy": 3, "stress": 2})
    c.close()
    s.close()


@pytest.mark.parametrize("known", ["loaded again", "being saved"])
def test_a_note_typed_on_before_the_entries_are_here_isnt_doubled(browser, fresh_server, known):
    """What was in the box already went under itself."""
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page, held = s.page, []
    s.open("#/journal")
    page.locator(".jr-mood").nth(1).click()
    note = page.locator("#jr-quick-note")
    note.press_sequentially("First words")
    if known == "being saved":
        page.route("**/api/journal**", lambda r: held.append(r))
        page.click("[data-action='save-checkin']")
        expect(page.locator("[data-action='save-checkin']")).to_have_attribute("aria-busy", "true")
        page.evaluate("() => { location.hash = '#/settings/general'; }")
        page.locator("#view h1:has-text('Settings')").wait_for()
        page.evaluate("() => { location.hash = '#/journal'; }")
    else:
        page.click("[data-action='save-checkin']")
        expect(page.locator(".toast:has-text('Checked in')")).to_be_visible()
        page.keyboard.press("Escape")
        note.focus()
        note.evaluate("(e) => e.setSelectionRange(e.value.length, e.value.length)")
        page.keyboard.type(", then a nap")
        page.route("**/api/biometrics/events**", lambda r: held.append(r))
        page.reload()
    expect(note).to_have_value("First words" if known == "being saved" else "First words, then a nap")
    note.focus()
    note.evaluate("(e) => e.setSelectionRange(e.value.length, e.value.length)")
    page.keyboard.type(", and more")
    for r in held:
        r.continue_()
    page.unroute("**/api/journal**" if known == "being saved" else "**/api/biometrics/events**")
    says = "First words, and more" if known == "being saved" else "First words, then a nap, and more"
    update = page.locator("[data-action='save-checkin']:has-text('Update check-in')")
    expect(update).to_be_enabled()
    expect(note).to_have_value(says)
    update.click()
    expect(page.locator(".toast:has-text('Check-in updated')")).to_be_visible()
    one, = checkins(c)
    assert one["note"] == says
    c.close()
    s.close()


@pytest.mark.parametrize("on_the_phone", ["checked in", "changed", "deleted"])
def test_a_page_left_open_saves_onto_what_a_phone_did_since(browser, fresh_server, on_the_phone):
    """It saved beside it, or over all of it, or was refused each time."""
    c = seed(fresh_server, simulated=False)
    now = datetime.now(timezone.utc).isoformat()
    before = None if on_the_phone == "checked in" else c.post("/api/journal", json={**CHECK_IN, "start": now}).raise_for_status().json()
    s = Session(browser, fresh_server)
    page = s.open("#/journal")
    page.locator("#jr-checkin .jr-mood").first.wait_for()
    if on_the_phone == "checked in":
        c.post("/api/journal", json={**CHECK_IN, "start": now}).raise_for_status()
        page.locator(".jr-mood").nth(3).click()
    elif on_the_phone == "changed":
        c.put(f"/api/journal/{before['id']}", json={**CHECK_IN, "start": now, "value": -1, "note": "From the phone", "details": {"energy": 1, "stress": 3}}).raise_for_status()
        page.locator("[data-field=energy][data-value='4']").click()
    else:
        c.delete(f"/api/journal/{before['id']}").raise_for_status()
        page.locator("[data-field=energy][data-value='4']").click()
    page.click("[data-action='save-checkin']")
    expect(page.locator(".toast.good")).to_be_visible()
    one, = checkins(c)
    got = (one["note"], one["metadata"].get("energy"), one["metadata"].get("stress"))
    assert got == {"checked in": ("Slept well", 3, 2), "changed": ("From the phone", 4, 3), "deleted": ("Slept well", 4, 2)}[on_the_phone]
    assert one["value"] == -1 if on_the_phone == "changed" else True
    c.close()
    s.close()


@pytest.mark.parametrize("phone", [True, False], ids=["the phone wrote one", "only here"])
@pytest.mark.parametrize("left", [False, True], ids=["stayed", "left and back"])
@pytest.mark.parametrize("first", ["", "Walked", "Walkd to work"], ids=["begun", "gone on with", "corrected"])
def test_a_note_typed_while_its_being_saved_is_all_there_once(browser, fresh_server, first, left, phone):
    """Under the phone's, and without what was corrected."""
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/journal")
    page.locator("#jr-checkin .jr-mood").first.wait_for()
    page.wait_for_timeout(300)
    page.locator(".jr-mood").nth(3).click()
    note = page.locator("#jr-quick-note")
    if first:
        note.fill(first)
    if phone:
        c.post("/api/journal", json={**CHECK_IN, "start": datetime.now(timezone.utc).isoformat(), "note": "Took ibuprofen at 9"}).raise_for_status()
    held, saves = [], lambda r: r.method in ("PUT", "POST") and "/api/journal" in r.url
    page.route("**/api/journal**", lambda r: held.append(r) if saves(r.request) and not held else r.continue_())
    with page.expect_request(saves):
        page.click("[data-action='save-checkin']")
    if left:
        page.evaluate("() => { location.hash = '#/timeline'; }")
        page.locator("#tl-q").wait_for()
        page.evaluate("() => { location.hash = '#/journal'; }")
        note.wait_for()
    note.fill("Walked to work")
    with page.expect_response(lambda r: saves(r.request)):
        held[0].continue_()
    says = "Took ibuprofen at 9\nWalked to work" if phone else "Walked to work"
    expect(note).to_have_value(says)
    page.click("[data-action='save-checkin']")
    expect(page.locator("[data-action='save-checkin']")).to_be_disabled()
    page.wait_for_timeout(300)
    one, = checkins(c)
    assert one["note"] == says
    c.close()
    s.close()


@pytest.mark.parametrize("on_the_phone", ["wrote a note", "added to the note", "changed the mood"])
def test_a_note_typed_here_goes_under_what_a_phone_wrote_since(browser, fresh_server, on_the_phone):
    """It took its place, unseen."""
    c = seed(fresh_server, simulated=False)
    now = datetime.now(timezone.utc).isoformat()
    first = on_the_phone != "wrote a note"
    before = c.post("/api/journal", json={**CHECK_IN, "start": now}).raise_for_status().json() if first else None
    s = Session(browser, fresh_server)
    page = s.open("#/journal")
    page.locator("#jr-checkin .jr-mood").first.wait_for()
    note = page.locator("#jr-quick-note")
    expect(note).to_have_value("Slept well" if first else "")
    page.wait_for_timeout(300)
    if not first:
        page.locator(".jr-mood").nth(3).click()
    note.focus()
    note.evaluate("(e) => e.setSelectionRange(e.value.length, e.value.length)")
    page.keyboard.type(". Walked to work" if first else "Walked to work")
    if on_the_phone == "wrote a note":
        c.post("/api/journal", json={**CHECK_IN, "start": now, "note": "Took ibuprofen at 9"}).raise_for_status()
    else:
        c.put(f"/api/journal/{before['id']}", json={**CHECK_IN, "start": now, **({"note": "Slept well, headache at noon"} if on_the_phone == "added to the note" else {"value": -1})}).raise_for_status()
    page.click("[data-action='save-checkin']")
    expect(page.locator(".toast.good")).to_be_visible()
    says = {"wrote a note": "Took ibuprofen at 9\nWalked to work", "added to the note": "Slept well, headache at noon\n. Walked to work",
            "changed the mood": "Slept well. Walked to work"}[on_the_phone]
    one, = checkins(c)
    assert one["note"] == says
    expect(note).to_have_value(says)
    c.close()
    s.close()


def test_past_midnight_the_card_is_the_new_days(browser, fresh_server):
    """It still showed yesterday's as chosen, and a note typed then couldn't be saved."""
    c = seed(fresh_server, simulated=False)
    c.post("/api/journal", json={**CHECK_IN, "start": datetime.now(timezone.utc).isoformat()}).raise_for_status()
    s = Session(browser, fresh_server)
    page = s.page
    page.clock.install()
    s.open("#/journal")
    expect(page.locator("#jr-checkin .jr-mood.active")).to_have_count(1)
    page.locator("[data-field=energy][data-value='4']").click()       # begun, and not saved
    page.clock.fast_forward("24:00:00")
    expect(page.locator("#jr-checkin .jr-mood.active")).to_have_count(0)
    expect(page.locator("#jr-quick-note")).to_have_value("")
    expect(page.locator("[data-field=energy][data-value='4']")).to_have_attribute("aria-checked", "true")
    expect(page.locator("[data-action='save-checkin']")).to_have_text("Save check-in")
    c.close()
    s.close()


@pytest.mark.parametrize("meanwhile", ["changed", "left"])
def test_a_check_in_changed_or_left_while_its_being_saved_is_saved_once(browser, fresh_server, meanwhile):
    """The held button could be pressed again after another choice, and the day had two check-ins."""
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page, held = s.page, []
    s.open("#/journal")
    page.locator(".jr-mood").nth(3).click()
    page.route("**/api/journal**", lambda r: held.append(r))
    save = page.locator("[data-action='save-checkin']")
    save.click()
    expect(save).to_have_attribute("aria-busy", "true")
    if meanwhile == "left":
        page.evaluate("() => { location.hash = '#/settings/general'; }")
        page.locator("#view h1:has-text('Settings')").wait_for()
        page.evaluate("() => { location.hash = '#/journal'; }")
        page.locator(".jr-mood").first.wait_for()
    page.locator(".jr-mood").nth(1).click()
    page.locator("#jr-quick-note").press_sequentially("Tired")
    expect(save).to_be_disabled()
    assert len(held) == 1
    held[0].continue_()
    page.unroute("**/api/journal**")
    expect(save).to_have_text("Update check-in")
    expect(save).to_be_enabled()
    assert page.locator("#jr-quick-note").input_value() == "Tired"
    save.click()
    expect(page.locator(".toast:has-text('Check-in updated')")).to_be_visible()
    one, = checkins(c)
    assert one["note"] == "Tired" and one["value"] == float(page.locator(".jr-mood").nth(1).get_attribute("data-value"))
    c.close()
    s.close()


def test_a_period_with_nothing_in_it_isnt_said_to_be_all_there_is(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    long_ago = "range=custom&from=1999-01-01&to=1999-02-01"
    s.open(f"#/journal?{long_ago}".replace("range=custom&", ""))
    expect(s.page.locator("#jr-body")).to_contain_text("Nothing logged yet")
    c.post("/api/journal", json={"event_type": "note", "category": "notes", "name": "Note", "start": "2024-03-01T08:00:00Z"}).raise_for_status()
    s.page.reload()
    expect(s.page.locator("#jr-body")).to_contain_text("Nothing in this range")
    s.close()
    c.close()


def test_workouts_kinds_have_their_place_from_the_start(browser, server):
    """On a phone the menu came in with the list, a line above it, and moved it down."""
    s = Session(browser, server, width="phone")
    page, held = s.page, []
    page.route("**/api/biometrics/**", lambda r: held.append(r))
    page.goto(f"{server.url}/#/workouts")
    menu = page.get_by_label("Kind of workout")
    expect(menu).to_be_visible()
    top = page.locator("#wk-body").bounding_box()["y"]
    for r in held:
        r.continue_()
    page.unroute("**/api/biometrics/**")
    expect(page.locator(".wk-row").first).to_be_visible()
    assert menu.is_enabled() and abs(page.locator("#wk-body").bounding_box()["y"] - top) < 1
    s.close()


def test_a_page_whose_code_is_still_coming_isnt_empty(browser, server):
    s = Session(browser, server)
    page, held = s.page, []
    s.open("#/overview")
    page.route("**/views/scans.js*", lambda r: held.append(r))
    page.evaluate("() => { location.hash = '#/scans'; }")
    expect(page.locator("#view .skeleton").first).to_be_visible()
    held[0].continue_()
    expect(page.locator("#view h1")).to_have_text("Scans")
    expect(page.locator("#view .skeleton")).to_have_count(0)
    s.close()


@pytest.mark.parametrize("where", ["browser", "a page not opened yet", "something keeps the page", "desktop app"])
def test_a_browser_taken_off_the_paired_ones_is_asked_for_a_code(browser, server, where):
    """It was asked for the password, which couldn't let it in, and then sent to where phones are paired."""
    more = {"user_agent": "Mozilla/5.0 (Macintosh) Safari/605.1.15 SyntropyHealthDesktop/9.9.9 (Mac)"} if where == "desktop app" else {}
    s = Session(browser, server, **more)
    page, loads = s.page, []
    if where == "a page not opened yet":
        page.route("**/js/views/timeline.js", lambda r: r.fulfill(status=401, json={"detail": "This device isn't paired with this server.", "unpaired": True}))
    s.open("#/journal")
    page.on("load", lambda _: loads.append(1))
    page.route("**/api/**", lambda r: r.fulfill(status=401, json={"detail": "This device isn't paired with this server.", "unpaired": True}))
    if where != "something keeps the page":
        page.route(f"{server.url}/", lambda r: r.fulfill(content_type="text/html", body="<h1>Pair this browser</h1>"))
    page.evaluate("(to) => { location.hash = to; }", "#/timeline" if where == "a page not opened yet" else "#/records")
    if where == "something keeps the page":
        page.wait_for_timeout(2500)
        assert len(loads) == 1         # not round and round
    else:
        expect(page.locator("h1")).to_have_text("Unlock" if where == "desktop app" else "Pair this browser")      # the desktop app has a page of its own
    s.errors[:] = []
    s.close()
