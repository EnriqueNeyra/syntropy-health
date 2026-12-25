"""A Mac or Windows PC joining the household's server on another computer (app.services.joining, app/api/desktop.py,
desktop/joined_server.py): every request it makes there checks the server's key before anything is sent, pairing proves
the server first, and the window gets in with a one-time ticket."""

from __future__ import annotations

import asyncio
import datetime
import json
import os
import socket
import ssl
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desktop"))
import joined_server  # noqa: E402
import own_pages  # noqa: E402
import syntropy_desktop  # noqa: E402
from windows_window import WindowsWindow  # noqa: E402

from app.core import auth, keystore, security, tls  # noqa: E402
from app.services import door as door_module, joining  # noqa: E402
from app.store import screens  # noqa: E402
from tests.conftest import CSRF  # noqa: E402
from tests.test_door import REMOTE, _free_port  # noqa: E402

SECRET = "sh_screen_" + "S3cretTokenThatMustNeverLeave_" * 2


# ---------------------------------------------------------------------------
# Servers to talk to
# ---------------------------------------------------------------------------

def _identity(folder: Path, name: str) -> tuple[Path, Path, str]:
    """A key and a certificate of the test's own, as a server nothing vouches for would have."""
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Syntropy Health")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30)).sign(key, hashes.SHA256()))
    cert_file, key_file = folder / f"{name}.crt", folder / f"{name}.key"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_file, key_file, tls.pin_of(cert)


def _server_context(identity) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(identity[0], identity[1])
    return ctx


def _read_request(conn: socket.socket) -> bytes:
    data = b""
    conn.settimeout(3)
    try:
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(65536)
            if not chunk:
                return data
            data += chunk
        head, _, body = data.partition(b"\r\n\r\n")
        length = next((int(line.split(b":")[1]) for line in head.split(b"\r\n") if line.lower().startswith(b"content-length:")), 0)
        while len(body) < length:
            chunk = conn.recv(65536)
            if not chunk:
                break
            body += chunk
        return head + b"\r\n\r\n" + body
    except (OSError, ssl.SSLError):
        return data


class RecordingServer:
    """HTTPS on 127.0.0.1 with a key of its own, keeping every byte it's sent and answering with ``reply``."""

    def __init__(self, identity, reply: dict, status: str = "200 OK"):
        self.pin = identity[2]
        self.ctx = _server_context(identity)
        self.reply = json.dumps(reply).encode()
        self.status = status
        self.received: list[bytes] = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen()
        self.url = f"https://127.0.0.1:{self.sock.getsockname()[1]}"
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                raw, _ = self.sock.accept()
            except OSError:
                return
            try:
                with self.ctx.wrap_socket(raw, server_side=True) as conn:
                    data = _read_request(conn)
                    self.received.append(data)
                    if data:
                        conn.sendall(f"HTTP/1.1 {self.status}\r\n".encode() + b"Content-Type: application/json\r\nConnection: close\r\n"
                                     + f"Content-Length: {len(self.reply)}\r\n\r\n".encode() + self.reply)
            except (OSError, ssl.SSLError):
                pass

    def saw(self, text: str) -> bool:
        return any(text.encode() in data for data in self.received)

    def close(self) -> None:
        self.sock.close()


class Impostor:
    """Something in between: TLS with a key of its own toward this computer, passing what it's sent on to the real
    server and back, and keeping a copy of everything this computer sent."""

    def __init__(self, identity, upstream_port: int):
        self.ctx = _server_context(identity)
        self.upstream_port = upstream_port
        self.sent: list[bytes] = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen()
        self.url = f"https://127.0.0.1:{self.sock.getsockname()[1]}"
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        upstream_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        upstream_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        upstream_ctx.check_hostname, upstream_ctx.verify_mode = False, ssl.CERT_NONE
        while True:
            try:
                raw, _ = self.sock.accept()
            except OSError:
                return
            try:
                with self.ctx.wrap_socket(raw, server_side=True) as conn, \
                        upstream_ctx.wrap_socket(socket.create_connection(("127.0.0.1", self.upstream_port), timeout=5)) as up:
                    data = _read_request(conn)
                    self.sent.append(data)
                    if not data:
                        continue
                    up.sendall(data.replace(b"Connection: keep-alive", b"Connection: close"))
                    up.settimeout(5)
                    while chunk := up.recv(65536):
                        conn.sendall(chunk)
            except (OSError, ssl.SSLError):
                pass

    def saw(self, text: str) -> bool:
        return any(text.encode() in data for data in self.sent)

    def close(self) -> None:
        self.sock.close()


@pytest.fixture
def identities(tmp_path):
    folder = tmp_path / "certs"
    folder.mkdir()
    return SimpleNamespace(right=_identity(folder, "right"), wrong=_identity(folder, "wrong"))


