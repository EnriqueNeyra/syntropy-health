"""
The Mac and Windows apps joining the household's server on another computer, instead of running one of their own.

That server answers other computers only through its network door (app.services.door): HTTPS with its own key, which
nothing vouches for. So every request made to it from here goes over a connection whose key is read before anything is
sent, and is compared with the key this computer pinned when it paired (app.core.tls.pin_of: the SHA-256 of the key's
SubjectPublicKeyInfo). A different key means another server, and the request is never sent.

Pairing, with a code typed from that server's Settings → Security → Pair a computer (or, while it isn't set up yet, its
one-time setup code):

1. ``hello``: on a new connection, read the server's key, then ask it to prove it made the code (POST
   /api/devices/pair/hello). Its answer is a proof made with the code and the key it holds; the same made here with the key
   seen on this connection has to match, or nothing more is sent.
2. ``pair``: send the code (POST /api/screens/pair) to the server holding that key, which answers with this computer's token.
3. To open the window: swap the token for a one-time ticket (POST /api/screens/ticket), which the window takes to
   GET /api/screens/enter.

Run in Python, by this computer's own server (POST /api/desktop/join) and by the desktop app, never by the page: the token
never reaches a page, and the page's Content-Security-Policy keeps it to this computer's server anyway.
"""

from __future__ import annotations

import hmac
import http.client
import ipaddress
import json
import logging
import platform
import re
import secrets
import ssl
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from app.core import security

log = logging.getLogger("syntropy.joining")

DEFAULT_PORT = 8443                 # the network door's first port (app.services.door.FIRST_PORT)
TIMEOUT = 8.0
MAX_ANSWER = 256 * 1024
TOKEN = re.compile(r"sh_screen_[A-Za-z0-9_-]{20,200}")
TICKET = re.compile(r"[A-Za-z0-9_-]{20,200}")
# Pairing codes (Settings → Security → Pair a computer), and a new server's setup code (app.core.security).
CODE_LENGTHS = (security.DEVICE_CODE_LENGTH, security.LONG_CODE_LENGTH)


class Refused(Exception):
    """Joining or opening the joined server stopped here, with what to tell the person. ``status`` is what the page's
    request is answered with."""

    status = 400


class Unreachable(Refused):
    """Nothing that speaks for a Syntropy Health server answered (off, asleep, another network, a mistyped address)."""

    status = 404


class KeyMismatch(Refused):
    """The server at that address holds another key than the one pinned, or couldn't prove the one it showed: not the
    server this computer paired with (or meant to pair with). Nothing was sent to it."""

    status = 409


class WrongCode(Refused):
    status = 400


class Removed(Refused):
    """The server no longer knows this computer's token: it was removed in Settings → Security there."""

    status = 401


class TooMany(Refused):
    status = 429


@dataclass
class Answer:
    status: int
    body: Any           # the JSON answer, or None
    pin: str            # the key the server showed on this connection


def canonical_host(host: Optional[str]) -> Optional[str]:
    """A host as a web view's address leaves it, by the WHATWG URL rules Chromium (WebView2) and WebKit follow: an IPv4
    address in any spelling (3232235796, 0xC0.0xA8.1.20, 192.168.1.020, which is octal) as four decimal numbers, an IPv6
    address compressed in lower case and without brackets, a name in lower case. Comparing these, rather than what was
    typed, is what makes "the joined server's address" mean the same thing here and in the web view. None for anything
    this app doesn't pair with: an IPv6 zone, a name outside plain ASCII, anything empty."""
    text = (host or "").strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    if not text:
        return None
    if ":" in text:
        if "%" in text:
            return None
        try:
            return _ipv6_text(ipaddress.IPv6Address(text))
        except ValueError:
            return None
    text = text.lower()
    labels = text.split(".")
    last = labels[-2] if labels[-1] == "" and len(labels) > 1 else labels[-1]
    if re.fullmatch(r"[0-9]+|0x[0-9a-f]*", last):        # "ends in a number": an IPv4 address, or no host at all
        return _ipv4_text(labels)
    return text if re.fullmatch(r"[a-z0-9_-]+(\.[a-z0-9_-]+)*\.?", text) else None


