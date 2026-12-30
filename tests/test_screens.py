"""Computers and browsers paired with this server (app.store.screens): let through the network door, and then signed in
with a password like anywhere else."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core import auth, tls
from app.services import door as door_module, network
from app.store import screens
from tests.conftest import CSRF, PASSPHRASE
from tests.test_accounts import MARIA_PASSWORD, _join, _person, _signed_in_owner
from tests.test_door import DOOR_URL, NONCE, REMOTE, _code_hash, _code_id, _refused, _through_door


def _pair_a_computer(client) -> tuple[TestClient, str]:
    """As the Mac or Windows app joins another computer's server: the code from Settings → Security, proven, then paired."""
    made = client.post("/api/screens/pairing-code", json={}).json()
    assert made["key"] == tls.pin()
    app = _through_door(client.app)
    proof = app.post("/api/devices/pair/hello", json={"code_id": _code_id(made["code"]), "nonce": NONCE}).json()
    from app.core import security
    assert proof["proof"] == security.pairing_proof(_code_hash(made["code"]), NONCE, tls.pin())
    paired = app.post("/api/screens/pair", json={"code": made["code"], "name": "Kitchen iMac"})
    assert paired.status_code == 200, paired.text
    body = paired.json()
    assert body["key"] == tls.pin() and body["screen_token"].startswith(screens.TOKEN_PREFIX)
    return app, body["screen_token"]


def _window(client, app, token) -> TestClient:
    """The app's window, let in by a one-time ticket."""
    ticket = app.post("/api/screens/ticket", headers={**CSRF, "Authorization": f"Bearer {token}"}).json()["ticket"]
    window = TestClient(door_module.gate(client.app), base_url=DOOR_URL, client=REMOTE)
    r = window.get(f"/api/screens/enter?ticket={ticket}", follow_redirects=False)
    assert r.status_code == 303 and screens.COOKIE in window.cookies
    return window


def test_the_log_says_which_computer_was_paired(raw_client):
    client = _signed_in_owner(raw_client)
    _pair_a_computer(client)
    paired = next(e for e in client.get("/api/audit").json()["events"] if e["action"] == "screen.paired")
    assert paired["who"] == "Kitchen iMac"


def test_a_paired_computer_gets_through_and_still_signs_in(raw_client):
    client = _signed_in_owner(raw_client)
    app, token = _pair_a_computer(client)
    window = _window(client, app, token)
    assert window.get("/").status_code == 200 and "<html" in window.get("/").text.lower()
    r = window.get("/api/profiles")
    assert r.status_code == 401 and not _refused(r)          # through the door, but not signed in
    assert window.post("/api/auth/login", json={"password": PASSPHRASE}, headers=CSRF).status_code == 200
    assert window.get("/api/profiles", headers=CSRF).status_code == 200


def test_a_ticket_works_once_and_a_screen_can_be_removed(raw_client):
    client = _signed_in_owner(raw_client)
    app, token = _pair_a_computer(client)
    ticket = app.post("/api/screens/ticket", headers={**CSRF, "Authorization": f"Bearer {token}"}).json()["ticket"]
    first = TestClient(door_module.gate(client.app), base_url=DOOR_URL, client=REMOTE)
    assert first.get(f"/api/screens/enter?ticket={ticket}", follow_redirects=False).status_code == 303
    second = TestClient(door_module.gate(client.app), base_url=DOOR_URL, client=REMOTE)
    second.get(f"/api/screens/enter?ticket={ticket}", follow_redirects=False)
    assert screens.COOKIE not in second.cookies and _refused(second.get("/"))
    listed = client.get("/api/screens").json()["screens"]
    assert [s["name"] for s in listed] == ["Kitchen iMac"]
    assert client.delete(f"/api/screens/{listed[0]['id']}").status_code == 200
    assert _refused(first.get("/"))
    assert app.post("/api/screens/ticket", headers={**CSRF, "Authorization": f"Bearer {token}"}).status_code == 401


def test_a_computer_cant_pair_with_a_made_up_code(raw_client):
    client = _signed_in_owner(raw_client)
    r = _through_door(client.app).post("/api/screens/pair", json={"code": "AAAA-BBBB-CCCC"})
    assert r.status_code == 400