@pytest.fixture
def door(raw_client, monkeypatch):
    """A household server's real network door, on 127.0.0.1: this test's app, through app.services.door's own listener."""
    from app.services import network
    monkeypatch.setenv("SYNTROPY_NETWORK_PORT", str(_free_port()))
    monkeypatch.setattr(network, "primary_address", lambda: "127.0.0.1")      # rather than asking the network
    monkeypatch.setattr(network, "home_addresses", lambda: ["127.0.0.1"])
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    d = door_module.Door()
    asyncio.run_coroutine_threadsafe(d.start(raw_client.app), loop).result(10)
    d.set_open(True, "127.0.0.1")
    yield SimpleNamespace(url=f"https://127.0.0.1:{d.port}", port=d.port, client=raw_client)
    asyncio.run_coroutine_threadsafe(d.stop(), loop).result(15)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)


@pytest.fixture(autouse=True)
def _no_keeper_left_behind():
    yield
    joining.set_keeper(None)


def _setup_code() -> str:
    return security.format_code(auth.setup_code())


# ---------------------------------------------------------------------------
# The pinned client
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("typed,url", [
    ("192.168.1.20", "https://192.168.1.20:8443"), ("https://192.168.1.20:8444/", "https://192.168.1.20:8444"),
    ("http://mac-mini.local", "https://mac-mini.local:8443"), ("Mac-Mini.tail1234.ts.net", "https://mac-mini.tail1234.ts.net:8443"),
    ("https://[fe80::1]:8443", "https://[fe80::1]:8443"), ("  10.0.0.2:9000  ", "https://10.0.0.2:9000")])
def test_a_typed_address_means_the_door(typed, url):
    assert joining.normalize(typed) == url


@pytest.mark.parametrize("typed", ["", "   ", "file:///etc/passwd", "https://a:99999", "https://[bad", "ftp://x", "https://a b",
                                   "user@192.168.1.20", "https://user:pass@192.168.1.20:8443", "https://192.168.1.20@evil.example",
                                   "https://[fe80::1%25en0]:8443", "https://mäc.local", "https://1.2.3.4.5", "https://256.1.1.1",
                                   "https://foo.123", "https://08.1.1.1", r"https://evil.example\@192.168.1.20"])
def test_what_isnt_an_address_is_refused(typed):
    assert joining.normalize(typed) is None


@pytest.mark.parametrize("typed,url", [
    # IPv4 in the spellings a web view rewrites: kept as it will be seen there.
    ("3232235796", "https://192.168.1.20:8443"), ("0xC0.0xA8.1.20", "https://192.168.1.20:8443"),
    ("192.168.1.020", "https://192.168.1.16:8443"), ("0300.0250.01.024", "https://192.168.1.20:8443"),
    ("192.168.276", "https://192.168.1.20:8443"), ("192.11010324", "https://192.168.1.20:8443"),
    ("192.168.1.20.", "https://192.168.1.20:8443"),
    # IPv6 compressed and in lower case, as WHATWG writes it.
    ("[FE80:0:0:0::1]", "https://[fe80::1]:8443"), ("https://[1:0:2:3:4:5:6:7]:8443", "https://[1:0:2:3:4:5:6:7]:8443"),
    ("[::ffff:192.168.1.20]", "https://[::ffff:c0a8:114]:8443"), ("[0:0:0:0:0:0:0:1]:9443", "https://[::1]:9443"),
    ("https://Mac-Mini.LOCAL:8443", "https://mac-mini.local:8443")])
def test_an_address_is_kept_as_the_web_view_will_see_it(typed, url):
    assert joining.normalize(typed) == url


def test_a_server_whose_key_isnt_proven_doesnt_put_words_on_the_screen(identities):
    # Whatever answers at the address can say anything in its refusal: none of it is shown before its key is proven.
    for status in ("404 Not Found", "429 Too Many Requests"):
        server = RecordingServer(identities.wrong, {"detail": "Call 555-0100 to finish pairing"}, status)
        try:
            with pytest.raises(joining.Refused) as refused:
                joining.pair([server.url], "AAAA-BBBB-CCCC", "Laptop")
            assert "555-0100" not in str(refused.value) and str(refused.value)
        finally:
            server.close()


@pytest.mark.parametrize("code", ["AAAA-BBBB", "AAAA-BBBB-CCCC-D", "AAAA-BBBB-CCCC-DDDD-EEEE", "", "----"])
def test_a_code_that_isnt_12_or_16_characters_is_never_sent(code):
    with pytest.raises(joining.WrongCode, match="12 characters"):
        joining.pair(["https://127.0.0.1:9"], code, "Laptop")


def test_the_right_key_gets_the_request(identities):
    server = RecordingServer(identities.right, {"ticket": "T" * 43})
    try:
        assert joining.ticket(server.url, identities.right[2], SECRET) == "T" * 43
        assert server.saw("POST /api/screens/ticket") and server.saw(f"Bearer {SECRET}") and server.saw("X-Requested-With: syntropy")
    finally:
        server.close()


