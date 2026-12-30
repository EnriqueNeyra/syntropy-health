"""The network door (app.services.door): other devices reach this server only over HTTPS with its own key (app.core.tls),
and only paired ones get further than pairing, whatever network the computer is on."""

from __future__ import annotations

import asyncio
import base64
import datetime
import hashlib
import hmac
import json
import re
import socket
import ssl
import threading

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from fastapi.testclient import TestClient

from app.core import auth, security, settings, tls
from app.services import door as door_module, network
from tests.conftest import CSRF, PASSPHRASE
from tests.test_access_matrix import _app_with_people, _call, _routes
from tests.test_accounts import _person, _phone, _signed_in_owner

DOOR_URL = "https://192.168.1.10:8443"
REMOTE = ("192.168.1.30", 51000)       # another device on the same network: "nearby", by every other rule the app has
NONCE = "a-fresh_Nonce-0123456789"


def _through_door(app, **kwargs) -> TestClient:
    return TestClient(door_module.gate(app), base_url=DOOR_URL, client=REMOTE, **kwargs)


def _refused(r) -> bool:
    """Turned away at the door: the API's answer, or for a page, the door's own (browsers aren't allowed by default)."""
    if r.status_code != 401:
        return False
    if r.headers.get("content-type", "").startswith("text/html"):
        return "This browser isn't paired" in r.text
    return r.json().get("detail") == door_module.REFUSED


# ---------------------------------------------------------------------------
# Who gets through
# ---------------------------------------------------------------------------

def test_a_device_that_isnt_paired_reaches_pairing_and_nothing_else(raw_client):
    client, _, _ = _app_with_people(raw_client)
    stranger = _through_door(client.app)
    surprises = []
    for method, path in _routes(client.app):
        open_to_all = (method, path) in door_module.PAIRING
        if _refused(_call(stranger, method, path)) == open_to_all:
            surprises.append(f"{method} {path}: {'refused' if open_to_all else 'answered'}")
    assert not surprises, "\n".join(surprises)
    # The app's pages and files, and what a sign-in page would need, are refused like the rest.
    for path in ("/", "/index.html", "/static/js/app.js", "/health", "/api/status", "/#/join/ABCD"):
        assert _refused(stranger.get(path)), path
    assert _refused(stranger.post("/api/auth/login", json={"password": PASSPHRASE}, headers=CSRF))


def test_every_pairing_route_the_door_opens_exists(raw_client):
    assert door_module.PAIRING <= set(_routes(raw_client.app))


def test_a_paired_phone_gets_through_and_a_password_alone_doesnt(raw_client):
    client = _signed_in_owner(raw_client)
    paired, _, token, screens = _phone(client)
    phone = _through_door(client.app)
    assert phone.get("/api/wearables/summary", headers=token).status_code == 200
    assert phone.get("/api/wearables/summary", headers={"Authorization": f"Bearer {token['X-Syntropy-Device-Token']}"}).status_code == 200
    # The phone's web view, with the session it was given.
    web = _through_door(client.app, cookies={auth.SESSION_COOKIE: screens.cookies[auth.SESSION_COOKIE]})
    assert web.get("/").status_code == 200
    assert web.get("/api/profiles").status_code == 200
    # A browser signed in with the password, here or anywhere: not a paired device.
    browser = _through_door(client.app, cookies={auth.SESSION_COOKIE: client.cookies[auth.SESSION_COOKIE]})
    assert _refused(browser.get("/api/profiles"))
    assert _refused(_through_door(client.app).get("/api/wearables/summary", headers={"X-Syntropy-Device-Token": "made-up"}))

    assert client.delete(f"/api/devices/{paired['device_id']}").status_code == 200
    assert _refused(phone.get("/api/wearables/summary", headers=token))
    assert _refused(web.get("/"))


def test_an_ai_apps_token_opens_mcp_and_nothing_else(client):
    made = client.post("/api/agents/tokens", json={"name": "Desk"}).json()
    agent = _through_door(client.app, headers={"Authorization": f"Bearer {made['token']}"})
    r = agent.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"MCP-Protocol-Version": "2025-06-18", "Accept": "application/json, text/event-stream"})
    assert not _refused(r) and r.status_code == 200, r.text
    assert _refused(agent.get("/api/profiles"))
    assert _refused(_through_door(client.app, headers={"Authorization": "Bearer sh_agent_made-up"}).post("/mcp", json={}))


