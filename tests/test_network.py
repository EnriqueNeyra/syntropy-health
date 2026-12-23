"""Reaching this server from other devices: addresses, the syntropyhealth.local name, and the desktop apps' switch, which
opens and shuts the network door (app.services.door; tests/test_door.py covers the door itself)."""

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.services import network
from tests.conftest import BASE, CSRF, LOCAL_CLIENT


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


@pytest.fixture
def names(monkeypatch):
    """This computer is called nas, "Living Room NAS" to a Mac's Bonjour, and mini on Tailscale."""
    monkeypatch.setattr(network.socket, "gethostname", lambda: "NAS.lan")
    monkeypatch.setattr(network, "_bonjour_name", lambda: "living-room-nas")
    monkeypatch.setattr(network, "tailscale_name", lambda: "mini.tail1234.ts.net")
    monkeypatch.setattr(network.advertiser, "name", "syntropyhealth-a1b2c3.local")
    for setting in ("SYNTROPY_ALLOWED_HOSTS", "SYNTROPY_NETWORK_ADDRESS", "FORWARDED_ALLOW_IPS"):
        monkeypatch.delenv(setting, raising=False)


OWN = ("localhost:8000", "LOCALHOST", "127.0.0.1:8000", "[::1]:8000", "192.168.1.20:8000", "100.101.102.103", "[fe80::1]:8000",
       "syntropyhealth.local:8000", "syntropyhealth-a1b2c3.local", "nas:8000", "nas.local:8000", "nas.lan", "nas.home.arpa",
       "living-room-nas.local", "mini.tail1234.ts.net:8000", "mini")
# Names anything on a home network, or on a tailnet of its own, could answer for.
NOT_OWN = ("printer:8000", "printer.local:8000", "syntropyhealth-ffffff.local", "tv.lan", "nas.printer.lan", "localhost.lan",
           "x.localhost:8000", "mini.tail9999.ts.net", "nas.tail1234.ts.net", "tail1234.ts.net")
FROM_AFAR = ("evil.example.com", "evil.example.com:8000", "127.0.0.1.nip.io:8000", "8.8.8.8", "nas.example.com", "")


def test_without_a_password_only_its_own_names_reach_the_api(raw_client, names):
    raw_client.post("/api/setup", json={"profile_name": "Alex"}, headers=CSRF)
    for host in OWN:
        assert raw_client.get("/api/status", headers={"host": host}).status_code == 200, host
    for host in NOT_OWN + FROM_AFAR:
        r = raw_client.get("/api/status", headers={"host": host})
        assert r.status_code == 421 and "SYNTROPY_ALLOWED_HOSTS" in r.json()["detail"], host
    assert raw_client.get("/health", headers={"host": "evil.example.com"}).status_code == 200    # not the API


def test_a_new_server_is_set_up_by_its_own_name(raw_client, names):
    body = {"password": "correct horse battery", "profile_name": "Alex", "accept_terms": True}
    assert raw_client.post("/api/setup", json=body, headers={**CSRF, "host": "printer.local:8000"}).status_code == 421
    assert raw_client.post("/api/setup", json=body, headers={**CSRF, "host": "nas.local:8000"}).status_code == 200


@pytest.mark.parametrize("docker,host,headers,where", [
    (False, "printer.local:8321", {}, "http://localhost:8321"),
    (False, "printer.local", {}, "http://localhost:8321"),
    (False, "health.example.com", {"X-Forwarded-For": "192.168.1.9"}, "http://localhost:8321"),
    # Docker publishes the port as any other. Someone who came to that one says which; a proxy's address doesn't.
    (True, "printer.local:9000", {}, "http://localhost:9000"),
    (True, "printer.local", {}, "it at localhost"),
    (True, "health.example.com", {"X-Forwarded-For": "192.168.1.9"}, "it at localhost"),
    (True, "health.home:8443", {"X-Forwarded-For": "192.168.1.9"}, "it at localhost"),
])
def test_before_set_up_another_name_is_told_where_to_do_it(raw_client, names, monkeypatch, docker, host, headers, where):
    monkeypatch.setenv("SYNTROPY_LISTEN_PORT", "8321")
    monkeypatch.setattr(network, "in_docker", lambda: docker)
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "127.0.0.1")
    for ask in (lambda: raw_client.get("/api/status", headers={"host": host, **headers}),
                lambda: raw_client.post("/api/setup", json={"password": "correct horse battery"}, headers={**CSRF, "host": host, **headers})):
        r = ask()
        assert r.status_code == 421
        assert f"open {where} on the computer" in r.json()["detail"] and "SYNTROPY_ALLOWED_HOSTS" in r.json()["detail"]
    monkeypatch.setenv("SYNTROPY_ALLOWED_HOSTS", host.partition(":")[0])
    assert raw_client.get("/api/status", headers={"host": host, **headers}).status_code == 200