def test_another_key_never_hears_the_token(identities):
    server = RecordingServer(identities.wrong, {"ticket": "T" * 43})
    try:
        with pytest.raises(joining.KeyMismatch):
            joining.ticket(server.url, identities.right[2], SECRET)
        with pytest.raises(joining.KeyMismatch):
            joining.request(server.url, "GET", "/api/wearables/pair", pin=identities.right[2], headers={"Authorization": f"Bearer {SECRET}"})
        with pytest.raises(joining.KeyMismatch):
            joining.reachable(server.url, identities.right[2])
        time.sleep(0.3)
        # It was connected to, and sent nothing at all: not the token, not even which page.
        assert server.received and all(data == b"" for data in server.received)
    finally:
        server.close()


def test_nothing_answering_is_said_in_words():
    url = f"https://127.0.0.1:{_free_port()}"
    with pytest.raises(joining.Unreachable):
        joining.ticket(url, "pin", SECRET)
    assert joining.reachable(url, "pin") is False
    with pytest.raises(joining.Unreachable, match="No Syntropy Health server answered"):
        joining.probe([url])


def test_proxies_in_the_environment_are_not_used(identities, monkeypatch):
    # A proxy would see the token: the requests go straight to the server.
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    server = RecordingServer(identities.right, {"service": "syntropy-health"})
    try:
        assert joining.reachable(server.url, identities.right[2]) is True
    finally:
        server.close()


# ---------------------------------------------------------------------------
# Pairing against the real door
# ---------------------------------------------------------------------------

def test_hello_proves_the_server_and_its_key(door):
    pin, server_id = joining.hello(door.url, _setup_code())
    from app.core import settings
    assert pin == tls.pin() and server_id == settings.server_id()


def test_a_server_in_between_cant_prove_the_code_and_never_gets_it(door, identities):
    impostor = Impostor(identities.wrong, door.port)
    try:
        code = _setup_code()
        with pytest.raises(joining.KeyMismatch, match="couldn't prove"):
            joining.pair([impostor.url], code, "Laptop")
        assert impostor.saw("POST /api/devices/pair/hello")           # it heard the question, which gives nothing away
        assert not impostor.saw("/api/screens/pair") and not impostor.saw(security.normalize_pairing_code(code)[:6])
        assert not impostor.saw(code)
    finally:
        impostor.close()
    assert screens.list_screens() == []


def test_a_computer_joins_a_new_server_with_its_setup_code_and_its_window_gets_in(door):
    paired = joining.pair([door.url], _setup_code(), "Kitchen iMac")
    assert paired["url"] == door.url and paired["pin"] == tls.pin() and joining.TOKEN.fullmatch(paired["token"])
    assert [s["name"] for s in screens.list_screens()] == ["Kitchen iMac"]

    ticket = joining.ticket(door.url, paired["pin"], paired["token"])
    status, headers, _ = _pinned(door, f"/api/screens/enter?ticket={ticket}")
    assert status == 303 and headers["location"] == "/" and screens.COOKIE in headers["set-cookie"]
    cookie = headers["set-cookie"].split(";")[0]
    status, _, body = _pinned(door, "/", cookie)
    assert status == 200 and b"<html" in body.lower()
    # Once only.
    status, headers, _ = _pinned(door, f"/api/screens/enter?ticket={ticket}")
    assert "set-cookie" not in headers


def test_a_computer_joins_a_set_up_server_with_a_pairing_code(door):
    client = door.client
    r = client.post("/api/setup", json={"passphrase": "correct horse battery", "profile_name": "Alex"}, headers=CSRF)
    assert r.status_code == 200
    made = client.post("/api/screens/pairing-code", json={}, headers=CSRF).json()
    with pytest.raises(joining.WrongCode):          # the setup code is spent once the server is set up
        joining.pair([door.url], _setup_code(), "Laptop")
    paired = joining.pair([door.url], made["code"], "Laptop")
    assert paired["pin"] == made["key"] == tls.pin()
    with pytest.raises(joining.WrongCode):          # and a pairing code works once
        joining.pair([door.url], made["code"], "Laptop")


def test_a_wrong_code_is_refused_before_it_is_sent(door):
    with pytest.raises(joining.WrongCode, match="isn't waiting"):
        joining.pair([door.url], "AAAA-BBBB-CCCC", "Laptop")
    assert screens.list_screens() == []


def test_a_removed_computer_is_told(door):
    paired = joining.pair([door.url], _setup_code(), "Laptop")
    screens.revoke(paired["screen_id"])
    with pytest.raises(joining.Removed):
        joining.ticket(door.url, paired["pin"], paired["token"])


def _pinned(door, path: str, cookie: str = "") -> tuple[int, dict, bytes]:
    """As the window would ask, holding the server to its key."""
    conn, seen = joining._connect(door.url, 5)
    try:
        assert seen == tls.pin()
        conn.request("GET", path, headers={"Cookie": cookie} if cookie else {})
        response = conn.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# This computer's own server: the first-launch page asks it to pair
# ---------------------------------------------------------------------------