def test_what_a_device_says_about_proxies_is_taken_out(client):
    stranger = _through_door(client.app)
    info = stranger.get("/api/wearables/pair", headers={"X-Forwarded-Host": "evil.example", "X-Forwarded-Proto": "http",
                                                        "X-Forwarded-For": "127.0.0.1", "Forwarded": "for=127.0.0.1"}).json()
    assert info["server_url"] == DOOR_URL


def test_websockets_are_refused(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with _through_door(client.app).websocket_connect("/anything"):
            pass


# ---------------------------------------------------------------------------
# Pairing that proves the server
# ---------------------------------------------------------------------------

def _code_hash(code: str) -> str:
    return hashlib.sha256(security.normalize_pairing_code(code).encode()).hexdigest()


def _code_id(code: str) -> str:
    """As the phone apps work it out from the code the person typed."""
    return hashlib.sha256(f"syntropy-code-id:{_code_hash(code)}".encode()).hexdigest()[:32]


def test_the_code_proof_matches_what_the_phone_apps_compute():
    # The same numbers are in the iPhone and Android apps' tests: change them together.
    code_hash = security.hash_token("ABCDEFGHJKLM")
    assert code_hash == "3f63d25fcb898ecfd6c2e2322bfdb11f44fe17dd0dc359e70b7246224bb223e9"
    assert security.code_id(code_hash) == "0f94181da613bdecd19538ea8d3016a3"
    assert security.pairing_proof(code_hash, NONCE, "n4YVhD4d0xkDY-YiCfAUWVLTRTqPMv_uwemK4Tf_Bbc") == \
        "8a04582c14a3b613508a0d1012a4297afc0752513738645719f10eb87a983a34"


def test_pairing_codes_are_twelve_characters_with_the_servers_key(client):
    made = client.post("/api/devices/pairing-code", json={}).json()
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}", made["code"])
    assert made["key"] == tls.pin()
    assert made["link"].startswith("syntropyhealth://pair?") and f"key={made['key']}" in made["link"]
    assert made["qr"].startswith("<svg") and "Pairing code" in made["qr"]
    # It's drawn to fit the box the page gives it. With a size of its own, a long link's code was cut off at the edge.
    head = made["qr"][:made["qr"].index(">")]
    assert "viewBox=" in head and "width=" not in head and "height=" not in head


def test_a_typed_code_proves_the_server_before_it_is_sent(client):
    made = client.post("/api/devices/pairing-code", json={}).json()
    phone = _through_door(client.app)
    r = phone.post("/api/devices/pair/hello", json={"code_id": _code_id(made["code"]), "nonce": NONCE})
    assert r.status_code == 200, r.text
    key = tls.pin()
    expected = hmac.new(_code_hash(made["code"]).encode(), f"{NONCE}:{key}".encode(), hashlib.sha256).hexdigest()
    assert r.json()["key"] == key and r.json()["proof"] == expected
    # A server in between, holding another key, would need an answer made with that key: this one isn't it.
    other = hmac.new(_code_hash(made["code"]).encode(), f"{NONCE}:another-key".encode(), hashlib.sha256).hexdigest()
    assert r.json()["proof"] != other
    paired = phone.post("/api/devices/pair", json={"code": made["code"], "device_name": "Pixel", "platform": "android"})
    assert paired.status_code == 200 and paired.json()["key"] == key
    # Used: nothing is waiting under that name any more.
    assert phone.post("/api/devices/pair/hello", json={"code_id": _code_id(made["code"]), "nonce": NONCE}).status_code == 404


def test_an_invitation_proves_the_server_the_same_way(client):
    maria = _person(client, "Maria")
    made = client.post(f"/api/profiles/{maria}/invite").json()
    assert made["key"] == tls.pin() and made["link"].startswith("syntropyhealth://join?")
    r = _through_door(client.app).post("/api/devices/pair/hello", json={"code_id": _code_id(made["code"]), "nonce": NONCE})
    assert r.status_code == 200 and r.json()["proof"] == security.pairing_proof(_code_hash(made["code"]), NONCE, tls.pin())


