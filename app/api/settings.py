"""Instance settings: EHR platform modes, wearable credentials, relay & sync configuration."""

from __future__ import annotations

from typing import Optional
from zoneinfo import available_timezones

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import directory
from app.connectors import smart
from app.connectors import wearable_common
from app.core import auth, config, context, encryption, settings
from app.core.db import db
from app.store import accounts, biometrics

# Anyone signed in can read these; changing them (they affect everyone on the server) is for owners. Units are each
# person's own.
router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(auth.require_user)])
owner = Depends(auth.require_owner)


def _source_order() -> dict:
    return {"orders": biometrics.source_orders(), "kinds": biometrics.SOURCE_KINDS,
            "groups": {g: {"label": spec["label"], "hint": spec["hint"], "default": spec["default"]}
                       for g, spec in biometrics.PRIORITY_GROUPS.items()}}


def _snapshot() -> dict:
    wearables = {}
    for provider, meta in settings.WEARABLES.items():
        creds = settings.wearable_credentials(provider)
        wearables[provider] = {"label": meta["label"], "client_id": creds["client_id"],
                               "client_secret_set": bool(creds["client_secret"]),
                               "redirect_uri": settings.get(f"wearable.{provider}.redirect_uri") or ""}
        if provider in wearable_common.RELAY_PROVIDERS:
            wearables[provider]["relay_url"] = settings.get(f"wearable.{provider}.relay_url") or ""
    platforms = []
    for key in settings.EHR_PLATFORMS:
        cfg = settings.platform_config(key)
        cfg["sandbox_base"] = directory.PLATFORMS[key]["sandbox_base"]
        cfg["sandbox_hint"] = directory.PLATFORMS[key]["sandbox_hint"]
        platforms.append(cfg)
    return {
        "developer_mode": settings.developer_mode(),
        "platforms": platforms,
        "wearables": wearables,
        "relay": {"redirect_uri": settings.get("relay.redirect_uri"),
                  "default_redirect_uri": config.DEFAULT_RELAY_URL,
                  "release_build": config.official_build()},
        "sync": {"ehr_interval_hours": settings.get("sync.ehr_interval_hours"),
                 "wearable_interval_hours": settings.get("sync.wearable_interval_hours"),
                 "scheduler_enabled": config.scheduler_enabled()},
        "source_order": _source_order(),
        "timezone": settings.timezone_name(),
        "units": _my_units(),
        "adult_age": settings.get("people.adult_age"),
        "auth_required": auth.auth_required(),
        # Usually names the owner's account on this computer: for them only.
        **({"data_dir": str(config.data_dir())} if _is_owner() else {}),
        "version": config.APP_VERSION,
    }


def _is_owner() -> bool:
    principal = context.principal()
    return principal is None or principal.owner


def _my_units() -> Optional[str]:
    principal = context.principal()
    account = accounts.get(principal.account_id) if principal and principal.account_id else None
    return (account or {}).get("prefs", {}).get("units")


@router.get("")
def get_settings() -> dict:
    return _snapshot()


class PlatformPatch(BaseModel):
    mode: Optional[str] = None      # used while developer mode is on
    sandbox_client_id: Optional[str] = Field(None, max_length=200)
    production_client_id: Optional[str] = Field(None, max_length=200)
    password: Optional[str] = Field(None, max_length=1024)


@router.put("/platforms/{platform}", dependencies=[owner])
def update_platform(platform: str, req: PlatformPatch, request: Request) -> dict:
    _from_phone(request, req.password)
    try:
        return settings.set_platform_config(platform, req.mode, req.sandbox_client_id, req.production_client_id)
    except KeyError:
        raise HTTPException(404, "Unknown platform")
    except ValueError as exc:
        raise HTTPException(400, str(exc))


# What a phone's Syntropy tab can't change without the password: where sign-ins and refresh tokens go, and which app a
# health system or wearable sees. Whoever holds the phone holds its screens (see auth.confirm_from_phone).
PHONE_NEEDS_PASSWORD = ("Where sign-ins go is changed with your password from a phone. Change it on a computer, or send "
                        "your password with it.")


def _from_phone(request: Request, password: Optional[str]) -> None:
    auth.confirm_from_phone(request, context.principal(), password, PHONE_NEEDS_PASSWORD)


class DeveloperPatch(BaseModel):
    enabled: bool
    password: Optional[str] = Field(None, max_length=1024)


@router.put("/developer", dependencies=[owner])
def update_developer(req: DeveloperPatch, request: Request) -> dict:
    """Developer mode: each platform uses its own mode (simulator, sandbox) instead of connecting for real."""
    _from_phone(request, req.password)
    settings.set_developer_mode(req.enabled)
    return _snapshot()


class WearablePatch(BaseModel):
    client_id: Optional[str] = Field(None, max_length=200)
    client_secret: Optional[str] = Field(None, max_length=400)
    redirect_uri: Optional[str] = Field(None, max_length=500)
    relay_url: Optional[str] = Field(None, max_length=500)
    password: Optional[str] = Field(None, max_length=1024)


