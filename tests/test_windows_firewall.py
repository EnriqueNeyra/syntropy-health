"""Noticing that Windows Firewall keeps other devices away (app/services/windows_firewall.py). It only reads."""

import re
import sys
import threading
from pathlib import Path

import pytest

from app.services import network, windows_firewall

APP = r"C:\Users\Zoë\AppData\Local\Programs\Syntropy Health\Syntropy Health.exe"
# As Windows 11 wrote it when its question was cancelled, but for the name of the account.
CANCELLED = (r"v2.10|Action=Block|Active=TRUE|Dir=In|Protocol=6|Profile=Public|App=C:\users\zoë\appdata\local\programs"
             r"\syntropy health\syntropy health.exe|Name=syntropy health.exe|Desc=syntropy health.exe|")


@pytest.mark.parametrize("rule,kinds", [
    (CANCELLED, {"public"}),
    (CANCELLED.replace("Profile=Public|", "Profile=Private|Profile=Public|"), {"private", "public"}),
    (CANCELLED.replace("Profile=Public|", ""), {"domain", "private", "public"}),
    (CANCELLED.replace("Protocol=6|", ""), {"public"}),
    (CANCELLED.replace("Action=Block", "Action=Allow"), set()),
    (CANCELLED.replace("Active=TRUE", "Active=FALSE"), set()),
    (CANCELLED.replace("Dir=In", "Dir=Out"), set()),
    (CANCELLED.replace("Protocol=6", "Protocol=17"), set()),           # its name on the network, not its door
    (CANCELLED.replace("Profile=Public|", "Profile=Public|LPort=5353|"), set()),
    (CANCELLED.replace("syntropy health.exe|N", "other.exe|N"), set()),
    ("", set()), ("v2.10|nonsense", set())])
def test_which_networks_a_rule_blocks_it_on(rule, kinds):
    assert windows_firewall.blocked_profiles([rule], [APP]) == kinds


@pytest.fixture
def windows_pc(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", APP)
    monkeypatch.setattr(windows_firewall, "_state", {"blocked": False, "at": -windows_firewall.CHECK_EVERY})
    monkeypatch.setattr(windows_firewall, "_rules", lambda: [CANCELLED])
    monkeypatch.setattr(network, "door_port", lambda: 8443)


def answer():
    """What Alerts gets, once what it set off has finished looking."""
    network.problems()
    for thread in threading.enumerate():
        if thread.name == "firewall":
            thread.join(10)
    return [p["id"] for p in network.problems()]


@pytest.mark.parametrize("on,said", [({"public"}, True), ({"private"}, False), (None, True)],
                         ids=["the network it's blocked on", "another kind of network", "Windows won't say"])
def test_a_block_is_in_alerts_while_it_matters(windows_pc, monkeypatch, on, said):
    monkeypatch.setattr(windows_firewall, "_current_profiles", lambda: on)
    assert ("windows-firewall" in answer()) is said


def test_nothing_is_said_while_the_door_is_shut_or_elsewhere(windows_pc, monkeypatch):
    monkeypatch.setattr(windows_firewall, "_current_profiles", lambda: {"public"})
    monkeypatch.setattr(network, "door_port", lambda: None)
    assert "windows-firewall" not in answer()
    monkeypatch.setattr(network, "door_port", lambda: 8443)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert "windows-firewall" not in answer()


def test_rules_that_cant_be_read_say_nothing(windows_pc, monkeypatch):
    def refused():
        raise PermissionError("no")
    monkeypatch.setattr(windows_firewall, "_rules", refused)
    assert "windows-firewall" not in answer()


def test_it_only_ever_reads():
    source = Path(windows_firewall.__file__).read_text()
    assert not re.search(r"KEY_SET|KEY_WRITE|KEY_ALL|SetValue|DeleteValue|CreateKey|netsh|NetFirewallRule|\.Rules\b|runas", source)


@pytest.mark.skipif(sys.platform != "win32", reason="the real registry")
def test_the_real_rules_can_be_read():
    assert any("|Action=" in rule for rule in windows_firewall._rules())
    assert windows_firewall._current_profiles()


@pytest.mark.parametrize("platform,own_port", [("win32", True), ("darwin", False), ("linux", False)])
def test_looking_for_servers_doesnt_bring_up_windows_question(monkeypatch, platform, own_port):
    zeroconf = pytest.importorskip("zeroconf")
    asked = {}

    class Looks:
        def __init__(self, **kwargs):
            asked.update(kwargs)

        def close(self): ...

    monkeypatch.setattr(zeroconf, "Zeroconf", Looks)
    monkeypatch.setattr(zeroconf, "ServiceBrowser", lambda *a: None)
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(network, "home_addresses", lambda: [])
    assert network.discover(0) == []
    assert asked["unicast"] is own_port         # mDNS's shared port is what Windows asks about