def test_guessing_at_codes_is_made_to_wait(client):
    from app.api import biometrics
    phone = _through_door(client.app)
    answers = [phone.post("/api/devices/pair/hello", json={"code_id": f"{i:032x}", "nonce": NONCE}).status_code
               for i in range(biometrics.PAIR_MAX_FAILURES + 1)]
    assert answers[:-1] == [404] * biometrics.PAIR_MAX_FAILURES and answers[-1] == 429


# ---------------------------------------------------------------------------
# The server's own key
# ---------------------------------------------------------------------------

def test_the_key_is_made_once_and_kept_encrypted(client):
    first = tls.pin()
    assert tls.pin() == first and len(base64.urlsafe_b64decode(first + "=")) == 32
    from app.core.db import read
    with read() as conn:
        stored = json.loads(conn.execute("SELECT value FROM app_settings WHERE key = ?", (tls.KEY_SETTING,)).fetchone()["value"])
    assert "PRIVATE KEY" not in json.dumps(stored)
    _, cert = tls.identity()
    assert cert.not_valid_after_utc - cert.not_valid_before_utc <= datetime.timedelta(days=398)


def test_a_certificate_near_its_end_is_renewed_over_the_same_key(client, monkeypatch):
    key, old = tls.identity()
    monkeypatch.setattr(tls, "VALID_DAYS", 10)
    settings.set(tls.CERT_SETTING, tls._certificate(key).public_bytes(serialization.Encoding.PEM).decode())
    monkeypatch.setattr(tls, "VALID_DAYS", 397)
    _, renewed = tls.identity()
    assert renewed.serial_number != old.serial_number
    assert renewed.not_valid_after_utc - datetime.datetime.now(datetime.timezone.utc) > datetime.timedelta(days=300)
    assert tls.pin_of(renewed) == tls.pin_of(old)


# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------

@pytest.fixture
def door_open_at(monkeypatch):
    monkeypatch.setattr(network, "home_addresses", lambda: ["192.168.1.10"])
    network.set_door("0.0.0.0", 8443)
    yield
    network.set_door(None, None)


def test_while_the_door_is_open_devices_are_given_its_https_address(client, door_open_at):
    described = network.describe(8000)
    assert described["on_network"] and described["network_port"] == 8443
    assert described["local_url"] == "http://localhost:8000"
    assert all(a["url"].startswith("https://") and a["url"].endswith(":8443") for a in described["addresses"])
    assert client.post("/api/devices/pairing-code", json={}).json()["server_url"] == "https://192.168.1.10:8443"


def test_with_the_door_shut_there_is_no_address_for_other_devices(client):
    assert not network.on_network() and network.phone_url() is None
    assert network.describe(8000)["addresses"] == []


# ---------------------------------------------------------------------------
# The real listener
# ---------------------------------------------------------------------------

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def real_door(client, monkeypatch):
    """The door's own listener, on 127.0.0.1, run on an event loop of its own as the app's server would."""
    monkeypatch.setenv("SYNTROPY_NETWORK_PORT", str(_free_port()))
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    d = door_module.Door()
    asyncio.run_coroutine_threadsafe(d.start(client.app), loop).result(10)
    assert not d.is_open        # SYNTROPY_LISTEN_HOST isn't set: shut unless asked
    d.set_open(True, "127.0.0.1")
    yield d
    asyncio.run_coroutine_threadsafe(d.stop(), loop).result(15)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)