def _check_relay(provider: str, value: Optional[str]) -> None:
    if not value or not value.strip():
        return
    if provider not in wearable_common.RELAY_PROVIDERS:
        raise HTTPException(400, f"{provider.title()} renews directly with the provider, so it can't use a relay.")
    if not wearable_common.own_relay_origin(value):
        raise HTTPException(400, "Your own relay needs an https address, and it can't be one of Syntropy Labs' own.")


def _check_redirect(value: Optional[str]) -> None:
    if value and not value.startswith(("http://", "https://")):
        raise HTTPException(400, "Redirect URIs must be absolute http(s) URLs.")


@router.put("/wearables/{provider}", dependencies=[owner])
def update_wearable(provider: str, req: WearablePatch, request: Request) -> dict:
    _from_phone(request, req.password)
    _check_redirect(req.redirect_uri)
    _check_relay(provider, req.relay_url)
    try:
        settings.set_wearable_credentials(provider, req.client_id, req.client_secret)
    except KeyError:
        raise HTTPException(404, "Unknown wearable")
    if req.redirect_uri is not None:
        settings.set(f"wearable.{provider}.redirect_uri", req.redirect_uri.strip() or None)
    if req.relay_url is not None:
        settings.set(f"wearable.{provider}.relay_url", wearable_common.own_relay_origin(req.relay_url))
    return _snapshot()["wearables"][provider]


class GeneralPatch(BaseModel):
    redirect_uri: Optional[str] = None
    ehr_interval_hours: Optional[float] = Field(None, ge=1, le=24 * 30)
    wearable_interval_hours: Optional[float] = Field(None, ge=0.5, le=24 * 7)
    timezone: Optional[str] = None
    units: Optional[str] = None     # "metric", "us", or "" to follow the browser
    adult_age: Optional[int] = Field(None, ge=14, le=25)
    password: Optional[str] = Field(None, max_length=1024)     # from a phone, with a new redirect_uri


@router.put("/source-order", dependencies=[owner])
def update_source_order(orders: dict[str, list[str]]) -> dict:
    """Which kind of device wins, per group of metrics, when several report the same day. Days whose figures were merged from
    several sources are worked out again in the new order before this returns."""
    try:
        biometrics.set_source_orders(orders)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return _source_order()


@router.get("/encryption")
def encryption_status() -> dict:
    """What's encrypted and how, for Settings → Security. Where the files are is for the owner, as elsewhere here."""
    state = encryption.status()
    principal = context.principal()
    state["password_recovery"]["yours"] = bool(principal and principal.account_id in state["password_recovery"]["accounts"])
    if not _is_owner():
        state.update(key_file=None, plain_copies=[], why_not="Your records aren't encrypted on this server yet. Ask whoever runs it." if not state["encrypted"] else None)
        state["password_recovery"] = {k: v for k, v in state["password_recovery"].items() if k != "accounts"}
    state["can_choose"] = _is_owner() and not state.get("encrypted") and encryption.enabled()
    state["chosen"] = encryption.asked_for()
    return state


class EncryptChoice(BaseModel):
    on: bool = True


@router.put("/encryption/at-next-start", dependencies=[owner])
def encrypt_at_next_start(req: EncryptChoice) -> dict:
    """Encrypts the records already here the next time the server starts."""
    encryption.ask_for_encryption(req.on)
    return {"chosen": encryption.asked_for()}


@router.put("/general")
def update_general(req: GeneralPatch, request: Request) -> dict:
    principal = context.principal()
    auth.refuse_if_limited(principal)        # it's the preferences of the account that paired this phone
    if req.units is not None:
        if req.units not in ("", "metric", "us"):
            raise HTTPException(400, "Units must be metric or us.")
        if principal and principal.account_id:
            accounts.set_pref(principal.account_id, "units", req.units or None)
    server_wide = req.model_dump(exclude_none=True, exclude={"units", "password"})
    if server_wide and principal and not principal.owner:
        raise HTTPException(403, "Only the server's owner can change this.")
    _check_redirect(req.redirect_uri)
    if req.redirect_uri is not None:
        _from_phone(request, req.password)
        settings.set("relay.redirect_uri", req.redirect_uri or None)
    if req.adult_age is not None:
        settings.set("people.adult_age", req.adult_age)
    if req.ehr_interval_hours is not None:
        settings.set("sync.ehr_interval_hours", req.ehr_interval_hours)
    if req.wearable_interval_hours is not None:
        settings.set("sync.wearable_interval_hours", req.wearable_interval_hours)
    if req.timezone is not None:
        if req.timezone and req.timezone not in available_timezones():
            raise HTTPException(400, "Unknown time zone.")
        if (req.timezone or config.timezone_name()) != settings.timezone_name():
            # Days are grouped in the new zone: every rollup is recomputed, which can take a while with years of data. Queued
            # first, so a kill partway is finished at the next start; running it again after a failure is harmless.
            with db() as conn:
                biometrics.queue_all_rebuilds(conn)
        settings.set("display.timezone", req.timezone or None)
        biometrics.run_queued_rebuilds()
    return _snapshot()