def test_the_port_to_open_here_is_known_without_being_told(monkeypatch):
    """Started with uvicorn directly: nothing says which port, but the connection does."""
    monkeypatch.delenv("SYNTROPY_LISTEN_PORT", raising=False)
    asked = {"type": "http", "headers": [(b"host", b"health.home"), (b"x-forwarded-for", b"192.168.1.9")], "server": ("127.0.0.1", 8123)}
    assert network.url_on_this_computer(Request(asked)) == "http://localhost:8123"


def test_who_signs_in_here_is_only_said_to_its_own_names(client, names):
    near = TestClient(client.app, base_url=BASE, client=LOCAL_CLIENT)
    for host in OWN:
        assert "accounts" in near.get("/api/status", headers={"host": host}).json(), host
    for host in NOT_OWN + FROM_AFAR:
        r = near.get("/api/status", headers={"host": host})
        assert r.status_code == 200 and "accounts" not in r.json(), host


def test_every_name_in_the_servers_certificate_is_its_own(client, names):
    from cryptography import x509
    from app.core import tls
    _, cert = tls.identity()
    in_it = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    assert in_it and all(network.is_own_name(name) for name in in_it)


def test_the_address_given_to_other_devices_is_a_name_of_its_own(client, names, monkeypatch):
    monkeypatch.setenv("SYNTROPY_NETWORK_ADDRESS", "192.168.1.10, Box.lan")       # Docker can't see what its host is called
    assert network.is_own_name("box.lan:8000") and not network.is_own_name("tv.lan")


@pytest.mark.parametrize("told,server,home_names", [
    ("172.18.0.5", ("172.18.0.2", 8000), True),       # a proxy on another address, which the server was told about
    ("172.18.0.0/16", ("172.18.0.2", 8000), True),
    ("*", ("172.18.0.2", 8000), True),
    ("127.0.0.1", ("127.0.0.1", 8000), False),        # what the Linux installer writes: a page open here connects the same way
    ("127.0.0.1, ::1", ("::1", 8000), False),
    ("172.18.0.5", ("127.0.0.1", 8000), False),       # not from that proxy: it can't connect to this computer's own address
    ("*", ("127.0.0.1", 8000), False),
    ("", ("127.0.0.1", 8000), False),
])
def test_only_through_a_proxy_on_another_address_does_any_home_name_work(client, names, monkeypatch, told, server, home_names):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", told)
    said = []

    async def served_there(scope, receive, send):
        if scope["type"] == "http":
            scope = {**scope, "server": server, "syntropy.connected": ("172.18.0.5", 5000)}      # the proxy, whoever it's for
            said.append(network.asked_by_its_own_name(Request(scope)))
        await client.app(scope, receive, send)
    proxied = TestClient(served_there, base_url=BASE, client=("192.168.1.9", 5000), headers={"X-Forwarded-For": "192.168.1.9"})
    seen = proxied.get("/api/status", headers={"host": "health.home.arpa"})
    assert seen.status_code == 200 and said == [home_names]
    # (With every address trusted as a proxy, nobody is known to be near, so nobody is told who signs in here.)
    assert ("accounts" in seen.json()) is (home_names and told != "*")
    assert "accounts" not in proxied.get("/api/status", headers={"host": "health.example.com"}).json()


def test_through_the_network_door_any_home_name_will_do(client, names):
    from app.services import door

    async def through(scope, receive, send):
        await client.app({**scope, door.SCOPE_MARK: True} if scope["type"] == "http" else scope, receive, send)
    paired = TestClient(through, base_url="https://box.lan:8443", client=("192.168.1.9", 5000))
    assert "accounts" in paired.get("/api/status").json()
    assert "accounts" not in paired.get("/api/status", headers={"host": "evil.example.com"}).json()


def test_finding_out_its_names_is_kept_off_the_event_loop(raw_client, names, monkeypatch):
    import threading
    asked = []
    monkeypatch.setattr(network, "tailscale_name", lambda: asked.append(threading.current_thread()) or "mini.tail1234.ts.net")
    raw_client.post("/api/setup", json={"profile_name": "Alex"}, headers=CSRF)
    assert raw_client.get("/api/status", headers={"host": "192.168.1.20:8000"}).status_code == 200 and not asked

    async def loop_thread():
        return threading.current_thread()
    assert raw_client.get("/api/status", headers={"host": "mini.tail1234.ts.net"}).status_code == 200
    assert asked and raw_client.portal.call(loop_thread) not in asked


def test_with_a_password_any_address_works(client, monkeypatch):
    assert client.get("/api/status", headers={"host": "health.example.com"}).status_code == 200


def test_extra_allowed_hosts(raw_client, monkeypatch):
    raw_client.post("/api/setup", json={"profile_name": "Alex"}, headers=CSRF)
    monkeypatch.setenv("SYNTROPY_ALLOWED_HOSTS", "health.example.com")
    assert raw_client.get("/api/status", headers={"host": "health.example.com"}).status_code == 200