def _pinned_get(port: int, path: str, pin: str) -> tuple[int, bytes]:
    """As the phone apps do: trust nothing but the key, by its SHA-256, whatever the name."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw, ctx.wrap_socket(raw) as conn:
        cert = x509.load_der_x509_certificate(conn.getpeercert(binary_form=True))
        if tls.pin_of(cert) != pin:
            raise ssl.SSLError("the server's key doesn't match the pin")
        conn.sendall(f"GET {path} HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        data = b""
        while chunk := conn.recv(65536):
            data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    return int(head.split()[1]), body


def test_the_door_speaks_https_with_the_servers_own_key(real_door):
    port = real_door.port
    assert network.on_network() and network.door_port() == port
    status, body = _pinned_get(port, "/api/wearables/pair", tls.pin())
    assert status == 200 and json.loads(body)["server_url"] == f"https://127.0.0.1:{port}"
    status, body = _pinned_get(port, "/api/profiles", tls.pin())
    assert status == 401 and json.loads(body) == {"detail": door_module.REFUSED, "unpaired": True}
    with pytest.raises(ssl.SSLError):
        _pinned_get(port, "/api/wearables/pair", "a-different-key")


def test_the_door_doesnt_speak_plain_http_or_pass_ordinary_certificate_checks(real_door):
    port = real_door.port
    with socket.create_connection(("127.0.0.1", port), timeout=5) as plain:
        plain.sendall(b"GET /api/wearables/pair HTTP/1.0\r\nHost: x\r\n\r\n")
        try:
            answer = plain.recv(1024)
        except ConnectionResetError:
            answer = b""
    assert not answer.startswith(b"HTTP/")
    with pytest.raises(ssl.SSLCertVerificationError):
        with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
            usual = ssl.create_default_context()
            usual.minimum_version = ssl.TLSVersion.TLSv1_2
            usual.wrap_socket(raw, server_hostname="syntropyhealth.local")


def test_the_door_shuts(real_door):
    port = real_door.port
    real_door.set_open(False)
    assert not network.on_network()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=2).close()


def test_the_app_opens_its_door_once_started_and_shuts_it_when_it_stops(monkeypatch):
    """The whole app under uvicorn, as `syntropy-health serve` and the desktop app run it: plain HTTP for this computer,
    and the door, opened by the app's own start-up (here on 127.0.0.1, so nothing outside this computer is involved)."""
    import time
    import urllib.request

    import uvicorn

    from app.main import create_app
    monkeypatch.setattr(network, "door_host", lambda: "127.0.0.1")
    monkeypatch.setenv("SYNTROPY_NETWORK_PORT", str(_free_port()))
    local = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=local, lifespan="on", log_config=None,
                                           http="h11", ws="none"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 30
        while not network.on_network() and time.monotonic() < deadline:
            time.sleep(0.05)
        door_port = network.door_port()
        assert server.started and door_port
        with urllib.request.urlopen(f"http://127.0.0.1:{local}/api/wearables/pair", timeout=5) as r:
            assert json.loads(r.read())["server_url"] == f"http://127.0.0.1:{local}"
        status, body = _pinned_get(door_port, "/api/wearables/pair", tls.pin())
        assert status == 200 and json.loads(body)["server_url"] == f"https://127.0.0.1:{door_port}"
        assert _pinned_get(door_port, "/api/profiles", tls.pin())[0] == 401
        status, body = _pinned_get(door_port, "/", tls.pin())      # not set up yet: the way to set it up from elsewhere
        assert status == 200 and b"setup code" in body
    finally:
        server.should_exit = True
        thread.join(30)
    assert not thread.is_alive() and not network.on_network()


def test_an_invited_persons_phone_joins_and_pairs_through_the_door_in_one_step(client):
    maria = _person(client, "Maria")
    made = client.post(f"/api/profiles/{maria}/invite").json()
    phone = _through_door(client.app)
    assert phone.post("/api/invites/check", json={"code": made["code"]}, headers=CSRF).json()["name"] == "Maria"
    r = phone.post("/api/invites/accept", headers=CSRF, json={"code": made["code"], "password": "maria's own password",
                                                              "accept_terms": True, "device_name": "Maria's iPhone"})
    assert r.status_code == 200, r.text
    device = r.json()["device"]
    assert device["profile_id"] == maria and device["key"] == tls.pin() and device["server_url"] == DOOR_URL
    token = {"X-Syntropy-Device-Token": device["device_token"]}
    assert phone.get("/api/wearables/summary", headers=token).status_code == 200
    # No password's session is left behind for a phone that paired instead.
    assert auth.SESSION_COOKIE not in phone.cookies and "set-cookie" not in r.headers
    assert _refused(phone.post("/api/devices/pairing-code", json={}, headers=CSRF))