@pytest.fixture
def kept(monkeypatch):
    """The desktop app's part, as far as the server sees it: what it was given, and what it ran afterwards."""
    got = SimpleNamespace(paired=[], opened=threading.Event(), asked=[], answer=True)
    joining.set_keeper(lambda paired: (got.paired.append(paired), got.opened.set)[1],
                       lambda name, address: (got.asked.append((name, address)), got.answer)[1])
    monkeypatch.setattr(joining, "this_computer_name", lambda: "Kitchen iMac")
    return got


def test_the_page_pairs_through_this_computers_server_and_never_sees_the_token(door, kept):
    client = door.client
    r = client.post("/api/desktop/probe", json={"url": door.url}, headers=CSRF)
    assert r.status_code == 200 and r.json()["url"] == door.url
    r = client.post("/api/desktop/join", json={"url": door.url, "code": _setup_code(), "name": "Mac mini"}, headers=CSRF)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "url": door.url} and "sh_screen_" not in r.text
    assert kept.opened.wait(5)                  # once the page had its answer
    assert kept.asked == [("Mac mini", door.url)]   # the app asked the person first, in a dialog of its own
    paired = kept.paired[0]
    assert paired["name"] == "Mac mini" and paired["pin"] == tls.pin() and paired["token"].startswith(screens.TOKEN_PREFIX)
    assert screens.list_screens()[0]["name"] == "Kitchen iMac"


def test_the_page_hears_a_wrong_code(door, kept):
    r = door.client.post("/api/desktop/join", json={"url": door.url, "code": "AAAA-BBBB-CCCC"}, headers=CSRF)
    assert r.status_code == 400 and "isn't waiting" in r.json()["detail"]
    assert kept.paired == []


def test_the_page_hears_when_nothing_answers(raw_client, kept):
    r = raw_client.post("/api/desktop/join", json={"url": f"127.0.0.1:{_free_port()}", "code": "AAAA-BBBB-CCCC"}, headers=CSRF)
    assert r.status_code == 404 and "No Syntropy Health server answered" in r.json()["detail"]
    r = raw_client.post("/api/desktop/join", json={"url": "file:///etc/passwd", "code": "AAAA-BBBB-CCCC"}, headers=CSRF)
    assert r.status_code == 400 and "Enter an address" in r.json()["detail"]


def test_only_the_desktop_app_on_this_computer_before_setup_can_join(raw_client, door, kept):
    from fastapi.testclient import TestClient
    body = {"url": door.url, "code": _setup_code()}
    elsewhere = TestClient(raw_client.app, base_url="http://192.168.1.10:8000", client=REMOTE)
    assert elsewhere.post("/api/desktop/join", json=body, headers=CSRF).status_code == 403    # plain HTTP from elsewhere
    assert raw_client.post("/api/desktop/join", json=body).status_code == 403            # a page from another site
    through_door = TestClient(door_module.gate(raw_client.app), base_url=door.url, client=("127.0.0.1", 50000))
    assert through_door.post("/api/desktop/join", json=body, headers=CSRF).status_code == 401
    joining.set_keeper(None)            # not the desktop app (syntropy-health serve, Docker)
    assert raw_client.post("/api/desktop/join", json=body, headers=CSRF).status_code == 404
    assert kept.paired == [] and kept.asked == [] and screens.list_screens() == []


@pytest.mark.parametrize("host,origin", [
    ("evil.local:8000", None), ("printer:8000", None), ("x.internal:8000", None), ("localhost.evil.example:8000", None),
    ("localhost:8001", None), ("localhost", None),           # another port, or none: not this server
    ("localhost:8000", "http://evil.local:8000"), ("localhost:8000", "http://localhost:8001"), ("localhost:8000", "null"),
    ("localhost:8000", "https://localhost:8000")])
def test_only_a_page_of_this_computers_own_server_by_its_own_name_can_ask(raw_client, kept, host, origin):
    # A device on the network can answer for a name (evil.local) with 127.0.0.1 while the person's browser has a page of
    # that name open: the request then comes from this computer, but names the other site.
    headers = {**CSRF, "Host": host, **({"Origin": origin} if origin else {})}
    for method, path in (("GET", "/api/desktop/discover"), ("POST", "/api/desktop/probe"), ("POST", "/api/desktop/join")):
        r = raw_client.request(method, path, json={"url": "192.168.1.20", "code": "AAAA-BBBB-CCCC"}, headers=headers)
        assert r.status_code in (404, 421), (method, path, r.status_code)       # 421: a name the server doesn't answer to
    assert kept.asked == []


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "[::1]:8000", "LOCALHOST:8000"])
def test_this_computers_own_names_are_accepted(raw_client, kept, host):
    headers = {**CSRF, "Host": host, "Origin": f"http://{host.lower()}"}
    r = raw_client.post("/api/desktop/probe", json={"url": "file:///etc/passwd"}, headers=headers)
    assert r.status_code == 400         # got as far as reading the address


def test_joining_waits_for_the_person_and_sends_nothing_if_they_say_no(door, kept):
    kept.answer = False
    r = door.client.post("/api/desktop/join", json={"url": door.url, "code": _setup_code(), "name": "Mac mini"}, headers=CSRF)
    assert r.status_code == 409 and "cancelled" in r.json()["detail"]
    assert kept.asked == [("Mac mini", door.url)] and kept.paired == [] and screens.list_screens() == []


