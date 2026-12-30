"""The phone apps people have now, against this server (tests/fixtures/phone_apps.json says which, and what each needs).

A phone keeps the app it has when its server updates, and a new app takes days to get through a store's review. In issue
113 a server went out that the App Store's app couldn't pair with. Here each app in a store, and the ones on their way
there, does everything it does with a server: over the real network door, with nothing of the server's own code between
them. When one of these fails, the server is what changes: it stays compatible, or waits until the app is out."""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import http.client
import json
import re
import secrets
import ssl
import zlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from tests.test_accounts import _person, _signed_in_owner
from tests.test_desktop_joining import door    # noqa: F401  (the real network door, on this computer)

FIXTURES = Path(__file__).parent / "fixtures"
APPS = json.loads((FIXTURES / "phone_apps.json").read_text())
KINDS = {"str": str, "int": int, "num": (int, float), "[str]": list}
EVERY_APP = [pytest.param(app, id=f"{app['app']}-{app.get('version', 'next')}") for app in APPS["stores"] + APPS["next"]]
PASSWORD = "maria's own passphrase"
# What an iPhone sends about each thing when Apple Health has it, on top of what's in the example.
_ANY = {"source_name": "Watch", "device_name": "Apple Watch", "metadata": {"HKTimeZone": "America/New_York"}, "tz_offset_min": -300}
EVERY_FIELD: dict[str, dict] = {
    "samples": _ANY,
    "workouts": _ANY | {"total_energy_kcal": 310.5, "step_count": 5200.0, "elevation_ascent_m": 41.5, "elevation_descent_m": 40.0, "temperature_c": 11.5, "humidity_pct": 60.0},
    "events": _ANY,
}


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class App:
    """A phone app as the server meets it: its requests, the key it checks, and the fields it reads."""

    def __init__(self, app: dict, url: str, pin: str | None):
        self.name, self.contract = app["app"], APPS["contracts"][app["contract"]]
        self.where, self.pin, self.token, self.seen = urlsplit(url), pin, None, None
        self.packs = "deflate" if self.name == "iphone" else "gzip"
        self.agent = f"SyntropyHealth-{'iOS' if self.name == 'iphone' else 'Android'}/{app.get('version', '9.9.9')}"

    def send(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None) -> SimpleNamespace:
        """One request, on a connection whose key is the pinned one (or is only read, before there's one to pin)."""
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE     # the key decides, as in the apps
        connection = http.client.HTTPSConnection(self.where.hostname, self.where.port, context=context, timeout=30)
        try:
            connection.connect()
            key = x509.load_der_x509_certificate(connection.sock.getpeercert(binary_form=True)).public_key()
            assert isinstance(key, ec.EllipticCurvePublicKey) and key.curve.name == "secp256r1", "The apps only read P-256 keys"
            self.seen = _b64(hashlib.sha256(key.public_bytes(serialization.Encoding.DER,
                                                             serialization.PublicFormat.SubjectPublicKeyInfo)).digest())
            assert self.pin in (None, self.seen), "The server showed another key than the one in its code"
            connection.request(method, path, body=body, headers={"User-Agent": self.agent, **(headers or {})})
            answer = connection.getresponse()
            return SimpleNamespace(status=answer.status, body=answer.read(), headers=answer.headers)
        finally:
            connection.close()

    def call(self, what: str, body: dict | None = None, packed: bool = False, expect: int = 200) -> dict:
        """A request in the app's contract, as it makes it; what it reads from the answer has to be there."""
        method, path = what.split(" ", 1)
        terms = self.contract[what]
        always, sometimes = ({n.rstrip("?") for n in terms.get("sends", []) if n.endswith("?") == q} for q in (False, True))
        assert always <= set(body or {}) <= always | sometimes, f"{what}: this test sends something else than the app does"
        headers = {"Accept": "application/json", "X-Requested-With": "syntropy"}
        if terms["token"]:
            headers["X-Syntropy-Device-Token"] = self.token
        raw = None if method == "GET" else json.dumps(body or {}).encode()
        if raw is not None:
            headers["Content-Type"] = "application/json"
        if packed:
            headers["Content-Encoding"] = self.packs
            # "deflate" from an iPhone is the bare stream, without zlib's header.
            raw = gzip.compress(raw) if self.packs == "gzip" else zlib.compress(raw, wbits=-15)
        answer = self.send(method, path, raw, headers)
        assert answer.status == expect, f"{what}: {answer.status} {answer.body[:300]!r}"
        if expect != 200:
            return {}
        said = json.loads(answer.body)
        _reads(what, said, terms)
        return said

    def proves(self, said: dict, key: str, message: str) -> bool:
        return hmac.compare_digest(said["proof"], hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest())


