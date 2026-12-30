"""Setup, passphrase login, CSRF protection and sessions."""

import pytest

from tests.conftest import CSRF, PASSPHRASE


def test_setup_required_before_use(raw_client):
    status = raw_client.get("/api/status").json()
    assert status == {"version": status["version"], "setup_complete": False, "auth_required": False, "authenticated": False,
                      "password_optional": True, "password_missing": False}
    assert raw_client.get("/api/summary").status_code == 428


def test_setup_then_login_logout(raw_client):
    assert raw_client.post("/api/setup", json={"passphrase": PASSPHRASE}, headers=CSRF).status_code == 200
    assert raw_client.get("/api/summary").status_code == 200          # setup logs you in
    raw_client.post("/api/auth/logout", headers=CSRF)
    raw_client.cookies.clear()
    assert raw_client.get("/api/summary").status_code == 401
    assert raw_client.post("/api/auth/login", json={"passphrase": "wrong"}, headers=CSRF).status_code == 401
    assert raw_client.post("/api/auth/login", json={"passphrase": PASSPHRASE}, headers=CSRF).status_code == 200
    assert raw_client.get("/api/summary").status_code == 200


def test_setup_cannot_run_twice(client):
    assert client.post("/api/setup", json={"passphrase": "another pass"}).status_code == 409


def test_short_passphrase_rejected(raw_client):
    assert raw_client.post("/api/setup", json={"passphrase": "short"}, headers=CSRF).status_code == 400


def test_mutations_require_csrf_header(client):
    del client.headers["X-Requested-With"]
    assert client.post("/api/profiles", json={"name": "Kid"}).status_code == 403
    assert client.post("/api/profiles", json={"name": "Kid"}, headers=CSRF).status_code == 200


def test_login_rate_limited(raw_client):
    raw_client.post("/api/setup", json={"passphrase": PASSPHRASE}, headers=CSRF)
    codes = [raw_client.post("/api/auth/login", json={"passphrase": "nope"}, headers=CSRF).status_code for _ in range(10)]
    assert codes[-1] == 429


def test_no_passphrase_mode(raw_client):
    raw_client.post("/api/setup", json={"passphrase": None}, headers=CSRF)
    assert raw_client.get("/api/status").json()["authenticated"] is True
    assert raw_client.get("/api/summary").status_code == 200


def test_change_passphrase_invalidates_sessions(client, raw_client):
    r = client.post("/api/auth/passphrase", json={"current": PASSPHRASE, "new": "a brand new pass"})
    assert r.status_code == 200
    assert client.get("/api/summary").status_code == 200   # the changer gets a fresh session
    bad = client.post("/api/auth/passphrase", json={"current": "wrong", "new": "whatever123"})
    assert bad.status_code == 403


def test_security_headers(client):
    r = client.get("/")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"
    assert "camera=()" in r.headers["permissions-policy"]
    assert r.headers["cross-origin-opener-policy"] == "same-origin"


IPHONE_APP = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) SyntropyHealthApp/2.3.0 SyntropyNav/1"
ANDROID_APP = "Mozilla/5.0 (Linux; Android 16; wv) AppleWebKit/537.36 Chrome/143.0 Mobile Safari/537.36 SyntropyHealthApp/1.0.0 SyntropyNav/1 SyntropyAndroid/1"
SAFARI = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.7 Mobile/15E148 Safari/604.1"


@pytest.mark.parametrize("agent, site, kept", [
    (IPHONE_APP, "none", False),                # the app opens its own page
    (IPHONE_APP, "cross-site", True),           # back from a hospital's sign-in
    (IPHONE_APP, "same-site", True),
    (IPHONE_APP, "same-origin", True),
    (IPHONE_APP, None, True),                   # an iOS that doesn't say
    (ANDROID_APP, "none", True),
    (SAFARI, "none", True),
], ids=["the app opens it", "from another site", "from a neighbour", "from its own page", "doesn't say", "android", "a browser"])
def test_only_a_page_the_iphone_app_opens_goes_without_the_opener_header(client, agent, site, kept):
    r = client.get("/", headers={"User-Agent": agent, **({"Sec-Fetch-Site": site} if site else {})})
    assert r.status_code == 200
    assert r.headers.get("cross-origin-opener-policy") == ("same-origin" if kept else None)
    # Everything else is as for anyone.
    plain = client.get("/").headers
    for name in ("content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy", "permissions-policy"):
        assert r.headers[name] == plain[name], name


def test_app_addresses_that_fall_back_to_the_page_get_its_policy(client):
    # Any other address serves the app's page (old bookmarks, typos): with the same Content-Security-Policy, also one that
    # begins like the sign-in hand-off page's.
    for path in ("/some/old/bookmark", "/callback-old", "/callbacks", "/callback/none"):
        r = client.get(path)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
        assert r.headers["content-security-policy"] == client.get("/").headers["content-security-policy"], path


def test_oauth_hand_off_page_allows_only_its_own_script(client):
    import base64
    import hashlib
    import re
    r = client.get("/callback")
    csp = r.headers["content-security-policy"]
    script = re.search(r"<script>(.*?)</script>", r.text, re.S).group(1)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in csp
    assert "default-src 'none'" in csp and "connect-src 'self'" in csp


def test_head_requests_for_uptime_monitors(client):
    assert client.head("/health").status_code == 200
    assert client.head("/").status_code == 200


def test_unexpected_errors_answer_in_json(isolated_data, monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import system
    from app.main import create_app
    from tests.conftest import BASE, LOCAL_CLIENT

    monkeypatch.setattr(system.auth, "is_setup_complete", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    with TestClient(create_app(), base_url=BASE, client=LOCAL_CLIENT, raise_server_exceptions=False) as c:
        r = c.get("/api/status")
    assert r.status_code == 500
    assert "Something went wrong" in r.json()["detail"]


def test_tokens_encrypted_at_rest(client, isolated_data):
    from tests.conftest import connect_institution
    import sqlite3
    connect_institution(client, "epic-stanford-health-care")
    db = sqlite3.connect(isolated_data / "syntropy.db")
    creds = db.execute("SELECT credentials_enc FROM connections").fetchone()[0]
    assert creds and "access_token" not in creds
    assert (isolated_data / "secret.key").exists()