def test_without_a_dialog_to_ask_there_is_no_joining(door, kept):
    joining.set_keeper(lambda paired: None)             # a keeper that can't ask isn't taken
    r = door.client.post("/api/desktop/join", json={"url": door.url, "code": _setup_code()}, headers=CSRF)
    assert r.status_code == 404 and screens.list_screens() == []


def test_once_set_up_there_is_nothing_to_join(client, kept):
    r = client.post("/api/desktop/join", json={"url": "192.168.1.20", "code": "AAAA-BBBB-CCCC"}, headers=CSRF)
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Keeping the pairing
# ---------------------------------------------------------------------------

def test_the_token_is_kept_apart_from_the_preferences(tmp_path):
    prefs = syntropy_desktop.Prefs(tmp_path)
    pairing = joined_server.Pairing(prefs, tmp_path)
    pairing.save("https://192.168.1.20:8443", "Mac mini", "pin-1", "srv", SECRET)
    assert pairing.complete and pairing.token() == SECRET and pairing.name == "Mac mini" and pairing.pin == "pin-1"
    saved = json.loads((tmp_path / "desktop.json").read_text())
    assert SECRET not in json.dumps(saved) and "server_pin" not in saved and saved["server"] == "https://192.168.1.20:8443"
    if os.name != "nt":
        assert stat.S_IMODE((tmp_path / joined_server.TOKEN_FILE).stat().st_mode) == 0o600
        assert stat.S_IMODE((tmp_path / "desktop.json").stat().st_mode) == 0o600
    pairing.forget()
    assert not pairing.complete and pairing.token() is None and not (tmp_path / joined_server.TOKEN_FILE).exists()
    assert not set(json.loads((tmp_path / "desktop.json").read_text())) & set(joined_server.KEYS)


def test_the_address_and_key_come_from_the_secret_not_the_preferences(tmp_path):
    # Whoever can write desktop.json could otherwise have the token sent to an address and a key of their choosing.
    prefs = syntropy_desktop.Prefs(tmp_path)
    joined_server.Pairing(prefs, tmp_path).save("https://192.168.1.20:8443", "Mac mini", "pin-1", None, SECRET)
    text = json.loads((tmp_path / "desktop.json").read_text())
    text.update(server="https://evil.example:8443", server_pin="evil-pin", server_name="Mac mini")
    (tmp_path / "desktop.json").write_text(json.dumps(text))
    pairing = joined_server.Pairing(syntropy_desktop.Prefs(tmp_path), tmp_path)
    assert pairing.url == "https://192.168.1.20:8443" and pairing.pin == "pin-1" and pairing.token() == SECRET


def test_a_damaged_or_altered_secret_is_no_pairing(tmp_path):
    prefs = syntropy_desktop.Prefs(tmp_path)
    joined_server.Pairing(prefs, tmp_path).save("https://192.168.1.20:8443", "Mac mini", "pin-1", None, SECRET)
    for value in ("not base64 json", joined_server._encode({"token": SECRET, "url": "https://user@evil.example:8443", "pin": "p"}),
                  joined_server._encode({"token": "not-a-token", "url": "https://192.168.1.20:8443", "pin": "p"})):
        (tmp_path / joined_server.TOKEN_FILE).write_text(value)
        pairing = joined_server.Pairing(syntropy_desktop.Prefs(tmp_path), tmp_path)
        assert not pairing.complete and pairing.stale and pairing.token() is None


def test_a_named_keychain_that_isnt_there_is_never_written_to(tmp_path, monkeypatch):
    # The tests' own seat belt (conftest: a keychain file that doesn't exist). Given one, the security tool can put an item
    # in the login keychain instead of failing: so it isn't run at all, by the pairing or by the database key.
    monkeypatch.setenv("SYNTROPY_KEY_STORE", keystore.KEYCHAIN)
    assert not Path(os.environ["SYNTROPY_KEYCHAIN_FILE"]).exists() and keystore.named_keychain_missing()
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: ran.append(a) or pytest.fail("ran the security tool"))
    pairing = joined_server.Pairing(syntropy_desktop.Prefs(tmp_path), tmp_path)
    with pytest.raises(keystore.CantSave):
        pairing._keychain_write("value")
    pairing.save("https://192.168.1.20:8443", "Mac mini", "pin-1", None, SECRET)       # kept in the file instead
    assert pairing.prefs.get("server_token_store") == keystore.FILE and pairing.token() == SECRET
    with pytest.raises(keystore.CantSave):
        keystore._keychain_write("account", os.urandom(keystore.KEY_BYTES))
    with pytest.raises(keystore.Unreachable):
        keystore._keychain_tool(["find-generic-password", "-s", keystore.KEYCHAIN_SERVICE, "-w"])
    pairing.forget()
    assert ran == []
    for relative in ("login.keychain-db", "no-such.keychain-db"):     # a name the tool would look up itself
        monkeypatch.setenv("SYNTROPY_KEYCHAIN_FILE", relative)
        assert keystore.named_keychain_missing()


