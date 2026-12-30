"""Setup, authentication and instance status."""

from __future__ import annotations

import ipaddress
import json
import shutil
import sys
import time
from datetime import date
from pathlib import Path
from typing import Annotated, Optional, Union
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app import directory
from app.api.deps import request_origin
from app.core import auth, config, context, data_fixes, maintenance, security, settings, tls
from app.core.db import audit, db, read, rows_to_dicts
from app.services import ai_agents, backup_schedule, backups, network, scheduler, updates
from app.store import accounts, agents, devices, profiles

router = APIRouter(tags=["system"])


@router.api_route("/health", methods=["GET", "HEAD"], include_in_schema=False)
def health(request: Request, response: Response) -> dict:
    """Whether this server can do its job: Docker's health check, the installers and scripts read it. 503 when the
    database can't be read or written; a long write in progress isn't a failure. Anyone can ask, so what's wrong in
    detail, which can name files on this computer, is only said on this computer."""
    state = maintenance.health()
    maintenance.report(state["detail"])
    out = {"status": "error" if state["detail"] else "ok", "service": "syntropy-health", "version": config.APP_VERSION,
           "journal_mode": state["journal_mode"], "database": state["database"], "schema_version": state["schema_version"]}
    if state["detail"]:
        response.status_code = 503
        out["detail"] = state["detail"] if network.from_this_computer(request) else maintenance.FROM_ELSEWHERE
    # For `syntropy-health info`: where paired devices connect, if anywhere. Only to this computer asking by its own name:
    # a page elsewhere that has a name pointed here mustn't be able to read the setup code out of a browser.
    if network.from_this_computer(request) and network.named_this_computer(request.headers.get("host")):
        out["network_port"] = network.door_port()
        if auth.setup_pending():                  # and what sets it up from another computer (it's in the log too)
            out["setup_code"] = security.format_code(auth.setup_code())
    return out


@router.get("/api/health", dependencies=[Depends(auth.require_owner)])
def health_details() -> dict:
    """For the server's owner: the state of the database and what runs in the background."""
    now = time.time()
    with read() as conn:
        syncs = {r["kind"]: r["at"] for r in conn.execute("SELECT kind, MAX(last_sync_at) AS at FROM connections "
                                                          "WHERE status != 'disconnected' GROUP BY kind")}
    tick = scheduler.last_tick_at
    return {
        "status": "error" if maintenance.health()["detail"] else "ok",
        "version": config.APP_VERSION,
        "database": maintenance.details(),
        "disk": {"free_bytes": shutil.disk_usage(config.data_dir()).free},
        "scheduler": {"enabled": config.scheduler_enabled(), "last_tick_at": tick, "age_seconds": round(now - tick) if tick else None},
        "last_sync": {kind: {"at": at, "age_seconds": round(now - at) if at else None} for kind, at in syncs.items()},
        "data_fixes": data_fixes.status(),
        "problems": _problems(),
    }


def _problems() -> list[dict[str, str]]:
    return (maintenance.problems() + backups.problems() + updates.problems() + backup_schedule.problems() + directory.problems()
            + network.problems())


