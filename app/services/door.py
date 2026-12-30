"""
The network door: how phones and other computers reach this server.

There are two ways in. The one this computer uses itself (the desktop app's window, a browser on it, AI apps on it) is
plain HTTP on 127.0.0.1, as it always was. The other, for every other device, is this one: HTTPS only, with the
server's own key (app.core.tls), on a port of its own (8443 unless that's taken), and open only while network access
is on. Through it only devices paired with this server get an answer. Anyone else, on whatever network this computer
has joined, reaches pairing and nothing more: no pages, no sign-in to guess at, nothing about whose records are here.

Paired means one of:
- a phone's device token (X-Syntropy-Device-Token, or Authorization: Bearer), as it sends with every sync;
- the session a paired phone's web view signs in with (POST /api/devices/web-session), while that phone stays paired;
- a paired computer or browser (app.store.screens): its token, or its cookie. Whoever uses it still signs in;
- an AI app's agent token (Settings → AI), on /mcp only.

A browser that isn't paired is shown one page of the door's own (browser_page): a box for a pairing code when the
server's owner allows browsers (Settings → Security), otherwise a note that this server answers paired devices only.

The door only decides who gets through. What a device may see once through is the app's to decide, as before.

The door's listener runs on the app's own event loop, beside whatever server runs the app (``syntropy-health serve``,
the desktop app, ``uvicorn`` in development), and is opened and closed by the app: after start-up has succeeded, when the
desktop app turns network access on or off, and at shutdown.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
import sys
from typing import Any, Awaitable, Callable, Optional

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.requests import cookie_parser
from starlette.responses import HTMLResponse, JSONResponse

from app.core import config, settings
from app.core.ports import nobody_on

log = logging.getLogger("syntropy.door")

ASGIApp = Callable[[dict, Callable[[], Awaitable[dict]], Callable[[dict], Awaitable[None]]], Awaitable[None]]

# What a device that isn't paired yet can reach: finding the server, proving it (a typed code), pairing, a paired
# phone proving the server before it sends its token, and accepting an invitation. Exact method and path.
PAIRING = frozenset({
    ("GET", "/api/wearables/pair"),
    ("POST", "/api/devices/pair/hello"),
    ("POST", "/api/devices/pair"),
    ("POST", "/api/devices/prove"),
    ("POST", "/api/invites/check"),
    ("POST", "/api/invites/accept"),
    ("POST", "/api/screens/pair"),
    ("GET", "/api/screens/enter"),
    ("POST", "/pair"),
})
# Said by a proxy about whom it passes a request on for. Nothing sits in front of the door, so anything sending these
# is only saying it: they're taken out before the app sees the request.
PROXY_HEADERS = frozenset({b"forwarded", b"x-forwarded-for", b"x-forwarded-host", b"x-forwarded-proto",
                           b"x-forwarded-port", b"x-forwarded-prefix", b"x-real-ip"})
REFUSED = "This device isn't paired with this server. Pair it from Syntropy Health → Sources → Phones & watches."
SCOPE_MARK = "syntropy.door"
PAGE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                                           "frame-ancestors 'none'; base-uri 'none'"}

FIRST_PORT, LAST_PORT = 8443, 8499
PORT_SETTING = "network.port"       # the port the door last opened on: what paired devices have saved


def came_through(request: Any) -> bool:
    """Whether a request reached the app through the door (from another device), rather than on this computer."""
    return bool(request.scope.get(SCOPE_MARK))


def _token(headers: Headers) -> Optional[str]:
    token = headers.get("x-syntropy-device-token")
    if token:
        return token.strip()
    authz = headers.get("authorization", "")
    return authz[7:].strip() if authz.lower().startswith("bearer ") else None


def _cookie(headers: Headers, name: str) -> Optional[str]:
    """As the app itself reads them (Starlette's parser): a stricter one would turn a paired browser away over some
    other site's cookie at the same address."""
    raw = headers.get("cookie")
    return cookie_parser(raw).get(name) if raw else None


def paired(headers: Headers, path: str) -> bool:
    """Whether a request comes from a paired device (see the module's docstring). Reads the database: run it off the
    event loop."""
    from app.core import auth
    from app.store import agents, screens

    token = _token(headers)
    if token:
        if token.startswith(agents.TOKEN_PREFIX):
            return path == "/mcp" and agents.authenticate(token) is not None
        if token.startswith(screens.TOKEN_PREFIX):
            return screens.authenticate(token) is not None
        if auth.device_from_token(token):
            return True
    screen = _cookie(headers, screens.COOKIE)
    if screen and screens.authenticate(screen):
        return True
    return auth.device_session(_cookie(headers, auth.SESSION_COOKIE))


def _wants_a_page(scope: dict) -> bool:
    return scope["method"] == "GET" and not scope["path"].startswith(("/api/", "/static/", "/mcp"))


def _setup_pending() -> bool:
    from app.core import auth
    return auth.setup_pending()


def _browsers_allowed() -> bool:
    """Whether an unpaired browser is offered the code box: when the owner allows browsers, and before setup, when the
    setup code is how a server with no screen of its own gets set up."""
    from app.core import auth
    from app.store import screens
    return bool(settings.get(screens.BROWSERS_SETTING)) or auth.setup_pending()


PAGE_CSS = ("body{font:16px/1.5 -apple-system,system-ui,sans-serif;max-width:30rem;margin:0 auto;padding:12vh 16px;"
            "color-scheme:light dark}h1{font-size:1.25rem}input{font:inherit;font-size:1.25rem;letter-spacing:.1em;width:100%;"
            "box-sizing:border-box;padding:.6rem;margin:.5rem 0;text-transform:uppercase}button{font:inherit;padding:.6rem 1.2rem}"
            ".err{color:#c0392b}")


def browser_page(allowed: bool = True, error: Optional[str] = None, setup: bool = False) -> str:
    """The one page an unpaired browser gets from the door. Self-contained: nothing else is served to it."""
    import html as html_module
    if allowed and setup:
        err = f'<p class="err">{html_module.escape(error)}</p>' if error else ""
        body = ("<h1>Set up Syntropy Health</h1><p>Type the one-time setup code from the server's log (or run "
                "<code>syntropy-health info</code> on it). This browser is then paired, and you choose your password.</p>" + err +
                '<form method="post" action="/pair"><input name="code" autocomplete="off" autocapitalize="characters" '
                'spellcheck="false" placeholder="ABCD-EFGH-JKLM-NPQR" maxlength="24" aria-label="Setup code" required autofocus>'
                '<button type="submit">Continue</button></form>')
    elif not allowed:
        body = ("<h1>This server answers devices paired with it</h1><p>Use the Syntropy Health app on your phone or "
                "computer, and pair it from Syntropy Health → Sources → Phones &amp; watches, or Settings → Security.</p>")
    else:
        err = f'<p class="err">{html_module.escape(error)}</p>' if error else ""
        body = ("<h1>Pair this browser</h1><p>On the computer running Syntropy Health, open Settings → Security → "
                "Pair a computer, and type the code it shows.</p>" + err +
                '<form method="post" action="/pair"><input name="code" autocomplete="off" autocapitalize="characters" '
                'spellcheck="false" placeholder="ABCD-EFGH-JKLM" maxlength="24" aria-label="Pairing code" required autofocus>'
                "<button type=\"submit\">Pair</button></form><p><small>Once paired, you sign in with your own password, "
                "as on the computer itself.</small></p>")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">'
            f"<title>Syntropy Health</title><style>{PAGE_CSS}</style></head><body>{body}</body></html>")


