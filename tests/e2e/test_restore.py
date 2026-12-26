"""A restore that fails can say where the only copy of someone's records is: that stays on the page, and in Alerts."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.e2e.conftest import CSRF, Session, seed

PASSPHRASE = "a long backup passphrase"
LEFT = "Not everything could be put back as it was: the database (in use). What was here before is kept in /data/pre-restore/20260101-abc."


def test_why_a_restore_failed_stays_until_its_closed(browser, fresh_server, tmp_path):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    answers = [(400, LEFT), (404, "That check has expired. Choose the backup again.")]

    def answer(route) -> None:
        status, detail = answers.pop(0)
        route.fulfill(status=status, content_type="application/json", body=json.dumps({"detail": detail}))
    s.page.route("**/api/restore/apply", answer)
    s.page.clock.install()
    page = s.open("#/settings/data")
    page.click("[data-action=backup]")
    page.fill("#bk-pass", PASSPHRASE)
    page.fill("#bk-pass2", PASSPHRASE)
    page.click("[data-make]")
    with page.expect_download() as made:
        page.locator("a.btn-primary[download]").click(timeout=60000)
    made.value.save_as(tmp_path / "backup.syntropy")
    # Closing it draws the page again, and the buttons of the page before stop working a moment before they go.
    page.evaluate("document.querySelector('#view').dataset.before = ''")
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    page.wait_for_selector("#view:not([data-before]):not([aria-busy]) [data-action=restore]")

    page.click("[data-action=restore]")
    page.set_input_files("#rs-file", tmp_path / "backup.syntropy")
    page.fill("#rs-pass", "not the passphrase")
    page.click("[data-check]")
    page.locator("#rs-steps .banner.bad").wait_for(timeout=60000)
    assert page.evaluate("document.querySelector('#rs-file').files[0].name") == "backup.syntropy"      # it needn't be chosen again
    page.fill("#rs-pass", PASSPHRASE)
    page.click("[data-check]")
    page.locator("#rs-type").fill("RESTORE", timeout=60000)
    page.click("[data-apply]")
    said = page.locator(".modal [role=alert]", has_text="is kept in")
    said.wait_for()
    page.clock.fast_forward("10:00")
    page.keyboard.press("Shift")
    assert said.inner_text() == LEFT
    said.locator("p").click(click_count=3)      # as someone does to copy it
    assert page.evaluate("getSelection().toString().trim()") == LEFT

    # That check is spent. The way on is to choose the file again, not a button that can't work.
    page.click("[data-apply]")
    page.wait_for_selector("#rs-file")
    assert "has expired" in page.locator("#rs-steps").inner_text()
    assert not [e for e in s.errors if "400" not in e and "404" not in e]
    s.close()
    c.close()


def _stopped_restore(data: Path) -> Path:
    """What a restore stopped partway leaves: the only copy of what was there before."""
    kept = data / "pre-restore" / "20260101-000000-abc"
    kept.mkdir(parents=True)
    (kept / "syntropy.db").write_bytes(b"what was here before")
    (kept / "unfinished.json").write_text('{"replaced": true}')
    return kept


def test_a_restore_that_was_stopped_is_in_alerts_until_its_dealt_with(browser, fresh_server, tmp_path):
    c = seed(fresh_server, simulated=False)
    kept = _stopped_restore(tmp_path)
    s = Session(browser, fresh_server)
    page = s.open()
    page.click(".topbar .alerts-btn")
    item = page.locator(".alert-item", has_text="A restore didn't finish")
    item.wait_for()
    assert str(kept) in item.inner_text()
    kept.rename(tmp_path / "somewhere-else")
    page.reload()
    page.wait_for_selector("#view:not([aria-busy])")
    page.click(".topbar .alerts-btn")
    page.wait_for_selector(".popover[aria-label=Alerts]")
    assert not page.locator(".alert-item", has_text="A restore didn't finish").count()
    assert not s.errors
    s.close()
    c.close()


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_each_delete_button_says_why_it_has_to_wait(browser, fresh_server, tmp_path, width):
    c = seed(fresh_server, simulated=False)
    robin = c.post("/api/profiles", json={"name": "Robin", "relationship": "partner"}).json()["id"]
    source = c.get("/api/connections").json()["connections"][0]["id"]
    kept = _stopped_restore(tmp_path)

    def refused(s: Session, *what: str) -> None:
        """In a dialog of its own, which stays: there's more to do than anyone reads and remembers in a few seconds."""
        said = s.page.locator(".modal", has_text="can't be deleted yet")
        said.wait_for()
        s.page.clock.fast_forward("10:00")
        assert s.page.locator(".modal").count() == 1 and all(w in said.inner_text() for w in ("only copy", *what))
        text, view = said.locator(".modal-body p"), s.page.viewport_size
        assert not said.evaluate("m => m.scrollWidth > m.clientWidth || m.querySelector('.modal-body').scrollWidth > m.clientWidth")
        box, close = said.bounding_box(), said.locator("[data-ok]")
        assert box["x"] >= 0 and box["x"] + box["width"] <= view["width"] and box["y"] >= 0 and box["y"] + box["height"] <= view["height"]
        text.click(click_count=3)       # as someone does to copy it
        assert s.page.evaluate("getSelection().toString().trim()") == text.inner_text()
        close.click()
        said.wait_for(state="detached")

    instructions = (str(kept), "To put it back, close Syntropy Health", "To keep what's here now instead, move")
    s = Session(browser, fresh_server, width=width)
    s.page.clock.install()
    page = s.open("#/settings/data")
    page.click("[data-action=wipe]")
    page.fill("#wipe-confirm", "DELETE")
    page.click(".modal [data-yes]")
    refused(s, "Not deleted", *instructions)

    s.open("#/settings/people")
    page.click(f"[data-action=person-menu][data-id={robin}]")
    page.click(".dropdown .menu-item:has-text('Remove')")
    page.click(".modal [data-yes]")
    refused(s, "Not removed", *instructions)
    assert page.locator(f"[data-action=person-menu][data-id={robin}]").count()

    s.open("#/sources")
    page.click(f"[data-action=menu][data-id={source}]")
    page.click(".dropdown .menu-item:has-text('emove…')")
    page.click(".modal [data-wipe]")
    refused(s, "Not removed", *instructions)
    page.click(f"[data-action=menu][data-id={source}]")      # the row is as it was, and can be used again
    assert "Removing" not in page.locator("#view").inner_text()
    page.keyboard.press("Escape")

    code = c.post(f"/api/profiles/{robin}/invite").json()["code"]
    theirs = Session(browser, fresh_server, width=width, sign_in=False)
    theirs.page.clock.install()
    joined = theirs.ctx.request.post(f"{fresh_server.url}/api/invites/accept", headers=CSRF,
                                     data={"code": code, "password": "another long password", "accept_terms": True})
    assert joined.ok, joined.text()
    for seen in ("onboarding/done", "accounts/me/join-review/seen"):     # what someone new is shown first
        assert theirs.ctx.request.post(f"{fresh_server.url}/api/{seen}", headers=CSRF).ok
    theirs.signed_in = True
    page = theirs.open("#/settings/people")
    page.click("[data-action=delete-me]")
    page.fill("#del-pass", "another long password")
    page.click(".modal [data-save]")
    refused(theirs, "Not deleted", "The server's owner can see in Alerts")

    assert [p["name"] for p in theirs.ctx.request.get(f"{fresh_server.url}/api/profiles").json()["profiles"]] == ["Robin"]
    assert source in [x["id"] for x in c.get("/api/connections").json()["connections"]] and kept.exists()
    assert not [e for e in (*s.errors, *theirs.errors) if "409" not in e]
    theirs.close()
    s.close()
    c.close()


def test_the_ready_backup_can_be_closed_on_a_phone(browser, fresh_server):
    """The file's name in a button once pushed Close off the screen."""
    seed(fresh_server, simulated=False).close()
    s = Session(browser, fresh_server, width="phone")
    page = s.open("#/settings/data")
    page.click("[data-action=backup]")
    page.fill("#bk-pass", PASSPHRASE)
    page.fill("#bk-pass2", PASSPHRASE)
    page.click("[data-make]")
    page.locator("a.btn-primary[download]").wait_for(timeout=60000)
    assert page.locator("a.btn-primary[download]").get_attribute("download") in page.locator(".modal").inner_text()
    for button in page.locator(".modal-foot .btn").all():
        box = button.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"] and box["y"] + box["height"] <= page.viewport_size["height"]
    s.close()