@router.get("/api/status")
def status(request: Request) -> dict:
    setup = auth.is_setup_complete()
    required = auth.auth_required()
    principal = auth.current_user(request) if setup else None
    authenticated = principal is not None
    missing = auth.password_missing()
    out = {"version": config.APP_VERSION, "setup_complete": setup, "auth_required": required,
           "authenticated": authenticated, "password_optional": auth.password_optional(),
           "password_missing": missing}
    if setup and not authenticated and _nearby(request) and network.asked_by_its_own_name(request):
        # Who can sign in, to choose from on this computer and the home network (from farther away, type the name). Only
        # to a name of this server's: a web page could otherwise point its own address here and read who lives here.
        out["accounts"] = [{"id": a["id"], "name": a["name"], "color": a["color"]}
                           for a in accounts.list_accounts() if a["has_password"]]
    if (not setup or missing) and not _nearby(request):
        out["setup_code_needed"] = True
    if missing:
        # Everyone counts as signed in until a password exists, so what they're told stops at what it takes to choose one.
        out["terms_accepted"] = terms_accepted(accounts.get(principal.account_id) if principal else None)
    elif authenticated:
        from app.api.profiles import visible_profiles

        token = context.PRINCIPAL.set(principal)
        try:
            out["profiles"] = visible_profiles()
        finally:
            context.PRINCIPAL.reset(token)
        account = accounts.get(principal.account_id)
        out["account"] = _account_summary(account, principal)
        out["preferences"] = preferences(account)
        # The first-run steps are the account's: a phone paired for someone else couldn't finish them.
        out["onboarding"] = bool(account and account["onboarding"]) and not principal.limited
        out["terms_accepted"] = terms_accepted(account)
        out["adult_age"] = settings.get("people.adult_age")
        out["developer_mode"] = settings.developer_mode()
        if account and account["prefs"].get("join_review"):
            out["join_review"] = account["prefs"]["join_review"]
        if principal.owner and updates.checks_on():
            update = updates.status()
            if update["available"]:
                out["update"] = {"version": update["latest"]["version"], "installs": update["method"]["installs"]}
        if principal.owner:
            out["problems"] = _problems()
            if backup_schedule.never_made():
                out["never_backed_up"] = True
    return out


def _account_summary(account: Optional[dict], principal: auth.Principal) -> Optional[dict]:
    if not account:
        return None
    everyone = accounts.list_accounts()
    return {"id": account["id"], "name": account["name"], "profile_id": account["profile_id"], "owner": principal.owner,
            "has_password": account["has_password"], "members": len(everyone), "limited": principal.limited,
            "owner_name": next((a["name"] for a in everyone if a["role"] == "owner"), None),
            # A phone's screens: what can't be undone asks for the password (auth.confirm_from_phone).
            "confirms_with_password": bool(principal.device_id and account["has_password"])}


# What the person acknowledges at setup (and once more when this changes): their records are on their own computer and
# theirs to secure and back up; AI providers they choose see what they ask about; it isn't medical advice. It's notice,
# not a condition of the AGPL (sections 2 and 9): the terms on health.syntropylabs.io/terms bind that site and the relay,
# and NOTICE carries the program's own section 7 terms. Bump the version when that summary changes in substance.
TERMS_VERSION = 1


def terms_accepted(account: Optional[dict]) -> bool:
    """Each person acknowledges it for themselves (with no account, only while developing, it isn't asked)."""
    return account is None or account.get("terms_version") == TERMS_VERSION


def _accept_terms(account_id: Optional[str]) -> None:
    if not account_id:
        return
    accounts.set_flags(account_id, terms_version=TERMS_VERSION)
    with db() as conn:
        audit(conn, f"user:{account_id}", "terms.accepted", {"version": TERMS_VERSION})


@router.post("/api/terms/accept")
def accept_terms(principal: auth.Principal = Depends(auth.require_user_to_set_password)) -> dict:
    auth.refuse_if_limited(principal)       # the account's own to accept, not a phone paired for someone else
    _accept_terms(principal.account_id)
    return {"ok": True}


def _visitor(request: Request) -> Optional[Union[ipaddress.IPv4Address, ipaddress.IPv6Address]]:
    """Who's asking, when that can be known."""
    host = network.client_address(request)      # None behind FORWARDED_ALLOW_IPS="*": anyone could have written it
    # A proxy puts who it heard from last; anything before that is only what the visitor sent. One this server was told to
    # trust (FORWARDED_ALLOW_IPS) has already put that same address in ``client``. Any other address there is a proxy's own,
    # and says nothing about who's behind it; nor does the address of a proxy that doesn't say whom it's passing on for.
    forwarded = network.forwarded_for(request)
    if not host or (forwarded and forwarded != host) or (network.through_a_proxy(request) and not forwarded):
        return None
    try:
        return ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return None


