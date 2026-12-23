"""Plain HTTP answers the computer the server runs on. Where the plain port listens on a network interface at all (Docker,
uvicorn started on every address), the server turns other devices away itself: how the port was published isn't the only
thing in the way. Other devices come in through the network door (tests/test_door.py)."""

from __future__ import annotations

import ipaddress

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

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


PROXY = "172.18.0.5"
SAYS_A_PROXY = [{"X-Forwarded-For": "203.0.113.9"}, {"X-Forwarded-For": "172.18.0.5"}, {"X-Forwarded-For": "192.168.1.30:51000"},
                {"X-Real-IP": "172.18.0.5"}, {"X-Forwarded-Proto": "https"}, {"X-Forwarded-Host": "health.example.com"}, {"Forwarded": "for=172.18.0.5"}]


def _through_uvicorn(app, peer, trusted) -> TestClient:
    """The app inside uvicorn's own proxy handling, as every way of starting it has it."""
    return _at(ProxyHeadersMiddleware(app, trusted_hosts=trusted), base="http://172.18.0.2:8000", client=peer)


@pytest.mark.parametrize("headers", SAYS_A_PROXY)
def test_only_the_proxy_itself_can_say_it_passed_a_request_on(client, monkeypatch, headers):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", PROXY)
    assert _turned_away(_through_uvicorn(client.app, OTHER, PROXY).get("/api/status", headers=headers))
    if headers != {"X-Forwarded-For": "192.168.1.30:51000"}:        # nginx, Caddy and Cloudflare Tunnel give an address alone
        assert _through_uvicorn(client.app, (PROXY, 40000), PROXY).get("/api/status", headers=headers).status_code == 200


@pytest.mark.parametrize("named", ["172.18.0.0/16", "10.0.0.1, 172.18.0.5", "*"])
def test_a_proxy_can_be_named_by_its_network_among_others_or_as_anyone(client, monkeypatch, named):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", named)
    for headers in SAYS_A_PROXY[:2] + SAYS_A_PROXY[3:]:
        assert _through_uvicorn(client.app, (PROXY, 40000), named).get("/api/status", headers=headers).status_code == 200, headers


def test_in_docker_a_proxy_on_the_machine_itself_is_answered_by_whichever_address_it_was_named(client, in_docker, monkeypatch):
    passed_on = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Host": "health.example.com"}
    assert _turned_away(_through_uvicorn(client.app, GATEWAY, "127.0.0.1").get("/api/status", headers=passed_on))      # none named
    for named in (GATEWAY[0], "192.168.1.10"):
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", named)
        assert _through_uvicorn(client.app, GATEWAY, named).get("/api/status", headers=passed_on).status_code == 200
        assert _turned_away(_through_uvicorn(client.app, OTHER, named).get("/api/status", headers=passed_on))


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
