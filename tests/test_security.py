"""Safeguards for an app holding health records: a required password, setup only from nearby, login throttling, and
private files."""

import os
import stat

import pytest
from fastapi.testclient import TestClient

from app.core import auth
from tests.conftest import BASE, CSRF, PASSPHRASE


@pytest.fixture
def strict(monkeypatch):
    """The real rule: a password is required (no development allowance)."""
    monkeypatch.delenv("SYNTROPY_ALLOW_NO_PASSWORD", raising=False)


def test_setup_requires_a_password(raw_client, strict):
    r = raw_client.post("/api/setup", json={"profile_name": "Alex"}, headers=CSRF)
    assert r.status_code == 400 and "password" in r.json()["detail"]
    assert raw_client.post("/api/setup", json={"password": PASSPHRASE, "profile_name": "Alex", "accept_terms": True},
                           headers=CSRF).status_code == 200
    status = raw_client.get("/api/status").json()
    assert status["auth_required"] and not status["password_optional"] and status["terms_accepted"]


def test_an_older_setup_without_a_password_must_choose_one(raw_client, monkeypatch):
    raw_client.post("/api/setup", json={"profile_name": "Alex"}, headers=CSRF)      # allowed while developing...
    monkeypatch.delenv("SYNTROPY_ALLOW_NO_PASSWORD")                                 # ...then required
    raw_client.headers.update(CSRF)
    status = raw_client.get("/api/status").json()
    assert status["password_missing"] and not status["terms_accepted"]
    r = raw_client.get("/api/records")
    assert r.status_code == 403 and "password" in r.json()["detail"]
    assert raw_client.put("/api/system/network", json={"enabled": True, "without_password": True}).status_code == 403
    assert raw_client.post("/api/auth/password", json={"current": None, "new": None}).status_code == 400
    assert raw_client.post("/api/auth/password", json={"current": None, "new": PASSPHRASE, "accept_terms": True}).json()["ok"]
    status = raw_client.get("/api/status").json()
    assert not status["password_missing"] and status["terms_accepted"]
    assert raw_client.get("/api/records").status_code == 200


def test_password_cant_be_removed(client, strict):
    r = client.post("/api/auth/password", json={"current": PASSPHRASE, "new": None})
    assert r.status_code == 400


def test_development_allowance_from_the_command_line(raw_client, strict):
    from app.core import settings
    settings.set("dev.allow_no_password", True)
    assert raw_client.post("/api/setup", json={"profile_name": "Alex"}, headers=CSRF).status_code == 200
    assert raw_client.get("/api/status").json()["password_optional"] is True


def test_setup_only_from_nearby(strict):
    from app.main import create_app
    for host, ok in (("1.1.1.1", False), ("8.8.8.8", False), ("192.168.1.20", True), ("100.101.102.103", True)):
        with TestClient(create_app(), base_url=BASE, client=(host, 5000)) as c:
            r = c.post("/api/setup", json={"password": PASSPHRASE, "profile_name": "Alex"}, headers=CSRF)
            assert (r.status_code == 200) is ok, (host, r.text)
            if not ok:
                assert "home network" in r.json()["detail"]
        from app.core import db
        db.reset_migration_cache()
        if ok:
            break      # set up now; the rest is covered


def test_guessing_from_many_addresses_slows_down_but_never_locks_out_the_right_password(client, monkeypatch):
    slept = []
    # time.sleep is everyone's: only what a sign-in waits counts here, not a background rewrite's pause.
    monkeypatch.setattr(auth.time, "sleep", lambda s: slept.append(s) if s == auth.LOGIN_SLOW_S else None)
    # Spread over a password, invitation codes and names nobody signs in with: any one of them tried this often from
    # everywhere stops altogether (test_proxy_trust).
    for i in range(auth.LOGIN_SLOW_AFTER):
        c = TestClient(client.app, base_url=BASE, client=(f"10.0.{i // 250}.{i % 250 + 1}", 5000))
        if i % 3 == 0:
            assert c.post("/api/auth/login", json={"password": "wrong"}, headers=CSRF).status_code == 401
        elif i % 3 == 1:
            assert c.post("/api/invites/check", json={"code": "WRONG-CODE"}, headers=CSRF).status_code == 404
        else:
            assert c.post("/api/auth/login", json={"account": "Nobody", "password": "wrong"}, headers=CSRF).status_code == 401
    assert not slept
    c = TestClient(client.app, base_url=BASE, client=("10.9.9.9", 5000))
    assert c.post("/api/auth/login", json={"password": PASSPHRASE}, headers=CSRF).status_code == 200
    assert slept == [auth.LOGIN_SLOW_S]