def gate(app: ASGIApp) -> ASGIApp:
    """The app as the door serves it: pairing for anyone, everything else for paired devices only."""

    async def door(scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] == "lifespan":         # only in tests: the door's own listener runs none
            await app(scope, receive, send)
            return
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            return
        connection = scope
        scope = {**scope, "headers": [(k, v) for k, v in scope["headers"] if k not in PROXY_HEADERS], SCOPE_MARK: True}
        if (scope["method"], scope["path"]) in PAIRING:
            await app(scope, receive, send)
            return
        if await run_in_threadpool(paired, Headers(scope=scope), scope["path"]):
            connection[KNOWN] = True
            await app(scope, receive, send)
            return
        if _wants_a_page(scope):
            allowed, setup = await run_in_threadpool(lambda: (_browsers_allowed(), _setup_pending()))
            response = HTMLResponse(browser_page(allowed, setup=setup), status_code=200 if allowed else 401, headers=PAGE_HEADERS)
        else:
            response = JSONResponse({"detail": REFUSED}, status_code=401, headers={"Cache-Control": "no-store"})
        await response(scope, receive, send)

    return door


# ---------------------------------------------------------------------------
# The listener
# ---------------------------------------------------------------------------

def _listener_class() -> type:
    import uvicorn

    class Listener(uvicorn.Server):
        @contextlib.contextmanager
        def capture_signals(self):  # type: ignore[override]
            # Signals belong to the server the app runs in. Its shutdown closes the door (Door.stop).
            yield

    return Listener


# Anyone on the network can connect to the door, so a connection that isn't getting anywhere isn't kept: without these, a
# few hundred idle ones (a Mac gives an app 256 open files) stopped the whole server, this computer's own page included.
FIRST_REQUEST_S = 15        # to finish sending a request's headers, from connecting or from the last answer
# From the last answer to a paired device. Reading a page takes longer than 15 seconds, and the next tap would start with a new
# secure connection: two more trips to the server, which away from home is a wait one can feel.
KNOWN_IDLE_S = 90
ANSWERED_IDLE_S = 5         # and to anyone else
KNOWN = "syntropy.paired"
BODY_STALL_S = 30           # between pieces of a request's body
MAX_CONNECTIONS = 256
MAX_PER_ADDRESS = 64        # a household behind one address (Docker Desktop shows every device as one) still fits
OPEN_FILES = 4096