def test_browsers_get_the_doors_own_page_and_pair_only_when_allowed(raw_client):
    client = _signed_in_owner(raw_client)
    browser = _through_door(client.app)
    page = browser.get("/")
    assert page.status_code == 401 and "answers devices paired with it" in page.text
    assert "default-src 'none'" in page.headers["content-security-policy"]
    made = client.post("/api/screens/pairing-code", json={}).json()
    assert browser.post("/pair", data={"code": made["code"]}, follow_redirects=False).status_code == 403

    assert client.put("/api/screens/browsers", json={"enabled": True}).json()["browsers"] is True
    page = browser.get("/settings")
    assert page.status_code == 200 and 'action="/pair"' in page.text
    wrong = browser.post("/pair", data={"code": "AAAA-BBBB-CCCC"}, follow_redirects=False)
    assert wrong.status_code == 400 and "invalid or has expired" in wrong.text
    right = browser.post("/pair", data={"code": made["code"]}, follow_redirects=False,
                         headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"})
    assert right.status_code == 303 and screens.COOKIE in browser.cookies
    assert "<html" in browser.get("/").text.lower() and "Pair this browser" not in browser.get("/").text
    assert browser.post("/api/auth/login", json={"password": PASSPHRASE}, headers=CSRF).status_code == 200
    assert [s["kind"] for s in client.get("/api/screens").json()["screens"]] == ["browser"]
    assert client.get("/api/screens").json()["screens"][0]["name"] == "Mac browser"


def test_only_the_owner_allows_browsers_and_members_see_their_own_computers(raw_client):
    client = _signed_in_owner(raw_client)
    maria, _ = _join(client, _person(client, "Maria"))
    assert maria.put("/api/screens/browsers", json={"enabled": True}).status_code == 403
    _pair_a_computer(client)
    assert maria.get("/api/screens").json()["screens"] == []
    owners = client.get("/api/screens").json()["screens"][0]
    assert maria.delete(f"/api/screens/{owners['id']}").status_code == 404


def test_a_server_with_no_screen_is_set_up_from_another_computer_with_its_setup_code(raw_client):
    """A home server with no screen of its own: the one-time setup code from its log pairs another computer's app (or a
    browser), which then chooses the password. Only until setup is done."""
    from app.core import security
    code = security.format_code(auth.setup_code())
    app = _through_door(raw_client.app)
    assert _refused(app.post("/api/setup", json={"password": PASSPHRASE, "profile_name": "Alex", "accept_terms": True}, headers=CSRF))
    proof = app.post("/api/devices/pair/hello", json={"code_id": _code_id(code), "nonce": NONCE}).json()
    assert proof["proof"] == security.pairing_proof(_code_hash(code), NONCE, tls.pin())
    token = app.post("/api/screens/pair", json={"code": code, "name": "Laptop"}).json()["screen_token"]
    window = _window(raw_client, app, token)
    r = window.post("/api/setup", json={"password": PASSPHRASE, "profile_name": "Alex", "accept_terms": True}, headers=CSRF)
    assert r.status_code == 200, r.text
    # Done: the setup code pairs nothing any more, and the door's page for browsers says so.
    assert _through_door(raw_client.app).post("/api/screens/pair", json={"code": code}).status_code == 400
    assert _refused(_through_door(raw_client.app).get("/"))


def test_a_browser_sets_up_a_server_with_its_setup_code(raw_client):
    from app.core import security
    browser = _through_door(raw_client.app)
    page = browser.get("/")
    assert page.status_code == 200 and "Set up Syntropy Health" in page.text
    assert browser.post("/pair", data={"code": "AAAA-BBBB-CCCC"}, follow_redirects=False).status_code == 400
    r = browser.post("/pair", data={"code": security.format_code(auth.setup_code())}, follow_redirects=False)
    assert r.status_code == 303 and screens.COOKIE in browser.cookies
    assert browser.get("/").status_code == 200 and "Set up Syntropy Health" not in browser.get("/").text


def test_the_setup_code_is_sixteen_characters_and_info_can_ask_for_it(raw_client):
    import re
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{16}", auth.setup_code())
    here = raw_client.get("/health").json()
    from app.core import security
    assert here["setup_code"] == security.format_code(auth.setup_code())
    # Through a reverse proxy, the only other way to reach plain HTTP: not this computer, so no code.
    proxied = TestClient(raw_client.app, client=REMOTE).get("/health", headers={"X-Forwarded-For": REMOTE[0]}).json()
    assert "setup_code" not in proxied


def test_the_pair_command_makes_a_code_for_a_server_with_no_screen(raw_client, capsys, monkeypatch):
    from app import cli
    monkeypatch.setattr(cli, "_local_health", lambda port: {"network_port": 8443})
    monkeypatch.setattr(network, "advertised_addresses", lambda: ["192.168.1.10"])
    monkeypatch.setattr(network, "tailscale_addresses", lambda: [])
    with pytest.raises(SystemExit) as stopped:      # not set up: the setup code is the way in
        cli.pair_command()
    assert "setup code" in str(stopped.value)
    client = _signed_in_owner(raw_client)
    cli.pair_command()
    said = capsys.readouterr().out
    assert "https://192.168.1.10:8443" in said
    code = said.split("Pairing code: ")[1].split()[0]
    paired = _through_door(client.app).post("/api/screens/pair", json={"code": code, "name": "Laptop"})
    assert paired.status_code == 200 and client.get("/api/screens").json()["screens"][0]["name"] == "Laptop"


def test_the_pair_command_makes_nothing_where_there_is_no_server(isolated_data):
    from app import cli
    with pytest.raises(SystemExit):
        cli.pair_command()
    assert list(isolated_data.iterdir()) == []


def test_codes_that_wait_a_week_are_sixteen_characters_and_pairing_codes_twelve(raw_client):
    import re
    client = _signed_in_owner(raw_client)
    invite = client.post(f"/api/profiles/{_person(client, 'Maria')}/invite").json()["code"]
    assert re.fullmatch(r"([A-HJ-NP-Z2-9]{4}-){3}[A-HJ-NP-Z2-9]{4}", invite)
    assert re.fullmatch(r"([A-HJ-NP-Z2-9]{4}-){2}[A-HJ-NP-Z2-9]{4}", client.post("/api/screens/pairing-code", json={}).json()["code"])
    assert re.fullmatch(r"([A-HJ-NP-Z2-9]{4}-){2}[A-HJ-NP-Z2-9]{4}", client.post("/api/devices/pairing-code", json={}).json()["code"])


def test_a_computer_takes_itself_off_the_list_when_it_leaves(raw_client):
    client = _signed_in_owner(raw_client)
    app, token = _pair_a_computer(client)
    window = _window(client, app, token)
    mine = {"Authorization": f"Bearer {token}"}
    assert app.delete("/api/screens/self", headers=mine).status_code == 403                 # not without the header
    assert app.delete("/api/screens/self", headers={**CSRF, **mine}).status_code == 200
    assert client.get("/api/screens").json()["screens"] == [] and _refused(window.get("/"))
    assert app.delete("/api/screens/self", headers={**CSRF, **mine}).status_code == 401


def test_a_windows_cookie_cant_make_tickets_or_remove_the_computer(raw_client):
    client = _signed_in_owner(raw_client)
    app, token = _pair_a_computer(client)
    window = _window(client, app, token)
    copied = {"Authorization": f"Bearer {window.cookies[screens.COOKIE]}"}
    assert app.post("/api/screens/ticket", headers={**CSRF, **copied}).status_code == 401
    assert app.delete("/api/screens/self", headers={**CSRF, **copied}).status_code == 401
    assert window.get("/").status_code == 200           # still a way through the door, as a cookie


def test_a_paired_computer_goes_with_the_account_that_paired_it(raw_client):
    client = _signed_in_owner(raw_client)
    maria, _ = _join(client, _person(client, "Maria"))
    made = maria.post("/api/screens/pairing-code", json={}).json()
    app = _through_door(client.app)
    token = app.post("/api/screens/pair", json={"code": made["code"], "name": "Maria's laptop"}).json()["screen_token"]
    window = _window(client, app, token)
    assert window.get("/").status_code == 200
    assert maria.post("/api/accounts/me/delete", json={"password": MARIA_PASSWORD}).status_code == 200
    assert _refused(window.get("/")) and client.get("/api/screens").json()["screens"] == []