def _place_zones() -> set[str]:
    """One time zone for each place people live (tzdata's zone.tab), without the retired names kept for old systems
    (America/Buenos_Aires, Africa/Timbuktu…). Region/City names from this system if that list isn't there."""
    try:
        from importlib import resources
        table = (resources.files("tzdata") / "zoneinfo" / "zone.tab").read_text(encoding="utf-8")
        zones = {line.split("\t")[2] for line in table.splitlines() if line.strip() and not line.startswith("#")}
        return zones & available_timezones()
    except (ImportError, OSError, IndexError):
        return {tz for tz in available_timezones() if "/" in tz and not tz.startswith(("Etc/", "SystemV/"))}


@router.get("/timezones")
def timezones() -> dict:
    # The places, plus UTC (servers and containers often run on it), plus whatever is in use now even if it's an older
    # name, so the list always shows the current setting rather than falling back to its first entry.
    zones = _place_zones()
    current = settings.timezone_name()
    zones.discard("UTC")
    extra = [current] if current not in zones and current != "UTC" and current in available_timezones() else []
    return {"timezones": ["UTC", *extra, *sorted(zones)]}


# Live probes: ask each vendor's authorization server whether it recognizes a client ID.
PROBES = {
    "epic": ("https://fhir.epic.com/interconnect-fhir-oauth/oauth2/authorize",
             "https://fhir.epic.com/interconnect-fhir-oauth/api/FHIR/R4"),
    "cerner": ("https://authorization.cerner.com/tenants/ec2458f2-1e24-41c8-b71b-0e701af7583d/protocols/oauth2/profiles/smart-v1/personas/patient/authorize",
               "https://fhir-myrecord.cerner.com/r4/ec2458f2-1e24-41c8-b71b-0e701af7583d"),
    "athena": ("https://api.preview.platform.athenahealth.com/oauth2/v1/authorize",
               "https://api.preview.platform.athenahealth.com/fhir/r4"),
}


@router.post("/platforms/{platform}/verify", dependencies=[owner])
async def verify_platform(platform: str, mode: str = "sandbox") -> dict:
    """Checks a client ID against the vendor's live authorization server: the sandbox's, or for a production ID, a
    health system's on that platform."""
    if platform not in settings.EHR_PLATFORMS or mode not in ("sandbox", "production"):
        raise HTTPException(404, "Unknown platform")
    cfg = settings.platform_config(platform, mode)
    if not cfg["client_id"]:
        return {"ok": False, "status": "not_configured", "detail": f"No {mode} client ID configured."}
    if mode == "sandbox":
        if platform not in PROBES:
            return {"ok": None, "status": "unverifiable", "detail": "This vendor does not support a pre-flight check."}
        authorize, aud = PROBES[platform]
        where, scope = f"{cfg['label']}'s sandbox", "openid launch/patient patient/Patient.read"
    else:
        # A featured health system, or any on the platform (eClinicalWorks has none featured).
        candidates = [*directory.featured(limit=100, available={platform}), *directory.search(None, platform, 5)["results"]]
        inst = next((i for i in candidates if i.get("fhir_base_url")), None)
        if inst is None:
            return {"ok": None, "status": "unverifiable", "detail": "No health system to check against."}
        try:
            offered = await smart.discover(inst["fhir_base_url"])
        except smart.SmartError:
            return {"ok": False, "status": "network_error", "detail": f"Couldn't reach {inst['name']}'s FHIR server."}
        authorize, aud, where = offered["authorization_endpoint"], inst["fhir_base_url"], inst["name"]
        # What a sign-in there asks for: a vendor can know the client and still turn away one of its permissions.
        scope = smart.fit_scopes(directory.PLATFORMS[platform]["scopes"], offered.get("scopes_supported"))
    params = {"response_type": "code", "client_id": cfg["client_id"], "redirect_uri": settings.get("relay.redirect_uri"),
              "scope": scope, "state": "probe", "aud": aud.rstrip("/"),
              "code_challenge": "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", "code_challenge_method": "S256"}
    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=10.0) as client:
            resp = await client.get(authorize, params=params)
    except httpx.HTTPError:
        return {"ok": False, "status": "network_error", "detail": f"Couldn't reach {where}'s sign-in server."}
    location = resp.headers.get("location", "")
    bad = any(s in (location + resp.text[:2000]).lower() for s in ("unknown-client", "invalid_client", "unauthorized_client", "invalid client"))
    # Epic answers an unknown client with a 200 error page, and a known one with a redirect to the portal's sign-in.
    recognized = resp.status_code in (302, 303) if platform == "epic" else resp.status_code in (200, 302, 303)
    if recognized and not bad and "error=" not in location:
        return {"ok": True, "status": "recognized", "detail": f"{where} accepted this client ID and redirect URI."}
    what = "one of the permissions asked for" if "invalid_scope" in location else "this client ID or redirect URI"
    return {"ok": False, "status": "rejected", "detail": f"HTTP {resp.status_code}: {where} rejected {what}."}