def _raise_file_limit() -> None:
    """Room for the door's connections beside everything else the server has open."""
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        want = OPEN_FILES if hard == resource.RLIM_INFINITY else min(OPEN_FILES, hard)
        if soft < want:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
    except (ImportError, ValueError, OSError):      # Windows has no such limit to raise
        pass


def _protocol_class() -> type:
    from uvicorn.protocols.http.h11_impl import H11Protocol

    counts: dict[str, int] = {}

    class DoorProtocol(H11Protocol):
        """uvicorn's HTTP/1.1 connection, which waits for a request as long as the other end likes."""

        _peer: Optional[str] = None
        _waiting: Optional[asyncio.TimerHandle] = None

        def connection_made(self, transport: Any) -> None:  # type: ignore[override]
            super().connection_made(transport)
            self._peer = self.client[0] if self.client else ""
            counts[self._peer] = counts.get(self._peer, 0) + 1
            if sum(counts.values()) > MAX_CONNECTIONS or counts[self._peer] > MAX_PER_ADDRESS:
                transport.abort()       # not close(): that waits on the other end to say goodbye, holding the place
                return
            self._watch()

        def data_received(self, data: bytes) -> None:
            super().data_received(data)
            self._watch()

        def on_response_complete(self) -> None:
            # uvicorn's own clock for what comes after an answer. Left at its five seconds, it closed every connection by then.
            self.timeout_keep_alive = KNOWN_IDLE_S if (self.scope or {}).get(KNOWN) else ANSWERED_IDLE_S
            super().on_response_complete()
            self._watch()

        def _watch(self) -> None:
            """Sets the clock for what's being waited on: a request's headers, or the rest of its body."""
            if self._waiting is not None:
                self._waiting.cancel()
                self._waiting = None
            if self.transport is None or self.transport.is_closing():
                return
            cycle = self.cycle
            if cycle is None or cycle.response_complete:
                known = cycle is not None and bool((self.scope or {}).get(KNOWN))
                self._waiting = self.loop.call_later(KNOWN_IDLE_S if known else FIRST_REQUEST_S, self._give_up, None)
            elif cycle.more_body:
                self._waiting = self.loop.call_later(BODY_STALL_S, self._give_up, cycle)

        def _give_up(self, cycle: Any) -> None:
            self._waiting = None
            now = self.cycle
            still = (now is None or now.response_complete) if cycle is None else (now is cycle and cycle.more_body
                                                                                 and not cycle.response_complete)
            if still and self.transport is not None and not self.transport.is_closing():
                self.transport.abort()

        def connection_lost(self, exc: Optional[Exception]) -> None:
            if self._waiting is not None:
                self._waiting.cancel()
                self._waiting = None
            if self._peer is not None:
                left = counts.get(self._peer, 1) - 1
                if left > 0:
                    counts[self._peer] = left
                else:
                    counts.pop(self._peer, None)
                self._peer = None
            super().connection_lost(exc)

    return DoorProtocol


def _answering(port: int) -> bool:
    if nobody_on(port):
        return False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.3)
            return probe.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False


def _bind(host: str, port: int) -> Optional[socket.socket]:
    """A listening socket, or None if the port is taken (by something answering on it, or that won't let go)."""
    if _answering(port):
        return None
    s = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform != "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, port))
        s.listen(128)
        s.setblocking(False)
    except OSError:
        s.close()
        return None
    return s


def _ports() -> list[int]:
    """The ports to try, best first. One set where the server is started (SYNTROPY_NETWORK_PORT; Docker publishes it) is
    the only one. Otherwise the one devices were paired with, then 8443 and the ones after it."""
    fixed = config.env("SYNTROPY_NETWORK_PORT")
    if fixed.isdigit():
        return [int(fixed)]
    saved = settings.get(PORT_SETTING)
    ports = [saved] if isinstance(saved, int) and 1 <= saved <= 65535 else []
    return ports + [p for p in range(FIRST_PORT, LAST_PORT + 1) if p not in ports]


