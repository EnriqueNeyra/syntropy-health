"""Adding lab results from a report, as a person does: drop a file, check the rows beside the page, correct one, save, see them everywhere, open the original."""
from __future__ import annotations

import base64
import json
import re

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import CSRF, Session, add_record, seed
from tests.e2e.test_ask_browser import Model
from tests.test_lab_report import pdf, two_columns

REPORT = two_columns()


def shown(page) -> list[str]:
    return [i.input_value() for i in page.locator(".lab-row [data-k=test]").all()]


def row_of(page, test: str):
    """The row of a test, once it's there. A box's contents aren't in the page's source, so no selector finds them."""
    for _ in range(100):
        if test in (names := shown(page)):
            return page.locator(".lab-row").nth(names.index(test))
        page.wait_for_timeout(100)
    raise AssertionError(f"no row for {test}, only {names}")


def drop_on(page, selector, name="report.pdf", data=REPORT, kind="application/pdf"):
    transfer = page.evaluate_handle("""([data, name, type]) => {
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      const dt = new DataTransfer();
      dt.items.add(new File([bytes], name, { type }));
      return dt;
    }""", [base64.b64encode(data).decode(), name, kind])
    page.dispatch_event(selector, "dragover", {"dataTransfer": transfer})
    page.dispatch_event(selector, "drop", {"dataTransfer": transfer})


def box_of(page, selector=".modal.lab-modal"):
    page.wait_for_timeout(300)      # past the opening animation
    return page.evaluate("(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round); }", selector)


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_report_dropped_on_sources_ends_up_everywhere_and_stays_with_its_results(browser, fresh_server, width):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server, width=width)
    page = s.open("#/sources")
    drop_on(page, "[data-drop]")
    page.click(".modal [data-kind=lab]")
    page.wait_for_selector(".lab-panes.lab-both")
    page.wait_for_selector(".lab-page img")

    # The page and the rows are both there: side by side, or the page on top.
    a, b = page.evaluate("[...document.querySelectorAll('.lab-source, .lab-review')].map((e) => { const r = e.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; })")
    assert (b["left"] >= a["right"] - 1) if width == "desktop" else (b["top"] >= a["bottom"] - 1)
    assert page.locator(".lab-row").count() == 4
    assert page.locator("#lab-date").input_value() == "2026-09-12"

    # Choosing a row points out its line on the page.
    # A name the lab shortens is shown as the test it's filed under, with what was printed under it.
    row = row_of(page, "White blood cells")
    assert "Printed as WBC" in row.inner_text()
    value = row.locator("[data-k=value]")
    value.click()
    assert page.locator(".lab-mark").count() == 1

    # Correct it, and save.
    value.fill("5.9")
    value.press("Tab")
    page.locator("[data-save]").click()

    # Saving lands on what was added, with the way back to the original.
    page.wait_for_selector("#rec-added")
    page.wait_for_selector("#rec-list .list-item")
    assert "4 results" in page.locator("#rec-added").inner_text() and "Sep 12, 2026" in page.locator("#rec-added").inner_text()
    assert page.locator("#rec-list .list-item").count() == 4

    # In the record, in Trends and on the Overview, with the correction, without a reload.
    saved = {r["title"]: r for r in c.get("/api/records", params={"category": "labs", "since": "2026-09-12", "until": "2026-09-12"}).json()["items"]}
    assert saved["White blood cells"]["value_num"] == 5.9 and saved["White blood cells"]["code"] == "6690-2"
    page.evaluate("location.hash = '#/trends/labs'")
    page.wait_for_selector("#tr-list .list-item")
    listed = page.locator("#tr-list").inner_text()
    assert "Sodium" in listed and "5.9" in listed

    # The original opens from a result. In a browser it's the file itself.
    record = c.get("/api/records", params={"category": "labs", "q": "Sodium"}).json()["items"][0]
    page.evaluate("location.hash = '#/records/labs'")
    page.wait_for_selector("#rec-list .list-item")
    page.locator("#rec-list .list-item", has_text="Sodium").first.click()
    page.wait_for_selector(".drawer a[target=_blank]")
    href = page.locator(".drawer a[target=_blank]").get_attribute("href")
    opened = page.context.request.get(fresh_server.url + href)
    assert opened.status == 200 and opened.body() == REPORT
    assert record["id"] in href
    assert "Read from" in page.locator(".drawer").inner_text()
    assert s.errors == []
    s.close()
    c.close()