def test_windows_protects_the_token(tmp_path, monkeypatch):
    def stand_in(data: bytes, protect: bool, description: str = "") -> bytes:
        if protect:
            assert description == joined_server.DPAPI_DESCRIPTION
            return b"PROTECTED" + data[::-1]
        return data[len(b"PROTECTED"):][::-1]

    monkeypatch.setenv("SYNTROPY_KEY_STORE", keystore.DPAPI)
    monkeypatch.setattr(keystore, "_dpapi", stand_in)
    prefs = syntropy_desktop.Prefs(tmp_path)
    pairing = joined_server.Pairing(prefs, tmp_path)
    pairing.save("https://192.168.1.20:8443", "PC", "pin-1", None, SECRET)
    assert prefs.get("server_token_store") == keystore.DPAPI and pairing.token() == SECRET
    assert SECRET not in (tmp_path / "desktop.json").read_text() and not (tmp_path / joined_server.TOKEN_FILE).exists()


@pytest.fixture
def keychain(tmp_path, monkeypatch):
    """A keychain file of the test's own, never the login keychain."""
    if sys.platform != "darwin":
        pytest.skip("the Mac's Keychain")
    path = tmp_path.parent / f"{tmp_path.name}-pairing.keychain-db"
    for args in (["create-keychain", "-p", "test", str(path)], ["unlock-keychain", "-p", "test", str(path)],
                 ["set-keychain-settings", str(path)]):
        subprocess.run([keystore.SECURITY_TOOL, *args], check=True, capture_output=True)
    monkeypatch.setenv("SYNTROPY_KEYCHAIN_FILE", str(path))
    monkeypatch.setenv("SYNTROPY_KEY_STORE", keystore.KEYCHAIN)
    yield path
    subprocess.run([keystore.SECURITY_TOOL, "delete-keychain", str(path)], capture_output=True)


def test_the_keychain_keeps_the_token_without_disturbing_the_database_key(tmp_path, keychain):
    database_key = os.urandom(keystore.KEY_BYTES)
    assert keystore.save_to_store(database_key) == keystore.KEYCHAIN
    prefs = syntropy_desktop.Prefs(tmp_path)
    pairing = joined_server.Pairing(prefs, tmp_path)
    pairing.save("https://192.168.1.20:8443", "Mac mini", "pin-1", None, SECRET)
    assert prefs.get("server_token_store") == keystore.KEYCHAIN and pairing.token() == SECRET
    assert not (tmp_path / joined_server.TOKEN_FILE).exists() and SECRET not in (tmp_path / "desktop.json").read_text()
    listing = subprocess.run([keystore.SECURITY_TOOL, "dump-keychain", str(keychain)], capture_output=True, text=True).stdout
    assert joined_server.SERVICE in listing and keystore.KEYCHAIN_SERVICE in listing

    pairing.forget()
    assert pairing.token() is None and keystore.from_store() == database_key       # the database key is still there
    pairing.save("https://192.168.1.20:8443", "Mac mini", "pin-1", None, SECRET)
    keystore.forget()                                                               # and the other way round
    assert pairing.token() == SECRET
    pairing.forget()


# ---------------------------------------------------------------------------
# The desktop app
# ---------------------------------------------------------------------------

class FakeWindow:
    def __init__(self):
        self.loaded, self.pages = [], []

    def load_url(self, url):
        self.loaded.append(url)

    def load_html(self, page):
        self.pages.append(page)

    def show(self):
        pass

    def restore(self):
        pass

    def create_confirmation_dialog(self, title, text):
        self.pages.append(f"{title}: {text}")
        return True


def a_windows_window(**does) -> SimpleNamespace:
    """A stand-in for the Windows app's window, with nothing in it that the real one doesn't have. ``shown`` counts how often it was
    brought back."""
    shown = []
    assert all(callable(getattr(WindowsWindow, name)) for name in (*does, "bring_back"))
    return SimpleNamespace(**does, away=False, bring_back=lambda: shown.append(True), shown=shown)