def _nearby(request: Request) -> bool:
    """A request from this computer, the home network or Tailscale (not the internet)."""
    return network.is_near(_visitor(request))


def _on_this_computer(request: Request) -> bool:
    """The server's own computer, asked for by name: a web page can point its own address here too. Not through a proxy,
    even one on this computer: the request is from whoever it heard from."""
    return network.from_this_computer(request) and network.asked_by_its_own_name(request)


def _may_claim(request: Request, code: Optional[str]) -> None:
    """Until a password exists, choosing it claims the server, and everyone in it: only from nearby, or with the one-time
    code this server printed to its log when it started (for setting up a server somewhere else, or behind a proxy)."""
    if _nearby(request):
        return
    auth.count_attempt(request, "setup-code")
    if not auth.setup_code_matches(code):
        raise HTTPException(403, "Finish setting up from this computer or your home network, or enter the setup code "
                                 "from the server's log.")
    auth.forget_failure(request, "setup-code")


# The accent color, chosen once for the web app, the desktop apps and the iPhone app. "heart" matches the logo.
ACCENTS = ("heart", "orange", "green", "teal", "blue", "indigo", "purple", "graphite")


def preferences(account: Optional[dict]) -> dict:
    """Each person's own display choices, followed on every device they use."""
    prefs = (account or {}).get("prefs") or {}
    return {"units": prefs.get("units"), "accent": prefs.get("accent") or "heart", "sidebar": prefs.get("sidebar")}


def _principal_account(principal: auth.Principal) -> Optional[dict]:
    return accounts.get(principal.account_id) if principal.account_id else None


@router.get("/api/preferences")
def get_preferences(principal: auth.Principal = Depends(auth.require_device_or_user)) -> dict:
    """Display choices every device follows. The paired iPhone app reads them with its device token (the choices of
    whoever paired it)."""
    return {**preferences(_principal_account(principal)), "accents": list(ACCENTS)}


SectionName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")]


class Sidebar(BaseModel):
    """How someone arranged the sections. Which sections there are is the web app's to know (NAV in app.js), and changes
    with its version: what's kept here is only what they chose, and sidebar.js fits it to the sections of the day."""
    groups: dict[SectionName, Annotated[list[SectionName], Field(max_length=64)]] = Field(default_factory=dict, max_length=16)
    hidden: list[SectionName] = Field(default_factory=list, max_length=64)


class PreferencesRequest(BaseModel):
    accent: Optional[str] = None
    units: Optional[str] = None     # "metric", "us", or "" to follow the device's region
    sidebar: Optional[Sidebar] = None     # {} goes back to the usual one


def _own_preferences(principal: auth.Principal) -> None:
    """Display choices are the account's own. A phone paired for someone else (a child's phone a parent paired) reads
    them, to show its person's data in the same units, but doesn't change them: not with its token, nor its screens."""
    if not principal.account_id:
        raise HTTPException(400, "Sign in to change your preferences.")
    auth.refuse_if_limited(principal)
    if principal.kind == "device":
        account = accounts.get(principal.account_id)
        if not account or account["profile_id"] != principal.profile_id:
            raise HTTPException(403, "This phone sends someone else's data, so it doesn't change the preferences of whoever paired it.")


@router.put("/api/preferences")
def put_preferences(req: PreferencesRequest, principal: auth.Principal = Depends(auth.require_device_or_user)) -> dict:
    _own_preferences(principal)
    if req.accent is not None:
        if req.accent not in ACCENTS:
            raise HTTPException(400, f"Accent must be one of: {', '.join(ACCENTS)}.")
        accounts.set_pref(principal.account_id, "accent", None if req.accent == "heart" else req.accent)
    if req.units is not None:
        if req.units not in ("", "metric", "us"):
            raise HTTPException(400, "Units must be metric or us.")
        accounts.set_pref(principal.account_id, "units", req.units or None)
    if req.sidebar is not None:
        chosen = req.sidebar.model_dump()
        accounts.set_pref(principal.account_id, "sidebar", chosen if any(chosen.values()) else None)
    return {**preferences(_principal_account(principal)), "accents": list(ACCENTS)}


