"""Computers and browsers paired with this server (app.store.screens): let through the network door, and then signed in
with a password like anywhere else."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core import auth, tls
from app.services import door as door_module
from app.store import screens
from tests.conftest import CSRF, PASSPHRASE
from tests.test_accounts import _join, _person, _signed_in_owner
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


@pytest.fixture(autouse=True)
def _fresh_tries():
    from app.api import screens as screens_api
    screens_api._failures.clear()
    screens_api._all_failures.clear()
    yield
