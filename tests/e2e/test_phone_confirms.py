"""In a phone's Syntropy tab, signed in with the phone's token, what can't be undone asks for the password first."""
from __future__ import annotations

import os
import re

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


def _from_menu(page, person: str, item: str) -> None:
    """Chooses from the menu beside someone in Settings, People."""
    page.click(f"[data-action=person-menu][data-id={person}]")
    page.click(f".dropdown .menu-item:has-text('{item}')")


def test_removing_someone_from_a_phone_asks_for_the_password(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    kid = c.post("/api/profiles", json={"name": "Robin", "relationship": "child"}).json()["id"]
    s = _phone_tab(browser, fresh_server, c)
    page = s.open("#/settings/people")
    _from_menu(page, kid, "Remove")
    page.fill("#ask-pass", "not my password")
    page.click(".modal [data-yes]")
    page.wait_for_selector("#toasts .toast")
    assert "incorrect" in page.locator("#toasts").inner_text()
    assert any(p["id"] == kid for p in c.get("/api/profiles").json()["profiles"])

    _from_menu(page, kid, "Remove")
    page.fill("#ask-pass", PASSWORD)
    page.click(".modal [data-yes]")
    page.wait_for_selector(f"[data-action=person-menu][data-id={kid}]", state="detached")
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


def _asked(page, title: str, says: str = "From a phone, this takes your password.") -> None:
    """The password dialog, over whatever opened it."""
    page.wait_for_selector("#ask-pass")
    dialog = page.locator(".modal", has=page.locator("#ask-pass"))
    assert dialog.locator("h2").inner_text() == title
    assert says in dialog.inner_text()
    if folder := os.environ.get("E2E_SCREENSHOTS"):
        page.screenshot(path=f"{folder}/{re.sub('[^a-z]+', '-', title.lower())}.png", animations="disabled")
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


def test_inviting_someone_from_a_phone_asks_for_the_password(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    sam = c.post("/api/profiles", json={"name": "Sam", "relationship": "partner"}).json()["id"]

    def invited():
        return next(p for p in c.get("/api/profiles").json()["profiles"] if p["id"] == sam)["invited_until"]
    s = _phone_tab(browser, fresh_server, c)
    page = s.open("#/settings/people")
    _from_menu(page, sam, "Invite")
    page.click(".modal [data-new]")
    page.wait_for_selector("#ask-pass")
    page.locator(".modal", has=page.locator("#ask-pass")).locator("[data-no]").click()
    page.wait_for_selector("#ask-pass", state="detached")
    assert not invited()

    # A mistyped password leaves the invitation open to try again.
    page.click(".modal [data-new]")
    page.fill("#ask-pass", "not my password")
    page.locator(".modal", has=page.locator("#ask-pass")).locator("[data-yes]").click()
    page.wait_for_selector("#toasts .toast")
    assert "incorrect" in page.locator("#toasts").inner_text() and not invited()

    page.click(".modal [data-new]")
    _asked(page, "Invite Sam")
    page.wait_for_selector(".modal .code-box")
    assert invited()
    if folder := os.environ.get("E2E_SCREENSHOTS"):
        page.screenshot(path=f"{folder}/invited.png")
    assert not [e for e in s.errors if "403" not in e]
    s.close()
    c.close()


def test_where_sign_ins_go_is_changed_from_a_phone_with_the_password(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = _phone_tab(browser, fresh_server, c)

    def settings():
        return c.get("/api/settings").json()
    page = s.open("#/settings/developer")
    page.click("label:has(#dev-mode)")
    page.wait_for_selector("#ask-pass")
    page.click(".modal [data-no]")
    page.wait_for_selector(".modal", state="detached")
    assert not page.locator("#dev-mode").is_checked() and not settings()["developer_mode"]
    page.click("label:has(#dev-mode)")
    _asked(page, "Developer mode")
    page.wait_for_selector("[data-action=mode]", state="attached")
    assert settings()["developer_mode"]

    epic = "[data-platform=epic]"
    now = next(p for p in settings()["platforms"] if p["platform"] == "epic")
    label, other = now["label"], "simulated" if now["mode"] != "simulated" else "sandbox"
    page.click("details[data-fold=epic] summary")
    page.click(f"[data-action=mode]{epic}[data-mode={other}]")
    _asked(page, label)
    page.wait_for_selector(f"[data-action=mode]{epic}[data-mode={other}].active")
    page.fill("#cid-production-epic", "made-up-client-id")
    page.click(f"[data-action=save-cid]{epic}[data-slot=production]")
    with page.expect_response(lambda r: r.request.method == "PUT" and "/api/settings/platforms/epic" in r.url):
        _asked(page, label)
    saved = next(p for p in settings()["platforms"] if p["platform"] == "epic")
    assert saved["mode"] == other and saved["client_ids"]["production"]["client_id"] == "made-up-client-id"

    s.open("#/overview")
    page = s.open("#/settings/developer")
    page.fill("#g-redirect", "https://example.net/callback")
    page.click("[data-action=save-relay]")
    with page.expect_response(lambda r: r.request.method == "PUT" and "/api/settings/general" in r.url):
        _asked(page, "Redirect URI")
    assert settings()["relay"]["redirect_uri"] == "https://example.net/callback"

    page = s.open("#/settings/wearables")
    page.click("[data-action=own-app][data-key=oura]")
    page.fill("#w-id-oura", "made-up-app")
    page.click("[data-action=save-wearable][data-key=oura]")
    with page.expect_response(lambda r: r.request.method == "PUT" and "/api/settings/wearables/oura" in r.url):
        _asked(page, settings()["wearables"]["oura"]["label"])
    assert settings()["wearables"]["oura"]["client_id"] == "made-up-app"
    assert not s.errors, s.errors
    s.close()
    c.close()


def test_the_network_switch_on_a_phone_asks_once_wherever_it_is(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = _phone_tab(browser, fresh_server, c)
    net = {**c.get("/api/system/network").json(), "managed": True, "on_network": False, "password_set": True}
    sent = []

    def answer(route):          # as in the Mac and Windows apps, where the door opens and shuts from here
        if route.request.method == "PUT":
            sent.append(route.request.post_data_json)
            net["on_network"] = sent[-1]["enabled"]
            return route.fulfill(json={"ok": True, "restarting": False, "on_network": net["on_network"]})
        return route.fulfill(json=net)
    s.ctx.route("**/api/system/network", answer)

    page = s.open("#/settings/security")
    page.click("label:has(#net-on)")
    _asked(page, "Let other devices connect?", "Phones and computers you pair will be able to connect.")
    page.wait_for_selector("#net-on:checked", state="attached")
    assert [(r["enabled"], r["password"]) for r in sent] == [(True, PASSWORD)]

    # In the pairing dialog the password was just typed.
    net["on_network"] = False
    page = s.open("#/sources?add=phone")
    _asked(page, "Pair a phone")
    page.click("#pair-net label:has(#net-on)")
    page.wait_for_selector("#pair-net", state="detached")
    page.wait_for_selector(".code-box")
    assert page.locator("#ask-pass").count() == 0
    assert [(r["enabled"], r["password"]) for r in sent] == [(True, PASSWORD)] * 2
    assert not s.errors, s.errors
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


def test_an_ai_that_was_never_connected_isnt_listed_as_agreed_to(browser, fresh_server):
    model = Model()
    c = seed(fresh_server, simulated=False)
    s = _phone_tab(browser, fresh_server, c)

    def state():
        cfg = c.get("/api/ai/config").json()
        return cfg["configured"], [a["name"] for a in cfg["cloud_acks"]]

    def connect():
        page.click("[data-action=add-ai] >> nth=0")
        page.click("[data-id=custom]")
        page.fill("#custom-url", model.url)
        page.fill("#custom-label", "Study")
        page.fill("#ai-key", "a key")
        page.click(".modal [data-list]")
        page.wait_for_selector("#ai-model")
        page.click(".modal [data-connect]:not([disabled])")
        page.click("button:has-text('I understand')")
        page.wait_for_selector("#ask-pass")
    page = s.open("#/settings/ai")
    connect()
    page.locator(".modal", has=page.locator("#ask-pass")).locator("[data-no]").click()
    page.wait_for_selector("#ask-pass", state="detached")
    s.settle()
    assert state() == (False, [])
    page.click(".modal [data-cancel]")

    s.open("#/overview")
    page = s.open("#/settings/ai")
    connect()
    with page.expect_response(lambda r: r.request.method == "PUT" and "/api/ai/config" in r.url):
        _asked(page, "Connect Another service")
    assert state() == (True, [f"Study ({model.host})"])
    assert not [e for e in s.errors if "400" not in e]        # the stand-in for a model fails the check that follows
    s.close()
    c.close()


def test_an_address_changed_while_someone_is_asked_is_asked_about_too(browser, fresh_server):
    model = Model()
    local = model.host.replace("127.0.0.1", "localhost")
    c = seed(fresh_server, simulated=False)

    def connect(provider, address, **more):
        r = c.put("/api/ai/config", json={"provider": provider, "base_url": address, "model": "m", **more})
        assert r.status_code == 200, r.text
    connect("local", model.url)
    connect("custom", model.url, label="Study", make_default=False)
    s = _phone_tab(browser, fresh_server, c)

    def state():
        cfg = c.get("/api/ai/config").json()
        return cfg["provider"], [a["name"] for a in cfg["cloud_acks"]]

    def pick_the_other():
        page.click("#default-pick")
        page.click(".model-group[aria-label=Study] .model-option >> nth=0")
        page.wait_for_selector(f".modal:has-text('Send your questions to Study ({model.host})?')")
        connect("custom", model.url.replace("127.0.0.1", "localhost"), label="Study", make_default=False)
        page.click(".modal button:has-text('I understand')")
        page.wait_for_selector(f".modal:has-text('Send your questions to Study ({local})?')")
        assert state() == ("local", [])
        if os.environ.get("E2E_SCREENSHOTS"):
            s.settle()
            page.screenshot(path=os.path.join(os.environ["E2E_SCREENSHOTS"], "ai-address-changed.png"))
    page = s.open("#/settings/ai")
    pick_the_other()
    page.locator(".modal", has_text=f"({local})").locator("[data-no]").click()
    page.wait_for_selector(".modal", state="detached")
    s.settle()
    assert state() == ("local", []) and page.locator("#toasts .toast").count() == 0

    connect("custom", model.url, label="Study", make_default=False)
    s.open("#/overview")
    page = s.open("#/settings/ai")
    pick_the_other()
    with page.expect_response(lambda r: r.request.method == "PUT" and "/api/ai/config" in r.url):
        page.locator(".modal", has_text=f"({local})").locator("[data-yes]").click()
    assert state() == ("custom", [f"Study ({local})"])
    assert not [e for e in s.errors if "409" not in e], s.errors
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