class SetupRequest(BaseModel):
    password: Optional[str] = Field(None, max_length=256)
    passphrase: Optional[str] = Field(None, max_length=256)     # earlier name, still accepted
    profile_name: str = Field("Me", max_length=80)
    birth_date: Optional[str] = Field(None, max_length=40)
    timezone: Optional[str] = Field(None, max_length=80)
    accept_terms: bool = False
    setup_code: Optional[str] = Field(None, max_length=40)


def _date_or_none(value: Optional[str]) -> Optional[str]:
    try:
        return date.fromisoformat(value).isoformat() if value else None
    except ValueError:
        return None


def _known_zone(name: str) -> bool:
    """A time zone this system knows (the browser's name for it), else the setting keeps its default."""
    try:
        ZoneInfo(name)
        return True
    except (ValueError, ZoneInfoNotFoundError):
        return False


@router.post("/api/setup")
def setup(req: SetupRequest, request: Request, response: Response) -> dict:
    if auth.is_setup_complete():
        raise HTTPException(409, "Setup has already been completed.")
    if request.headers.get(auth.CSRF_HEADER, "").lower() != auth.CSRF_VALUE:
        raise HTTPException(403, "Missing X-Requested-With: syntropy header.")
    _may_claim(request, req.setup_code)
    password = req.password or req.passphrase or None
    if not password and not auth.password_optional():
        raise HTTPException(400, "Choose a password to protect your health records.")
    if password:
        auth.validate_password(password)        # before anything is saved
    prof = profiles.default_profile()
    profiles.update_profile(prof["id"], name=(req.profile_name or "").strip() or "Me", birth_date=_date_or_none(req.birth_date))
    if req.timezone and _known_zone(req.timezone):
        settings.set("display.timezone", req.timezone)
    owner = auth.complete_setup(password, prof["id"])
    auth.setup_code_used()
    accounts.set_flags(owner["id"], onboarding=True)     # the rest of first-run: other devices, data, AI
    if req.accept_terms:
        _accept_terms(owner["id"])
    if password:
        accounts.touch_login(owner["id"])
        auth.set_session_cookie(response, auth.create_session(request, owner["id"]), request)
    return {"ok": True}


@router.post("/api/onboarding/done")
def onboarding_done(principal: auth.Principal = Depends(auth.require_user)) -> dict:
    auth.refuse_if_limited(principal)
    if principal.account_id:
        accounts.set_flags(principal.account_id, onboarding=False)
    return {"ok": True}


@router.post("/api/onboarding/restart")
def onboarding_restart(principal: auth.Principal = Depends(auth.require_user)) -> dict:
    """Settings → General: walk through other devices, data and AI again."""
    auth.refuse_if_limited(principal)
    if principal.account_id:
        accounts.set_flags(principal.account_id, onboarding=True)
    return {"ok": True}


@router.get("/api/system/network", dependencies=[Depends(auth.require_user)])
async def network_status(request: Request) -> dict:
    """Where this server can be opened from, and whether it listens beyond this computer."""
    port = network.listen_port() or request.url.port
    info = await run_in_threadpool(network.describe, port)
    return {**info, "password_set": auth.auth_required(), "password_optional": auth.password_optional()}


class NetworkRequest(BaseModel):
    enabled: bool
    without_password: bool = False
    password: Optional[str] = Field(None, max_length=256)       # from a phone's own screens


