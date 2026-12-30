"""How many wearable samples each source and person has, without counting millions of rows on every request.

Counting ``biometric_samples`` takes about a second per million rows, and Sources, the alerts and every upload from the
iPhone asked for it. The counts are taken once, kept up to date as samples arrive, and recounted in the background
every few minutes so they never drift far. Deleting samples drops them, so the next request counts afresh. They're written
down as the server stops, so the first page after a start (each time the Mac or Windows app is opened) doesn't wait for a
count either.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Optional

from app.core import settings
from app.core.db import read
from app.core.sqlite import sqlite3

log = logging.getLogger("syntropy.sample_counts")

RECOUNT_AFTER_S = 600
_KEPT = "counts.samples"

_lock = threading.Lock()
_by_connection: Optional[dict[Optional[str], int]] = None
_by_profile: dict[str, int] = {}
_counted_at = 0.0
_recounting = False
_arrived_while_recounting: list[tuple[str, Optional[str], int]] = []


def _count() -> tuple[dict[Optional[str], int], dict[str, int]]:
    # By source first: that walks the small connection_id index rather than every row. Samples without a source
    # (none are stored that way today) are counted per person separately.
    by_connection: dict[Optional[str], int] = {}
    by_profile: dict[str, int] = {}
    with read() as conn:
        owner = {r[0]: r[1] for r in conn.execute("SELECT id, profile_id FROM connections")}
        for connection_id, n in conn.execute("SELECT connection_id, COUNT(*) FROM biometric_samples GROUP BY connection_id").fetchall():
            by_connection[connection_id] = n
            if connection_id is None:
                continue
            profile_id = owner.get(connection_id) or conn.execute(   # a source removed some other way
                "SELECT profile_id FROM biometric_samples WHERE connection_id = ? LIMIT 1", (connection_id,)).fetchone()[0]
            by_profile[profile_id] = by_profile.get(profile_id, 0) + n
        for profile_id, n in conn.execute("SELECT profile_id, COUNT(*) FROM biometric_samples WHERE connection_id IS NULL GROUP BY profile_id"):
            by_profile[profile_id] = by_profile.get(profile_id, 0) + n
    return by_connection, by_profile


def _stand(conn: Any) -> list[int]:
    """Changes when samples are stored or removed: new ones raise the highest rowid, and either has the days worked out again,
    which raises the person's revision."""
    return [conn.execute("SELECT MAX(rowid) FROM biometric_samples").fetchone()[0] or 0,
            *conn.execute("SELECT COUNT(*), COALESCE(SUM(rev), 0) FROM daily_revisions").fetchone()]


def keep() -> None:
    """Writes the counts down for the next start."""
    try:
        with read() as conn:
            stand = _stand(conn)
        with _lock:
            if _by_connection is None or _recounting:
                return
            counts = {"stand": stand, "by_connection": list(_by_connection.items()), "by_profile": dict(_by_profile)}
        settings.note(_KEPT, counts)      # stopping doesn't wait for whatever else is writing
    except Exception as exc:              # nor does the rest of it go undone, whatever this is: the next start counts, then
        log.info("Couldn't write the sample counts down: %s", exc)


def _recall() -> None:
    """The counts from when the server last stopped, if nothing has changed since. They're counted again all the same."""
    kept = settings.get(_KEPT)
    if not kept:
        return
    with read() as conn:
        if kept["stand"] != _stand(conn):
            return
    with _lock:
        if _by_connection is None:
            _store({connection: n for connection, n in kept["by_connection"]}, dict(kept["by_profile"]), at=0.0)


def warm() -> None:
    """When the server starts: no request waits for a count."""
    try:
        _recall()
    except Exception as exc:              # written by another version, say: a start never fails for it
        log.warning("Couldn't read the sample counts at start-up: %s", exc)

    def count() -> None:
        try:
            _ensure()
        except sqlite3.DatabaseError as exc:
            log.warning("Couldn't count samples at start-up: %s", exc)      # the next request asks again, and says what's wrong
    threading.Thread(target=count, name="sample-count", daemon=True).start()


def _store(by_connection: dict[Optional[str], int], by_profile: dict[str, int], at: Optional[float] = None) -> None:
    global _by_connection, _by_profile, _counted_at
    _by_connection, _by_profile, _counted_at = by_connection, by_profile, time.time() if at is None else at


def _recount_in_background() -> None:
    global _recounting, _counted_at
    try:
        by_connection, by_profile = _count()
    except Exception as exc:  # noqa: BLE001 - keep serving the previous counts
        log.warning("Couldn't recount samples: %s", exc)
        with _lock:
            _recounting, _counted_at = False, time.time()      # not again with the very next request
            _arrived_while_recounting.clear()
        return
    with _lock:
        # Samples stored while counting may be missing from the count; add them back.
        for profile_id, connection_id, n in _arrived_while_recounting:
            by_connection[connection_id] = by_connection.get(connection_id, 0) + n
            by_profile[profile_id] = by_profile.get(profile_id, 0) + n
        _arrived_while_recounting.clear()
        _recounting = False
        if _by_connection is not None:   # not forgotten meanwhile
            _store(by_connection, by_profile)


def _ensure() -> None:
    """Counts now if there are no counts; starts a recount if they're old."""
    global _recounting
    with _lock:
        have = _by_connection is not None
        stale = have and time.time() - _counted_at > RECOUNT_AFTER_S and not _recounting
        if stale:
            _recounting = True
    if not have:
        by_connection, by_profile = _count()
        with _lock:
            if _by_connection is None:
                _store(by_connection, by_profile)
    elif stale:
        threading.Thread(target=_recount_in_background, name="sample-recount", daemon=True).start()


def for_connection(connection_id: str) -> int:
    _ensure()
    with _lock:
        return (_by_connection or {}).get(connection_id, 0)


def for_profile(profile_id: str) -> int:
    _ensure()
    with _lock:
        return _by_profile.get(profile_id, 0)


def added(profile_id: str, connection_id: Optional[str], n: int) -> None:
    """Records samples that were just stored, or with a negative ``n``, that just went."""
    if n == 0:
        return
    with _lock:
        if _by_connection is None:
            return
        _by_connection[connection_id] = _by_connection.get(connection_id, 0) + n
        _by_profile[profile_id] = _by_profile.get(profile_id, 0) + n
        if _recounting:
            _arrived_while_recounting.append((profile_id, connection_id, n))


def moved(profile_id: str, from_connection: Optional[str], to_connection: Optional[str], n: int) -> None:
    """Samples now belong to another source of the same person."""
    added(profile_id, from_connection, -n)
    added(profile_id, to_connection, n)


def forget() -> None:
    """Samples were deleted or moved: count again on the next request."""
    global _by_connection, _by_profile
    with _lock:
        _by_connection, _by_profile = None, {}
        _arrived_while_recounting.clear()