def _ipv4_text(labels: list[str]) -> Optional[str]:
    if labels[-1] == "" and len(labels) > 1:
        labels = labels[:-1]
    if len(labels) > 4 or "" in labels:
        return None
    numbers = []
    for label in labels:
        if re.fullmatch(r"0x[0-9a-f]*", label):
            numbers.append(int(label[2:] or "0", 16))
        elif re.fullmatch(r"0[0-7]+", label):
            numbers.append(int(label[1:], 8))
        elif re.fullmatch(r"0|[1-9][0-9]*", label):
            numbers.append(int(label))
        else:
            return None
    if any(n > 255 for n in numbers[:-1]) or numbers[-1] >= 256 ** (5 - len(numbers)):
        return None
    value = numbers[-1] + sum(n * 256 ** (3 - i) for i, n in enumerate(numbers[:-1]))
    return str(ipaddress.IPv4Address(value))


def _ipv6_text(address: ipaddress.IPv6Address) -> str:
    """As WHATWG writes one: hex pieces, the first longest run of two or more zero pieces as "::" (Python's own form
    differs for a single zero piece and for IPv4-mapped addresses)."""
    pieces = [int.from_bytes(address.packed[i:i + 2], "big") for i in range(0, 16, 2)]
    start, length, i = -1, 1, 0
    while i < 8:
        if pieces[i]:
            i += 1
            continue
        j = i
        while j < 8 and not pieces[j]:
            j += 1
        if j - i > length:
            start, length = i, j - i
        i = j
    if start < 0:
        return ":".join(f"{p:x}" for p in pieces)
    return (":".join(f"{p:x}" for p in pieces[:start]) + "::" + ":".join(f"{p:x}" for p in pieces[start + length:]))


def url_host(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def normalize(raw: str) -> Optional[str]:
    """An address typed or found, as this computer reaches the door: https, and the door's first port unless one is
    given, with its host in canonical form (canonical_host). http:// becomes https://, since the door speaks nothing else.
    None for anything that isn't an address, or that names a user (user@host): nothing to do with a server."""
    raw = (raw or "").strip().rstrip("/")
    if not raw or any(c.isspace() or c == "\\" for c in raw):
        return None
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
        if parts.scheme.lower() not in ("http", "https") or "@" in parts.netloc:
            return None
        port = parts.port or DEFAULT_PORT
    except ValueError:      # https://[bad, or a port above 65535
        return None
    host = canonical_host(parts.hostname)
    if host is None:
        return None
    return f"https://{url_host(host)}:{port}"


def _place(url: str) -> tuple[str, int]:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise Unreachable(f"{url} isn't an address this computer can pair with.")
    return parts.hostname, parts.port or DEFAULT_PORT


def _context() -> ssl.SSLContext:
    # Nothing vouches for the server's certificate, so it isn't checked the usual way: its key is compared with the pin.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def pin_of_der(der: bytes) -> str:
    from cryptography import x509

    from app.core import tls
    return tls.pin_of(x509.load_der_x509_certificate(der))


def _connect(url: str, timeout: float) -> tuple[http.client.HTTPSConnection, str]:
    """A connection of its own, and the key the server showed on it. No request has been sent yet."""
    host, port = _place(url)
    conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=_context())
    try:
        conn.connect()
        der = conn.sock.getpeercert(binary_form=True) if conn.sock else None
        if not der:
            raise Unreachable(f"The server at {url} didn't show a certificate.")
        return conn, pin_of_der(der)
    except Refused:
        conn.close()
        raise
    except (OSError, ValueError) as exc:
        conn.close()
        raise Unreachable(f"Nothing answered at {url} ({_reason(exc)}).") from exc


def _reason(exc: BaseException) -> str:
    text = str(exc).strip() or type(exc).__name__
    return text[:160]


def _send(conn: http.client.HTTPSConnection, url: str, method: str, path: str, body: Any,
          headers: Optional[dict[str, str]]) -> tuple[int, Any]:
    sent = {"Accept": "application/json", "User-Agent": "SyntropyHealthDesktop", **(headers or {})}
    payload = None
    if body is not None:
        payload = json.dumps(body).encode()
        sent["Content-Type"] = "application/json"
    try:
        conn.request(method, path, body=payload, headers=sent)
        response = conn.getresponse()
        data = response.read(MAX_ANSWER + 1)
    except (OSError, http.client.HTTPException) as exc:
        raise Unreachable(f"The server at {url} stopped answering ({_reason(exc)}).") from exc
    if len(data) > MAX_ANSWER:
        raise Unreachable(f"The server at {url} didn't answer as Syntropy Health does.")
    try:
        parsed = json.loads(data) if data else None
    except ValueError:
        parsed = None
    return response.status, parsed


