"""
How this server is reached from other devices: its addresses on the home network and on Tailscale, the
``syntropyhealth.local`` name it announces with Bonjour (mDNS), and, in the Mac and Windows apps, switching between
"only this computer" and "this computer and other devices".

``syntropy-health serve`` and the desktop apps set ``SYNTROPY_LISTEN_HOST`` and ``SYNTROPY_LISTEN_PORT``; plain
``uvicorn app.main:app`` (Docker, development) leaves them unset and nothing here is announced.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Optional, Union

from app.core import config
from app.services import windows_firewall

log = logging.getLogger("syntropy.network")
# zeroconf logs a traceback for each interface it can't send on yet (at startup, or before macOS allows local
# network access); the name is announced on the others regardless.
logging.getLogger("zeroconf").setLevel(logging.ERROR)

LOCAL_NAME = "syntropyhealth"           # announced as syntropyhealth.local
SERVICE_TYPE = "_https._tcp.local."     # the network door (app.services.door): HTTPS, for paired devices
TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
# Virtual machines, containers and VPN bridges: their addresses mean nothing to a phone on the home network.
# A bridge that carries the default route can be the real connection (Hyper-V's external switch is one); a tunnel can't.
TUNNEL_PREFIXES = ("tailscale", "zt", "feth", "utun", "wg", "tun", "tap", "ipsec", "ppp")
VIRTUAL_PREFIXES = TUNNEL_PREFIXES + ("docker", "br-", "veth", "vmnet", "vboxnet", "virbr", "bridge", "cni", "flannel",
                                      "lxc", "podman", "vethernet")
# Proxy apps (Clash, Surge, sing-box) take an address from here for their tunnel. It's set aside for testing equipment
# (RFC 2544), so no home network uses it, though Python counts it as private.
PROXY_NET = ipaddress.ip_network("198.18.0.0/15")

# Set by the Mac and Windows apps: called with True or False to listen on the network or only on this computer.
_controller: Optional[Callable[[bool], None]] = None


def set_controller(fn: Optional[Callable[[bool], None]]) -> None:
    global _controller
    _controller = fn


_moved_port: Optional[dict[str, Any]] = None


def set_moved_port(home: Optional[int], now: Optional[int], holder: Optional[str]) -> None:
    """The desktop app's saved port is busy, so it's on another one until the next start."""
    global _moved_port
    _moved_port = {"home": home, "now": now, "holder": holder} if home else None


_door_problem: dict[str, Optional[str]] = {"text": None}


def set_door_problem(text: Optional[str]) -> None:
    """Set by app.services.door when it couldn't open (cleared when it does)."""
    _door_problem["text"] = text


def problems() -> list[dict[str, str]]:
    found = []
    if _door_problem["text"]:
        found.append({"id": "network-door", "title": "Your phone and other devices can't connect right now",
                      "text": _door_problem["text"]})
    if door_port() and windows_firewall.blocks_this_program():
        found.append({"id": "windows-firewall", "title": "Windows Firewall is stopping your phone and other devices",
                      "text": "In Windows Security, open Firewall & network protection, then Allow an app through firewall. "
                              "Choose Change settings and tick Syntropy Health, with Private and Public."})
    if not _moved_port:
        return found
    by = f"another program ({_moved_port['holder']})" if _moved_port["holder"] else "another program"
    return found + [{"id": f"port-moved-{_moved_port['home']}", "title": "Your phone can't reach Syntropy Health right now",
             "text": f"The port it normally uses, {_moved_port['home']}, is taken by {by}, so it's on {_moved_port['now']} for now. "
                     "Close that program and open Syntropy Health again: it goes back by itself, and your phone starts syncing again."}]


def managed() -> bool:
    """True in the Mac and Windows apps, which can switch network access on and off themselves."""
    return _controller is not None


def listen_host() -> str:
    """Where other devices are meant to reach this server: 0.0.0.0 for every network this computer joins, a single
    address for that one, or this computer only (127.0.0.1, or unset)."""
    return config.env("SYNTROPY_LISTEN_HOST")


def listen_port() -> Optional[int]:
    """The port this computer itself uses (plain HTTP, on 127.0.0.1)."""
    raw = config.env("SYNTROPY_LISTEN_PORT")
    return int(raw) if raw.isdigit() else None


