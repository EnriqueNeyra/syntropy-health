"""Plain HTTP answers the computer the server runs on. Where the plain port listens on a network interface at all (Docker,
uvicorn started on every address), the server turns other devices away itself: how the port was published isn't the only
thing in the way. Other devices come in through the network door (tests/test_door.py)."""

from __future__ import annotations

import ipaddress

import pytest
from fastapi.testclient import TestClient

from app.services import door as door_module, network
from tests.conftest import CSRF

LAN = "http://192.168.1.10:8000"         # an address of this computer's on the home network
OTHER = ("192.168.1.30", 51000)          # another device there
GATEWAY = ("172.17.0.1", 40000)          # in Docker: the machine running it


def _at(app, base=LAN, client=OTHER, **kwargs) -> TestClient:
    return TestClient(app, base_url=base, client=client, **kwargs)


def _turned_away(r) -> bool:
    return r.status_code == 403 and "answers only on the computer" in r.text


@pytest.fixture
def in_docker(monkeypatch):
    monkeypatch.setattr(network, "in_docker", lambda: True)
    monkeypatch.setattr(network, "docker_host", lambda: ipaddress.ip_address(GATEWAY[0]))


def test_another_device_gets_nothing_over_plain_http(client):
    other = _at(client.app)
    for path in ("/", "/api/status", "/api/wearables/pair", "/health", "/static/js/app.js", "/mcp"):
        assert _turned_away(other.get(path)), path
    assert _turned_away(other.post("/api/auth/login", json={"password": "x"}, headers=CSRF))
    assert _turned_away(other.post("/api/devices/pair", json={"code": "AAAA-BBBB-CCCC"}))
    # Saying a proxy passed it on, or that it's this computer by name, changes nothing.
    assert _turned_away(other.get("/api/status", headers={"X-Forwarded-For": "127.0.0.1"}))
    assert _turned_away(other.get("/api/status", headers={"Host": "localhost:8000"}))


def test_this_computer_is_answered_whatever_address_asks_on_loopback(client):
    assert client.get("/api/status").status_code == 200
    assert _at(client.app, base="http://127.0.0.1:8000", client=("127.0.0.1", 5000)).get("/api/status").status_code == 200
    assert _at(client.app, base="http://[::1]:8000", client=("::1", 5000)).get("/api/status").status_code == 200


def test_the_network_door_is_not_this_rule(client):
    r = TestClient(door_module.gate(client.app), base_url="https://192.168.1.10:8443", client=OTHER).get("/api/wearables/pair")
    assert r.status_code == 200


def test_in_docker_the_machine_running_it_is_answered_by_its_own_name(client, in_docker):
    host = _at(client.app, base="http://172.17.0.2:8000", client=GATEWAY)
    assert host.get("/api/status", headers={"Host": "localhost:8000"}).status_code == 200
    assert host.get("/api/status", headers={"Host": "127.0.0.1:8000"}).status_code == 200
    # Reached by the machine's network address: that's another device's way in (or looks just like it).
    assert _turned_away(host.get("/api/status", headers={"Host": "192.168.1.10:8000"}))
    assert _turned_away(host.get("/api/status", headers={"Host": "nas.local:8000"}))
    # Another device, on a Docker that shows who's really asking.
    assert _turned_away(_at(client.app, base="http://172.17.0.2:8000").get("/api/status", headers={"Host": "localhost:8000"}))


def test_a_reverse_proxy_the_server_was_told_about_is_answered(client, monkeypatch):
    proxied = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https", "X-Forwarded-Host": "health.example.com"}
    behind = _at(client.app, base="http://172.18.0.2:8000", client=("203.0.113.9", 0))    # as uvicorn leaves it
    assert _turned_away(behind.get("/api/status", headers=proxied))                          # not told about one
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "172.18.0.5")
    assert behind.get("/api/status", headers=proxied).status_code == 200
    assert _turned_away(behind.get("/api/status"))                                           # straight to the port


def test_addresses_named_for_plain_http_are_answered(client, monkeypatch):
    monkeypatch.setenv("SYNTROPY_PLAIN_HTTP_FROM", "192.168.1.30, 10.42.0.0/16")
    assert _at(client.app).get("/api/status").status_code == 200
    assert _at(client.app, client=("10.42.7.7", 1)).get("/api/status").status_code == 200
    assert _turned_away(_at(client.app, client=("192.168.1.31", 1)).get("/api/status"))


def test_the_gateway_is_read_from_the_default_route(monkeypatch, tmp_path):
    import builtins
    routes = ("Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n"
              "eth0\t00000000\t010011AC\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
              "eth0\t000011AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n")
    table = tmp_path / "route"
    table.write_text(routes)
    real_open = builtins.open
    monkeypatch.setattr(builtins, "open", lambda name, *a, **k: real_open(table if name == "/proc/net/route" else name, *a, **k))
    monkeypatch.setattr(network, "_gateway", {"read": False, "address": None})
    assert str(network.docker_host()) == "172.17.0.1"
