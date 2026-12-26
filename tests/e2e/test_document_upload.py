"""Adding a document, as a person does: drop a file, say what it is, save, find it open in Records with its original, and by a word in it."""
from __future__ import annotations

import os

import pytest

from tests.e2e.conftest import Session, add_record, seed
from tests.e2e.test_bridge import STAND_IN, UA
from tests.e2e.test_lab_report import drop_on
from tests.e2e.test_sign_in import MAC_UA
from tests.test_lab_report import two_columns

DOCUMENT = two_columns()
SHOTS = os.environ.get("E2E_SHOTS")      # a folder to leave pictures of the dialog in, when looking at it


def shot(page, name):
    if SHOTS:
        page.wait_for_timeout(300)      # past the opening animation
        page.screenshot(path=os.path.join(SHOTS, f"{name}.png"))


def test_a_document_dropped_on_sources_is_kept_and_opens_in_records(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/sources")
    page.locator("[data-drop]").scroll_into_view_if_needed()
    shot(page, "sources")
    drop_on(page, "[data-drop]", name="haynie_dental-records.pdf", data=DOCUMENT)
    assert "haynie_dental-records.pdf" in page.locator(".modal").inner_text()
    page.click(".modal [data-kind=document]")
    page.wait_for_selector(".doc-modal .doc-chosen")

    # The file is named, and its name is a start on the document's.
    assert "haynie_dental-records.pdf" in page.locator(".doc-chosen").inner_text()
    assert page.locator("[name=title]").input_value() == "haynie dental records"
    page.wait_for_function("document.querySelector('.doc-modal [name=kind]').options.length > 2")
    shot(page, "dialog-with-file")

    # Without a date and a kind it isn't saved: the person says when and what.
    page.locator(".doc-modal [data-save]").click()
    assert page.locator(".doc-modal").count() == 1 and c.get("/api/records", params={"category": "notes"}).json()["total"] == 0
    page.locator("[name=title]").fill("Cleaning and exam")
    page.locator("[name=date]").fill("2026-03-04")
    page.locator("[name=kind]").select_option("Dental record")
    page.locator("[name=source]").fill("Haynie Dental")
    page.locator(".doc-modal [data-save]").click()

    # Saving lands on Records with the document open, and the original a click away.
    page.wait_for_selector(".drawer a[target=_blank]")
    shown = page.locator(".drawer").inner_text()
    assert "Cleaning and exam" in shown and "Dental record" in shown and "Haynie Dental" in shown and "Mar 4, 2026" in shown
    assert "You added this." in shown
    opened = page.context.request.get(fresh_server.url + page.locator(".drawer a[target=_blank]").get_attribute("href"))
    assert opened.status == 200 and opened.body() == DOCUMENT
    assert "open=" not in page.url          # a reload wouldn't open it again
    shot(page, "record-open")

    # In the apps there's no other window to open it in, so its pages are drawn in place.
    kept = c.get("/api/records", params={"category": "notes"}).json()["items"][0]["id"]
    for app, address in ((MAC_UA, f"#/records/notes?open={kept}"), (UA, f"#/_record/{kept}")):
        inside = Session(browser, fresh_server, user_agent=app)
        inside.page.add_init_script(STAND_IN)
        inside.open(address)
        inside.page.wait_for_selector("[data-view-file]")
        assert inside.page.locator(f"a[target=_blank][href*='{kept}']").count() == 0
        inside.close()

    # Search finds it by what the page says.
    page.locator(".drawer [data-close]").click()
    page.locator("#rec-q").fill("Hemoglobin")
    page.wait_for_function("document.querySelectorAll('#rec-list .list-item').length === 1")
    assert "Cleaning and exam" in page.locator("#rec-list").inner_text()
    assert s.errors == []
    s.close()
    c.close()


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_document_added_from_records_and_deleted_again(browser, fresh_server, width):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server, width=width)
    page = s.open("#/records")
    shot(page, f"records-{width}")
    add_record(page, "Document")
    page.wait_for_selector(".doc-modal .doc-drop")
    shot(page, f"dialog-empty-{width}")

    # Saving with no file chosen says so, and keeps the dialog.
    page.locator(".doc-modal [data-save]").click()
    assert page.locator(".doc-modal").count() == 1

    page.locator("#doc-file").set_input_files({"name": "letter.pdf", "mimeType": "application/pdf", "buffer": DOCUMENT})
    page.wait_for_selector(".doc-chosen")
    page.locator("[name=date]").fill("2026-02-01")
    page.locator("[name=kind]").select_option("Letter or referral")
    # The dialog fits the screen, buttons included.
    box = page.evaluate("(() => { const r = document.querySelector('.doc-modal').getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom]; })()")
    assert box[0] >= 0 and box[1] <= page.viewport_size["width"] and box[2] >= 0 and box[3] <= page.viewport_size["height"]
    shot(page, f"dialog-filled-{width}")
    page.locator(".doc-modal [data-save]").click()

    page.wait_for_selector(".drawer [data-delete]")
    assert "letter" in page.locator(".drawer").inner_text()
    assert c.get("/api/records", params={"category": "notes"}).json()["total"] == 1

    # It's the person's own, so it can be deleted, and its file goes with it.
    page.locator(".drawer [data-delete]").click()
    page.get_by_role("button", name="Delete", exact=True).last.click()
    page.wait_for_selector(".drawer", state="detached")
    assert c.get("/api/records", params={"category": "notes"}).json()["total"] == 0
    assert s.errors == []
    s.close()
    c.close()
