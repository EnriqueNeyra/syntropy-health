"""Reaching this server from other devices: addresses, the syntropyhealth.local name, and the desktop apps' switch, which
opens and shuts the network door (app.services.door; tests/test_door.py covers the door itself)."""

import pytest

from app.services import network
from tests.conftest import CSRF


@pytest.fixture
def door_switch(monkeypatch):
    """The desktop app's switch, as the server sees it: the door opens on 8443 and shuts, nothing more."""
    calls = []

    def switch(on):
        calls.append(on)
        network.set_door("0.0.0.0" if on else None, 8443 if on else None)

    monkeypatch.setattr(network, "_controller", switch)
    yield calls
    network.set_door(None, None)


def test_servers_report_where_they_listen_but_cant_be_switched(client):
    net = client.get("/api/system/network").json()
    assert net["managed"] is False and net["on_network"] is False and net["addresses"] == []
    assert net["password_set"] is True and net["local_url"].startswith("http://localhost:")
    r = client.put("/api/system/network", json={"enabled": True})
    assert r.status_code == 409 and "where it's started" in r.json()["detail"]


def test_desktop_switch_asks_for_a_password_first(raw_client, door_switch):
    raw_client.post("/api/setup", json={"profile_name": "Alex"}, headers=CSRF)     # no password
    r = raw_client.put("/api/system/network", json={"enabled": True}, headers=CSRF)
    assert r.status_code == 400 and "password" in r.json()["detail"] and door_switch == []
    r = raw_client.put("/api/system/network", json={"enabled": True, "without_password": True}, headers=CSRF)
    assert r.json() == {"ok": True, "restarting": False, "on_network": True} and door_switch == [True]
    events = raw_client.get("/api/audit").json()["events"]
    assert any(e["action"] == "network.enabled" for e in events)


def test_desktop_switch_with_a_password(client, door_switch):
    assert client.put("/api/system/network", json={"enabled": True}).json()["on_network"] is True
    assert client.put("/api/system/network", json={"enabled": True}).json()["on_network"] is True     # already open
    assert client.put("/api/system/network", json={"enabled": False}).json()["on_network"] is False
    assert door_switch == [True, False]


def test_a_door_that_cant_open_is_said(client, monkeypatch):
    def taken(_on):
        raise OSError("ports 8443 to 8499 are taken by other programs")

    monkeypatch.setattr(network, "_controller", taken)
    r = client.put("/api/system/network", json={"enabled": True})
    assert r.status_code == 409 and "taken by other programs" in r.json()["detail"]
    assert client.get("/api/system/network").json()["on_network"] is False


def test_switch_needs_sign_in(raw_client, monkeypatch):
    raw_client.post("/api/setup", json={"password": "correct horse battery", "profile_name": "Alex"}, headers=CSRF)
    raw_client.cookies.clear()
    monkeypatch.setattr(network, "_controller", lambda on: None)
    assert raw_client.put("/api/system/network", json={"enabled": True, "without_password": True}, headers=CSRF).status_code == 401
    assert raw_client.get("/api/system/network").status_code == 401


def test_addresses_shown_while_the_door_is_open(client, monkeypatch, door_switch):
    monkeypatch.setenv("SYNTROPY_LISTEN_PORT", "8000")
    monkeypatch.setattr(network, "home_addresses", lambda: ["192.168.1.20"])
    monkeypatch.setattr(network, "tailscale_addresses", lambda: ["100.101.102.103"])
    monkeypatch.setattr(network, "tailscale_name", lambda: "mini.tail1234.ts.net")
    monkeypatch.setattr(network.advertiser, "name", "syntropyhealth.local")
    network.set_door("0.0.0.0", 8443)
    net = client.get("/api/system/network").json()
    assert [a["url"] for a in net["addresses"]] == [
        "https://syntropyhealth.local:8443", "https://192.168.1.20:8443",
        "https://mini.tail1234.ts.net:8443", "https://100.101.102.103:8443"]
    assert net["local_name"] == "syntropyhealth.local" and net["tailscale"] is True
    assert net["local_url"] == "http://localhost:8000" and net["network_port"] == 8443


def test_home_addresses_leave_out_tailscale_vpns_and_virtual_machines(monkeypatch):
    monkeypatch.setattr(network, "_default_route_address", lambda: "192.168.1.20")
    monkeypatch.setattr(network, "_interfaces", lambda: [
        ("lo0", "127.0.0.1"), ("en0", "192.168.1.20"), ("utun7", "100.101.102.103"), ("feth1214", "10.147.18.33"),
        ("docker0", "172.17.0.1"), ("en1", "10.0.0.8"), ("en5", "169.254.10.2")])
    assert network.home_addresses() == ["192.168.1.20", "10.0.0.8"]
    assert network.tailscale_addresses() == ["100.101.102.103"]