def request(url: str, method: str, path: str, *, pin: Optional[str], body: Any = None,
            headers: Optional[dict[str, str]] = None, timeout: float = TIMEOUT) -> Answer:
    """One request over a connection of its own, sent only once the server's key is shown to be ``pin``. ``pin=None``
    takes any key: only for asking an address what it is before pairing, when nothing secret is sent."""
    conn, seen = _connect(url, timeout)
    try:
        if pin is not None and not hmac.compare_digest(seen.encode(), pin.encode()):
            log.warning("The server at %s showed another key than the one this computer paired with", url)
            raise KeyMismatch(f"The server at {url} isn't the one this computer paired with.")
        status, parsed = _send(conn, url, method, path, body, headers)
        return Answer(status, parsed, seen)
    finally:
        conn.close()


def _detail(answer: Answer, fallback: str) -> str:
    detail = answer.body.get("detail") if isinstance(answer.body, dict) else None
    return detail if isinstance(detail, str) and detail else fallback


# ---------------------------------------------------------------------------
# Before pairing
# ---------------------------------------------------------------------------

def probe(urls: list[str]) -> dict[str, Any]:
    """Which of these addresses (one server's name and its address, say) a Syntropy Health server answers at. Sends
    nothing but the question, which anyone may ask the door."""
    last: Optional[Refused] = None
    for url in urls:
        try:
            answer = request(url, "GET", "/api/wearables/pair", pin=None, timeout=5.0)
        except Refused as exc:
            last = exc
            continue
        if isinstance(answer.body, dict) and answer.body.get("service") == "syntropy-health":
            return {"url": url, "version": answer.body.get("version"), "key": answer.pin}
        last = Unreachable(f"Something answered at {url}, but it isn't Syntropy Health.")
    raise Unreachable(_nothing_answered(urls, last))


def _nothing_answered(urls: list[str], last: Optional[Refused]) -> str:
    if last is not None:
        log.info("Nothing answered at %s: %s", ", ".join(urls), last)
    where = urls[0] if urls else "that address"
    return (f"No Syntropy Health server answered at {where}. Check the address (on that computer, Settings → Security "
            "lists it), that the computer is on and awake, and that it lets other devices connect.")


def hello(url: str, code: str) -> tuple[str, Optional[str]]:
    """The server proves it made ``code``, over a connection whose key is read first. Returns that key's pin (to pin) and
    the server's id. Raises KeyMismatch when the proof doesn't hold for the key this connection showed."""
    code_hash = security.hash_token(security.normalize_pairing_code(code))
    nonce = secrets.token_urlsafe(24)
    conn, seen = _connect(url, TIMEOUT)
    try:
        status, body = _send(conn, url, "POST", "/api/devices/pair/hello", {"code_id": security.code_id(code_hash), "nonce": nonce}, None)
    finally:
        conn.close()
    # Nothing this server says is shown yet: its key isn't proven, so the words are this app's own.
    if status == 404:
        raise WrongCode("That code isn't waiting on that server. Check that you typed it as it appears in Settings → "
                        "Security → Pair a computer there (or, for a new server, its setup code), and that it hasn't "
                        "expired.")
    if status == 429:
        raise TooMany("That server is turning away codes for now, after too many attempts. Wait a few minutes and try "
                      "again.")
    if status != 200 or not isinstance(body, dict):
        raise Unreachable(f"The server at {url} didn't answer as Syntropy Health does ({status}). It may need updating.")
    proof = body.get("proof")
    expected = security.pairing_proof(code_hash, nonce, seen)
    if not isinstance(proof, str) or not hmac.compare_digest(proof.encode(), expected.encode()):
        log.warning("The server at %s couldn't prove it made the code: nothing was sent to it", url)
        raise KeyMismatch(f"The server at {url} couldn't prove it's the one that made this code, so the code wasn't sent "
                          "to it. Something on the network may be pretending to be it. Check the address, and try again "
                          "on your home network.")
    server_id = body.get("server_id")
    return seen, server_id if isinstance(server_id, str) else None