def _reads(what: str, said: dict, terms: dict) -> None:
    for name, kind in terms["reads"].items():
        value: Any = said
        for part in name.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if value is None:
            assert kind.endswith("?"), f"{what}: the answer lost {name}"
            continue
        wanted = KINDS[kind.rstrip("?")]
        assert isinstance(value, wanted) and not isinstance(value, bool), f"{what}: {name} is now {value!r}, and the app reads {kind}"
        if kind.startswith("["):
            assert all(isinstance(item, str) for item in value), f"{what}: {name} is now {value!r}"
    for name, value in terms.get("needs", {}).items():
        has = said.get(name)      # a number is how much the server can do, and the apps take more than they need
        assert has >= value if isinstance(value, int) else has == value, f"{what}: {name} is {has!r}, and the app needs {value!r}"


def _link(link: str, kind: str) -> dict:
    """What an app takes from a scanned code or an opened link."""
    parts = urlsplit(link)
    assert (parts.scheme, parts.netloc) == ("syntropyhealth", kind)
    found = {name: values[0].strip() for name, values in parse_qs(parts.query, strict_parsing=True).items()}
    assert len(base64.urlsafe_b64decode(found["key"] + "=")) == 32 and "=" not in found["key"]
    assert urlsplit(found["server"]).scheme == "https", "The apps go to a server with a key over https:// only"
    return found


def _plain(code: str) -> str:
    return "".join(c for c in code.upper() if c.isascii() and c.isalnum())


def _uses_everything(phone: App, paired: dict) -> None:
    """What a paired app does from then on."""
    phone.token = paired["device_token"]
    info = phone.call("GET /api/wearables/pair")
    # Before its token goes anywhere, the server at this address shows it's the one the phone paired with.
    nonce = secrets.token_urlsafe(24)
    said = phone.call("POST /api/devices/prove", {"device_id": paired["device_id"], "nonce": nonce})
    assert phone.proves(said, hashlib.sha256(phone.token.encode()).hexdigest(), nonce)
    assert paired["server_id"] == info["server_id"] == said["server_id"] and len(info["server_id"]) == 32

    # Its Health data, compressed as the server says it reads it.
    assert phone.packs in info["upload_encodings"]
    batch = json.loads((FIXTURES / ("ios_ingest_batch.json" if phone.name == "iphone" else "android_health_connect_batch.json")).read_text())
    batch = {name: batch.get(name, []) for name in phone.contract["POST /api/ingest/wearables"]["sends"] if not name.endswith("?")}
    for kind, fields in EVERY_FIELD.items():
        batch[kind] = [fields | item for item in batch[kind]]
    first = phone.call("POST /api/ingest/wearables", batch, packed=True)
    # What the server can't read it leaves out, and answers 200 all the same. The app never sends it again.
    assert "rejected_fields" not in first and (first["inserted"], first.get("workouts_inserted", 0), first.get("events_inserted", 0)) == \
        tuple(len(batch[kind]) for kind in EVERY_FIELD) and first["inserted"], first
    assert phone.call("POST /api/ingest/wearables", batch, packed=True)["inserted"] == 0       # sent twice, kept once
    # Something deleted on the phone.
    gone = batch["samples"][0]
    after = phone.call("POST /api/ingest/wearables", batch | {"samples": [], "workouts": [], "events": [], "deleted": [{"id": gone["id"], "kind": "sample"}]}, packed=True)
    assert "rejected_fields" not in after
    phone.call("POST /api/wearables/history", {"complete": False, "sent": 6, "types_done": 1, "types_total": 40, "current": "Steps"})
    phone.call("POST /api/wearables/history", {"complete": True, "sent": 6, "types_done": None, "types_total": None, "current": None})
    assert phone.call("GET /api/wearables/summary")["data"]["total_samples"] == first["server_total_samples"] - 1

    # The color chosen once for every device.
    phone.call("PUT /api/preferences", {"accent": "green"})
    assert phone.call("GET /api/preferences")["accent"] == "green"

    # Its screens are the server's pages, opened with the session it's given.
    cookie = phone.call("POST /api/devices/web-session", {})["cookie"]
    as_a_page = {"Cookie": f"{cookie['name']}={cookie['value']}", "User-Agent": f"Mozilla/5.0 (iPhone) {phone.agent} SyntropyNav/1"}
    page = phone.send("GET", "/", headers=as_a_page)
    assert page.status == 200
    named = re.findall(rb'(?:src|href)="(/static/[^"]+\.(?:js|css))"', page.body)
    assert any(name.endswith(b"/js/app.js") for name in named) and any(name.endswith(b"/css/app.css") for name in named)
    for name in named:
        assert phone.send("GET", name.decode(), headers=as_a_page).status == 200, name

    # Disconnected in the app: the server forgets it, and says so in the ways the app understands.
    phone.call("POST /api/devices/self/revoke", {})
    phone.call("GET /api/wearables/summary", expect=401)
    phone.call("POST /api/devices/prove", {"device_id": paired["device_id"], "nonce": nonce}, expect=404)


