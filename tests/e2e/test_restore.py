"""A restore that fails can say where the only copy of someone's records is: that stays on the page, and in Alerts."""
from __future__ import annotations

import json

from tests.e2e.conftest import Session, seed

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
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")

    page.click("[data-action=restore]")
    page.set_input_files("#rs-file", tmp_path / "backup.syntropy")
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


def test_a_restore_that_was_stopped_is_in_alerts_until_its_dealt_with(browser, fresh_server, tmp_path):
    c = seed(fresh_server, simulated=False)
    kept = tmp_path / "pre-restore" / "20260101-000000-abc"
    kept.mkdir(parents=True)
    (kept / "syntropy.db").write_bytes(b"what was here before")
    (kept / "unfinished.json").write_text('{"replaced": true}')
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