def test_without_a_password_a_phones_web_view_still_gets_through(raw_client):
    """Developing with no password: on this computer nobody needs a session, but through the door the web view does."""
    raw_client.post("/api/setup", json={"profile_name": "Alex", "accept_terms": True}, headers=CSRF)
    made = raw_client.post("/api/devices/pairing-code", json={}, headers=CSRF).json()
    phone = _through_door(raw_client.app)
    paired = phone.post("/api/devices/pair", json={"code": made["code"], "device_name": "iPhone"}).json()
    token = {"X-Syntropy-Device-Token": paired["device_token"]}
    cookie = phone.post("/api/devices/web-session", headers=token).json()["cookie"]
    assert cookie and cookie["name"] == auth.SESSION_COOKIE
    web = _through_door(raw_client.app, cookies={cookie["name"]: cookie["value"]})
    assert web.get("/").status_code == 200
    # On this computer, as before: nothing to sign in to.
    assert raw_client.post("/api/devices/web-session", headers=token).json()["cookie"] is None


# ---------------------------------------------------------------------------
# What anyone on the network can do to the door without being paired
# ---------------------------------------------------------------------------

def _tls(port: int) -> ssl.SSLSocket:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    return ctx.wrap_socket(socket.create_connection(("127.0.0.1", port), timeout=5))


def _ask(conn: ssl.SSLSocket, path: str = "/api/wearables/pair", token: str = "") -> int:
    """One request on a kept-open connection, its whole answer read; the status."""
    known = f"X-Syntropy-Device-Token: {token}\r\n" if token else ""
    conn.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\n{known}\r\n".encode())
    data = b""
    while b"\r\n\r\n" not in data:
        piece = conn.recv(65536)
        if not piece:
            return 0
        data += piece
    head, _, body = data.partition(b"\r\n\r\n")
    length = next((int(line.split(b":")[1]) for line in head.split(b"\r\n") if line.lower().startswith(b"content-length")), 0)
    while len(body) < length:
        piece = conn.recv(65536)
        if not piece:
            return 0
        body += piece
    return int(head.split()[1])


def _closed_by_server(conn: ssl.SSLSocket, within: float) -> bool:
    conn.settimeout(within)
    try:
        return conn.recv(1) == b""
    except (TimeoutError, socket.timeout):
        return False
    except OSError:
        return True


def test_a_connection_that_sends_nothing_is_closed(real_door, monkeypatch):
    monkeypatch.setattr(door_module, "FIRST_REQUEST_S", 0.4)
    idle, slow = _tls(real_door.port), _tls(real_door.port)
    slow.sendall(b"GET /api/wearables/pair HTTP/1.1\r\nHost: x\r\nX-Half:")        # headers never finished
    assert _closed_by_server(idle, 3) and _closed_by_server(slow, 3)
    # One that asks properly is answered, and may ask again on the same connection.
    polite = _tls(real_door.port)
    assert _ask(polite) == 200 and _ask(polite) == 200
    polite.close()


def test_only_a_paired_devices_connection_waits_for_its_next_tap(real_door, client, monkeypatch):
    monkeypatch.setattr(door_module, "FIRST_REQUEST_S", 0.4)
    monkeypatch.setattr(door_module, "KNOWN_IDLE_S", 2)
    monkeypatch.setattr(network, "home_addresses", lambda: ["192.168.1.10"])
    made = client.post("/api/devices/pairing-code", json={}).json()
    token = client.post("/api/devices/pair", json={"code": made["code"], "device_name": "iPhone"}).json()["device_token"]
    phone, stranger, refused = (_tls(real_door.port) for _ in range(3))
    assert _ask(phone, "/api/wearables/summary", token) == 200
    assert _ask(stranger) == 200 and _ask(refused, "/api/wearables/summary", "made-up") == 401
    assert _closed_by_server(stranger, 1.2) and _closed_by_server(refused, 1.2)
    assert _ask(phone, "/api/wearables/summary", token) == 200         # still there
    # Having been let in once doesn't hold it for what comes after without the token, nor for good.
    assert _ask(phone) == 200 and _closed_by_server(phone, 1.2)
    phone = _tls(real_door.port)
    assert _ask(phone, "/api/wearables/summary", token) == 200 and _closed_by_server(phone, 4)


