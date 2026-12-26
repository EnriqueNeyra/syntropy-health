"""Profiles (the people whose health data is kept here), who can see them, and invitations to sign in."""

from __future__ import annotations

import time
from datetime import date
from typing import Any, Optional
from urllib.parse import urlencode
from zoneinfo import available_timezones

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from app.api.deps import check_access, deleting_for_good, phone_origin, resolve_profile
from app.core import auth, context, settings, tls
from app.core.db import db
from app.services import network, sample_data
from app.services.qr import pairing_qr
from app.store import accounts, biometrics, connections, profiles, records

router = APIRouter(prefix="/api/profiles", tags=["profiles"], dependencies=[Depends(auth.require_user)])
whole_account = Depends(auth.require_whole_account)


DATE = r"^\d{4}-\d{2}-\d{2}$"


def _real_date(value: Optional[str]) -> Optional[str]:
    """A birth date the age can be worked out from (the pattern alone lets 2026-02-31 through), or none."""
    if value:
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Dates must look like 2026-01-31.") from exc
    return value or None


class ProfileIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    relationship: str = "other"
    birth_date: Optional[str] = Field(None, max_length=10)
    sex: Optional[str] = Field(None, max_length=20)

    check_birth_date = field_validator("birth_date")(_real_date)


class ProfilePatch(BaseModel):
    name: Optional[str] = Field(None, max_length=80)
    relationship: Optional[str] = Field(None, pattern=f"^({'|'.join(profiles.RELATIONSHIPS)})$")
    birth_date: Optional[str] = Field(None, max_length=10)       # null clears it
    sex: Optional[str] = Field(None, max_length=20)              # null clears it
    color: Optional[str] = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    timezone: Optional[str] = Field(None, max_length=64)         # their home time zone; null follows the server's
    is_default: Optional[bool] = None       # earlier versions: whom to open first (now always yourself)

    check_birth_date = field_validator("birth_date")(_real_date)

    @field_validator("name")
    @classmethod
    def _named(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not value.strip():
            raise ValueError("A name is needed.")
        return value.strip() if value is not None else None


class ConfirmRequest(BaseModel):
    password: Optional[str] = Field(None, max_length=256)


def visible_profiles() -> list[dict[str, Any]]:
    """The people the signed-in account can see: itself first, with what it may do and whether each signs in."""
    principal = context.principal()
    signs_in = {a["profile_id"]: a for a in accounts.list_accounts()}
    invites = accounts.pending_invites()
    out = []
    for p in profiles.list_profiles():
        level = principal.level(p["id"]) if principal else "manage"
        if not level:
            continue
        account = signs_in.get(p["id"])
        mine = bool(principal) and p["id"] == principal.home
        out.append({**p, "access": level, "is_self": bool(principal) and account is not None and account["id"] == principal.account_id,
                    "is_default": mine, "signs_in": account is not None, "owner": bool(account and account["role"] == "owner"),
                    "invited_until": invites.get(p["id"]) if level == "manage" and not account else None})
    out.sort(key=lambda p: (not p["is_default"], not p["is_self"]))
    return out


@router.get("")
def list_profiles() -> dict:
    return {"profiles": visible_profiles()}


def _person_at_a_glance(prof: dict[str, Any]) -> dict[str, Any]:
    pid = prof["id"]
    principal = context.principal()
    key = records.seen_key(pid, principal.account_id if principal else None)
    mark = settings.get(key)
    if mark is None:    # counting starts here, or someone never opened would go on looking as if nothing had arrived
        settings.set(key, time.time())
    arrived = records.new_since(pid, float(mark)) if mark is not None else None
    flagged = [l for l in records.flagged_labs(pid) if not l.get("older")]
    now = time.time()
    sources = connections.list_for_profile(pid)
    stale = {"ehr": 7, "wearable": 3}
    return {"id": pid, "name": prof["name"], "access": prof.get("access"),
            "new_records": (sum(g["count"] for g in arrived["groups"]) + sum(i["count"] for i in arrived["imported"]) + arrived["older"]) if arrived else None,
            "new_since": mark,
            "flagged_labs": len(flagged),
            "sources": len(sources),
            "sources_need_signing_in": sum(1 for c in sources if c["status"] == "needs_reauth" and not c.get("access_ended")),
            "sources_failed": sum(1 for c in sources if c["status"] == "error" and not c.get("access_ended")),
            "sources_not_synced_lately": sum(1 for c in sources if c["status"] == "active" and not c.get("access_ended") and c["kind"] in stale
                                             and c.get("last_sync_at") and now - c["last_sync_at"] > stale[c["kind"]] * 86400)}


@router.get("/at-a-glance")
def people_at_a_glance() -> dict:
    """Everyone this account can see, with what's new, what's out of range and how their sources are, without switching to each."""
    return {"people": [_person_at_a_glance(p) for p in visible_profiles()]}


@router.post("", dependencies=[whole_account])
def create_profile(req: ProfileIn) -> dict:
    """Someone to look after (a child, a parent): whoever adds them manages them, and can invite them to sign in."""
    prof = profiles.create_profile(req.name, req.relationship, req.birth_date, req.sex)
    principal = context.principal()
    if principal and principal.account_id:
        accounts.grant(principal.account_id, prof["id"], "manage")
    return prof


@router.post("/sample", dependencies=[Depends(auth.require_owner)])
async def add_sample_person() -> dict:
    """The made-up person to look around with, made if there isn't one yet (app.services.sample_data)."""
    try:
        return await sample_data.add()
    except sample_data.SampleDataProblem as exc:
        raise HTTPException(500, str(exc)) from exc


@router.delete("/sample", dependencies=[Depends(auth.require_owner)])
def remove_sample_person() -> dict:
    """All of the sample data. Nothing real can be in it, so this asks for no password, from a phone or anywhere."""
    sample_data.remove()
    return {"ok": True}


@router.patch("/{profile_id}")
def update_profile(profile_id: str, req: ProfilePatch) -> dict:
    check_access(profile_id, "manage")
    fields = req.model_dump(exclude_unset=True, exclude={"is_default"})
    # A name, relationship or color can only be changed; a birth date or sex can also be cleared (sent as null).
    fields = {k: v for k, v in fields.items() if v is not None or k in ("birth_date", "sex", "timezone")}
    if fields.get("timezone") and fields["timezone"] not in available_timezones():
        raise HTTPException(400, "Unknown time zone.")
    if fields.get("name") and accounts.for_profile(profile_id) and accounts.name_taken(fields["name"], profile_id):
        raise HTTPException(409, f"Someone else here already signs in as {fields['name']}. Choose a different name.")
    moved = "timezone" in fields and fields["timezone"] != (profiles.get_profile(profile_id) or {}).get("timezone")
    if moved:       # queued first, so a kill partway is finished at the next start
        with db() as conn:
            biometrics.queue_rebuild(conn, profile_id)
    prof = profiles.update_profile(profile_id, **fields)
    if not prof:
        raise HTTPException(404, "Profile not found")
    if moved:
        biometrics.run_queued_rebuilds()
    return prof


@router.delete("/{profile_id}", dependencies=[whole_account])
def delete_profile(profile_id: str, request: Request, req: Optional[ConfirmRequest] = None) -> dict:
    """Deletes a person and all their data. Someone who signs in: an owner removing them from the server (leaving is
    POST /api/accounts/me/delete, with their password). Anyone else: whoever manages them. From a phone, with the
    password too (``{"password": ...}``)."""
    principal = context.principal()
    if not profiles.get_profile(profile_id):
        raise HTTPException(404, "Profile not found")
    account = accounts.for_profile(profile_id)
    if account:
        if principal and principal.account_id == account["id"]:
            raise HTTPException(403, "To delete your own account, use Settings → People and confirm with your password.")
        if not principal or not principal.owner:
            raise HTTPException(404 if not principal or not principal.level(profile_id) else 403,
                                "Only they, or the server's owner, can remove someone who signs in.")
        _can_be_removed(account)
    else:
        check_access(profile_id, "manage")
    if len(profiles.list_profiles()) <= 1:
        raise HTTPException(400, "At least one profile must remain.")
    with deleting_for_good():
        auth.confirm_from_phone(request, principal, req.password if req else None,
                                "Removing someone deletes all of their data. Enter your password to do it from this phone.")
        profiles.delete_profile(profile_id)
    return {"ok": True}


def _can_be_removed(account: dict[str, Any]) -> None:
    if account["role"] == "owner" and not any(a["role"] == "owner" and a["id"] != account["id"] for a in accounts.list_accounts()):
        raise HTTPException(400, "Make someone else the owner first (Settings → People): the server needs one.")


def _theirs_alone(profile_id: str) -> None:
    """Who sees someone who signs in, and whether their data is wiped, is for them to decide: 'change' access lets
    someone help look after their data, not pass it on."""
    principal = context.principal()
    account = accounts.for_profile(profile_id)
    if principal and account and account["id"] != principal.account_id:
        raise HTTPException(403, f"Only {account['name']} can choose who sees their data.")


# ---------------------------------------------------------------------------
# Sharing and invitations
# ---------------------------------------------------------------------------

@router.get("/{profile_id}/access", dependencies=[whole_account])
def get_access(profile_id: str) -> dict:
    """Who else can see this person (for whoever manages them, or themselves), and who could be given access."""
    check_access(profile_id, "manage")
    _theirs_alone(profile_id)
    account = accounts.for_profile(profile_id)
    others = [{"account_id": a["id"], "name": a["name"], "color": a["color"]}
              for a in accounts.list_accounts() if a["profile_id"] != profile_id]
    return {"access": accounts.access_to(profile_id), "accounts": others, "signs_in": account is not None,
            "invited_until": accounts.pending_invites().get(profile_id)}


class AccessRequest(BaseModel):
    account_id: str
    level: Optional[str] = None       # 'view' or 'manage'; None removes access
    password: Optional[str] = Field(None, max_length=1024)      # from a phone's Syntropy tab


_MORE = {None: 0, "view": 1, "manage": 2}


@router.put("/{profile_id}/access", dependencies=[whole_account])
def set_access(profile_id: str, req: AccessRequest, request: Request) -> dict:
    """Shares a person's record, or ends that. From a phone, giving someone more than they have takes the password."""
    check_access(profile_id, "manage")
    _theirs_alone(profile_id)
    if not accounts.get(req.account_id):
        raise HTTPException(404, "Account not found")
    now = next((a["level"] for a in accounts.access_to(profile_id) if a["account_id"] == req.account_id), None)
    if _MORE.get(req.level, 0) > _MORE[now]:
        auth.confirm_from_phone(request, context.principal(), req.password)
    if req.level is None:
        accounts.revoke_access(req.account_id, profile_id)
    else:
        try:
            accounts.grant(req.account_id, profile_id, req.level)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return get_access(profile_id)


class InviteRequest(BaseModel):
    password: Optional[str] = Field(None, max_length=1024)     # from a phone's Syntropy tab


@router.post("/{profile_id}/invite", dependencies=[whole_account])
def invite(profile_id: str, request: Request, req: Optional[InviteRequest] = None) -> dict:
    """A one-time code (a week) for this person to choose their own password. Once they do, their data is theirs:
    whoever manages them now stops seeing it unless they share it back. So from a phone it takes the password: whoever
    held the phone could otherwise take someone's records away from the people who look after them."""
    check_access(profile_id, "manage")
    auth.confirm_from_phone(request, context.principal(), req.password if req else None,
                            "Inviting someone hands them their records. Enter your password to do it from this phone.")
    if not auth.auth_required():
        raise HTTPException(400, "Set a password for yourself first (Settings → Security). Without one, anyone who opens "
                                 "Syntropy Health is signed in as you, so a password of their own wouldn't protect them.")
    principal = context.principal()
    try:
        made = accounts.create_invite(profile_id, principal.account_id if principal else None)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    # The address other devices use (not "localhost", which on their device would mean themselves), and the server's key,
    # so the invited person's phone knows the server from the start: in a link the app opens, and as a QR code for it.
    server_url, key = phone_origin(request), tls.pin()
    link = "syntropyhealth://join?" + urlencode({"server": server_url, "code": made["code"], "key": key})
    return {**made, "server_url": server_url, "key": key, "link": link, "qr": pairing_qr(link), "on_network": network.on_network()}


@router.delete("/{profile_id}/invite", dependencies=[whole_account])
def cancel_invite(profile_id: str) -> dict:
    check_access(profile_id, "manage")
    accounts.cancel_invite(profile_id)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Who signs in: the server's owner sees everyone's name and last sign-in, never their health data
# ---------------------------------------------------------------------------

accounts_router = APIRouter(prefix="/api/accounts", tags=["profiles"])


@accounts_router.get("", dependencies=[Depends(auth.require_owner)])
def list_accounts() -> dict:
    principal = context.principal()
    return {"accounts": [{"id": a["id"], "name": a["name"], "color": a["color"], "profile_id": a["profile_id"], "role": a["role"],
                          "created_at": a["created_at"], "last_login_at": a["last_login_at"], "has_password": a["has_password"],
                          "is_self": bool(principal) and a["id"] == principal.account_id}
                         for a in accounts.list_accounts()]}


class RoleRequest(BaseModel):
    role: str = Field(..., pattern="^(owner|member)$")
    step_down: bool = False                 # handing over: the one asking stops being an owner in the same step
    password: Optional[str] = Field(None, max_length=256)


@accounts_router.put("/{account_id}/role")
def set_role(account_id: str, req: RoleRequest, request: Request, principal: auth.Principal = Depends(auth.require_owner)) -> dict:
    """Who runs the server. Asks for the owner's own password: this hands over the backup and every server setting."""
    if not accounts.get(account_id):
        raise HTTPException(404, "Account not found")
    auth.confirm_password(request, principal.account_id, req.password)
    try:
        accounts.set_role(account_id, req.role, principal.account_id if req.step_down else None)
    except ValueError as exc:
        raise HTTPException(400, f"{exc} Make someone else an owner first.") from exc
    return list_accounts()


@accounts_router.post("/me/delete")
def delete_my_account(req: ConfirmRequest, request: Request, response: Response,
                      principal: auth.Principal = Depends(auth.require_whole_account)) -> dict:
    """Leaving: this person's account and all their data go. People only they looked after pass to the server's owner."""
    account = accounts.get(principal.account_id)
    if not account:
        raise HTTPException(400, "No account to delete.")
    with deleting_for_good():
        auth.confirm_password(request, account["id"], req.password)
        _can_be_removed(account)
        if len(profiles.list_profiles()) <= 1:
            raise HTTPException(400, "At least one profile must remain.")
        profiles.delete_profile(account["profile_id"])
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return {"ok": True}


@accounts_router.post("/me/join-review/seen", dependencies=[Depends(auth.require_whole_account)])
def join_review_seen() -> dict:
    principal = context.principal()
    if principal and principal.account_id:
        accounts.set_pref(principal.account_id, "join_review", None)
    return {"ok": True}


class OverviewWidget(BaseModel):
    """A card ("sleep", "labs"…) or a single number ("m:step_count"), in the order shown."""
    id: str = Field(..., max_length=60)
    visible: bool = True
    size: Optional[str] = Field(None, pattern="^(s|m|l|xl)$")      # a quarter, half, three quarters or all of the width
    rows: Optional[int] = Field(None, ge=1, le=6)                  # how tall, once the person has set it; otherwise as its content needs
    options: dict[str, Any] = Field(default_factory=dict)


class OverviewLayout(BaseModel):
    widgets: list[OverviewWidget] = Field(..., max_length=60)


def _layout_key(profile_id: str) -> str:
    """Each account arranges its own view of a person."""
    principal = context.principal()
    return f"overview.layout.{profile_id}.{principal.account_id if principal and principal.account_id else ''}"


@router.get("/{profile_id}/overview")
def get_overview_layout(profile_id: str) -> dict:
    """The Overview's widgets for this person, in order, and which are shown. ``null`` until customized."""
    resolve_profile(profile_id, "view")
    return {"widgets": settings.get(_layout_key(profile_id))}


@router.put("/{profile_id}/overview")
def set_overview_layout(profile_id: str, req: OverviewLayout) -> dict:
    resolve_profile(profile_id, "view")
    widgets = [{k: v for k, v in w.model_dump().items() if v is not None} for w in req.widgets]
    if len(str(widgets)) > 12000:
        raise HTTPException(400, "Layout is too large.")
    settings.set(_layout_key(profile_id), widgets)
    return {"widgets": widgets}


@router.delete("/{profile_id}/overview")
def reset_overview_layout(profile_id: str) -> dict:
    resolve_profile(profile_id, "view")
    settings.set(_layout_key(profile_id), None)
    return {"widgets": None}


# Which alerts (behind the bell) have been seen or dismissed, kept here rather than in each browser so clearing them
# on the computer also clears them in the iPhone app. Alert ids are made by the web app.
ALERT_IDS_KEPT = 400


def _alerts_key(profile_id: str, kind: str) -> str:
    principal = context.principal()
    return f"alerts.{kind}.{profile_id}.{principal.account_id if principal and principal.account_id else ''}"


def _alert_ids(profile_id: str, kind: str) -> list[str]:
    return settings.get(_alerts_key(profile_id, kind)) or []


class AlertState(BaseModel):
    seen: list[str] = Field(default_factory=list, max_length=ALERT_IDS_KEPT)
    dismissed: list[str] = Field(default_factory=list, max_length=ALERT_IDS_KEPT)


def _alert_state(profile_id: str) -> dict:
    return {"seen": _alert_ids(profile_id, "seen"), "dismissed": _alert_ids(profile_id, "dismissed")}


@router.get("/{profile_id}/alerts")
def get_alert_state(profile_id: str) -> dict:
    resolve_profile(profile_id, "view")
    return _alert_state(profile_id)


@router.post("/{profile_id}/alerts")
def add_alert_state(profile_id: str, req: AlertState) -> dict:
    """Adds ids to the seen and dismissed lists (nothing is ever un-seen). Only the most recent ids are kept. Each
    account has its own: seeing an alert about someone doesn't mark it seen for the others who look after them."""
    resolve_profile(profile_id, "view")
    for kind, ids in (("seen", req.seen), ("dismissed", req.dismissed)):
        ids = [i[:300] for i in ids if isinstance(i, str) and i]
        if not ids:
            continue
        new = set(ids)
        current = [i for i in _alert_ids(profile_id, kind) if i not in new]
        settings.set(_alerts_key(profile_id, kind), (current + ids)[-ALERT_IDS_KEPT:])
    return _alert_state(profile_id)
