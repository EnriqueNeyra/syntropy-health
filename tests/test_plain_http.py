"""Plain HTTP answers the computer the server runs on. Where the plain port listens on a network interface at all (Docker,
uvicorn started on every address), the server turns other devices away itself: how the port was published isn't the only
thing in the way. Other devices come in through the network door (tests/test_door.py)."""

from __future__ import annotations

import ipaddress

import pytest
import uvicorn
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


PROXY = "172.18.0.5"
FAR = "8.8.8.8"         # a visitor from the internet
SAYS_A_PROXY = [{"X-Forwarded-For": FAR}, {"X-Forwarded-For": PROXY}, {"X-Forwarded-For": f"{FAR}:51234"}, {"X-Forwarded-For": "[2001:db8::1]:443"},
                {"X-Forwarded-For": f"{OTHER[0]}:{OTHER[1]}"}, {"X-Forwarded-For": f"{PROXY}:40000"}, {"X-Real-IP": PROXY},
                {"X-Forwarded-Proto": "https"}, {"X-Forwarded-Host": "health.example.com"}, {"Forwarded": f"for={PROXY}"}]


def _through_uvicorn(app, peer, trusted) -> TestClient:
    """The app inside uvicorn's own proxy handling, as every way of starting it has it."""
    return _at(ProxyHeadersMiddleware(app, trusted_hosts=trusted), base="http://172.18.0.2:8000", client=peer)


@pytest.mark.parametrize("headers", SAYS_A_PROXY)
def test_only_the_proxy_itself_can_say_it_passed_a_request_on(client, monkeypatch, headers):
    assert _turned_away(_through_uvicorn(client.app, (PROXY, 40000), "127.0.0.1").get("/api/status", headers=headers))      # not told about one
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", PROXY)
    assert _through_uvicorn(client.app, (PROXY, 40000), PROXY).get("/api/status", headers=headers).status_code == 200
    # Another device, whatever it says and whichever port it connects from.
    for port in (OTHER[1], 0):
        assert _turned_away(_through_uvicorn(client.app, (OTHER[0], port), PROXY).get("/api/status", headers=headers))
    assert _turned_away(_through_uvicorn(client.app, (PROXY, 40000), PROXY).get("/api/status"))         # passed on by nobody


@pytest.mark.parametrize("named", ["172.18.0.0/16", "10.0.0.1, 172.18.0.5", "caddy, 172.18.0.5", "*"])
def test_a_proxy_can_be_named_by_its_network_among_others_or_as_anyone(client, monkeypatch, named):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", named)
    for headers in SAYS_A_PROXY:
        assert _through_uvicorn(client.app, (PROXY, 40000), named).get("/api/status", headers=headers).status_code == 200, headers


def test_in_docker_a_proxy_on_the_machine_itself_is_answered_by_whichever_address_it_was_named(client, in_docker, monkeypatch):
    passed_on = {"X-Forwarded-For": FAR, "X-Forwarded-Host": "health.example.com"}
    assert _turned_away(_through_uvicorn(client.app, GATEWAY, "127.0.0.1").get("/api/status", headers=passed_on))      # none named
    for named in (GATEWAY[0], "192.168.1.10"):
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", named)
        assert _through_uvicorn(client.app, GATEWAY, named).get("/api/status", headers=passed_on).status_code == 200
        assert _turned_away(_through_uvicorn(client.app, OTHER, named).get("/api/status", headers=passed_on))


def test_uvicorn_as_it_is_installed_leaves_the_connections_own_address(client, monkeypatch):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", PROXY)
    started = uvicorn.Config(client.app, proxy_headers=True, forwarded_allow_ips=PROXY, log_config=None)
    started.load()
    assert started.loaded_app is not client.app
    for peer, answered in (((PROXY, 40000), True), (OTHER, False)):
        r = _at(started.loaded_app, base="http://172.18.0.2:8000", client=peer).get("/api/status", headers={"X-Forwarded-For": f"{OTHER[0]}:{OTHER[1]}"})
        assert (r.status_code == 200) == answered


@pytest.fixture
def its_log(monkeypatch):
    lines: list[str] = []
    monkeypatch.setattr(network, "_proxies_noted", set())
    monkeypatch.setattr(network.log, "warning", lambda text, *args: lines.append(text % args))
    return lines


def test_a_proxy_that_is_turned_away_is_told_what_the_server_saw(client, monkeypatch, its_log):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", PROXY)
    moved = _through_uvicorn(client.app, ("172.18.0.6", 40000), PROXY)
    said = moved.get("/api/status", headers={"X-Forwarded-For": "192.168.1.30"}).json()["detail"]
    assert said.endswith("the server saw it connect from 172.18.0.6, and FORWARDED_ALLOW_IPS says 172.18.0.5. "
                         "Set it to 172.18.0.6, or to its network, and start the server again.")
    assert "connect from 172.18.0.6" in moved.get("/", headers={"X-Forwarded-For": "192.168.1.30:5000"}).text
    # A visitor from the internet isn't told how things are laid out behind it. Whoever runs the server can read its log.
    for headers in ({"X-Forwarded-For": FAR}, {"X-Forwarded-For": f"192.168.1.30, {FAR}"}, {"X-Forwarded-Proto": "https"}):
        said = moved.get("/api/status", headers=headers).json()["detail"]
        assert "172.18" not in said and said.endswith("set FORWARDED_ALLOW_IPS to its address. The server's log says which address it saw.")
    assert len(its_log) == 1 and "connect from 172.18.0.6, and FORWARDED_ALLOW_IPS says 172.18.0.5." in its_log[0]


def test_a_name_in_the_setting_is_said_not_to_work(client, monkeypatch, its_log):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "caddy")
    named = _through_uvicorn(client.app, (PROXY, 40000), "caddy")
    near, far = (named.get("/api/status", headers={"X-Forwarded-For": who}).json()["detail"] for who in ("192.168.1.30", FAR))
    assert "says caddy. It takes addresses and networks, not names (caddy). Set it to 172.18.0.5, or to its network" in near
    assert "to its address, not its name." in far and "caddy" not in far
    assert len(its_log) == 1 and "not names (caddy)" in its_log[0]


def test_what_is_said_without_a_setting_or_without_a_proxys_headers(client, monkeypatch, its_log):
    ask = _through_uvicorn(client.app, (PROXY, 40000), "127.0.0.1")
    assert "FORWARDED_ALLOW_IPS isn't set. Set it to 172.18.0.5" in ask.get("/api/status", headers={"X-Forwarded-For": "192.168.1.30"}).json()["detail"]
    assert ask.get("/api/status").json()["detail"].endswith("set FORWARDED_ALLOW_IPS to its address.")
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", PROXY)
    assert "has to pass on X-Forwarded-Proto and X-Forwarded-Host." in ask.get("/api/status").json()["detail"]
    assert len(its_log) == 1


def test_a_visitor_whose_address_came_with_a_port_is_still_known(raw_client, monkeypatch):
    """Whether they're near decides who may set the server up."""
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", PROXY)
    ask = _through_uvicorn(raw_client.app, (PROXY, 40000), PROXY)
    for says, near in (("192.168.1.30:51000", True), ("192.168.1.30", True), (f"{FAR}:51000", False), (f"192.168.1.30, {FAR}:1", False)):
        r = ask.post("/api/setup", json={"password": "short", "profile_name": "Alex", "accept_terms": True}, headers={**CSRF, "X-Forwarded-For": says})
        assert ("setup code" not in r.text) == near, (says, r.text)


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