@router.put("/api/system/network")
def set_network(req: NetworkRequest, request: Request, principal: auth.Principal = Depends(auth.require_owner)) -> dict:
    """The Mac and Windows apps: open the network door, so paired phones and computers can connect (over HTTPS, see
    app.services.door), or shut it. Nothing restarts: this computer's own connection carries on as it was."""
    if not network.managed():
        raise HTTPException(409, "This server's network access is set where it's started (for example "
                                 "`syntropy-health serve --host 127.0.0.1`), not here.")
    auth.confirm_from_phone(request, principal, req.password,
                            "Who can reach your records is for you to change. Enter your password to do it from this phone.")
    password = auth.auth_required()
    if req.enabled and not password and not (req.without_password and auth.password_optional()):
        raise HTTPException(400, "Set a password first, so other people on your network can't open your records.")
    with db() as conn:
        audit(conn, "user", "network.enabled" if req.enabled else "network.disabled", {"password": password})
    if req.enabled != network.on_network():
        try:
            network.set_on_network(req.enabled)
        except OSError as exc:
            raise HTTPException(409, f"Other devices can't connect yet: {exc}.") from exc
    return {"ok": True, "restarting": False, "on_network": network.on_network()}


# ---------------------------------------------------------------------------
# Updates (for the server's owner)
# ---------------------------------------------------------------------------

@router.get("/api/system/updates", dependencies=[Depends(auth.require_owner)])
def update_status() -> dict:
    return updates.status()


@router.post("/api/system/updates/check", dependencies=[Depends(auth.require_owner)])
async def check_for_updates() -> dict:
    if not updates.checks_allowed():
        raise HTTPException(409, "Update checks are turned off where this server is started (SYNTROPY_UPDATE_CHECK).")
    return await run_in_threadpool(updates.check)


class UpdateSettings(BaseModel):
    check: Optional[bool] = None
    auto: Optional[bool] = None


@router.put("/api/system/updates", dependencies=[Depends(auth.require_owner)])
def set_update_settings(req: UpdateSettings) -> dict:
    if req.check is not None:
        settings.set("updates.check", req.check)
    if req.auto is not None:
        if req.auto and not updates.method()["automatic"]:
            raise HTTPException(409, "This installation can't install updates by itself.")
        settings.set("updates.auto", req.auto)
    with db() as conn:
        audit(conn, "user", "updates.settings", req.model_dump(exclude_none=True))
    return updates.status()


class ConfirmRequest(BaseModel):
    password: Optional[str] = Field(None, max_length=256)       # from a phone's own screens


@router.post("/api/system/updates/install")
def install_update(request: Request, req: Optional[ConfirmRequest] = None,
                   principal: auth.Principal = Depends(auth.require_owner)) -> dict:
    """The Mac and Windows apps: download and install the latest release, then open again."""
    auth.confirm_from_phone(request, principal, req.password if req else None,
                            "Installing an update restarts Syntropy Health. Enter your password to do it from this phone.")
    try:
        result = updates.install()
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    with db() as conn:
        audit(conn, "user", "updates.install", {"version": (result["latest"] or {}).get("version")})
    return result


class LoginRequest(BaseModel):
    password: Optional[str] = Field(None, max_length=256)
    passphrase: Optional[str] = Field(None, max_length=256)     # earlier name, still accepted (older iPhone app)
    account: Optional[str] = Field(None, max_length=120)        # who: an account id or the person's name


@router.post("/api/auth/login")
def login(req: LoginRequest, request: Request, response: Response) -> dict:
    if request.headers.get(auth.CSRF_HEADER, "").lower() != auth.CSRF_VALUE:
        raise HTTPException(403, "Missing X-Requested-With: syntropy header.")
    token = auth.login(request, req.password or req.passphrase or "", req.account)
    auth.set_session_cookie(response, token, request)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Invitations: a person someone added chooses their own password and signs in as themselves
# ---------------------------------------------------------------------------

class InviteCode(BaseModel):
    code: str = Field(..., max_length=40)


@router.post("/api/invites/check")
def check_invite(req: InviteCode, request: Request) -> dict:
    """Whom an invitation is for, before choosing a password. Counts toward the guessing limits like a sign-in."""
    if request.headers.get(auth.CSRF_HEADER, "").lower() != auth.CSRF_VALUE:
        raise HTTPException(403, "Missing X-Requested-With: syntropy header.")
    auth.count_attempt(request, "invite", everywhere=False)
    invite = accounts.peek_invite(req.code)
    if not invite:
        raise HTTPException(404, "That invitation code isn't valid. Codes last a week and work once; ask for a new one.")
    auth.give_back(request, "invite")
    return {**invite, "name_taken": accounts.name_taken(invite["name"])}