@pytest.fixture
def desktop(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNTROPY_DATA_DIR", str(tmp_path))
    for hook in ("update_installer", "network_controller", "when_working", "joining_keeper"):
        monkeypatch.setattr(syntropy_desktop, hook, lambda *a: None)
    app = syntropy_desktop.DesktopApp(background=False)
    app.window = FakeWindow()
    monkeypatch.setattr(app.server, "stop", lambda: True)
    return app


def _joined(desktop, door) -> dict:
    paired = {**joining.pair([door.url], _setup_code(), "Laptop"), "name": "Mac mini"}
    then = desktop.paired_with(paired)
    assert then == desktop.open_joined_instead
    return paired


def _rekey(desktop, pin=None, url=None) -> None:
    """As if another server now answered at the address (or the pairing named another one)."""
    held = desktop.pairing.held()
    desktop.pairing.save(url or held["url"], held["name"], pin or held["pin"], held["server_id"], held["token"])


def test_joining_keeps_the_pairing_and_opens_the_server_with_a_ticket(desktop, door):
    paired = _joined(desktop, door)
    assert desktop.joined == door.url and desktop.menu_state()["joined"] == "Mac mini"
    desktop.open_joined_instead()
    assert desktop.window.loaded[-1].startswith(f"{door.url}/api/screens/enter?ticket=")
    pinned = desktop.pinned_server()
    assert pinned.covers("https", "127.0.0.1", door.port) and pinned.pin == paired["pin"]
    with pytest.raises(joining.Refused, match="already"):
        desktop.paired_with(paired)


def test_a_removed_computer_is_offered_pairing_again(desktop, door):
    paired = _joined(desktop, door)
    screens.revoke(paired["screen_id"])
    desktop.open_joined()
    page = desktop.window.pages[-1]
    assert "isn't paired with Mac mini any more" in page and "send('pair-again')" in page and "send('retry')" not in page


def test_another_key_at_the_address_is_said_and_offers_no_way_on(desktop, door):
    _joined(desktop, door)
    _rekey(desktop, pin="a-different-key")
    desktop.open_joined()
    page = desktop.window.pages[-1]
    assert "isn't the Mac mini this computer paired with" in page and "nothing was" in page
    assert "send('pair-again')" in page and desktop.window.loaded == []


def test_a_server_thats_off_is_said(desktop, door):
    _joined(desktop, door)
    _rekey(desktop, url=f"https://127.0.0.1:{_free_port()}")
    desktop.open_joined()
    assert "Can't reach Mac mini" in desktop.window.pages[-1]


def test_the_web_views_refusal_shows_the_page_once(desktop, door):
    _joined(desktop, door)
    for _ in range(3):          # each connection the page tries is refused in turn
        desktop.pinned_server().refused()
    deadline = time.monotonic() + 5
    while not desktop.window.pages and time.monotonic() < deadline:
        time.sleep(0.05)
    time.sleep(0.3)
    assert len(desktop.window.pages) == 1 and "isn't the Mac mini this computer paired with" in desktop.window.pages[0]


def test_a_load_that_fails_on_the_joined_server_tells_a_new_key_from_trouble(desktop, door):
    _joined(desktop, door)
    desktop.on_load_failed(f"{door.url}/", -1004, "Could not connect to the server.")
    assert "Can't reach Mac mini" in desktop.window.pages[-1] and "Could not connect" in desktop.window.pages[-1]
    _rekey(desktop, pin="a-different-key")
    desktop.on_load_failed(f"{door.url}/", -1202, "The certificate for this server is invalid.")
    assert "isn't the Mac mini this computer paired with" in desktop.window.pages[-1]


def test_pairing_again_forgets_everything_and_goes_straight_to_joining(desktop, door, monkeypatch):
    _joined(desktop, door)
    brought_up = []
    monkeypatch.setattr(desktop, "bring_up_own_server", lambda route="": brought_up.append(route))
    desktop.on_request({"type": "pair-again"})                     # only a page the app wrote may ask
    assert desktop.joined and brought_up == []
    desktop.on_request({"type": "pair-again", "_own_page": True})
    assert brought_up == ["/#/join-server"] and not desktop.joined and desktop.pairing.token() is None
    assert not set(json.loads((Path(os.environ["SYNTROPY_DATA_DIR"]) / "desktop.json").read_text())) & set(joined_server.KEYS)


def test_a_different_server_forgets_everything_there_and_here(desktop, door, monkeypatch):
    paired = _joined(desktop, door)
    assert screens.get(paired["screen_id"])
    brought_up, forgot = [], []
    monkeypatch.setattr(desktop, "bring_up_own_server", lambda route="": brought_up.append(route))
    desktop.mac = SimpleNamespace(forget_site_data=forgot.append, away=False, shown=False, in_dock=lambda on: None)
    desktop.on_request({"type": "switch", "_own_page": True})
    assert brought_up == [""] and not desktop.joined and desktop.pairing.token() is None
    assert screens.get(paired["screen_id"]) is None                  # the server took it off its list
    assert forgot == [door.url]                                      # and the window forgot what it kept for it


def test_leaving_a_server_thats_off_still_forgets_it_here(desktop, door, monkeypatch):
    _joined(desktop, door)
    _rekey(desktop, url=f"https://127.0.0.1:{_free_port()}")
    forgot = []
    desktop.win = a_windows_window(forget_server=forgot.append, checks_keys=lambda timeout=30: True)
    monkeypatch.setattr(desktop, "bring_up_own_server", lambda route="": None)
    desktop.on_request({"type": "pair-again", "_own_page": True})
    assert not desktop.joined and len(forgot) == 1


def test_leaving_another_key_at_the_address_sends_it_nothing(desktop, door, monkeypatch):
    paired = _joined(desktop, door)
    _rekey(desktop, pin="a-different-key")
    monkeypatch.setattr(desktop, "bring_up_own_server", lambda route="": None)
    desktop.on_request({"type": "switch", "_own_page": True})
    assert not desktop.joined and screens.get(paired["screen_id"])   # the token wasn't sent to the wrong key


@pytest.mark.parametrize("kind", ["retry", "switch", "pair-again"])
def test_the_joined_servers_own_pages_cant_make_this_computer_leave_or_reload(desktop, door, monkeypatch, kind):
    # Its main frame is "home" to the window, but what it may ask the app stops at the window's looks.
    _joined(desktop, door)
    asked = []
    monkeypatch.setattr(desktop, "switch_server", lambda pair_again=False: asked.append("switch"))
    monkeypatch.setattr(desktop, "open_joined", lambda: asked.append("retry"))
    desktop.on_request({"type": kind, "_origin": door.url, "_from": ("https", "127.0.0.1", door.port), "_main_frame": True})
    assert asked == [] and desktop.joined
    desktop.on_request({"type": kind, "_own_page": True})
    assert asked == ["retry" if kind == "retry" else "switch"]


def test_a_webview2_that_cant_check_keys_doesnt_open_the_server(desktop, door):
    _joined(desktop, door)
    desktop.win = a_windows_window(checks_keys=lambda timeout=30: False)
    desktop.open_joined()
    assert desktop.window.loaded == [] and "Update Microsoft Edge WebView2" in desktop.window.pages[-1]
    assert "send('switch')" in desktop.window.pages[-1] and desktop.win.shown


def test_joining_asks_the_person_in_the_apps_own_dialog(desktop):
    asked = []
    desktop.window.create_confirmation_dialog = lambda title, text: asked.append((title, text)) or False
    assert desktop.confirm_join("Mac mini", "https://192.168.1.20:8443") is False
    assert asked[0][0] == "Join Mac mini at https://192.168.1.20:8443?"
    desktop.window = None
    assert desktop.confirm_join("Mac mini", "https://192.168.1.20:8443") is False


def test_uninstalling_with_the_data_forgets_the_pairing(desktop, door, monkeypatch):
    _joined(desktop, door)
    forgotten = []
    monkeypatch.setattr(desktop.pairing, "forget", lambda: forgotten.append(True))
    for name in ("set_open_at_login", "app_bundle"):
        monkeypatch.setattr(syntropy_desktop, name, lambda *a: None)
    monkeypatch.setattr(keystore, "forget", lambda: None)
    monkeypatch.setattr(syntropy_desktop.shutil, "rmtree", lambda *a, **k: None)
    monkeypatch.setattr(desktop, "quit", lambda: None)
    desktop.uninstall(erase=False)
    assert forgotten == []
    desktop.uninstall(erase=True)
    assert forgotten == [True]


def test_open_in_browser_explains_while_joined(desktop, door, monkeypatch):
    _joined(desktop, door)
    opened = []
    monkeypatch.setattr(syntropy_desktop.webbrowser, "open", opened.append)
    desktop.open_browser()
    assert opened == [] and "Open in Browser isn't available" in desktop.window.pages[-1]
    import tray
    assert "browser" not in {a for a, _t, _c in tray._labels({"joined": "Mac mini"})}


def test_a_mac_that_joined_before_pairing_starts_over(desktop):
    desktop.prefs.update({"role": "join", "server": "http://mac-mini.local:8000", "server_name": "Mac mini", "server_pin": "p"})
    desktop.pairing.reload()
    assert desktop.joined is None and desktop.pairing.stale


def test_a_locked_keychain_keeps_the_pairing_and_says_so(desktop, door, monkeypatch):
    _joined(desktop, door)

    def locked(_self):
        raise keystore.Unreachable("The Keychain didn't answer. It may be locked.")

    monkeypatch.setattr(joined_server.Pairing, "_load", locked)
    desktop.pairing.reload()
    assert desktop.joined == door.url and not desktop.pairing.stale and desktop.pinned_server() is None
    desktop.open_joined()
    assert "may be locked" in desktop.window.pages[-1] and desktop.window.loaded == []


def test_without_webview2_a_joined_pc_says_what_it_needs_and_keeps_its_pairing(desktop, door, monkeypatch):
    _joined(desktop, door)
    told = []
    monkeypatch.setattr(syntropy_desktop, "alert", lambda title, text, offer=None: told.append(text))
    monkeypatch.setattr(syntropy_desktop.SingleInstance, "signal_existing", lambda self: False)
    monkeypatch.setattr(desktop, "start_own_server", lambda: pytest.fail("started a server of its own"))
    desktop.run_in_browser()
    assert "WebView2" in told[0] and "Mac mini" in told[0] and desktop.joined


def test_own_pages_for_the_joined_server_escape_what_they_show():
    for page in (own_pages.removed_page("<b>x</b>"), own_pages.server_changed_page("<b>x</b>", "https://<x>:8443"),
                 own_pages.connecting_page("<b>x</b>"), own_pages.webview_too_old_page("<b>x</b>")):
        assert "<b>x</b>" not in page and "&lt;b&gt;" in page
