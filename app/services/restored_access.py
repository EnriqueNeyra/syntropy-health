"""
What still lets someone in after a restore: phones, computers and browsers paired with the server, AI apps' tokens, codes
waiting to be used. A backup holds them as they were when it was made, and some may have been taken away since.

Put back over the same server's database, whatever no longer works there stays gone. On another computer, over an empty
server, or when the database here can't be read, there's nothing to go by: everything in the backup works again, which is
what moving to a new computer needs, and how many there are is said before and after.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

from app.core import config, db, settings
from app.core.sqlite import sqlite3

# Each table, and the column with the hash of what's shown to get in.
_KEYS = {"devices": "token_hash", "screens": "token_hash", "screen_cookies": "token_hash", "user_sessions": "token_hash",
         "agent_tokens": "token_hash", "pairing_codes": "code_hash", "screen_codes": "code_hash", "invites": "code_hash"}


@dataclass
class Access:
    server: Optional[str]
    people: set[str]
    live: dict[str, set[str]]       # what works now, by table. One that a version didn't have yet isn't in it


def _rows(conn: Any, query: str) -> Optional[list[dict[str, Any]]]:
    """None for a table from after this database's version."""
    try:
        found = conn.execute(query)
    except sqlite3.OperationalError as exc:
        if db.error_code(exc) != sqlite3.SQLITE_ERROR:
            raise
        return None
    columns = [c[0] for c in found.description]
    return [dict(zip(columns, tuple(row))) for row in found]


def read(conn: Any) -> Access:
    now = time.time()
    live = {}
    for table, key in _KEYS.items():
        rows = _rows(conn, f"SELECT * FROM {table}")
        if rows is not None:
            live[table] = {r[key] for r in rows if not r.get("revoked_at") and (r.get("expires_at") or now + 1) > now}
    server = None
    for row in _rows(conn, f"SELECT value FROM app_settings WHERE key = '{settings.SERVER_ID}'") or []:
        try:
            server = json.loads(row["value"])
        except (TypeError, ValueError):
            pass
    return Access(server if isinstance(server, str) else None, {r["id"] for r in _rows(conn, "SELECT id FROM profiles") or []}, live)


def here(path: Optional[Path] = None, *, read_only: bool = False) -> Optional[Access]:
    """In the database in use. None when there's none, or it can't be read."""
    path = path or config.db_path()
    if not path.exists() or not path.stat().st_size:
        return None
    conn = None
    try:
        conn = db.open_connection(path, timeout=2.0, read_only=read_only)
        return read(conn)
    except (sqlite3.Error, db.StartupProblem):
        return None
    finally:
        if conn:
            conn.close()


def same_server(one: Access, other: Access) -> bool:
    """By the id the phones know a server by. One from before there was an id, or that no phone has asked for it, is known by
    its people: their ids are made at random."""
    if one.server and other.server:
        return one.server == other.server
    return bool(one.people & other.people)


def _count(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def said(there: Access, current: Optional[Access]) -> Optional[str]:
    """What a backup from elsewhere lets in: "2 devices, 1 AI app". None when there's nothing to say."""
    if current and same_server(there, current):
        return None
    devices = len(there.live.get("devices", ())) + len(there.live.get("screens", ()))
    apps = len(there.live.get("agent_tokens", ()))
    return ", ".join([_count(devices, "device")] * bool(devices) + [_count(apps, "AI app")] * bool(apps)) or None


def settle(path: Path, current: Optional[Access], keys: Optional[Iterable[str]] = None) -> Optional[str]:
    """Makes a database that's about to take the place of the one in use, ``current``, let in only who it should. Before the
    swap, so there's no moment when it lets in more. Browsers sign in again whatever they had. Returns what ``said`` does."""
    conn = db.open_copy(path, keys, isolation_level=None)
    try:
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute("BEGIN IMMEDIATE")
        there = read(conn)
        if current and same_server(there, current):
            _leave_out(conn, there, current)
        if "user_sessions" in there.live:
            of_a_phone = _rows(conn, "SELECT device_id FROM user_sessions LIMIT 1") is not None
            conn.execute("DELETE FROM user_sessions" + (" WHERE device_id IS NULL" if of_a_phone else ""))
        conn.execute("COMMIT")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")     # it's moved without its log
    finally:
        conn.close()
        for extra in ("-wal", "-shm"):
            Path(f"{path}{extra}").unlink(missing_ok=True)
    return said(there, current)


def _leave_out(conn: Any, there: Access, current: Access) -> None:
    """As removing each of them does (app.store.devices, screens, agents)."""
    gone = {table: [(value,) for value in live - current.live[table]] for table, live in there.live.items() if table in current.live}
    sources = [row for (value,) in gone.get("devices", ())
               for row in conn.execute("SELECT connection_id FROM devices WHERE token_hash = ?", (value,)).fetchall()]
    for table, values in gone.items():
        if table == "agent_tokens":     # the log names an AI app by its row
            conn.executemany("UPDATE agent_tokens SET revoked_at = ? WHERE token_hash = ?", [(time.time(), *v) for v in values])
        else:
            conn.executemany(f"DELETE FROM {table} WHERE {_KEYS[table]} = ?", values)
    conn.executemany("UPDATE connections SET status = 'disconnected' WHERE id = ? "
                     "AND NOT EXISTS (SELECT 1 FROM devices WHERE connection_id = connections.id)", sources)