def test_one_address_only_uses_up_its_own_tries_at_one_person(raw_client):
    client = raw_client
    assert client.post("/api/setup", json={"password": PASSPHRASE, "profile_name": "Alex"}, headers=CSRF).status_code == 200
    client.headers.update(CSRF)
    maria = client.post("/api/profiles", json={"name": "Maria"}).json()["id"]
    code = client.post(f"/api/profiles/{maria}/invite").json()["code"]
    c = TestClient(client.app, base_url=BASE, client=("10.0.0.5", 5000))
    c.headers.update(CSRF)
    for _ in range(auth.LOGIN_MAX_FAILURES):
        assert c.post("/api/auth/login", json={"account": "Alex", "password": "wrong"}).status_code == 401
    assert c.post("/api/auth/login", json={"account": "Alex", "password": PASSPHRASE}).status_code == 429
    # Another address isn't held back. Nor is another person, or an invitation, from this one.
    other = TestClient(client.app, base_url=BASE, client=("10.0.0.6", 5000))
    assert other.post("/api/auth/login", json={"account": "Alex", "password": PASSPHRASE}, headers=CSRF).status_code == 200
    assert c.post("/api/invites/check", json={"code": code}).status_code == 200
    assert c.post("/api/auth/login", json={"account": "Nobody", "password": "wrong"}).status_code == 401
    # Bad invitation codes don't use up sign-in tries, or the other way round.
    for _ in range(auth.LOGIN_MAX_FAILURES):
        assert c.post("/api/invites/check", json={"code": "ZZZZ-ZZZZ"}).status_code == 404
    assert c.post("/api/invites/check", json={"code": code}).status_code == 429


def test_a_right_password_clears_only_its_own_tries(raw_client):
    client = raw_client
    assert client.post("/api/setup", json={"password": PASSPHRASE, "profile_name": "Alex"}, headers=CSRF).status_code == 200
    c = TestClient(client.app, base_url=BASE, client=("10.0.0.5", 5000))
    c.headers.update(CSRF)
    for _ in range(auth.LOGIN_MAX_FAILURES - 1):
        assert c.post("/api/auth/login", json={"account": "Nobody", "password": "wrong"}).status_code == 401
    assert c.post("/api/auth/login", json={"account": "Alex", "password": PASSPHRASE}).status_code == 200
    c.cookies.clear()
    assert c.post("/api/auth/login", json={"account": "Nobody", "password": "wrong"}).status_code == 401
    assert c.post("/api/auth/login", json={"account": "Nobody", "password": "wrong"}).status_code == 429


def test_wrong_pairing_codes_make_one_address_wait_and_nobody_else(client):
    # Codes are 60 bits and more: guessing from many addresses gets nowhere, and a limit everyone shared would let one
    # device on the network keep everyone else from pairing.
    from app.api import biometrics
    guesser = TestClient(client.app, base_url=BASE, client=("10.0.0.1", 5000))
    answers = [guesser.post("/api/devices/pair", json={"code": "ZZZZ-ZZZZ-ZZZZ", "device_name": "x"}).status_code
               for _ in range(biometrics.PAIR_MAX_FAILURES + 1)]
    assert answers == [400] * biometrics.PAIR_MAX_FAILURES + [429]
    for i in range(30):         # and from many more addresses
        other = TestClient(client.app, base_url=BASE, client=(f"10.0.2.{i + 1}", 5000))
        assert other.post("/api/devices/pair", json={"code": "ZZZZ-ZZZZ-ZZZZ", "device_name": "x"}).status_code == 400
    code = client.post("/api/devices/pairing-code", json={}).json()["code"]
    phone = TestClient(client.app, base_url=BASE, client=("10.0.9.9", 5000))
    assert phone.post("/api/devices/pair", json={"code": code, "device_name": "x"}).status_code == 200