@pytest.mark.parametrize("app", EVERY_APP)
def test_it_pairs_by_scanning_and_does_all_it_does(app, door):  # noqa: F811
    owner = _signed_in_owner(door.client)
    link = _link(owner.post("/api/devices/pairing-code", json={}).json()["link"], "pair")
    phone = App(app, door.url, pin=link["key"])
    phone.call("GET /api/wearables/pair")
    paired = phone.call("POST /api/devices/pair", {"code": link["code"], "device_name": "Alex's phone", "platform": "ios" if phone.name == "iphone" else "android"})
    assert paired["key"] == link["key"]
    _uses_everything(phone, paired)


@pytest.mark.parametrize("app", EVERY_APP)
def test_a_first_sync_sends_as_much_at_once_as_the_apps_do(app, door):  # noqa: F811
    owner = _signed_in_owner(door.client)
    phone = App(app, door.url, pin=None)
    phone.token = phone.call("POST /api/devices/pair", {"code": owner.post("/api/devices/pairing-code", json={}).json()["code"], "device_name": "Phone", "platform": "ios"})["device_token"]
    batch = json.loads((FIXTURES / "ios_ingest_batch.json").read_text())
    began = datetime(2026, 1, 1, tzinfo=UTC)
    batch["samples"] = [EVERY_FIELD["samples"] | {
        "id": f"full-{n}", "metric_type": "heart_rate", "value": 60 + n % 40, "unit": "count/min",
        "start_date": (began + timedelta(minutes=n)).isoformat(), "end_date": (began + timedelta(minutes=n)).isoformat()} for n in range(5000)]
    said = phone.call("POST /api/ingest/wearables", batch, packed=True)
    assert said["inserted"] == 5000 and "rejected_fields" not in said


def test_the_apps_can_find_a_server_on_the_home_network():
    from app.services import network
    assert network.SERVICE_TYPE == "_https._tcp.local." and network.ANNOUNCED["service"] == "syntropy-health"


@pytest.mark.parametrize("app", EVERY_APP)
def test_it_pairs_with_a_typed_code(app, door):  # noqa: F811
    owner = _signed_in_owner(door.client)
    typed = _plain(owner.post("/api/devices/pairing-code", json={}).json()["code"])
    assert len(typed) == 12, "The apps ask for a pairing code of 12 characters"
    phone = App(app, door.url, pin=None)
    phone.call("GET /api/wearables/pair")
    _knows_the_server_by(phone, typed)
    paired = phone.call("POST /api/devices/pair", {"code": typed, "device_name": "Alex's phone", "platform": "ios"})
    assert paired["key"] == phone.pin