def pair(urls: list[str], code: str, name: str) -> dict[str, Any]:
    """Pairs this computer: hello, then the code, at the first of these addresses that answers. Returns
    {url, pin, server_id, token, screen_id}."""
    code = (code or "").strip()
    if len(security.normalize_pairing_code(code)) not in CODE_LENGTHS:
        raise WrongCode("A code is 12 characters (from Settings → Security → Pair a computer on that server) or 16 (a new "
                        "server's setup code).")
    last: Optional[Refused] = None
    for url in urls:
        try:
            pin, server_id = hello(url, code)
        except Unreachable as exc:
            last = exc
            continue
        # From here on the server has proven its key, and what it says may be shown.
        answer = request(url, "POST", "/api/screens/pair", pin=pin, body={"code": code, "name": name})
        if answer.status == 400:
            raise WrongCode(_detail(answer, "That code is invalid or has expired."))
        if answer.status == 429:
            raise TooMany(_detail(answer, "Too many attempts. Wait a few minutes and try again."))
        body = answer.body if isinstance(answer.body, dict) else {}
        token = body.get("screen_token")
        if answer.status != 200 or not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise Unreachable(f"The server at {url} didn't pair this computer ({answer.status}). It may need updating.")
        if body.get("key") not in (None, pin):
            raise KeyMismatch(f"The server at {url} named another key than the one it showed.")
        return {"url": url, "pin": pin, "server_id": body.get("server_id") or server_id, "token": token,
                "screen_id": body.get("screen_id")}
    raise Unreachable(_nothing_answered(urls, last))


# ---------------------------------------------------------------------------
# Once paired
# ---------------------------------------------------------------------------

def ticket(url: str, pin: str, token: str) -> str:
    """A one-time ticket for the window (GET /api/screens/enter?ticket=…). The token is only sent to the pinned key."""
    answer = request(url, "POST", "/api/screens/ticket", pin=pin,
                     headers={"Authorization": f"Bearer {token}", "X-Requested-With": "syntropy"})
    if answer.status == 401:
        raise Removed("This computer isn't paired with that server any more.")
    value = answer.body.get("ticket") if isinstance(answer.body, dict) else None
    if answer.status != 200 or not isinstance(value, str) or not TICKET.fullmatch(value):
        raise Unreachable(f"The server at {url} didn't let this computer in ({answer.status}).")
    return value


def leave(url: str, pin: str, token: str) -> bool:
    """Takes this computer off the server's list (DELETE /api/screens/self), so its token and its window's cookies stop
    working there. Best effort: whether the server said so. Only ever sent to the pinned key."""
    try:
        answer = request(url, "DELETE", "/api/screens/self", pin=pin, timeout=4.0,
                         headers={"Authorization": f"Bearer {token}", "X-Requested-With": "syntropy"})
    except Refused as exc:
        log.info("Couldn't tell %s this computer is leaving: %s", url, exc)
        return False
    return answer.status == 200


def reachable(url: str, pin: str) -> bool:
    """Whether the joined server answers, with its key. Raises KeyMismatch when another key answers there."""
    try:
        answer = request(url, "GET", "/api/wearables/pair", pin=pin, timeout=4.0)
    except KeyMismatch:
        raise
    except Refused:
        return False
    return isinstance(answer.body, dict) and answer.body.get("service") == "syntropy-health"


# ---------------------------------------------------------------------------
# The desktop app's part
# ---------------------------------------------------------------------------

# Set by the desktop app while its own server shows the first-launch choice. ``confirm(name, address)`` asks the person in
# a dialog of the app's own, which no page can answer, before anything is sent; ``keep(paired)`` keeps a pairing (raising
# Refused if it can't) and returns what to run once the page has its answer (stop this server, open the joined one).
Confirm = Callable[[str, str], bool]
Keeper = Callable[[dict[str, Any]], Callable[[], None]]
_keeper: Optional[tuple[Keeper, Confirm]] = None


def set_keeper(keep: Optional[Keeper], confirm: Optional[Confirm] = None) -> None:
    global _keeper
    _keeper = (keep, confirm) if keep and confirm else None


def keeper() -> Optional[tuple[Keeper, Confirm]]:
    return _keeper


def this_computer_name() -> str:
    """What the server's Settings → Security lists this computer as."""
    name = ""
    if sys.platform == "darwin":
        try:
            name = subprocess.run(["/usr/sbin/scutil", "--get", "ComputerName"], capture_output=True, text=True,
                                  timeout=3, check=False).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            name = ""
    name = name or platform.node().split(".")[0]
    return (name or ("Mac" if sys.platform == "darwin" else "Windows PC" if sys.platform == "win32" else "Computer"))[:80]
