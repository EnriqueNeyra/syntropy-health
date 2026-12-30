"""What to say when a request failed: the same words whether it failed at once or after minutes (app/api/waiting.py)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException

from app.core import db, maintenance, security, tls
from app.core.sqlite import sqlite3

Answer = tuple[int, dict[str, Any]]


def database_trouble(exc: BaseException) -> Optional[Answer]:
    """When a request failed because of the database rather than a bug: the status, and what to answer."""
    if not isinstance(exc, sqlite3.DatabaseError):
        return None
    if db.is_damage(exc):
        maintenance.note_damage(str(exc))
        return 500, {"detail": "Syntropy Health found damage in its database file, so this couldn't be read. Keep your older backups: "
                               "they may be the last good copies."}
    if not isinstance(exc, sqlite3.OperationalError):
        return None
    code = db.error_code(exc)
    if db.is_busy(exc) or "locked" in str(exc):
        return 503, {"detail": "The database is busy with a long task. Try again in a minute."}
    if code == sqlite3.SQLITE_FULL:
        return 503, {"detail": "The disk is full, so this couldn't be saved. Free up some space and try again."}
    if code == sqlite3.SQLITE_READONLY:
        return 503, {"detail": "Syntropy Health can't write to its database. Check the data folder's permissions."}
    if code in (sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_IOERR):
        return 503, {"detail": "Syntropy Health can't get to its database. Check that the data folder is there and its disk is connected."}
    return None


def said(exc: BaseException, here: bool = False) -> Answer:
    """``here``: to someone at this computer, who can do something about its files. Anyone else isn't told where they are."""
    if isinstance(exc, HTTPException):
        return exc.status_code, {"detail": exc.detail}
    if isinstance(exc, db.StartupProblem) and not here:
        return 503, {"detail": maintenance.FROM_ELSEWHERE}
    if isinstance(exc, (security.ServerBusy, tls.Unreadable, db.StartupProblem)):
        return 503, {"detail": str(exc)}
    return database_trouble(exc) or (500, {"detail": "Something went wrong on the server. Try again; if it keeps happening, the server log has the details."})