def test_a_burst_of_wrong_codes_gets_no_more_tries_than_one_at_a_time(client):
    import threading
    from app.api import biometrics
    answers: list[int] = []

    def guess():
        c = TestClient(client.app, base_url=BASE, client=("10.0.0.7", 5000))
        answers.append(c.post("/api/devices/pair", json={"code": "ZZZZ-ZZZZ-ZZZZ", "device_name": "x"}).status_code)

    threads = [threading.Thread(target=guess) for _ in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert answers.count(400) == biometrics.PAIR_MAX_FAILURES and answers.count(429) == 40 - biometrics.PAIR_MAX_FAILURES


def _at_once(n: int, run) -> list:
    import threading
    answers: list = []
    threads = [threading.Thread(target=lambda: answers.append(run())) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return answers


@pytest.mark.parametrize("path,body,wrong", [
    ("/api/auth/login", {"password": "wrong"}, 401),
    ("/api/auth/password", {"current": "wrong", "new": "a long new password"}, 403),
    ("/api/invites/check", {"code": "ZZZZ-ZZZZ"}, 404),
])
def test_a_burst_of_wrong_passwords_gets_no_more_tries_than_one_at_a_time(client, monkeypatch, path, body, wrong):
    import time
    from app.store import accounts
    # Whatever is looked up between arriving and answering takes a while, so all of them are on their way together.
    for name in ("password_unreadable", "has_password", "verify_password", "peek_invite"):
        monkeypatch.setattr(accounts, name, lambda *a, real=getattr(accounts, name): (time.sleep(0.05), real(*a))[1])
    cookies = dict(client.cookies)

    def guess() -> int:
        c = TestClient(client.app, base_url=BASE, client=("10.0.0.7", 5000), cookies=cookies, headers=CSRF)
        return c.post(path, json=body).status_code
    answers = _at_once(30, guess)
    assert (answers.count(wrong), answers.count(429)) == (auth.LOGIN_MAX_FAILURES, 30 - auth.LOGIN_MAX_FAILURES)


def test_a_slow_password_check_holds_nobody_else_up(client, monkeypatch):
    import threading
    from app.store import accounts
    checking, finish = threading.Event(), threading.Event()
    real = accounts.verify_password

    def slow(account_id, password):
        if password == "slow to check":
            checking.set()
            assert finish.wait(30)
        return real(account_id, password)
    monkeypatch.setattr(accounts, "verify_password", slow)

    def sign_in(address: str, password: str) -> int:
        return TestClient(client.app, base_url=BASE, client=(address, 5000), headers=CSRF).post(
            "/api/auth/login", json={"password": password}).status_code
    first: list[int] = []
    waiting = threading.Thread(target=lambda: first.append(sign_in("10.0.0.7", "slow to check")))
    waiting.start()
    try:
        assert checking.wait(30)
        assert sign_in("10.0.0.8", PASSPHRASE) == 200 and sign_in("10.0.0.7", "wrong") == 401 and not first
    finally:
        finish.set()
        waiting.join()
    assert first == [401]


def test_right_answers_use_up_no_tries(client):
    maria = client.post("/api/profiles", json={"name": "Maria"}).json()["id"]
    code = client.post(f"/api/profiles/{maria}/invite").json()["code"]
    c = TestClient(client.app, base_url=BASE, client=("10.0.0.5", 5000), headers=CSRF)
    join = {"code": code, "password": "maria's own password", "accept_terms": True}
    for _ in range(auth.LOGIN_MAX_FAILURES + 1):
        assert c.post("/api/auth/login", json={"password": PASSPHRASE}).status_code == 200
        assert c.post("/api/invites/check", json={"code": code}).status_code == 200
        assert c.post("/api/invites/accept", json={**join, "name": "Alex"}).status_code == 409      # someone here has that name
    # A right one in between doesn't bring the wrong ones back: an invitation isn't a password someone may have mistyped.
    for _ in range(auth.LOGIN_MAX_FAILURES - 1):
        assert c.post("/api/invites/check", json={"code": "ZZZZ-ZZZZ"}).status_code == 404
    assert c.post("/api/invites/check", json={"code": code}).status_code == 200
    assert c.post("/api/invites/check", json={"code": "ZZZZ-ZZZZ"}).status_code == 404
    assert c.post("/api/invites/accept", json=join).status_code == 429
    assert len(auth._all_failures) == auth.LOGIN_MAX_FAILURES


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_data_folder_and_database_are_private(client, isolated_data):
    from app.core import config
    assert stat.S_IMODE(os.stat(config.data_dir()).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(config.db_path()).st_mode) == 0o600