class Door:
    def __init__(self) -> None:
        self.app: Optional[ASGIApp] = None
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.server: Any = None
        self.task: Optional[asyncio.Task] = None
        self.host: Optional[str] = None
        self.port: Optional[int] = None
        self._lock: Optional[asyncio.Lock] = None
        self._fresh: Optional[asyncio.Task] = None

    @property
    def is_open(self) -> bool:
        return self.port is not None

    async def start(self, app: ASGIApp) -> None:
        """On start-up, once the data is usable: opens the door if this server is meant to be reached from elsewhere."""
        from app.services import network
        running = asyncio.get_running_loop()
        if self.loop is not None and self.loop is not running and not self.loop.is_closed():
            return      # another server running this app has the door (only in tests, which start one app several times)
        self.app, self.loop, self._lock = app, running, asyncio.Lock()
        self._fresh = running.create_task(self._keep_fresh(), name="network-door-certificate")
        host = network.door_host()
        if host:
            try:
                await self.open(host)
            except OSError as exc:
                log.error("Other devices can't reach this server: %s", exc)

    async def open(self, host: str) -> int:
        assert self._lock is not None and self.app is not None, "start() first"
        async with self._lock:
            if self.port is not None and self.host == host:
                return self.port
            await self._close()
            return await self._open(host)

    async def _open(self, host: str) -> int:
        from app.core import tls
        from app.services import network

        ports = await asyncio.to_thread(_ports)
        sock = await asyncio.to_thread(lambda: next((s for s in (_bind(host, p) for p in ports) if s), None))
        if sock is None:
            taken = f"port {ports[0]} is" if len(ports) == 1 else f"ports {min(ports)} to {max(ports)} are"
            network.set_door_problem(f"The {taken} taken by other programs, so phones and other computers can't reach "
                                     "Syntropy Health. Close what's using them and turn network access off and on again.")
            raise OSError(f"{taken} taken by other programs")
        port = sock.getsockname()[1]
        try:
            context = await asyncio.to_thread(tls.ssl_context)
        except tls.Unreadable as exc:
            sock.close()
            network.set_door_problem(str(exc))
            raise OSError(str(exc)) from exc
        except BaseException:
            sock.close()
            raise
        import uvicorn
        _raise_file_limit()
        cfg = uvicorn.Config(gate(self.app), host=host, port=port, loop="none", http=_protocol_class(), ws="none", lifespan="off",
                             proxy_headers=False, server_header=False, date_header=False, access_log=False,
                             log_config=None, timeout_graceful_shutdown=5,
                             ssl_context_factory=lambda _cfg, _default: context)
        server = _listener_class()(cfg)

        async def serve() -> None:
            try:
                await server.serve(sockets=[sock])
            except SystemExit:      # uvicorn's way of saying it couldn't start: not a reason to end the whole app
                log.error("The listener for other devices stopped as it started")
            finally:
                sock.close()

        self.server, self.task = server, asyncio.get_running_loop().create_task(serve(), name="network-door")
        while not server.started and not self.task.done():
            await asyncio.sleep(0.02)
        if not server.started:
            self.server = self.task = None
            raise OSError("the listener for other devices didn't start")
        self.host, self.port = host, port
        network.set_door_problem(None)
        if port != settings.get(PORT_SETTING) and not config.env("SYNTROPY_NETWORK_PORT"):
            await asyncio.to_thread(settings.set, PORT_SETTING, port)
        await asyncio.to_thread(network.set_door, host, port)      # and announces it, which takes a moment
        log.info("Paired devices can connect on port %s (HTTPS)", port)
        return port

    async def close(self) -> None:
        if self._lock is None:
            return
        async with self._lock:
            await self._close()

    async def _close(self) -> None:
        from app.services import network
        server, task = self.server, self.task
        was_open = self.port is not None
        self.server = self.task = self.host = self.port = None
        if was_open:
            await asyncio.to_thread(network.set_door, None, None)
        if server is not None:
            server.should_exit = True
        if task is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(task, 10)

    async def _keep_fresh(self) -> None:
        """A server left running for months: when its certificate comes due, the door reopens with the new one (same key,
        so nothing changes for a paired device but a moment's reconnecting)."""
        from app.core import tls
        while True:
            await asyncio.sleep(12 * 3600)
            try:
                if self.port is not None and await asyncio.to_thread(tls.renewal_due):
                    host = self.host
                    assert self._lock is not None and host is not None
                    async with self._lock:
                        await self._close()
                        await self._open(host)
            except Exception:  # noqa: BLE001 - tried again in half a day
                log.exception("Couldn't renew the certificate for other devices")

    async def stop(self) -> None:
        if self.loop is not asyncio.get_running_loop():
            return      # it belongs to the server that started it
        fresh, self._fresh = self._fresh, None
        if fresh is not None:
            fresh.cancel()
        await self.close()
        self.app = self.loop = self._lock = None

    def set_open(self, want: bool, host: str = "0.0.0.0", timeout: float = 30) -> None:
        """From another thread (the desktop app's menu): open or close the door on the app's loop, and wait for it."""
        loop = self.loop
        if loop is None:
            raise RuntimeError("The server isn't running.")
        work = self.open(host) if want else self.close()
        asyncio.run_coroutine_threadsafe(work, loop).result(timeout)


door = Door()
