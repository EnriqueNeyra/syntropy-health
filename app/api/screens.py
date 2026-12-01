"""Computers and browsers paired with this server (app.store.screens): pairing one, a desktop app's window entering, the
list in Settings → Security, and whether browsers on other devices may pair at all."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from app.api.deps import phone_origin, request_origin
from app.core import auth, context, settings, tls
from app.services import network
from app.store import screens

router = APIRouter()
whole_account = Depends(auth.require_whole_account)

_failures: dict[str, list[float]] = {}
_all_failures: list[float] = []
WINDOW, MAX_FAILURES, MAX_FAILURES_ALL = 900, 10, 200


def _check_tries(request: Request) -> tuple[str, list[float], float]:
    ip = network.client_address(request) or "forwarded"
    now = time.time()
    recent = [t for t in _failures.get(ip, []) if now - t < WINDOW]
    _all_failures[:] = [t for t in _all_failures if now - t < WINDOW]
    if len(recent) >= MAX_FAILURES or len(_all_failures) >= MAX_FAILURES_ALL:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    return ip, recent, now


def _note_failure(ip: str, recent: list[float], now: float) -> None:
    if len(_failures) > 10000:
        _failures.clear()
    _failures[ip] = recent + [now]
    _all_failures.append(now)


def browsers_allowed() -> bool:
    return bool(settings.get(screens.BROWSERS_SETTING))


def _browser_may_pair() -> bool:
    return browsers_allowed() or auth.setup_pending()


@router.post("/api/screens/pairing-code", dependencies=[whole_account])
def pairing_code(request: Request) -> dict:
    """A code for another computer (the Mac or Windows app, or a browser if those are allowed) to pair with."""
    principal = context.principal()
    made = screens.create_code(principal.account_id if principal else None)
    return {**made, "server_url": phone_origin(request), "key": tls.pin(), "browsers": browsers_allowed(),
            "on_network": network.on_network()}


class ScreenPair(BaseModel):
    code: str = Field(..., max_length=24)
    name: str = Field("Computer", max_length=80)


@router.post("/api/screens/pair")
def pair(req: ScreenPair, request: Request) -> dict:
    """The Mac or Windows app pairing, once it has proven the server (POST /api/devices/pair/hello) or was given its key."""
    ip, recent, now = _check_tries(request)
    paired = screens.claim(req.code, req.name, "app")
    if not paired:
        _note_failure(ip, recent, now)
        raise HTTPException(400, "That code is invalid or has expired. Make a new one in Settings → Security on the server.")
    return {**paired, "server_url": request_origin(request), "server_id": settings.server_id(), "key": tls.pin()}


def _screen_from_bearer(request: Request) -> dict:
    authz = request.headers.get("authorization", "")
    screen = screens.authenticate(authz[7:].strip() if authz.lower().startswith("bearer ") else None)
    if not screen:
        raise HTTPException(401, "This computer isn't paired with this server any more. Pair it again.")
    return screen


@router.post("/api/screens/ticket")
def ticket(request: Request) -> dict:
    """A desktop app swaps its token for a one-time ticket that lets its window in (GET /api/screens/enter)."""
    if request.headers.get(auth.CSRF_HEADER, "").lower() != auth.CSRF_VALUE:
        raise HTTPException(403, "Missing X-Requested-With: syntropy header.")
    return {"ticket": screens.ticket(_screen_from_bearer(request)["id"])}


@router.delete("/api/screens/self")
def forget_self(request: Request) -> dict:
    """A desktop app leaving this server ("Use a Different Server…") takes itself off the list: its token and its
    window's cookies stop working here."""
    if request.headers.get(auth.CSRF_HEADER, "").lower() != auth.CSRF_VALUE:
        raise HTTPException(403, "Missing X-Requested-With: syntropy header.")
    screens.revoke(_screen_from_bearer(request)["id"])
    return {"ok": True}


def _set_screen_cookie(response, token: str, request: Request) -> None:
    response.set_cookie(screens.COOKIE, token, max_age=screens.COOKIE_MAX_AGE, httponly=True, samesite="lax",
                        secure=True, path="/")


@router.get("/api/screens/enter", include_in_schema=False)
def enter(request: Request, ticket: str = "") -> RedirectResponse:
    screen_id = screens.redeem(ticket)
    cookie = screens.token_for_cookie(screen_id) if screen_id else None
    response = RedirectResponse("/", status_code=303)
    if cookie:
        _set_screen_cookie(response, cookie, request)
    return response


@router.post("/pair", include_in_schema=False)
def pair_browser(request: Request, code: str = Form("", max_length=24)) -> HTMLResponse:
    """The network door's page for a browser (app.services.door.browser_page) posts its code here."""
    from app.services import door
    setup = auth.setup_pending()
    if not _browser_may_pair():
        return HTMLResponse(door.browser_page(allowed=False), status_code=403, headers=door.PAGE_HEADERS)
    try:
        ip, recent, now = _check_tries(request)
    except HTTPException as exc:
        return HTMLResponse(door.browser_page(error=exc.detail, setup=setup), status_code=429, headers=door.PAGE_HEADERS)
    agent = request.headers.get("user-agent", "")
    name = next((n for key, n in (("iPhone", "iPhone browser"), ("iPad", "iPad browser"), ("Android", "Android browser"),
                                  ("Windows", "Windows browser"), ("Macintosh", "Mac browser"), ("Linux", "Linux browser"))
                 if key in agent), "Browser")
    paired = screens.claim(code, name, "browser")
    if not paired:
        _note_failure(ip, recent, now)
        return HTMLResponse(door.browser_page(error="That code is invalid or has expired." if setup else
                                              "That code is invalid or has expired. Make a new one on the server.", setup=setup),
                            status_code=400, headers=door.PAGE_HEADERS)
    response = HTMLResponse("", status_code=303, headers={"Location": "/", "Cache-Control": "no-store"})
    _set_screen_cookie(response, paired["screen_token"], request)
    return response


@router.get("/api/screens", dependencies=[whole_account])
def list_screens() -> dict:
    principal = context.principal()
    mine = None if (principal and principal.owner) else (principal.account_id if principal else None)
    return {"screens": screens.list_screens(mine), "browsers": browsers_allowed()}


@router.delete("/api/screens/{screen_id}", dependencies=[whole_account])
def revoke(screen_id: str) -> dict:
    principal = context.principal()
    screen = screens.get(screen_id)
    if not screen or not (principal and (principal.owner or screen["account_id"] == principal.account_id)):
        raise HTTPException(404, "Not found")
    screens.revoke(screen_id)
    return {"ok": True}


class BrowsersRequest(BaseModel):
    enabled: bool


@router.put("/api/screens/browsers", dependencies=[Depends(auth.require_owner)])
def set_browsers(req: BrowsersRequest) -> dict:
    """Whether a browser on another device may pair (with a code, after accepting a certificate it can't check)."""
    settings.set(screens.BROWSERS_SETTING, True if req.enabled else None)
    return {"ok": True, "browsers": browsers_allowed()}