def test_the_dialog_doesnt_move_as_it_loads_or_as_the_tabs_change(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/records/labs")
    add_record(page, "Lab results")
    page.wait_for_selector(".modal.lab-modal")
    typed = box_of(page)
    page.locator("[data-mode=report]").click()
    assert box_of(page) == typed
    page.wait_for_selector(".lab-drop")
    page.locator("#lab-file").set_input_files({"name": "report.pdf", "mimeType": "application/pdf", "buffer": REPORT})
    page.wait_for_selector(".lab-panes.lab-both")
    assert box_of(page) == typed
    # The page's room is kept before its picture is decoded, so the panes don't shift either.
    assert page.evaluate("document.querySelector('.lab-page').style.aspectRatio") != ""
    page.locator("[data-mode=type]").click()
    assert box_of(page) == typed
    assert page.locator(".lab-source").is_hidden() and page.locator(".lab-row").count() == 4
    assert s.errors == []
    s.close()
    c.close()


def test_results_already_on_file_are_pointed_out_and_left_out(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    r = c.post("/api/labs", json={"collected": "2026-09-12", "lab": "Earlier", "results": [{"test": "Glucose", "loinc": "2345-7", "value": 92, "unit": "mg/dL"}, {"test": "Sodium", "value": 139, "unit": "mmol/L"}]})
    assert r.status_code == 200
    s = Session(browser, fresh_server)
    page = s.open("#/records/labs")
    add_record(page, "Lab report")
    page.wait_for_selector(".lab-drop")
    page.locator("#lab-file").set_input_files({"name": "report.pdf", "mimeType": "application/pdf", "buffer": REPORT})
    page.wait_for_selector(".lab-panes.lab-both")
    glucose = row_of(page, "Glucose")
    sodium = row_of(page, "Sodium")
    assert "Already on file" in glucose.inner_text() and "lab-left-out" in glucose.get_attribute("class")
    assert "another result" in sodium.inner_text() and "lab-left-out" not in sodium.get_attribute("class")
    assert page.locator("[data-save]").inner_text() == "Save 3 results"
    glucose.locator("[data-keep]").click()
    assert page.locator("[data-save]").inner_text() == "Save 4 results"
    row_of(page, "Glucose").locator("[data-keep]").click()
    assert page.locator("[data-save]").inner_text() == "Save 3 results"
    # Changing the day asks again: on another day, nothing's on file.
    page.locator("#lab-date").fill("2026-09-11")
    page.locator("#lab-date").press("Tab")
    page.locator("[data-on-file]").first.wait_for(state="detached")
    assert page.locator("[data-save]").inner_text() == "Save 4 results"
    assert s.errors == []
    s.close()
    c.close()


def test_a_file_chosen_while_the_dialog_loads_is_read(browser, fresh_server):
    """A file picker hands its choice to the box it was opened from, so the rest of the dialog loading mustn't put a new
    box in its place: the choice would go nowhere. CI caught it as a test that chose a file the moment the box appeared."""
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/records/labs")
    held = []
    page.route("**/api/labs/reader", lambda route: held.append(route))
    add_record(page, "Lab report")
    page.wait_for_selector(".lab-drop")
    page.evaluate("window.picker = document.querySelector('#lab-file')")     # the person opens the picker
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(50)
    held[0].continue_()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-drop", state="attached")        # loaded
    page.evaluate("""(data) => {
      const dt = new DataTransfer();
      dt.items.add(new File([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], "report.pdf", { type: "application/pdf" }));
      window.picker.files = dt.files;
      window.picker.dispatchEvent(new Event("change", { bubbles: true }));
    }""", base64.b64encode(REPORT).decode())
    page.wait_for_selector(".lab-panes.lab-both")
    assert page.locator(".lab-row").count() == 4
    assert s.errors == []
    s.close()
    c.close()


def rows_pdf(*rows, date="Date Collected: Sep 12, 2026") -> bytes:
    cells = [(40, 750, date)] if date else []
    for i, row in enumerate(rows):
        cells += [(40 + dx, 700 - i * 14, text) for dx, text in zip((0, 150, 200, 280), row)]
    return pdf([cells])


PAGE_ONE = rows_pdf(("Glucose", "92", "mg/dL", "70-99"), ("Sodium", "141", "mmol/L", "136-145"))
PAGE_TWO = rows_pdf(("Lymphs", "48", "%", "20-45"), ("Lymphs (Absolute)", "2.7", "x10E3/uL", "0.7-3.1"), ("Glucose", "92", "mg/dL", "70-99"), date=None)


def open_report_dialog(browser, fresh_server, *files):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/records/labs")
    add_record(page, "Lab report")
    page.wait_for_selector(".lab-drop")
    if files:
        page.locator("#lab-file").set_input_files([{"name": name, "mimeType": "application/pdf", "buffer": data} for name, data in files])
        page.wait_for_selector(".lab-panes.lab-both")
    return c, s, page


def test_several_files_chosen_together_are_one_report(browser, fresh_server):
    c, s, page = open_report_dialog(browser, fresh_server, ("page 1.pdf", PAGE_ONE), ("page 2.pdf", PAGE_TWO))
    page.locator(".lab-page").nth(1).wait_for()
    assert "2 files" in page.locator(".lab-pages-head").inner_text()
    # Every page's rows, each test once: the second page repeats the first's glucose.
    assert shown(page) == ["Glucose", "Sodium", "Lymphocytes %", "Lymphocytes (absolute)"]
    assert page.locator("#lab-date").input_value() == "2026-09-12"          # the first page says the day for both
    # A row from the second file points at the second page.
    row_of(page, "Lymphocytes %").locator("[data-k=value]").click()
    assert page.locator(".lab-page[data-page='1'] .lab-mark").count() == 1
    page.locator("[data-save]").click()
    page.wait_for_selector("#rec-added")
    saved = {r["title"]: r for r in c.get("/api/records", params={"category": "labs", "since": "2026-09-12", "until": "2026-09-12"}).json()["items"]}
    assert {saved["Lymphocytes %"]["code"], saved["Lymphocytes (absolute)"]["code"]} == {"736-9", "731-0"}
    one = c.get(f"/api/records/{saved['Sodium']['id']}").json()
    assert [f["name"] for f in one["files"]] == ["page 1.pdf", "page 2.pdf"]
    assert s.errors == []
    s.close()
    c.close()


def test_a_server_that_can_be_a_gateway_is_asked_about_before_it_reads_a_report(browser, fresh_server):
    """Nobody had asked the server where its model runs when the dialog opened, so nothing was asked of the person either."""
    model = Model()
    model.owner = "openai"
    c = seed(fresh_server, simulated=False)
    assert c.put("/api/ai/config", json={"provider": "local", "base_url": model.url, "model": "m", "label": "Gateway"}).status_code == 200
    s = Session(browser, fresh_server)
    page = s.open("#/records/labs")
    add_record(page, "Lab report")
    page.wait_for_selector(".lab-modal[data-loaded]")
    page.locator("#lab-file").set_input_files([{"name": "page 1.pdf", "mimeType": "application/pdf", "buffer": PAGE_ONE}])
    page.wait_for_selector(".lab-panes.lab-both")
    with page.expect_response(lambda r: r.request.method == "GET" and "/api/ai/config" in r.url):
        page.locator("[data-read=ai]").click()
    page.wait_for_selector(f"#toasts .toast:has-text('Gateway ({model.host})')")
    page.locator("[data-read=ai]").click()
    page.wait_for_selector(f".modal:has-text('Send your questions to Gateway ({model.host})?')")
    assert model.bodies == []
    assert not [e for e in s.errors if "400" not in e], s.errors
    s.close()
    c.close()


def test_an_ai_app_on_the_computer_is_offered_to_read_every_file_and_where_it_differs_is_shown(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    here = [c.post("/api/labs/extract", files={"file": (name, data, "application/pdf")}).json() for name, data in (("page 1.pdf", PAGE_ONE), ("page 2.pdf", PAGE_TWO))]
    s = Session(browser, fresh_server)
    page = s.open("#/records/labs")
    asked = []

    def extract(route):
        body = route.request.post_data_buffer
        if b'name="method"\r\n\r\nai' not in body:
            return route.continue_()
        read = here[1 if b"page 2.pdf" in body else 0]
        asked.append("page 2.pdf" if read is here[1] else "page 1.pdf")
        rows = [dict(r) for r in read["results"]]
        if read is here[0]:
            # Claude Code read the first page's sodium another way than this computer did.
            rows[1].update(value=rows[1]["value"] + 100, unsure=["value"], read_here=str(rows[1]["value"]))
        route.fulfill(json={**read, "results": rows, "read_as": "text"})
    page.route("**/api/ai/config", lambda route: route.fulfill(json={
        "configured": True, "provider": "agent", "kind": "agent", "label": "Claude Code", "sends_elsewhere": True, "cloud_ack": True,
        "vendor_name": "Anthropic", "vendor_key": "agent:claude"}) if route.request.method == "GET" else route.continue_())
    page.route("**/api/labs/extract", extract)
    add_record(page, "Lab report")
    page.wait_for_selector(".lab-modal[data-loaded]")
    assert "Claude Code is usually better with blurry photos" in page.locator(".lab-modal").inner_text()
    page.locator("#lab-file").set_input_files([{"name": name, "mimeType": "application/pdf", "buffer": data} for name, data in (("page 1.pdf", PAGE_ONE), ("page 2.pdf", PAGE_TWO))])
    page.wait_for_selector(".lab-panes.lab-both")
    before = shown(page)
    page.locator("[data-read=ai]", has_text="Read with Claude Code").click()
    page.locator("[data-read-here]").wait_for()
    assert sorted(asked) == ["page 1.pdf", "page 2.pdf"], "every file is read again, not only the first"
    assert shown(page) == before
    first = page.locator(".lab-row").nth(1)
    assert first.locator("[data-read-here]").inner_text().strip() == f"This computer read {here[0]['results'][1]['value']}: check the result."
    assert "lab-unsure" in first.locator("[data-k=value]").get_attribute("class")
    assert page.locator("[data-read-here]").count() == 1 and page.locator(".lab-page").count() == 2
    # Looking at it and correcting it settles it.
    first.locator("[data-k=value]").fill(str(here[0]["results"][1]["value"]))
    first.locator("[data-k=unit]").click()
    assert "lab-unsure" not in first.locator("[data-k=value]").get_attribute("class")
    assert s.errors == []
    s.close()
    c.close()


def test_pages_can_be_added_to_what_was_read(browser, fresh_server):
    c, s, page = open_report_dialog(browser, fresh_server, ("page 1.pdf", PAGE_ONE))
    row = row_of(page, "Glucose").locator("[data-k=value]")
    row.fill("93")                                                          # a correction made before the next page arrives
    row.press("Tab")
    page.locator("#lab-more").set_input_files({"name": "page 2.pdf", "mimeType": "application/pdf", "buffer": PAGE_TWO})
    page.locator(".lab-page").nth(1).wait_for()
    page.locator(".lab-pages-head", has_text="2 files").wait_for()
    assert shown(page)[:2] == ["Glucose", "Sodium"] and "Lymphocytes %" in shown(page)
    assert row_of(page, "Glucose").locator("[data-k=value]").input_value() == "93"
    # Choosing another starts over.
    page.locator("#lab-file").set_input_files({"name": "page 2.pdf", "mimeType": "application/pdf", "buffer": PAGE_TWO})
    page.locator(".lab-pages-head", has_text="page 2.pdf").wait_for()
    assert "Sodium" not in shown(page)
    assert s.errors == []
    s.close()
    c.close()


def test_pages_that_cant_be_read_leave_the_report_thats_open(browser, fresh_server):
    c, s, page = open_report_dialog(browser, fresh_server, ("page 1.pdf", PAGE_ONE))
    row = row_of(page, "Glucose").locator("[data-k=value]")
    row.fill("93")
    row.press("Tab")
    before = shown(page)
    page.locator("#lab-more").set_input_files({"name": "notes.txt", "mimeType": "text/plain", "buffer": b"hello"})
    page.wait_for_selector("#toasts .toast:has-text('PDF or a photo')")
    assert shown(page) == before and row.input_value() == "93"
    assert page.locator(".lab-page").count() == 1 and "page 1.pdf" in page.locator(".lab-pages-head").inner_text()
    page.locator("[data-save]").click()
    page.wait_for_selector("#rec-added")
    assert not [e for e in s.errors if "400" not in e], s.errors        # the browser logs the 400 it was told
    s.close()
    c.close()


def test_a_test_is_chosen_from_a_list_that_knows_what_labs_call_it(browser, fresh_server):
    c, s, page = open_report_dialog(browser, fresh_server)
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    name = page.locator(".lab-row [data-k=test]").first
    name.click()
    name.press_sequentially("lymphs")
    page.wait_for_selector("#lab-picker .lab-pick")
    assert [o.inner_text().split("\n")[0] for o in page.locator("#lab-picker .lab-pick").all()] == ["Lymphocytes (absolute)", "Lymphocytes %"]
    # The list is the app's own, one row after another with nothing between them, and inside the window.
    tops = page.evaluate("[...document.querySelectorAll('#lab-picker .lab-pick')].map((o) => { const r = o.getBoundingClientRect(); return [r.top, r.bottom]; })")
    assert abs(tops[1][0] - tops[0][1]) < 3
    assert page.locator("datalist").count() == 0
    name.press("ArrowDown")
    name.press("ArrowDown")
    name.press("Enter")
    page.wait_for_selector("#lab-picker", state="detached")
    page.wait_for_selector(".lab-row[data-loinc='736-9']")
    row = page.locator(".lab-row").first
    assert row.locator("[data-k=test]").input_value() == "Lymphocytes %" and row.locator("[data-k=unit]").input_value() == "%"
    assert page.evaluate("document.activeElement.dataset.k") == "value"      # on to the result, in the same row
    assert page.evaluate("document.activeElement.closest('.lab-row').dataset.i") == "0"
    # By the mouse, in another row; and Escape closes the list and not the dialog.
    second = page.locator(".lab-row [data-k=test]").nth(1)
    second.click()
    second.press_sequentially("a1c")
    page.locator("#lab-picker .lab-pick", has_text="Hemoglobin A1c").click()
    assert second.input_value() == "Hemoglobin A1c"
    third = page.locator(".lab-row [data-k=test]").nth(2)
    third.click()
    third.press_sequentially("chol")
    page.wait_for_selector("#lab-picker .lab-pick")
    third.press("Escape")
    page.wait_for_selector("#lab-picker", state="detached")
    assert page.locator(".modal.lab-modal").is_visible()
    # On a slow connection, the answer about the test just chosen comes while the next one is being typed: its list stays.
    held = []
    page.route("**/api/labs/on-file", lambda route: held.append(route))
    second.fill("ferr")
    page.locator("#lab-picker .lab-pick", has_text="Ferritin").first.click()
    third.click()
    third.fill("")
    third.press_sequentially("chol")
    page.evaluate("document.querySelector('.lab-row').dataset.old = 'yes'")
    for route in held:
        route.continue_()
    page.unroute("**/api/labs/on-file")
    page.wait_for_selector(".lab-row:not([data-old]):first-child")
    assert page.locator("#lab-picker .lab-pick").count() and third.input_value() == "chol"
    assert third.evaluate("(f) => f === document.activeElement && f.getAttribute('aria-expanded') === 'true'")
    third.press("Escape")
    # A name that's no common test stays as typed, and says it's the person's own.
    third.fill("Zonulin")
    third.press("Tab")
    page.locator(".lab-row").nth(2).get_by_text("Custom test").wait_for()
    assert s.errors == []
    s.close()
    c.close()


@pytest.mark.parametrize("already_there", [False, True])
def test_typing_in_a_unit_that_was_filled_in_replaces_it(browser, fresh_server, already_there):
    """The app fills in a test's usual unit: while the person is in that box, or before they get to it. Typed after it, it said "%mmol/mol"."""
    c, s, page = open_report_dialog(browser, fresh_server)
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    name, unit = (page.locator(f".lab-row [data-k={k}]").first for k in ("test", "unit"))
    held = []
    page.route("**/api/labs/match", lambda route: route.continue_() if already_there else held.append(route))
    name.click()
    name.press_sequentially("Hemoglobin A1c")
    if already_there:
        page.locator(".lab-row [data-k=value]").first.click()
    else:
        unit.click()
        for _ in range(100):
            if held:
                break
            page.wait_for_timeout(50)
        held[0].continue_()
    expect(unit).to_have_value("%")
    if already_there:
        unit.click()
    page.keyboard.type("mmol/mol")
    assert unit.input_value() == "mmol/mol"
    # It's theirs now: another tap only puts the cursor there.
    page.locator(".lab-row [data-k=value]").first.click()
    unit.click()
    assert unit.evaluate("(f) => f.selectionStart === f.selectionEnd")
    assert s.errors == []
    s.close()
    c.close()


def test_what_is_typed_and_pressed_while_a_result_is_checked_counts(browser, fresh_server):
    """Leaving a box asks the server about it, and the answer draws the rows again: over what's typed in the next one by then, and
    under the button being pressed."""
    c, s, page = open_report_dialog(browser, fresh_server)
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    names = page.locator(".lab-row [data-k=test]")
    values = page.locator(".lab-row [data-k=value]")
    held = []
    page.route("**/api/labs/on-file", lambda route: held.append(route))
    names.nth(0).click()
    names.nth(0).press_sequentially("a1c")
    page.locator("#lab-picker .lab-pick", has_text="Hemoglobin A1c").click()
    values.nth(0).press_sequentially("5.4")
    names.nth(1).click()
    names.nth(1).press_sequentially("vitamin ")
    page.wait_for_selector("#lab-picker .lab-pick")
    names.nth(1).evaluate("(f) => f.setSelectionRange(3, 3)")
    with page.expect_response("**/api/labs/on-file"):
        for route in held:
            route.continue_()
    page.unroute("**/api/labs/on-file")
    expect(page.locator("[data-save]")).to_have_text("Save 1 result")
    page.wait_for_timeout(200)
    assert held and names.nth(1).input_value() == "vitamin " and values.nth(0).input_value() == "5.4"
    assert names.nth(1).evaluate("(f) => [f === document.activeElement, f.selectionStart]") == [True, 3]
    assert page.locator("#lab-picker .lab-pick").count()
    # Escape is still for the list: the dialog doesn't ask whether to throw everything away.
    names.nth(1).press("Escape")
    page.wait_for_selector("#lab-picker", state="detached")
    assert page.locator(".modal").count() == 1
    # A press as long as a person's, on a button in the rows, right after typing.
    names.nth(1).fill("")
    values.nth(0).click()
    page.keyboard.type("5")
    rows = page.locator(".lab-row").count()
    page.locator("[data-add]").scroll_into_view_if_needed()
    page.locator("[data-add]").click(delay=300)
    expect(page.locator(".lab-row")).to_have_count(rows + 1)
    assert values.nth(0).input_value() == "5.45"
    # With a row taken out, each of the others keeps what it holds.
    names.nth(1).fill("Zonulin")
    values.nth(1).fill("30")
    page.locator("[data-remove='0']").click(delay=300)
    expect(page.locator(".lab-row")).to_have_count(rows)
    assert names.nth(0).input_value() == "Zonulin" and values.nth(0).input_value() == "30"
    assert s.errors == []
    s.close()
    c.close()


def test_a_row_is_looked_up_also_when_one_above_it_is_removed_meanwhile(browser, fresh_server):
    """It stayed as typed, with no unit, and was saved as a test of its own."""
    c, s, page = open_report_dialog(browser, fresh_server)
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    names, values, units = (page.locator(f".lab-row [data-k={k}]") for k in ("test", "value", "unit"))
    held = []
    page.route("**/api/labs/match", lambda route: held.append(route))
    names.nth(1).fill("tsh")
    values.nth(1).fill("2")
    values.nth(1).press("Tab")
    page.locator("[data-remove='0']").click()
    expect(names.nth(0)).to_have_value("tsh")
    for route in held:
        route.continue_()
    expect(names.nth(0)).to_have_value("TSH")
    expect(units.nth(0)).to_have_value("mIU/L")         # as people write it, not m[IU]/L
    s.close()
    c.close()


def test_a_filled_in_unit_goes_with_its_test_and_a_typed_one_stays(browser, fresh_server):
    """Another test chosen in the same row kept the first one's unit, and was saved in it."""
    c, s, page = open_report_dialog(browser, fresh_server)
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    name, value, unit = (page.locator(f".lab-row [data-k={k}]").first for k in ("test", "value", "unit"))

    def choose(text):
        name.fill(text)
        page.locator("#lab-picker .lab-pick").first.wait_for()
        name.press("ArrowDown")
        name.press("Enter")
        expect(value).to_be_focused()

    choose("ferritin")
    expect(unit).to_have_value("ng/mL")
    value.press("Tab")          # through the unit's box, without typing in it
    page.keyboard.press("Tab")
    choose("glucose")
    expect(unit).to_have_value("mg/dL")
    # Typed in full rather than chosen, and then one that's nobody's.
    with page.expect_response("**/api/labs/match"):
        name.fill("ferritin")
        name.press("Tab")
    expect(unit).to_have_value("ng/mL")
    with page.expect_response("**/api/labs/match"):
        name.fill("Zonulin")
        name.press("Tab")
    expect(unit).to_have_value("")
    # The person's own unit stays, whatever the test becomes.
    choose("glucose")
    with page.expect_response("**/api/labs/match"):
        unit.fill("mmol/L")
        unit.press("Tab")
    choose("ferritin")
    expect(unit).to_have_value("mmol/L")
    s.close()
    c.close()


@pytest.mark.parametrize("how", ["pressed", "without leaving the box", "looking it up is slow", "looking it up fails"])
def test_a_test_renamed_and_saved_at_once_isnt_saved_as_the_one_before(browser, fresh_server, how):
    """It kept the first one's code and unit, and went into that test's history."""
    c, s, page = open_report_dialog(browser, fresh_server)
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    name, value = (page.locator(f".lab-row [data-k={k}]").first for k in ("test", "value"))
    with page.expect_response("**/api/labs/match"):
        name.fill("ferritin")
        name.press("Tab")
    expect(page.locator(".lab-row [data-k=unit]").first).to_have_value("ng/mL")
    value.fill("94")
    page.fill("#lab-date", "2025-11-03")
    page.locator("#lab-date").press("Tab")
    if how == "looking it up is slow":
        page.evaluate("""() => { const real = window.fetch; window.fetch = async (u, o) => { if (String(u).includes("/labs/match")) await new Promise((r) => setTimeout(r, 700)); return real(u, o); }; }""")
    if how == "looking it up fails":
        page.route("**/api/labs/match", lambda r: r.fulfill(status=500, json={"detail": "No."}))
    name.fill("")
    name.press_sequentially("glucose")
    save = page.locator("[data-save]")
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith(("/api/labs", "/api/labs?"))) as sent:
        if how == "without leaving the box":        # an iPhone's button doesn't take the focus
            save.evaluate("(b) => b.click()")
        else:
            save.click()
    one, = sent.value.post_data_json["results"]
    assert (one["test"].lower(), one["value"]) == ("glucose", 94)
    assert (one["loinc"], one["unit"]) == ((None, None) if how == "looking it up fails" else ("2345-7", "mg/dL"))
    page.locator(".lab-modal").wait_for(state="detached")
    s.errors[:] = [e for e in s.errors if "500" not in e]
    s.close()
    c.close()


# Whether it's on file for the test before is answered with which test it is now, one or the other a few steps ahead.
AT_ONCE = """(hops) => { const real = window.fetch; let first = null; window.fetch = async (u, o) => { const url = String(u);
  const r = await real(u, o); if (!url.includes('/labs/on-file') && !url.includes('/labs/match')) return r;
  const body = await r.text(); let extra = 0;
  const answer = { ok: r.ok, status: r.status, headers: r.headers, text: () => Promise.resolve(body) };
  if (url.includes('/on-file') && !window.held) return await new Promise((res) => { window.held = () => res(answer); });
  if (url.includes('/match') && window.held && window.held !== 1) return await new Promise((res) => { const h = window.held; window.held = 1; setTimeout(async () => {
      const late = async (go, n) => { for (let i = 0; i < n; i++) await null; go(); };
      late(h, Math.max(0, hops)); late(() => res(answer), Math.max(0, -hops)); }, 50); });
  return answer; }; }"""


@pytest.mark.parametrize("ahead", range(-3, 4))
def test_two_answers_at_once_dont_put_the_last_test_s_unit_back(browser, fresh_server, ahead):
    c, s, page = open_report_dialog(browser, fresh_server)
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    name, unit = (page.locator(f".lab-row [data-k={k}]").first for k in ("test", "unit"))
    page.evaluate(AT_ONCE, ahead)
    name.fill("ferritin")
    name.press("Tab")
    expect(unit).to_have_value("ng/mL")
    name.fill("Zonulin")
    name.press("Tab")
    expect(page.locator(".lab-row").first).to_contain_text("Custom test")
    page.wait_for_timeout(100)
    expect(unit).to_have_value("")
    s.close()
    c.close()


@pytest.mark.parametrize("answer", ["found", "failed"])
def test_a_name_typed_on_while_the_last_was_looked_up_doesnt_keep_that_one_s_unit(browser, fresh_server, answer):
    """The answer changed what the app knew and not what the box said, and from then on the unit counted as the person's own."""
    c, s, page = open_report_dialog(browser, fresh_server)
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    name, unit = (page.locator(f".lab-row [data-k={k}]").first for k in ("test", "unit"))
    name.fill("glucose")
    name.press("Tab")
    expect(unit).to_have_value("mg/dL")
    held = []
    page.route("**/api/labs/match", lambda r: held.append(r))
    with page.expect_request("**/api/labs/match"):
        name.fill("ferritin")
        name.press("Tab")
    name.fill("Zon")
    with page.expect_response("**/api/labs/match"):
        held[0].continue_() if answer == "found" else held[0].fulfill(status=500, json={"detail": "No."})
    page.wait_for_timeout(200)
    expect(name).to_have_value("Zon")
    page.keyboard.type("ulin")
    page.unroute("**/api/labs/match")
    name.press("Tab")
    expect(page.locator(".lab-row").first).to_contain_text("Custom test")
    expect(unit).to_have_value("")
    expect(name).to_have_value("Zonulin")
    s.errors[:] = [e for e in s.errors if "500" not in e]
    s.close()
    c.close()


def typed_in(page, *rows):
    """Rows typed in, each left before the next: (test, result)."""
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    for n, (test, value) in enumerate(rows):
        if n:
            page.locator("[data-add]").click()
        with page.expect_response("**/api/labs/match"):
            box(page, n, "test").fill(test)
            box(page, n, "test").press("Tab")
        if value:
            with page.expect_response("**/api/labs/on-file"):
                box(page, n, "value").fill(value)
                box(page, n, "value").press("Tab")
    page.wait_for_timeout(150)


def box(page, n, what):
    return page.locator(f".lab-row[data-i='{n}'] [data-k={what}]")


def labs(c, name):
    rows = c.get("/api/records", params={"type": "labs", "limit": 100}).json()["items"]
    return [r for r in rows if name.lower() in (r["title"] or "").lower()]


def test_save_pressed_straight_from_the_last_result_saves(browser, fresh_server):
    """In Safari the press was dropped: leaving the box put another text on the button in the middle of it."""
    c, s, page = open_report_dialog(browser, fresh_server)
    before = len(labs(c, "ferritin"))
    typed_in(page, ("ferritin", ""))
    box(page, 0, "value").fill("48")
    page.locator("[data-save]").click()
    expect(page.locator(".toast:has-text('Saved 1 result')")).to_be_visible()
    assert len(labs(c, "ferritin")) == before + 1
    s.close()
    c.close()


@pytest.mark.parametrize("how", ["discarded", "another page"])
def test_what_was_discarded_while_a_name_was_looked_up_isnt_saved(browser, fresh_server, how):
    c, s, page = open_report_dialog(browser, fresh_server)
    typed_in(page, ("ferritin", "48"))
    held, sent = [], []
    page.on("request", lambda r: sent.append(r.url) if r.method == "POST" and r.url.endswith("/api/labs") else None)
    page.route("**/api/labs/match", lambda r: held.append(r))
    box(page, 0, "test").fill("glucose")
    with page.expect_request("**/api/labs/match"):
        page.locator("[data-save]").click()
    expect(page.locator("[data-save]")).to_be_disabled()
    if how == "discarded":
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Discard").click()
    else:
        page.evaluate("() => { location.hash = '#/journal'; }")
    page.locator(".lab-modal").wait_for(state="detached")
    at = page.url
    held[0].continue_()
    page.wait_for_timeout(600)
    assert sent == [] and page.url == at
    # Someone who discarded them was told. Someone who only went elsewhere wasn't.
    assert page.locator(".toast", has_text="weren't saved").count() == (how == "another page")
    s.close()
    c.close()


def test_a_row_left_out_by_hand_stays_out(browser, fresh_server):
    """Leaving any other box asked what's on file again, which put it back, and it was saved."""
    c, s, page = open_report_dialog(browser, fresh_server)
    typed_in(page, ("ferritin", "48"), ("glucose", ""))
    page.route("**/api/labs/on-file", lambda r: r.fulfill(json={"results": [{"value": "51 ng/mL", "source": "North Clinic", "same": False}, None][:len(r.request.post_data_json["results"])]}))
    with page.expect_response("**/api/labs/on-file"):
        box(page, 0, "value").fill("49")
        box(page, 0, "value").press("Tab")
    page.locator("[data-keep='0']").click()
    expect(page.locator(".lab-row[data-i='0']")).to_have_class(re.compile("lab-left-out"))
    box(page, 1, "value").fill("94")
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/labs")) as req:
        page.locator("[data-save]").click()
    assert [r["test"] for r in req.value.post_data_json["results"]] == ["Glucose"]
    s.close()
    c.close()


def test_a_row_thats_on_file_counts_again_once_its_another_test(browser, fresh_server):
    """Left out as on file, then renamed: it was dropped without a word if looking that up failed."""
    c, s, page = open_report_dialog(browser, fresh_server)
    page.route("**/api/labs/on-file", lambda r: r.fulfill(json={"results": [{"value": "497 ng/mL", "source": "North Clinic", "same": True}]}))
    typed_in(page, ("ferritin", "497"))
    expect(page.locator(".lab-row[data-i='0']")).to_have_class(re.compile("lab-left-out"))
    page.unroute("**/api/labs/on-file")
    page.route("**/api/labs/on-file", lambda r: r.fulfill(status=500, json={"detail": "No."}))
    page.route("**/api/labs/match", lambda r: r.fulfill(status=500, json={"detail": "No."}))
    box(page, 0, "test").fill("glucose")
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/labs")) as req:
        page.locator("[data-save]").click()
    one, = req.value.post_data_json["results"]
    assert (one["test"], one["value"], one["unit"], one["loinc"]) == ("glucose", 497, None, None)
    s.errors[:] = [e for e in s.errors if "500" not in e]
    s.close()
    c.close()


def test_the_boxes_hold_still_while_its_being_saved(browser, fresh_server):
    """Another name typed after Save was pressed was saved with the code of the one before."""
    c, s, page = open_report_dialog(browser, fresh_server)
    typed_in(page, ("ferritin", "48"))
    held = []
    page.route("**/api/labs/match", lambda r: held.append(r))
    box(page, 0, "test").fill("glucose")
    with page.expect_request("**/api/labs/match"):
        page.locator("[data-save]").click()
    expect(page.locator("[data-save]")).to_be_disabled()
    page.keyboard.type("a1c")
    expect(box(page, 0, "test")).to_have_value("glucose")
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/labs")) as req:
        held[0].continue_()
    one, = req.value.post_data_json["results"]
    assert (one["test"], one["loinc"], one["unit"]) == ("Glucose", "2345-7", "mg/dL")
    s.close()
    c.close()


def test_removing_the_last_row_leaves_the_keyboard_on_the_one_above(browser, fresh_server):
    c, s, page = open_report_dialog(browser, fresh_server)
    page.locator("[data-mode=type]").click()
    page.wait_for_selector(".lab-modal[data-loaded], [data-loaded] .lab-row", state="attached")
    rows = page.locator(".lab-row").count()
    page.locator("[data-remove]").last.focus()
    page.keyboard.press("Enter")
    expect(page.locator(".lab-row")).to_have_count(rows - 1)
    assert page.evaluate("document.activeElement.dataset.remove") == str(rows - 2)
    s.close()
    c.close()


def test_the_page_zooms_in_and_back_out(browser, fresh_server):
    c, s, page = open_report_dialog(browser, fresh_server, ("page 1.pdf", PAGE_ONE))
    page.wait_for_selector(".lab-page img")
    # The page's width over the width it has to fit in: a scroll bar that comes and goes with zooming changes the second.
    scale = """(() => { const box = document.querySelector('.lab-pages'), style = getComputedStyle(box);
      return document.querySelector('.lab-page').getBoundingClientRect().width / (box.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)); })()"""
    assert abs(page.evaluate(scale) - 1) < 0.01
    assert page.locator("[data-zoom=out]").is_disabled() and page.locator("[data-zoom=reset]").inner_text() == "100%"
    page.locator("[data-zoom=in]").click()
    assert page.locator("[data-zoom=reset]").inner_text() == "150%" and abs(page.evaluate(scale) - 1.5) < 0.01
    page.locator("[data-zoom=in]").click()
    page.locator("[data-zoom=out]").click()
    assert page.locator("[data-zoom=reset]").inner_text() == "150%"
    page.locator("[data-zoom=reset]").click()
    assert abs(page.evaluate(scale) - 1) < 0.01 and page.locator("[data-zoom=out]").is_disabled()
    for _ in range(4):
        page.locator("[data-zoom=in]").click()
    assert page.locator("[data-zoom=in]").is_disabled() and page.locator("[data-zoom=reset]").inner_text() == "400%"
    # The controls stay over the corner of the page however far it's scrolled or zoomed.
    assert page.locator(".lab-zoom").is_visible()
    assert s.errors == []
    s.close()
    c.close()


def test_a_report_that_doesnt_say_its_day_isnt_saved_under_today(browser, fresh_server):
    c, s, page = open_report_dialog(browser, fresh_server, ("undated.pdf", rows_pdf(("Glucose", "92", "mg/dL", "70-99"), ("Sodium", "141", "mmol/L", "136-145"), date=None)))
    assert page.locator("#lab-date").input_value() == ""
    assert "Not found on the report" in page.locator("[data-date-note]").inner_text()
    page.locator("[data-save]").click()
    page.wait_for_timeout(300)
    assert page.locator(".modal.lab-modal").is_visible() and page.evaluate("document.activeElement.id") == "lab-date"
    assert c.get("/api/records", params={"category": "labs", "q": "Sodium"}).json()["items"] == []
    page.locator("#lab-date").fill("2026-09-10")
    page.locator("[data-save]").click()
    page.wait_for_selector("#rec-added")
    assert "Sep 10, 2026" in page.locator("#rec-added").inner_text()
    assert s.errors == []
    s.close()
    c.close()


def test_a_file_that_cant_be_read_says_why_in_place(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/records/labs")
    add_record(page, "Lab report")
    page.wait_for_selector(".lab-drop")
    page.locator("#lab-file").set_input_files({"name": "notes.txt", "mimeType": "text/plain", "buffer": b"hello"})
    page.wait_for_selector(".lab-source .banner.bad")
    assert "PDF or a photo" in page.locator(".lab-source .banner.bad").inner_text()
    assert page.locator(".lab-drop").is_visible()       # ready for another try
    s.errors.clear()                                    # the browser logs the 400 it was told
    s.close()
    c.close()


def test_the_way_in_is_on_records_and_trends_and_the_android_app_isnt_offered_a_dead_box(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    # Each way in opens the dialog ready for a report: a button that's shown and does nothing is no way in.
    for address, press in (("#/records/labs", lambda p: add_record(p, "Lab report")), ("#/trends/labs", lambda p: p.locator("#tr-add-report").click())):
        page = s.open(address)
        press(page)
        page.wait_for_selector(".modal.lab-modal #lab-file", state="attached")
        page.locator(".modal.lab-modal [data-cancel]").click()
        page.wait_for_selector(".modal.lab-modal", state="detached")
    page = s.open("#/sources")
    assert page.locator("[data-drop]").is_visible() and page.locator("#imp-file").count() == 1
    assert s.errors == []
    s.close()
    android = Session(browser, fresh_server, width="phone", user_agent="Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36 SyntropyHealthApp/1.0 SyntropyNav/1 SyntropyAndroid/1")
    page = android.open("#/sources")
    page.wait_for_selector("#import-card")
    assert page.locator("#import-card input[type=file]").count() == 0
    assert "can't open files yet" in page.locator("#import-card").inner_text()
    page = android.open("#/records/labs")
    page.locator("#view [data-action=add]").click()
    assert page.locator("[role=menuitem]").all_inner_texts() == ["Lab results", "Medication or allergy", "Document"]
    android.close()
    c.close()


def test_on_a_touch_screen_a_camera_is_offered_as_well_as_files(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server, width="phone", has_touch=True, is_mobile=True)
    page = s.open("#/records/labs")
    add_record(page, "Lab report")
    page.wait_for_selector(".lab-drop")
    assert page.locator("#lab-camera").get_attribute("capture") == "environment" and page.locator("#lab-camera").get_attribute("accept") == "image/*"
    assert "application/pdf" in page.locator("#lab-file").get_attribute("accept")
    assert s.errors == []
    s.close()
    c.close()


def test_the_original_is_drawn_inside_the_apps(browser, fresh_server):
    """The Mac, Windows and phone apps send a new window to the system browser, which isn't signed in: it opens in place instead."""
    c = seed(fresh_server, simulated=False)
    entry = {"collected": "2026-09-12", "results": [{"test": "Sodium", "value": 141, "unit": "mmol/L"}]}
    r = c.post("/api/labs/report", headers=CSRF, files={"file": ("report.pdf", REPORT, "application/pdf")}, data={"entry": json.dumps(entry)})
    assert r.status_code == 200, r.text
    s = Session(browser, fresh_server, width="phone", user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 SyntropyHealthApp/1.5.0 SyntropyNav/1")
    page = s.open("#/records/labs")
    page.locator("#rec-list .list-item", has_text="Sodium").first.click()
    page.wait_for_selector("[data-view-file]")
    page.locator("[data-view-file]").click()
    page.wait_for_selector(".lab-viewer img")
    assert page.locator(".lab-viewer img").count() == 1
    assert s.errors == []
    s.close()
    c.close()