@pytest.mark.parametrize("app", EVERY_APP)
def test_someone_joins_with_an_invitation(app, door):  # noqa: F811
    owner = _signed_in_owner(door.client)
    invited = owner.post(f"/api/profiles/{_person(owner, 'Maria')}/invite").json()
    link = _link(invited["link"], "join")
    assert _plain(link["code"]) == _plain(invited["code"]) and len(_plain(invited["code"])) == 16
    phone = App(app, door.url, pin=None)
    _knows_the_server_by(phone, _plain(invited["code"]))
    assert phone.pin == link["key"]
    assert phone.call("POST /api/invites/check", {"code": link["code"]})["name"] == "Maria"
    joined = phone.call("POST /api/invites/accept", {"code": link["code"], "password": PASSWORD, "accept_terms": True,
                                                     "device_name": "Maria's phone", "platform": "ios"})
    assert joined["device"]["key"] == phone.pin and joined["device"]["profile_name"] == "Maria"
    _uses_everything(phone, joined["device"])


def _knows_the_server_by(phone: App, typed: str) -> None:
    """A code someone typed carries no key, so the server first shows it made that code and holds the key it's showing."""
    code_hash = hashlib.sha256(typed.encode()).hexdigest()
    nonce = secrets.token_urlsafe(24)
    said = phone.call("POST /api/devices/pair/hello", {
        "code_id": hashlib.sha256(f"syntropy-code-id:{code_hash}".encode()).hexdigest()[:32], "nonce": nonce})
    assert said["key"] == phone.seen and phone.proves(said, code_hash, f"{nonce}:{phone.seen}")
    phone.pin = phone.seen


def test_every_request_in_a_contract_is_made_here():
    """A line in the list that nothing tries would say more than is checked."""
    made = Path(__file__).read_text()
    for name, contract in APPS["contracts"].items():
        assert [what for what in contract if f'"{what}"' not in made] == [], name
    assert {app["contract"] for app in APPS["stores"] + APPS["next"]} == set(APPS["contracts"])


def test_the_list_cant_be_shortened_to_get_a_change_through():
    from copy import deepcopy

    from scripts import phones
    assert phones.kept(APPS, APPS) == []
    app = APPS["stores"][0]
    # Something it reads, a whole request, or the app itself.
    for spoil in (lambda a: a["contracts"][app["contract"]]["POST /api/devices/pair"]["reads"].pop("device_token"),
                  lambda a: a["contracts"][app["contract"]].pop("POST /api/devices/prove"),
                  lambda a: a["stores"].remove(app),
                  lambda a: (a["stores"].remove(app), a["retired"].append({**app, "reason": " "}))):
        after = deepcopy(APPS)
        spoil(after)
        assert phones.kept(APPS, after), "It got through"
    # What's allowed: another app with needs of its own, and one that nobody should have any more, with the reason.
    after = deepcopy(APPS)
    after["contracts"]["later"] = {"GET /api/wearables/pair": {"token": False, "reads": {}}}
    after["stores"].append({"app": "iphone", "version": "9.0.0", "contract": "later"})
    after["contracts"][app["contract"]]["POST /api/devices/pair"]["reads"]["more"] = "str?"         # and saying more about one
    assert phones.kept(APPS, after, None) == []
    after["stores"].remove(app)
    after["retired"].append({**app, "reason": "Loses entries. Everyone was moved to 9.0.0."})
    assert phones.kept(APPS, after, lambda: ("9.0.0", None)) == []
    assert "gives people today" in phones.kept(APPS, after, lambda: (app["version"], None))[0]


def test_a_new_version_in_the_app_store_is_noticed():
    from scripts import phones
    assert phones.unlisted(APPS, APPS["stores"][-1]["version"]) == ""
    assert "9.9.9" in phones.unlisted(APPS, "9.9.9")
