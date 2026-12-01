"""For the Mac and Windows apps' first launch: set up a server on this computer, or join the household's server that
already runs on another one, by pairing with it (app.services.joining). Only the app's own window (this computer) asks,
and only before this server is set up: once it is, this computer is the server and there's nothing to join.

The pairing happens here, in Python: the page sends the address and the code, and hears whether it worked. The token
the other server gives this computer goes to the desktop app, never to the page."""

from __future__ import annotations

import threading
from typing import Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.core import auth
from app.services import door, joining, network

router = APIRouter(prefix="/api/desktop", tags=["desktop"], include_in_schema=False)
ADDRESS_ADVICE = "Enter an address like 192.168.1.20 or https://192.168.1.20:8443."


LOOPBACK_NAMES = ("localhost", "127.0.0.1", "[::1]")


def _asked_for_here(request: Request) -> bool:
    """Whether the request names this computer's own server exactly: Host is localhost, 127.0.0.1 or [::1] with this
    server's port, and Origin, if it's sent, is the same. A page whose name was pointed at 127.0.0.1 behind the person's
    back (a device on the network answering for evil.local, say) still sends its own name, and is turned away."""
    server = request.scope.get("server") or (None, None)
    port = server[1]
    allowed = {f"{name}:{port}" for name in LOOPBACK_NAMES} if port else set()
    host = request.headers.get("host", "").lower()
    if host not in allowed:
        return False
    origin = request.headers.get("origin")
    return origin is None or origin.lower() == f"http://{host}"


def _only_before_setup_here(request: Request) -> None:
    if (door.came_through(request) or not network.from_this_computer(request) or not _asked_for_here(request)
            or auth.is_setup_complete()):
        raise HTTPException(404, "Not found")
    if request.headers.get(auth.CSRF_HEADER, "").lower() != auth.CSRF_VALUE:
        raise HTTPException(403, "Missing X-Requested-With: syntropy header.")


@router.get("/discover")
async def discover(request: Request) -> dict:
    """Syntropy Health servers on the home network."""
    _only_before_setup_here(request)
    return {"servers": await run_in_threadpool(network.discover)}


class ProbeRequest(BaseModel):
    url: str = Field(..., max_length=300)
    address: Optional[str] = Field(None, max_length=300)     # the same server by IP, if its name doesn't resolve


def _addresses(url: str, address: Optional[str]) -> list[str]:
    tried = list(dict.fromkeys(u for u in (joining.normalize(url), joining.normalize(address or "")) if u))
    if not tried:
        raise HTTPException(400, ADDRESS_ADVICE)
    return tried


@router.post("/probe")
async def probe(req: ProbeRequest, request: Request) -> dict:
    """Is a Syntropy Health server answering at this address? The page can't ask another address itself (its
    Content-Security-Policy keeps it to this server). Nothing is sent but the question."""
    _only_before_setup_here(request)
    tried = _addresses(req.url, req.address)
    try:
        found = await run_in_threadpool(joining.probe, tried)
    except joining.Refused as exc:
        raise HTTPException(exc.status, str(exc)) from None
    return {"ok": True, "url": found["url"], "version": found["version"]}


class JoinRequest(BaseModel):
    url: str = Field(..., max_length=300)
    address: Optional[str] = Field(None, max_length=300)
    code: str = Field(..., max_length=24)
    name: Optional[str] = Field(None, max_length=80)        # the server, as the page found it


@router.post("/join")
async def join(req: JoinRequest, request: Request) -> JSONResponse:
    """Pairs this computer with the household's server, and has the desktop app open that one from now on. Only the
    desktop app (which keeps the pairing) can: anything else running this server answers Not found. The app first asks
    the person, in a dialog of its own that no page can answer, whether to join that server at that address."""
    _only_before_setup_here(request)
    hooks = joining.keeper()
    if hooks is None:
        raise HTTPException(404, "Not found")
    keep, confirm = hooks
    tried = _addresses(req.url, req.address)
    name = (req.name or "").strip() or urlsplit(tried[0]).hostname or tried[0]
    if not await run_in_threadpool(confirm, name, tried[0]):
        raise HTTPException(409, "Joining was cancelled on this computer. Nothing was sent to that server.")
    try:
        paired = await run_in_threadpool(joining.pair, tried, req.code, joining.this_computer_name())
        paired["name"] = (req.name or "").strip() or None
        then = await run_in_threadpool(keep, paired)
    except joining.Refused as exc:
        raise HTTPException(exc.status, str(exc)) from None
    except OSError as exc:
        raise HTTPException(500, f"This computer couldn't keep the pairing: {exc}") from None
    # Once the page has its answer: this server stops, and the window opens the other one.
    return JSONResponse({"ok": True, "url": paired["url"]},
                        background=BackgroundTask(lambda: threading.Thread(target=then, daemon=True, name="joining").start()))