def test_the_servers_own_clock_leaves_a_paired_devices_connection_open(real_door, client, monkeypatch):
    """uvicorn has one too, for what comes after an answer: five seconds unless told otherwise, whoever is asking."""
    monkeypatch.setattr(door_module, "ANSWERED_IDLE_S", 0.4)
    monkeypatch.setattr(door_module, "KNOWN_IDLE_S", 3)
    monkeypatch.setattr(network, "home_addresses", lambda: ["192.168.1.10"])
    made = client.post("/api/devices/pairing-code", json={}).json()
    token = client.post("/api/devices/pair", json={"code": made["code"], "device_name": "iPhone"}).json()["device_token"]
    phone, stranger = _tls(real_door.port), _tls(real_door.port)
    assert _ask(phone, "/api/wearables/summary", token) == 200 and _ask(stranger) == 200
    assert _closed_by_server(stranger, 1.2)
    assert _ask(phone, "/api/wearables/summary", token) == 200 and _closed_by_server(phone, 5)


def test_a_request_whose_body_stops_coming_is_closed(real_door, monkeypatch):
    monkeypatch.setattr(door_module, "BODY_STALL_S", 0.4)
    stalled = _tls(real_door.port)
    stalled.sendall(b"POST /api/devices/pair HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
                    b"Content-Length: 500\r\n\r\n{\"code\":")
    assert _closed_by_server(stalled, 3)


def test_one_address_can_only_hold_so_many_connections(real_door, monkeypatch):
    monkeypatch.setattr(door_module, "MAX_PER_ADDRESS", 3)
    held = [_tls(real_door.port) for _ in range(3)]
    for conn in held:           # make sure each is counted before the next is judged
        assert _ask(conn) == 200
    extra = _tls(real_door.port)
    assert _closed_by_server(extra, 3)
    held[0].close()
    import time
    time.sleep(0.3)
    again = _tls(real_door.port)
    assert _ask(again) == 200
    for conn in (*held[1:], again):
        conn.close()


def test_a_key_that_cant_be_read_is_said_not_replaced(client):
    first = tls.pin()
    from app.core.db import db
    with db() as conn:      # as after the database's own key was replaced: there, and unreadable
        conn.execute("UPDATE app_settings SET value = ? WHERE key = ?", (json.dumps("not-what-was-stored"), tls.KEY_SETTING))
    with pytest.raises(tls.Unreadable):
        tls.pin()
    r = client.post("/api/devices/pairing-code", json={})
    assert r.status_code == 503 and "can't be read" in r.json()["detail"]
    tls.forget()            # `syntropy-health key new-door`: on purpose, a different server from now on
    assert tls.pin() != first


def test_an_unrelated_cookie_doesnt_lock_a_paired_browser_out(raw_client):
    client = _signed_in_owner(raw_client)
    _, _, _, screens_client = _phone(client)
    session = screens_client.cookies[auth.SESSION_COOKIE]
    for other in ('other=a b', 'prefs={"a":1}', "path=/x", "café=1"):
        web = _through_door(client.app, headers={"Cookie": f"{other}; {auth.SESSION_COOKIE}={session}; z=1".encode("utf-8")})
        assert web.get("/api/profiles", headers=CSRF).status_code == 200, other


def test_through_the_door_nothing_is_this_computer(raw_client):
    # Even from a loopback address (another program here, a forwarder): the setup code and local details stay local.
    here_via_door = TestClient(door_module.gate(raw_client.app), base_url="https://127.0.0.1:8443", client=("127.0.0.1", 50000))
    asked = here_via_door.get("/health")        # not set up yet: the door's own page for the setup code, not the answer
    assert "Set up Syntropy Health" in asked.text and security.format_code(auth.setup_code()) not in asked.text
    assert _refused(here_via_door.get("/api/status"))
    assert "setup_code" in raw_client.get("/health").json()
    renamed = raw_client.get("/health", headers={"Host": "printer.local:8000"}).json()
    assert "setup_code" not in renamed and "network_port" not in renamed