@pytest.mark.parametrize("default, interfaces, expected", [
    ("198.18.0.1", [("en0", "192.168.1.20"), ("utun4", "198.18.0.1")], ["192.168.1.20"]),
    ("10.8.0.2", [("utun4", "10.8.0.2"), ("en0", "192.168.1.20")], ["192.168.1.20"]),
    ("10.8.0.2", [("ipsec0", "10.8.0.2"), ("en0", "192.168.1.20")], ["192.168.1.20"]),
    ("198.18.0.1", [("Meta Tunnel", "198.18.0.1"), ("Intel(R) Wi-Fi 6", "192.168.1.20")], ["192.168.1.20"]),
    ("10.5.0.2", [("NordLynx Tunnel", "10.5.0.2"), ("Intel(R) Wi-Fi 6", "192.168.1.20")], ["192.168.1.20"]),
    ("192.168.1.20", [("Proxy", "198.18.0.1"), ("en0", "192.168.1.20")], ["192.168.1.20"]),
    ("100.100.1.2", [("utun4", "100.100.1.2"), ("en0", "192.168.1.20")], ["192.168.1.20"]),
    ("10.0.0.8", [("en0", "192.168.1.20"), ("en1", "10.0.0.8")], ["10.0.0.8", "192.168.1.20"]),
    ("192.168.1.20", [("vEthernet (External)", "192.168.1.20"), ("docker0", "172.17.0.1")], ["192.168.1.20"]),
    ("203.0.114.7", [("eth0", "203.0.114.7")], ["203.0.114.7"]),
    ("192.168.1.20", [], ["192.168.1.20"]),
    ("198.18.0.1", [], []),
    (None, [("en0", "192.168.1.20")], ["192.168.1.20"]),
], ids=["mac-proxy", "mac-vpn", "mac-ikev2", "windows-proxy", "windows-vpn", "proxy-not-default", "tailscale-exit-node", "two-networks",
        "hyper-v-switch", "public-address", "interfaces-unknown", "interfaces-unknown-proxy", "no-default-route"])
def test_a_vpn_or_proxy_never_stands_in_for_the_home_address(monkeypatch, default, interfaces, expected):
    monkeypatch.setattr(network, "_default_route_address", lambda: default)
    monkeypatch.setattr(network, "_interfaces", lambda: interfaces)
    assert network.home_addresses() == expected
    assert network.primary_address() == (expected[0] if expected else None)


def test_with_a_vpn_on_the_name_and_the_pairing_address_are_the_home_one(monkeypatch):
    monkeypatch.setattr(network, "_default_route_address", lambda: "198.18.0.1")
    monkeypatch.setattr(network, "_interfaces", lambda: [("utun4", "198.18.0.1"), ("en0", "192.168.1.20")])
    monkeypatch.setattr(network, "in_docker", lambda: False)
    monkeypatch.setitem(network._door, "port", 8443)
    assert network.phone_url() == "https://192.168.1.20:8443"
    announced = []
    advertiser = network.Advertiser()

    def register(addr, port):
        announced.append((addr, port))
        advertiser._stop.set()

    advertiser.zc = object()
    monkeypatch.setattr(advertiser, "_unregister", lambda: None)
    monkeypatch.setattr(advertiser, "_register", register)
    advertiser._run(8443)
    assert announced == [("192.168.1.20", 8443)]


def test_the_door_is_announced_while_it_is_open(monkeypatch):
    started, stopped = [], []
    monkeypatch.setattr(network.advertiser, "start", started.append)
    monkeypatch.setattr(network.advertiser, "stop", lambda: stopped.append(True))
    network.start_announcing()                  # shut: nothing to announce
    network.set_door("0.0.0.0", 8443)
    network.set_door(None, None)
    assert started == [8443] and stopped == [True]


def test_onboarding_follows_setup(raw_client):
    raw_client.post("/api/setup", json={"password": "correct horse battery", "profile_name": "Alex"}, headers=CSRF)
    raw_client.headers.update(CSRF)
    assert raw_client.get("/api/status").json()["onboarding"] is True
    assert raw_client.post("/api/onboarding/done").json() == {"ok": True}
    assert raw_client.get("/api/status").json()["onboarding"] is False


def test_onboarding_can_be_shown_again(client):
    assert client.get("/api/status").json()["onboarding"] is True
    client.post("/api/onboarding/done")
    client.post("/api/onboarding/restart")
    assert client.get("/api/status").json()["onboarding"] is True


def test_without_a_password_only_local_names_reach_the_api(raw_client):
    raw_client.post("/api/setup", json={"profile_name": "Alex"}, headers=CSRF)
    for host in ("localhost:8000", "127.0.0.1:8000", "192.168.1.20:8000", "100.101.102.103", "syntropyhealth.local:8000",
                 "mini.tail1234.ts.net:8000", "nas:8000", "[::1]:8000"):
        assert raw_client.get("/api/status", headers={"host": host}).status_code == 200, host
    for host in ("evil.example.com", "evil.example.com:8000", "127.0.0.1.nip.io:8000", "8.8.8.8"):
        assert raw_client.get("/api/status", headers={"host": host}).status_code == 421, host
    assert raw_client.get("/health", headers={"host": "evil.example.com"}).status_code == 200    # not the API


def test_with_a_password_any_address_works(client, monkeypatch):
    assert client.get("/api/status", headers={"host": "health.example.com"}).status_code == 200


def test_extra_allowed_hosts(raw_client, monkeypatch):
    raw_client.post("/api/setup", json={"profile_name": "Alex"}, headers=CSRF)
    monkeypatch.setenv("SYNTROPY_ALLOWED_HOSTS", "health.example.com")
    assert raw_client.get("/api/status", headers={"host": "health.example.com"}).status_code == 200
