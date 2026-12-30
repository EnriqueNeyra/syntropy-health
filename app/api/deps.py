"""Shared request helpers for routers."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Optional

from fastapi import HTTPException, Request

from app.core import context, db
from app.store import profiles


def request_origin(request: Request) -> str:
    """Canonical scheme://host[:port] of this instance as seen by the browser (proxy aware)."""
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost:8000").split(",")[0].strip()
    return f"{proto}://{host}"


def phone_origin(request: Request) -> str:
    """The address to give a phone (or another computer) to pair with. A device that reached this server through its
    network door gets the address it used. Anything else (the desktop app's own window, a browser on this computer, a
    proxy in front) gets the network door's address on the home network, while the door is open: the only way in for
    other devices. With the door shut there's none, and this one is returned for the page to say so."""
    from app.services import door, network

    origin = request_origin(request)
    if door.came_through(request):
        return origin
    return network.phone_url() or origin


def resolve_profile(profile_id: Optional[str], level: Optional[str] = None) -> dict[str, Any]:
    """The person a request is about, if the signed-in account may see them. Without an id, the account's own.

    ``level`` is what the request needs: 'view' or 'manage'. Unset, reading needs 'view' and changing needs 'manage'.
    Someone the account can't see is "not found", the same as someone who doesn't exist."""
    principal = context.principal()
    if principal is None:            # the scheduler, the command line and other code outside a request
        try:
            return profiles.resolve(profile_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
    pid = profile_id or principal.home or next(iter(principal.access), None)
    check_access(pid, level)
    prof = profiles.get_profile(pid) if pid else None
    if not prof:
        raise HTTPException(404, f"Profile '{profile_id}' not found" if profile_id else "Profile not found")
    return prof


def check_access(profile_id: Optional[str], level: Optional[str] = None) -> None:
    """For a record, source, device or other item that belongs to a person: may this request read (or change) it?"""
    principal = context.principal()
    if principal is None:
        return
    need = level or ("manage" if principal.writing else "view")
    have = principal.level(profile_id)
    if not have:
        raise HTTPException(404, "Not found")
    if need == "manage" and have != "manage":
        name = (profiles.get_profile(profile_id or "") or {}).get("name", "this person")
        raise HTTPException(403, f"You can see {name}'s data but not change it.")


@contextmanager
def deleting_for_good(profile_id: str) -> Iterator[None]:
    """Around the whole of any delete of someone's data. It clears the copies kept on this computer too
    (db.discard_pre_upgrade_copies), and after a restore that didn't finish, one of them has the only records from before it.
    Left out of the clearing, it would bring back whoever is being deleted, so the restore is dealt with first. Nor does a
    delete carry on in what a restore brings in."""
    from app.services import backups, exports

    if exports.is_being_made(profile_id):
        raise HTTPException(409, "Everything about this person is still being downloaded. Delete it once the download is finished, so nothing is missing from the file.")
    with db.not_during_a_restore():
        if problems := backups.problems():
            principal = context.principal()
            # The instructions themselves: an alert someone has closed is hidden until the next day.
            what = (" ".join(p["text"] for p in problems) if principal is None or principal.owner
                    else "The server's owner can see in Alerts what to do first.")
            raise HTTPException(409, "This can't be deleted yet: that would also delete the only copy of what was here before a restore "
                                     f"that didn't finish. {what}")
        yield


def visible_profile_ids() -> Optional[set[str]]:
    """Who the signed-in account can see (None outside a request: everyone)."""
    principal = context.principal()
    return None if principal is None else set(principal.access)