class JoinRequest(BaseModel):
    code: str = Field(..., max_length=40)
    password: str = Field(..., max_length=256)
    accept_terms: bool = False
    name: Optional[str] = Field(None, max_length=80)        # when someone else here already signs in with theirs
    # From a phone app: pair this phone as the person's own, in the same step. Through the network door a password's
    # session is no way in (app.services.door), so a phone couldn't ask for a pairing code with it afterwards.
    device_name: Optional[str] = Field(None, max_length=80)
    platform: Optional[str] = Field(None, max_length=20)


@router.post("/api/invites/accept")
def accept_invite(req: JoinRequest, request: Request, response: Response) -> dict:
    if request.headers.get(auth.CSRF_HEADER, "").lower() != auth.CSRF_VALUE:
        raise HTTPException(403, "Missing X-Requested-With: syntropy header.")
    if not auth.is_setup_complete():
        raise HTTPException(428, "Setup required.")
    auth.validate_password(req.password)
    if not req.accept_terms:
        raise HTTPException(400, "Agree to the terms to continue.")
    auth.count_attempt(request, "invite", everywhere=False)
    name = (req.name or "").strip() or None
    if name and accounts.name_taken(name):
        auth.give_back(request, "invite")
        raise HTTPException(409, f"Someone here already signs in as {name}. Choose a different name.")
    account = accounts.accept_invite(req.code, req.password, name)
    if not account:
        raise HTTPException(404, "That invitation code isn't valid. Codes last a week and work once; ask for a new one.")
    auth.give_back(request, "invite")
    _accept_terms(account["id"])
    accounts.touch_login(account["id"])
    if not req.device_name:     # a phone pairs below instead: a password's session would only linger unused
        auth.set_session_cookie(response, auth.create_session(request, account["id"]), request)
    joined: dict = {"ok": True, "account": {"id": account["id"], "name": account["name"]}}
    if req.device_name:
        code = devices.create_pairing_code(account["profile_id"], account["id"])
        paired = devices.claim(code["code"], req.device_name, req.platform)
        if paired:
            joined["device"] = {**paired, "server_url": request_origin(request), "server_id": settings.server_id(),
                                "key": tls.pin()}
    return joined


@router.get("/api/auth/recovery")
def recovery(request: Request) -> dict:
    """How a forgotten password gets reset: on the computer this runs on, by someone who could read the file anyway. NAME
    is for the page to fill in. The exact path to the program is only for that computer: it can name who owns it, and it's
    the only place the command can run. ``run_there``: the page there shows the path this one left out."""
    here = _on_this_computer(request)
    return {"command": _reset_command(here), "run_there": updates.method()["kind"] == "app" and not here}


def _reset_command(here: bool) -> str:
    kind = updates.method()["kind"]
    args = 'accounts reset-password "NAME"'
    if kind == "docker":     # the entry point runs it as whoever owns the data, as it does the server
        return f"docker exec -it syntropy-health docker-entrypoint.sh python -m app.cli {args}"
    if kind == "source":
        return f"python -m app.cli {args}"
    if kind == "linux":
        return f"sudo syntropy-health {args}"
    if kind == "app" and here and getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        console = exe.with_name("syntropy-health.exe")      # Windows: the console build next to the app
        return f'"{console if console.exists() else exe}" {args}'
    return f"syntropy-health {args}"


@router.post("/api/auth/logout")
def logout(request: Request, response: Response) -> dict:
    auth.logout(request)
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return {"ok": True}


class PasswordRequest(BaseModel):
    current: Optional[str] = Field(None, max_length=256)
    new: Optional[str] = Field(None, max_length=256)
    accept_terms: bool = False          # choosing the password an older setup didn't have
    setup_code: Optional[str] = Field(None, max_length=40)