def door_host() -> Optional[str]:
    """The address the network door listens on (app.services.door), or None to keep it shut."""
    host = listen_host()
    return None if not host or host in ("127.0.0.1", "::1", "localhost") else host


# Where the network door is open: set by app.services.door as it opens and closes.
_door: dict[str, Any] = {"host": None, "port": None}


def set_door(host: Optional[str], port: Optional[int]) -> None:
    _door.update(host=host, port=port)
    if port:
        start_announcing()
    else:
        stop_announcing()


def door_port() -> Optional[int]:
    return _door["port"]


def on_network() -> bool:
    """Whether other devices can reach this server now: its network door is open."""
    return _door["port"] is not None


def set_on_network(enabled: bool) -> None:
    if not _controller:
        raise RuntimeError("This server's network access is set by how it is started.")
    _controller(enabled)


# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------

def _default_route_address() -> Optional[str]:
    """The address of the interface with the default route: a VPN's or a proxy's, while one is on."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))      # no packet is sent; this only picks the interface
            return s.getsockname()[0]
    except OSError:
        return None


def _interfaces() -> list[tuple[str, str]]:
    """(interface, IPv4 address) for every interface that's up."""
    try:
        import ifaddr
    except ImportError:
        return []
    found = []
    for adapter in ifaddr.get_adapters():
        for ip in adapter.ips:
            if isinstance(ip.ip, str):
                found.append((adapter.nice_name or adapter.name, ip.ip))
    return found


def _is_tunnel(name: str) -> bool:
    # Windows gives an adapter's description: "WireGuard Tunnel", "Meta Tunnel", "TAP-Windows Adapter V9".
    return name.lower().startswith(TUNNEL_PREFIXES) or "tunnel" in name.lower()


def _reachable_at_home(addr: str) -> bool:
    ip = ipaddress.ip_address(addr)
    return not (ip.is_loopback or ip.is_link_local or ip in TAILSCALE_NET or ip in PROXY_NET)


def home_addresses() -> list[str]:
    """Home-network addresses, the default route's first; Tailscale, VPNs, proxies and virtual interfaces left out."""
    found: list[str] = []
    tunnels = set()
    for name, addr in _interfaces():
        if _is_tunnel(name):
            tunnels.add(addr)
        elif (addr not in found and _reachable_at_home(addr) and ipaddress.ip_address(addr).is_private
                and not name.lower().startswith(VIRTUAL_PREFIXES)):
            found.append(addr)
    default = _default_route_address()
    if default and default not in tunnels and _reachable_at_home(default):
        found = [default] + [addr for addr in found if addr != default]
    return found


def primary_address() -> Optional[str]:
    """The address other devices at home use."""
    return next(iter(home_addresses()), None)


def in_docker() -> bool:
    from app.services.ai_local import in_docker as docker
    return docker()


def advertised_addresses() -> list[str]:
    """The addresses to give other devices for this server's network door. SYNTROPY_NETWORK_ADDRESS (comma-separated
    names or addresses) when it's set: in Docker, where the container's own addresses mean nothing to a phone, or behind a
    name of your own. Otherwise this computer's home-network addresses."""
    fixed = [a.strip() for a in config.env("SYNTROPY_NETWORK_ADDRESS").split(",") if a.strip()]
    if fixed:
        return fixed
    return [] if in_docker() else home_addresses()


def tailscale_addresses() -> list[str]:
    return [addr for _, addr in _interfaces() if ipaddress.ip_address(addr) in TAILSCALE_NET]


_ts_cache: dict[str, Any] = {"at": 0.0, "name": None}


def _tailscale_cli() -> Optional[str]:
    found = shutil.which("tailscale")
    if found:
        return found
    for path in ("/Applications/Tailscale.app/Contents/MacOS/Tailscale",
                 r"C:\Program Files\Tailscale\tailscale.exe"):
        if os.path.exists(path):
            return path
    return None


