"""In a phone's Syntropy tab, signed in with the phone's token, what can't be undone asks for the password first."""
from __future__ import annotations

import os

import httpx

from tests.e2e.conftest import CSRF, PASSWORD, Session, seed
from tests.e2e.test_ask_browser import Model


def _phone_tab(browser, server, client, profile_id=None) -> Session:
    code = client.post("/api/devices/pairing-code", json={"profile_id": profile_id}).json()["code"]
    with httpx.Client(base_url=server.url) as phone:
        paired = phone.post("/api/devices/pair", json={"code": code, "device_name": "Phone"}).json()
        cookie = phone.post("/api/devices/web-session", headers={"X-Syntropy-Device-Token": paired["device_token"]}).json()["cookie"]
    s = Session(browser, server, width="phone", sign_in=False)
    s.ctx.add_cookies([{"name": cookie["name"], "value": cookie["value"], "url": server.url}])
    s.signed_in = True
    return s


def test_removing_someone_from_a_phone_asks_for_the_password(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    kid = c.post("/api/profiles", json={"name": "Robin", "relationship": "child"}).json()["id"]
    s = _phone_tab(browser, fresh_server, c)
    page = s.open("#/settings/people")
    page.click(f"[data-action=delete-profile][data-id={kid}]")
    page.fill("#ask-pass", "not my password")
    page.click(".modal [data-yes]")
    page.wait_for_selector("#toasts .toast")
    assert "incorrect" in page.locator("#toasts").inner_text()
    assert any(p["id"] == kid for p in c.get("/api/profiles").json()["profiles"])

    page.click(f"[data-action=delete-profile][data-id={kid}]")
    page.fill("#ask-pass", PASSWORD)
    page.click(".modal [data-yes]")
    page.wait_for_selector(f"[data-action=delete-profile][data-id={kid}]", state="detached")
    assert not any(p["id"] == kid for p in c.get("/api/profiles").json()["profiles"])
    assert not [e for e in s.errors if "403" not in e]
    s.close()
    c.close()


def test_deleting_data_from_a_phone_asks_for_the_password(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = _phone_tab(browser, fresh_server, c)
    page = s.open("#/settings/data")
    page.click("[data-action=wipe]")
    page.fill("#wipe-confirm", "DELETE")
    page.click(".modal [data-yes]")
    page.wait_for_selector("#toasts .toast")
    assert "password" in page.locator("#toasts").inner_text().lower()
    page.fill("#wipe-pass", PASSWORD)
    page.click(".modal [data-yes]")
    page.wait_for_selector(".modal", state="detached")
    assert "Deleted" in page.locator("#toasts").inner_text()
    # A browser, signed in with the password, isn't asked.
    assert c.get("/api/status", headers=CSRF).json()["account"]["confirms_with_password"] is False
    s.close()
    c.close()


def test_scheduled_backups_from_a_phone_ask_for_the_password(browser, fresh_server, tmp_path):
    c = seed(fresh_server, simulated=False)
    folder = tmp_path / "drive"
    folder.mkdir()
    s = _phone_tab(browser, fresh_server, c)
    page = s.open("#/settings/data")
    page.click("[data-action=schedule]")
    page.fill("#sc-folder", str(folder))
    page.fill("#bk-pass", "a long backup passphrase")
    page.fill("#bk-pass2", "a long backup passphrase")
    page.fill("#sc-password", PASSWORD)
    page.click(".modal [data-save]")
    page.wait_for_selector(".modal", state="detached", timeout=60000)
    assert "a backup was made" in page.locator("#toasts").inner_text()
    assert list(folder.glob("*.syntropy"))
    s.close()
    c.close()


def _asked(page, title: str) -> None:
    """The password dialog, over whatever opened it."""
    page.wait_for_selector("#ask-pass")
    dialog = page.locator(".modal", has=page.locator("#ask-pass"))
    assert dialog.locator("h2").inner_text() == title
    assert "From a phone, this takes your password." in dialog.inner_text()
    if folder := os.environ.get("E2E_SCREENSHOTS"):
        page.screenshot(path=f"{folder}/{title.replace(' ', '-').lower()}.png")
    page.fill("#ask-pass", PASSWORD)
    dialog.locator("[data-yes]").click()
    page.wait_for_selector("#ask-pass", state="detached")


def test_giving_lasting_access_from_a_phone_asks_for_the_password(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    sam = c.post("/api/profiles", json={"name": "Sam", "relationship": "partner"}).json()["id"]
    code = c.post(f"/api/profiles/{sam}/invite").json()["code"]
    with httpx.Client(base_url=fresh_server.url, headers=CSRF) as theirs:
        assert theirs.post("/api/invites/accept", json={"code": code, "password": "sam's own password", "accept_terms": True}).status_code == 200
    s = _phone_tab(browser, fresh_server, c)

    # Pairing another phone: cancelled, nothing happens; with the password, the code shows.
    page = s.open("#/sources?add=phone")
    page.wait_for_selector("#ask-pass")
    page.click(".modal [data-no]")
    page.wait_for_selector(".modal", state="detached")
    s.open("#/overview")
    page = s.open("#/sources?add=phone")
    page.fill("#ask-pass", "not my password")
    page.click(".modal [data-yes]")
    page.wait_for_selector("#toasts .toast")
    assert "incorrect" in page.locator("#toasts").inner_text()
    assert page.locator(".code-box").count() == 0
    page.wait_for_selector(".modal", state="detached")
    s.open("#/overview")
    page = s.open("#/sources?add=phone")
    _asked(page, "Pair a phone")
    page.wait_for_selector(".code-box")
    page.click(".modal [data-close]")

    page = s.open("#/settings/security")
    page.click("[data-action=pair-screen]")
    _asked(page, "Pair a computer")
    page.wait_for_selector(".code-box")
    page.click(".modal [data-close]")

    page = s.open("#/settings/people")
    page.click("[data-action=share]")
    page.click("[data-account][data-level=view]")
    _asked(page, "Share your data")
    page.wait_for_selector("[data-account][data-level=view].active")
    page.click("[data-account][data-level='']")         # ending it is only a tap
    page.wait_for_selector("[data-account][data-level=''].active")
    page.click(".modal [data-done]")

    page = s.open("#/settings/ai")
    page.click("[data-action=connect-app]")
    page.click(".ai-app:has-text('Claude Code')")
    page.click("[data-step=create]")
    _asked(page, "Connect an app")
    page.wait_for_selector(".modal .banner.good")
    assert not [e for e in s.errors if "403" not in e]
    s.close()
    c.close()


def test_an_ais_key_from_a_phone_asks_for_the_password_and_its_model_does_not(browser, fresh_server):
    model = Model()
    c = seed(fresh_server, simulated=False)
    assert c.put("/api/ai/config", json={"provider": "local", "base_url": model.url, "model": "m", "acknowledged": True}).status_code == 200
    s = _phone_tab(browser, fresh_server, c)
    page = s.open("#/settings/ai")
    page.click("[data-action=manage][data-id=local]")
    page.wait_for_selector("#local-model")
    page.click(".modal [data-connect]:not([disabled])")
    page.wait_for_selector(".modal", state="detached")
    page.wait_for_selector("#toasts .toast")
    assert "Local model connected" in page.locator("#toasts").inner_text()

    s.open("#/overview")
    page = s.open("#/settings/ai")
    page.click("[data-action=manage][data-id=local]")
    page.wait_for_selector("#local-model")
    page.fill("#local-key", "a key")
    page.click(".modal [data-connect]:not([disabled])")
    _asked(page, "A model on your computer")
    page.wait_for_selector(".modal", state="detached")
    assert next(p for p in c.get("/api/ai/config").json()["providers"] if p["id"] == "local")["has_key"]
    assert not [e for e in s.errors if "400" not in e]        # the stand-in for a model fails the check that follows
    s.close()
    c.close()


def test_a_childs_phone_isnt_offered_the_parents_choices(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    kid = c.post("/api/profiles", json={"name": "Robin", "relationship": "child"}).json()["id"]
    s = _phone_tab(browser, fresh_server, c, kid)
    page = s.open("#/settings/general")
    assert page.locator("[data-action=accent]").count() == 0 and page.locator("[data-action=units]").count() == 0
    assert page.locator("[data-action=onboarding]").count() == 0
    assert not s.errors, s.errors
    s.close()
    c.close()