@router.post("/api/auth/password")
@router.post("/api/auth/passphrase", include_in_schema=False)     # earlier address
def change_password(req: PasswordRequest, request: Request, response: Response,
                          principal: auth.Principal = Depends(auth.require_user_to_set_password)) -> dict:
    auth.refuse_if_limited(principal)
    if not principal.account_id:
        raise HTTPException(400, "No account to change the password of.")
    claiming = auth.password_missing()
    if claiming:
        _may_claim(request, req.setup_code)
    auth.change_password(request, principal.account_id, req.current, req.new)
    if claiming:
        auth.setup_code_used()
    if req.accept_terms:
        _accept_terms(principal.account_id)
    if req.new:
        auth.set_session_cookie(response, auth.create_session(request, principal.account_id), request)
    return {"ok": True, "auth_required": auth.auth_required()}


@router.get("/api/auth/sessions")
def list_sessions(request: Request, principal: auth.Principal = Depends(auth.require_user)) -> dict:
    """Where this account is signed in (its browsers and the screens of phones it paired)."""
    if principal.limited:
        return {"sessions": []}
    with read() as conn:
        rows = conn.execute("SELECT s.token_hash, s.created_at, s.last_seen_at, s.expires_at, s.user_agent, s.ip, s.device_id, "
                            "d.name AS device_name, d.platform AS device_platform FROM user_sessions s "
                            "LEFT JOIN devices d ON d.id = s.device_id "
                            "WHERE s.account_id IS ? AND s.expires_at > ? ORDER BY s.last_seen_at DESC",
                            (principal.account_id, time.time())).fetchall()
    token = request.cookies.get(auth.SESSION_COOKIE)
    mine = security.hash_token(token) if token else None
    sessions = []
    for session in rows_to_dicts(rows):
        stored = session.pop("token_hash")
        sessions.append({**session, "id": auth.session_handle(stored), "current": stored == mine})
    return {"sessions": sessions}


@router.delete("/api/auth/sessions/{session_id}")
def end_session(session_id: str, principal: auth.Principal = Depends(auth.require_whole_account)) -> dict:
    if not auth.end_session(principal.account_id, session_id):
        raise HTTPException(404, "That sign-in has already ended.")
    return {"ok": True}


@router.post("/api/auth/sessions/end-others")
def end_other_sessions(request: Request, principal: auth.Principal = Depends(auth.require_whole_account)) -> dict:
    return {"ok": True, "ended": auth.end_other_sessions(request, principal.account_id)}


# What reaches everyone's data, whose ever account it is, or changes who holds the keys: each member sees it in their log.
EVERYONE_IS_TOLD = ["export.backup", "auth.password_reset", "account.role"]