def tailscale_name() -> Optional[str]:
    """This computer's MagicDNS name (e.g. mac-mini.tail1234.ts.net), when Tailscale and MagicDNS are on."""
    if time.time() - _ts_cache["at"] < 60:
        return _ts_cache["name"]
    name = None
    cli = _tailscale_cli()
    if cli and tailscale_addresses():
        try:
            out = subprocess.run([cli, "status", "--json"], capture_output=True, text=True, timeout=4,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            status = json.loads(out.stdout or "{}")
            if status.get("CurrentTailnet", {}).get("MagicDNSEnabled", True):
                name = (status.get("Self", {}).get("DNSName") or "").rstrip(".") or None
        except (OSError, ValueError, subprocess.SubprocessError):
            name = None
    _ts_cache.update(at=time.time(), name=name)
    return name


def describe(port: Optional[int] = None) -> dict[str, Any]:
    """Where this server can be reached, for Settings, onboarding and the pairing screen: this computer's own address,
    and while the network door is open, the addresses other devices pair with (HTTPS, on the door's port)."""
    port = port or listen_port() or 8000
    reach, door = on_network(), door_port()
    urls: list[dict[str, str]] = []
    if reach:
        name = advertiser.name
        if name:
            urls.append({"kind": "name", "label": "On your home network", "url": f"https://{name}:{door}"})
        for addr in advertised_addresses():
            urls.append({"kind": "home", "label": "Home network address", "url": f"https://{addr}:{door}"})
        ts_name = tailscale_name()
        if ts_name:
            urls.append({"kind": "tailscale", "label": "Tailscale", "url": f"https://{ts_name}:{door}"})
        for addr in tailscale_addresses():
            urls.append({"kind": "tailscale", "label": "Tailscale address", "url": f"https://{addr}:{door}"})
    return {"managed": managed(), "on_network": reach, "port": port, "network_port": door,
            "local_url": f"http://localhost:{port}", "local_name": advertiser.name if reach else None,
            "addresses": urls, "tailscale": bool(tailscale_addresses())}


def phone_address(port: Optional[int] = None) -> Optional[str]:
    """The address a phone should pair with at home, while the network door is open. An address rather than the
    .local name: the iPhone's own rules let it reach that one whatever it's called."""
    if not on_network():
        return None
    home = advertised_addresses()
    return home[0] if home else None


def phone_url() -> Optional[str]:
    """https://address:port for a phone to pair with, while the network door is open."""
    home = phone_address()
    return f"https://{home}:{door_port()}" if home else None


LOCAL_SUFFIXES = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localhost", ".ts.net")


# ---------------------------------------------------------------------------
# Who's asking
#
# uvicorn's ProxyHeadersMiddleware (on wherever it's started: Docker, `syntropy-health serve`, the desktop apps) replaces
# ``client`` in place, before any of this app runs, with an address from X-Forwarded-For, when the connection comes from
# an address FORWARDED_ALLOW_IPS trusts. The connection's own address is gone by then (``scope["server"]`` is this
# server's, not the peer's). Without X-Forwarded-For, ``client`` is the connection's own address. With it, and proxies
# named in FORWARDED_ALLOW_IPS, it's the address the nearest of them heard from: what that proxy says, which can be
# believed. With "*", it's the first address in the header, which whoever connected wrote, so it says nothing.
# ---------------------------------------------------------------------------

# What reverse proxies add. Any of them means a proxy passed the request on: it's from whoever that proxy heard from.
PROXY_HEADERS = (b"x-forwarded-for", b"forwarded", b"x-real-ip", b"x-forwarded-host", b"x-forwarded-proto")


def _has_header(request: Any, names: tuple[bytes, ...]) -> bool:
    return any(k.lower() in names for k, _ in request.scope.get("headers") or [])


def through_a_proxy(request: Any) -> bool:
    return _has_header(request, PROXY_HEADERS)


def trusts_every_proxy() -> bool:
    """FORWARDED_ALLOW_IPS="*" (or a network as wide as everything): whatever connects may say whom it's passing on for.
    Docker, the Linux service, `syntropy-health serve` and the desktop apps all start uvicorn from this setting."""
    for entry in config.env("FORWARDED_ALLOW_IPS").split(","):
        entry = entry.strip()
        if entry == "*":
            return True
        try:
            if "/" in entry and ipaddress.ip_network(entry, strict=False).prefixlen == 0:
                return True
        except ValueError:
            continue
    return False


def client_address(request: Any) -> Optional[str]:
    """Who's asking, as far as can be known: the address the connection came from or, behind a proxy named in
    FORWARDED_ALLOW_IPS, the one that proxy says it's for. None when it can't be known: with every address trusted as a
    proxy, a forwarded address is only what the sender wrote."""
    if not request.client or not request.client.host:
        return None
    if trusts_every_proxy() and _has_header(request, (b"x-forwarded-for",)):
        return None
    return request.client.host


# ---------------------------------------------------------------------------
# Plain HTTP is for this computer
#
# Other devices come in through the network door (app.services.door). `syntropy-health serve` and the desktop apps
# listen for plain HTTP on 127.0.0.1 only, so nothing else can reach it. In Docker, and wherever uvicorn is started on
# every address, the plain port listens on a network interface, and who reaches it is up to how the port is published
# (docker-compose.yml publishes it to 127.0.0.1). That shouldn't be the only thing in the way, so the server checks too.
# ---------------------------------------------------------------------------

def _address(text: Optional[str]) -> Optional[Union[ipaddress.IPv4Address, ipaddress.IPv6Address]]:
    try:
        ip = ipaddress.ip_address((text or "").split("%")[0])
    except ValueError:
        return None
    return ip.ipv4_mapped or ip if isinstance(ip, ipaddress.IPv6Address) else ip


def _networks(setting: str) -> list[Union[ipaddress.IPv4Network, ipaddress.IPv6Network]]:
    found = []
    for entry in config.env(setting).split(","):
        try:
            found.append(ipaddress.ip_network(entry.strip(), strict=False))
        except ValueError:
            continue
    return found


_gateway: dict[str, Any] = {"read": False, "address": None}


def docker_host() -> Optional[Union[ipaddress.IPv4Address, ipaddress.IPv6Address]]:
    """In a container, the address the machine running Docker reaches it from: the default route's gateway."""
    if not _gateway["read"]:
        _gateway["read"] = True
        try:
            with open("/proc/net/route", encoding="ascii") as routes:
                for line in routes.read().splitlines()[1:]:
                    fields = line.split()
                    if len(fields) > 2 and fields[1] == "00000000":
                        _gateway["address"] = ipaddress.ip_address(socket.inet_ntoa(bytes.fromhex(fields[2])[::-1]))
                        break
        except (OSError, ValueError):
            pass
    return _gateway["address"]


def declares_a_proxy() -> bool:
    """FORWARDED_ALLOW_IPS names something other than this computer: whoever runs this server put a reverse proxy in
    front of it, on another address."""
    for entry in config.env("FORWARDED_ALLOW_IPS").split(","):
        entry = entry.strip()
        if not entry:
            continue
        ip = _address(entry)
        if ip is None or not ip.is_loopback:
            return True
    return False


_CONNECTED = "syntropy.connected"


def keep_who_connected() -> None:
    """Has uvicorn's proxy handling, which runs before any of this app, leave the connection's own address in the request
    beside the one it puts in its place. Every way of starting this server has that around it."""
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    handle = ProxyHeadersMiddleware.__call__
    if getattr(handle, "keeps_who_connected", False):
        return

    async def keeping(self: Any, scope: Any, receive: Any, send: Any) -> None:
        scope.setdefault(_CONNECTED, scope.get("client"))
        await handle(self, scope, receive, send)
    keeping.keeps_who_connected = True      # type: ignore[attr-defined]
    ProxyHeadersMiddleware.__call__ = keeping       # type: ignore[method-assign]


def who_connected(request: Any) -> Optional[Union[ipaddress.IPv4Address, ipaddress.IPv6Address]]:
    """The address the connection itself came from, whatever its headers say: a proxy's own, not its visitor's."""
    client = request.scope.get(_CONNECTED) or request.scope.get("client")
    return _address(client[0]) if client else None


def from_a_declared_proxy(request: Any) -> bool:
    """Whether the connection came from a proxy named in FORWARDED_ALLOW_IPS. In Docker, one on the machine itself arrives
    from the gateway, whichever of the machine's addresses was named."""
    if not declares_a_proxy():
        return False
    peer = who_connected(request)
    return trusts_every_proxy() or peer is not None and (any(peer in net for net in _networks("FORWARDED_ALLOW_IPS"))
                                                         or in_docker() and peer == docker_host())


def forwarded_for(request: Any) -> Optional[str]:
    """Who the nearest proxy says it heard from: the last address in X-Forwarded-For, without the port some proxies add."""
    values = request.headers.getlist("x-forwarded-for")
    said = values[-1].rsplit(",", 1)[-1].strip() if values else ""
    if said.startswith("["):
        return said[1:].partition("]")[0]
    return (said.partition(":")[0] if said.count(":") == 1 else said) or None


def is_near(ip: Optional[Union[ipaddress.IPv4Address, ipaddress.IPv6Address]]) -> bool:
    """This computer, the home network or Tailscale (not the internet)."""
    return ip is not None and (ip.is_loopback or ip.is_private or ip.is_link_local or ip in TAILSCALE_NET)


_proxies_noted: set[str] = set()


def how_to_name_this_proxy(request: Any) -> str:
    """For a request that's turned away: what a reverse proxy of one's own needs. The addresses are only in the server's log:
    the page can be seen by whoever the site is published to, who'd learn how the network behind it is laid out, and what
    a proxy that isn't known says about its visitor doesn't tell who that is."""
    yours = "If this is a reverse proxy of your own"
    if not through_a_proxy(request):
        if from_a_declared_proxy(request):
            return f"{yours}, it has to pass on X-Forwarded-Proto and X-Forwarded-Host."
        return f"{yours}, set FORWARDED_ALLOW_IPS to its address."
    peer, setting = who_connected(request) or "an unknown address", config.env("FORWARDED_ALLOW_IPS").strip()
    names = ", ".join(e.strip() for e in setting.split(",") if e.strip() and not _is_network(e.strip()))
    seen = f"the server saw it connect from {peer}, and FORWARDED_ALLOW_IPS " + (f"says {setting}." if setting else "isn't set.")
    if names:
        seen += f" It takes addresses and networks, not names ({names})."
    if seen not in _proxies_noted and len(_proxies_noted) < 50:
        _proxies_noted.add(seen)
        log.warning("Turned away a request that a reverse proxy passed on, or says so: %s If it's yours, set it to that address or its network.", seen)
    return (f"{yours}, set FORWARDED_ALLOW_IPS to its address{', not its name,' if names else ''} and start the server again. "
            "The server's log says which address it saw.")


def _is_network(entry: str) -> bool:
    try:
        ipaddress.ip_network(entry, strict=False)
    except ValueError:
        return False
    return True


def arrived_on_this_computer(request: Any) -> bool:
    """Whether the connection was made to one of this computer's own loopback addresses, which only it can do. (The
    address connected *to*: a proxy's headers don't change it.) A socket file counts: only this computer can open one."""
    server = request.scope.get("server")
    if not server or not server[0]:
        return True
    ip = _address(str(server[0]))
    # Not an address: a test's stand-in name. A real server always gives the address the connection was made to.
    return ip is None or ip.is_loopback


def plain_http_allowed(request: Any) -> bool:
    """Whether a request that didn't come through the network door may be answered. Yes on this computer. Over a network
    interface, only for:
    - an address named in SYNTROPY_PLAIN_HTTP_FROM (addresses or networks, comma-separated);
    - a reverse proxy the server was told about (FORWARDED_ALLOW_IPS), which says in its headers that it's passing it on;
    - in Docker, the machine running Docker (the container's gateway), opening it by a name that means itself
      (localhost): what a port published to 127.0.0.1 looks like from there.

    Tried on Docker Desktop 29 for Mac (2026-11-30): a port published to 127.0.0.1 arrives from the gateway and is
    answered; one published to every address, or to the machine's network address, arrives from another address
    (192.168.65.1) whoever asks, the machine itself included, and is turned away. On Linux a device elsewhere arrives
    from its own address (not tried here). Where some Docker would show every device as the gateway, the name asked for
    is all that's left to tell them apart, and a device can lie about that: publish the port to 127.0.0.1 regardless."""
    if arrived_on_this_computer(request):
        return True
    peer = who_connected(request)
    if peer is not None and any(peer in net for net in _networks("SYNTROPY_PLAIN_HTTP_FROM")):
        return True
    if through_a_proxy(request):
        return from_a_declared_proxy(request)
    if in_docker() and peer is not None and peer == docker_host():
        host = (request.headers.get("host") or "").lower()
        host = host[1:host.find("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        named = _address(host)
        return host == "localhost" or (named is not None and named.is_loopback)
    return False


def named_this_computer(host: Optional[str]) -> bool:
    """Whether a Host header is this computer's own name for itself and nothing else: localhost, 127.0.0.1 or [::1], with
    or without a port. Stricter than is_local_name: a name on the home network (printer.local, a single word) can be
    pointed at 127.0.0.1 by whoever answers for it, to have a browser here ask in a page of theirs."""
    host = (host or "").strip().lower()
    if host.startswith("["):
        host = host[1:host.find("]")] if "]" in host else host[1:]
    elif host.count(":") == 1:
        host = host.rsplit(":", 1)[0]
    ip = _address(host)
    return host == "localhost" or (ip is not None and ip.is_loopback)


def from_this_computer(request: Any) -> bool:
    """Whether a request came from this computer itself. One a proxy passed on doesn't, even a proxy on this computer:
    it's from whoever the proxy heard from, and with FORWARDED_ALLOW_IPS="*", the address it gives is anyone's to write."""
    if through_a_proxy(request) or request.scope.get("syntropy.door"):      # (the door's mark: app.services.door)
        return False
    try:
        return ipaddress.ip_address((request.client.host if request.client else "").split("%")[0]).is_loopback
    except ValueError:
        return False


def _name_in(host: Optional[str]) -> str:
    """The name or address in a Host header, without its port."""
    host = (host or "").strip().lower()
    if host.startswith("["):
        host = host[1:host.find("]")] if "]" in host else host[1:]
    elif host.count(":") == 1:
        host = host.rsplit(":", 1)[0]
    return host.rstrip(".")


def _listed(setting: str) -> set[str]:
    return {h.strip().lower() for h in config.env(setting).split(",") if h.strip()}


def is_local_name(host: str) -> bool:
    """Whether a Host header names this computer, the home network or Tailscale, judged from the name alone.

    Deliberately never resolved: a web page using DNS rebinding points its own domain at 127.0.0.1, and would pass
    any check that looks up the address. ``SYNTROPY_ALLOWED_HOSTS`` (comma-separated) adds names such as a reverse
    proxy's domain. For what a page on this computer could ask, see ``asked_by_its_own_name``."""
    host = _name_in(host)
    if not host:
        return False
    if (host in _listed("SYNTROPY_ALLOWED_HOSTS") or host == "localhost" or "." not in host and ":" not in host
            or host.endswith(LOCAL_SUFFIXES)):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip in TAILSCALE_NET


HOME_SUFFIXES = ("local", "lan", "home", "home.arpa", "internal")       # what a router or Bonjour puts after a computer's name

_mac_name: dict[str, Any] = {"at": 0.0, "name": None}


def _bonjour_name() -> Optional[str]:
    """On a Mac, the name it answers to with .local after it. Its host name can be another: a router may give it one."""
    if sys.platform != "darwin":
        return None
    if time.time() - _mac_name["at"] >= 60:
        try:
            out = subprocess.run(["/usr/sbin/scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=4)
            _mac_name["name"] = out.stdout.strip().lower() or None
        except (OSError, subprocess.SubprocessError):
            _mac_name["name"] = None
        _mac_name["at"] = time.time()
    return _mac_name["name"]


def is_own_name(host: Optional[str], *, look_up: bool = True) -> bool:
    """Whether a Host header is a name this server goes by: localhost, an address, this computer's name (alone, or with
    what a home network puts after it), the .local name it announces and its certificate has, its Tailscale name, and what
    SYNTROPY_NETWORK_ADDRESS and SYNTROPY_ALLOWED_HOSTS say. Stricter than is_local_name, which takes any name a home
    network could have: another device there can answer for one of those, and point it at this computer. It can take a
    command to find a name out, which doesn't belong on the event loop: ``look_up=False`` goes without."""
    host = _name_in(host)
    if _address(host) is not None or host == "localhost" or host in _listed("SYNTROPY_ALLOWED_HOSTS"):
        return is_local_name(host)
    if not host:
        return False
    own = socket.gethostname().lower().rstrip(".")
    if host in {f"{LOCAL_NAME}.local", (advertiser.name or "").lower(), own} | _listed("SYNTROPY_NETWORK_ADDRESS"):
        return True
    name, _, rest = host.partition(".")
    at_home = name != "localhost" and (not rest or rest in HOME_SUFFIXES)
    if at_home and name == own.partition(".")[0]:
        return True
    if not look_up:
        return False
    if at_home and name == _bonjour_name():
        return True
    if rest and not host.endswith(".ts.net"):
        return False
    tailscale = (tailscale_name() or "").lower()
    return bool(tailscale) and host in (tailscale, tailscale.partition(".")[0])


def asked_by_its_own_name(request: Any, *, look_up: bool = True) -> bool:
    """Whether a request asked for this server by a name of its own (is_own_name), so not from a web page that pointed a
    name of its own here (DNS rebinding). Any home-network name will do through the network door, which only paired devices
    get past, and through a reverse proxy on another address this server was told about (FORWARDED_ALLOW_IPS): whoever runs
    it picked its name. One on this computer isn't enough, whatever the setting says: a page open here connects from the same
    address and can add the same headers."""
    host = request.headers.get("host")
    proxied = from_a_declared_proxy(request) and through_a_proxy(request) and not arrived_on_this_computer(request)
    if request.scope.get("syntropy.door") or proxied:      # (the door's mark: app.services.door)
        return is_local_name(host or "")
    return is_own_name(host, look_up=look_up)


def url_on_this_computer(request: Any) -> Optional[str]:
    """Where to open this server on the computer it runs on. In Docker its port can be published as any other, and only a
    request that came straight to that one says which: None when it didn't (through a proxy, or the network door)."""
    if not in_docker():
        return f"http://localhost:{listen_port() or (request.scope.get('server') or ('', 0))[1] or 8000}"
    port = (request.headers.get("host") or "").rpartition(":")[2]
    straight = port.isdigit() and not through_a_proxy(request) and not request.scope.get("syntropy.door")
    return f"http://localhost:{port}" if straight else None


# ---------------------------------------------------------------------------
# Bonjour: syntropyhealth.local
# ---------------------------------------------------------------------------

def _resolves_elsewhere(host: str, mine: set[str]) -> bool:
    """Whether another machine already answers to ``host`` (checked through the system's own resolver)."""
    result: list[set[str]] = []

    def look() -> None:
        try:
            result.append({i[4][0] for i in socket.getaddrinfo(host, None, socket.AF_INET)})
        except OSError:
            result.append(set())

    t = threading.Thread(target=look, daemon=True)
    t.start()
    t.join(3)
    return bool(result and result[0] and not result[0] <= mine)


# Anyone on the network hears this before signing in, so it says only what finding the server needs: not whose computer
# it is, or which version it runs. Those who look for it manage without (Servers before 1.1 didn't say either).
ANNOUNCED = {"path": "/", "service": "syntropy-health"}


class Advertiser:
    """Announces ``syntropyhealth.local`` (or a variation if that name is taken) and an ``_https._tcp`` service on the
    network door's port, and follows this computer to a new address when the network changes."""

    def __init__(self) -> None:
        self.zc = None
        self.info = None
        self.name: Optional[str] = None
        self.address: Optional[str] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def start(self, port: int) -> None:
        if self._thread or config.env("SYNTROPY_MDNS").lower() in ("0", "false", "off"):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(port,), daemon=True, name="mdns")
        self._thread.start()

    def _run(self, port: int) -> None:
        try:
            from zeroconf import IPVersion, Zeroconf
        except ImportError:
            log.info("zeroconf isn't installed; %s.local won't be announced", LOCAL_NAME)
            return
        failed: Optional[str] = None
        while not self._stop.is_set():
            addr = primary_address()
            if addr != self.address:
                with self._lock:
                    self._unregister()
                    if addr:
                        try:
                            if self.zc is None:
                                self.zc = Zeroconf(ip_version=IPVersion.V4Only)
                            self._register(addr, port)
                        except Exception:  # noqa: BLE001 - never take the server down over a name. The network may not be up yet
                            if addr != failed:
                                log.exception("Couldn't announce %s.local. Trying again every half minute", LOCAL_NAME)
                            failed = addr
                    self.address = addr if self.name or not addr else None
            self._stop.wait(30)

    def _register(self, addr: str, port: int) -> None:
        from zeroconf import ServiceInfo

        name = f"{LOCAL_NAME}.local"
        if _resolves_elsewhere(name, {addr, "127.0.0.1"}):
            # Told apart by something that stays the same here, without saying what this computer is called.
            suffix = hashlib.sha256(socket.gethostname().encode()).hexdigest()[:6]
            name = f"{LOCAL_NAME}-{suffix}.local"
        self.info = ServiceInfo(
            SERVICE_TYPE, f"Syntropy Health.{SERVICE_TYPE}", port=port, server=f"{name}.",
            addresses=[socket.inet_aton(addr)],
            properties=ANNOUNCED)
        self.zc.register_service(self.info, allow_name_change=True)
        self.name = name
        log.info("Announced https://%s:%s (%s)", name, port, addr)

    def _unregister(self) -> None:
        if self.zc and self.info:
            try:
                self.zc.unregister_service(self.info)
            except Exception:  # noqa: BLE001
                pass
        self.info, self.name = None, None

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(5)
        with self._lock:
            self._unregister()
            if self.zc:
                self.zc.close()
            self.zc, self.address, self._thread = None, None, None


advertiser = Advertiser()


def discover(seconds: float = 2.5) -> list[dict[str, Any]]:
    """Syntropy Health servers announcing their network door on the home network (for a desktop app joining one instead
    of running its own): [{name, url, address, version}]. Empty when zeroconf isn't installed or nothing answers. What
    answers is only a place to pair with: which server it is, pairing proves."""
    try:
        from zeroconf import IPVersion, ServiceBrowser, ServiceListener, Zeroconf
    except ImportError:
        return []
    found: dict[str, dict[str, Any]] = {}
    own = {*home_addresses(), "127.0.0.1"}
    own_port = door_port()

    class Listener(ServiceListener):
        def add_service(self, zc: Any, type_: str, name: str) -> None:
            info = zc.get_service_info(type_, name, timeout=1500)
            if not info:
                return
            props = {k.decode(errors="ignore"): (v or b"").decode(errors="ignore") for k, v in info.properties.items()}
            if props.get("service") != "syntropy-health":
                return
            addresses = info.parsed_addresses(IPVersion.V4Only)
            if own_port and info.port == own_port and set(addresses) & own:
                return      # this computer's own server
            host = (info.server or "").rstrip(".")
            address = f"https://{addresses[0]}:{info.port}" if addresses else None
            # Servers before 1.1 don't announce their computer's name.
            fallback = f"Syntropy Health at {addresses[0]}" if addresses else host or name.split(".")[0]
            found[name] = {"name": props.get("computer") or fallback,
                           "url": f"https://{host}:{info.port}" if host else address, "address": address,
                           "version": props.get("version")}

        update_service = add_service

        def remove_service(self, zc: Any, type_: str, name: str) -> None:
            pass

    # On Windows, listening on mDNS's own port brings up the firewall's question, on the very first page, before anything
    # needs an answer. Cancel there blocks the app for good, and with it every phone. Asked from a port of its own, servers
    # answer straight back.
    zc = Zeroconf(ip_version=IPVersion.V4Only, unicast=sys.platform == "win32")
    try:
        ServiceBrowser(zc, SERVICE_TYPE, Listener())
        time.sleep(seconds)
    finally:
        zc.close()
    return sorted(found.values(), key=lambda s: s["name"].lower())


def start_announcing() -> None:
    """When the network door opens: announce it (not in Docker, whose network is private)."""
    port = door_port()
    if port and not in_docker():
        advertiser.start(port)


def stop_announcing() -> None:
    advertiser.stop()