@router.get("/api/audit")
def audit_log(limit: int = 100, principal: auth.Principal = Depends(auth.require_user)) -> dict:
    """What happened to the people this account can see, and what it and its AI apps did. Owners also see what happened
    to the server (sign-ins, settings)."""
    visible = list(principal.access)
    marks = ",".join("?" * len(visible)) or "NULL"
    own_apps = agents.log_actors(principal.account_id, principal.owner)
    # What this account asked through Ask, or through an AI app the assistant started for them.
    own_apps |= {f"ask:{principal.account_id}", *(f"agent:{a}:{principal.account_id}" for a in ai_agents.AGENTS)}
    if principal.owner:
        own_apps.update(("mcp", "ask"))     # the connection on the computer holding the data, and asking before accounts
    if principal.limited:
        own_apps = set()        # the words the account that paired this phone searched for are that account's
    apps = ",".join("?" * len(own_apps)) or "NULL"
    where = f"(a.profile_id IN ({marks})"
    params: list = [*visible]
    if not principal.limited:
        where += f" OR a.actor = ? OR a.actor IN ({apps})"
        params += [principal.actor, *own_apps]
    if principal.owner:
        where += " OR a.profile_id IS NULL"
    if not principal.limited:
        where += f" OR a.action IN ({','.join('?' * len(EVERYONE_IS_TOLD))})"
        params += EVERYONE_IS_TOLD
    where += ")"
    if not principal.owner:      # who else has access to someone is that person's to know: see _theirs_alone in app.api.profiles
        where += " AND NOT (a.action IN ('access.granted', 'access.revoked') AND a.profile_id IS NOT ?)"
        params.append(principal.home)
    with read() as conn:
        rows = conn.execute(f"SELECT a.* FROM audit_log a WHERE {where} ORDER BY a.at DESC LIMIT ?",
                            (*params, max(1, min(limit, 500)))).fetchall()
        names = {r["id"]: r["name"] for r in conn.execute("SELECT a.id, p.name FROM accounts a JOIN profiles p ON p.id = a.profile_id")}
        devices = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM devices")}
        screens = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM screens")}
        known = {"source": {r["id"]: r["display_name"] for r in conn.execute("SELECT id, display_name FROM connections")},
                 "person": names,
                 "for": {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM profiles")},
                 "app": {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM agent_tokens")}}
    events = rows_to_dicts(rows)
    for e in events:
        kind, _, ref = (e["actor"] or "").partition(":")
        e["who"] = (names.get(ref) if kind == "user" else devices.get(ref) if kind == "device" else screens.get(ref) if kind == "screen" else
                    (known["app"].get(ref) or ref or "AI app on this computer") if kind == "mcp" else
                    "Ask" if kind == "ask" else
                    ai_agents.AGENTS.get(ref.partition(":")[0], {}).get("label") if kind == "agent" and ":" in ref else None) or e["actor"]
        detail = _ai_lookup_detail(e["detail"], e["actor"] in own_apps) if (e["action"] or "").startswith("mcp.") else e["detail"]
        e["detail"] = _readable_detail(e["action"], detail, known)
        if e["profile_id"] not in principal.access:      # what everyone is told doesn't say which record it was about
            e["profile_id"] = None
    return {"events": events}


def _ai_lookup_detail(detail: Optional[str], own: bool) -> Optional[str]:
    """What an AI app looked up is for the account whose app it is. Anyone else who can see the person learns that it was
    read and whether that worked, not the words searched for."""
    try:
        value = json.loads(detail) if detail else {}
    except ValueError:
        value = {}
    if not isinstance(value, dict):
        value = {}
    outcome = value.get("outcome")
    shown = {k: v for k, v in value.items() if k not in ("outcome", "ms", "chars")} if own else {}
    if outcome:
        shown["outcome"] = "ok" if outcome == "ok" else f"failed: {str(outcome).removeprefix('error:').replace('_', ' ')}"
    return json.dumps(shown) if shown else None


# Ids in an entry's details that have a name to show instead: {key in the details: its key once named}.
_DETAIL_IDS = {"connection": "source", "account": "person", "profile": "for"}
# What's shown for an id whose thing has since been deleted.
_GONE = {"source": "a removed source", "person": "a removed account", "for": "someone removed", "app": "a removed app"}


def _readable_detail(action: str, detail: Optional[str], known: dict[str, dict[str, str]]) -> Optional[str]:
    """An entry's details with names where they hold ids ("source: Sutter Health" rather than "connection: con_8f2…"),
    and an id left out when the entry names what it's about already."""
    try:
        value = json.loads(detail) if detail else None
    except ValueError:
        return detail
    if not isinstance(value, dict):
        return detail
    out = {}
    for key, v in value.items():
        if key in _DETAIL_IDS and isinstance(v, str):
            new = _DETAIL_IDS[key]
            out[new] = known[new].get(v, _GONE[new])
        elif key == "id" and isinstance(v, str):
            if "name" in value:
                continue
            what = "source" if action.startswith("connection.") else "app" if action.startswith("agent.") else None
            out["name" if what else key] = known[what].get(v, _GONE[what]) if what else v
        else:
            out[key] = v
    return json.dumps(out)


