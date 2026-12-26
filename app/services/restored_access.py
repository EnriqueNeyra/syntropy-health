"""
What still lets someone in after a restore: phones, computers and browsers paired with the server, AI apps' tokens, codes
waiting to be used. A backup holds them as they were when it was made, and some may have been taken away since. So may
AI's leave to see someone's scans.

Over the same server's database, whatever that one records as removed stays gone, and the restored one remembers it, so the
next restore knows too. Only what's recorded: something this database has never heard of may be from a backup newer than it
(going back after trying an older one), and nobody removed that. On another computer, over an empty server, or when the
database here can't be read, there's nothing to go by. Whatever then connects that doesn't now is said before and after.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

from app.core import config, db, keystore, security, settings
from app.core.sqlite import sqlite3

# What's paired or made once, under an id of its own that's never used again, until someone removes it.
_WAYS_IN = ("devices", "screens", "agent_tokens")
# Used once, within minutes or days.
_CODES = ("pairing_codes", "screen_codes", "invites")
# Ids of what's been removed, beside what the log and the tables say: those are the backup's own after a restore.
REMOVED = "access.removed"
_IN_LOG = "'device.paired', 'screen.paired', 'device.revoked', 'screen.revoked', 'agent.token_revoked'"


@dataclass
class Access:
    server: Optional[str]
    people: set[str]
    live: dict[str, dict[str, Optional[str]]]       # what works now, by table: its id, and the person it's for
    codes: dict[str, set[str]] = field(default_factory=dict)
    removed: set[str] = field(default_factory=set)
    people_gone: set[str] = field(default_factory=set)
    no_ai_scans: set[str] = field(default_factory=set)      # settings of people who've turned off AI seeing their scans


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


def _setting(conn: Any, key: str) -> Any:
    for row in _rows(conn, f"SELECT value FROM app_settings WHERE key = '{key}'") or []:
        try:
            return json.loads(row["value"])
        except (TypeError, ValueError):
            pass
    return None


def _said_in_log(conn: Any) -> set[str]:
    """Everything the log says was paired or removed. What it said about a person goes with them, but not which phone an
    entry is from."""
    found = set()
    for row in _rows(conn, f"SELECT actor, action, detail FROM audit_log WHERE action IN ({_IN_LOG})") or []:
        if row["action"].endswith(".paired"):
            found.add(row["actor"].partition(":")[2])
            continue
        try:
            found.add(json.loads(row["detail"])["id"])
        except (TypeError, ValueError, KeyError):
            pass
    return found - {""}


def read(conn: Any) -> Access:
    now = time.time()
    live, revoked, held = {}, set(), set()
    for table in _WAYS_IN:
        rows = _rows(conn, f"SELECT * FROM {table}")
        if rows is not None:
            revoked |= {r["id"] for r in rows if r.get("revoked_at")}
            held |= {r["id"] for r in rows if not r.get("revoked_at")}
            live[table] = {r["id"]: r.get("profile_id") for r in rows if not r.get("revoked_at") and (r.get("expires_at") or now + 1) > now}
    codes = {}
    for table in _CODES:
        rows = _rows(conn, f"SELECT code_hash FROM {table} WHERE expires_at > {now}")
        if rows is not None:
            codes[table] = {r["code_hash"] for r in rows}
    server, remembered = _setting(conn, settings.SERVER_ID), _setting(conn, REMOVED)
    people = {r["id"] for r in _rows(conn, "SELECT id FROM profiles") or []}
    mentioned = {r["profile_id"] for r in _rows(conn, "SELECT DISTINCT profile_id FROM audit_log WHERE profile_id IS NOT NULL") or []}
    no_ai_scans = {r["key"] for r in _rows(conn, "SELECT key FROM app_settings WHERE key LIKE 'scans.ai.%' AND value = 'false'") or []}
    return Access(server if isinstance(server, str) else None, people, live, codes,
                  (revoked | _said_in_log(conn) | set(remembered if isinstance(remembered, list) else ())) - held, mentioned - people, no_ai_scans)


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


def _gone(there: Access, current: Access) -> dict[str, list[str]]:
    """What ``there`` would let in and ``current`` records as removed, by table."""
    return {table: [i for i, person in live.items() if i in current.removed or person in current.people_gone]
            for table, live in there.live.items()}


def said(there: Access, current: Optional[Access]) -> Optional[dict[str, Any]]:
    """What a restore lets in, in words: "2 devices, 1 AI app". Over the same server's database, only what doesn't work there
    now (``again``). None when that's nothing."""
    again = bool(current and same_server(there, current))
    left = {table: set(live) for table, live in there.live.items()}
    if current and again:
        gone = _gone(there, current)
        left = {table: ids - set(gone[table]) - set(current.live.get(table, ())) for table, ids in left.items()}
    devices, apps = len(left.get("devices", ())) + len(left.get("screens", ())), len(left.get("agent_tokens", ()))
    who = ", ".join([_count(devices, "device")] * bool(devices) + [_count(apps, "AI app")] * bool(apps))
    return {"who": who, "again": again} if who else None


def settle(path: Path, current: Optional[Access], keys: Optional[Iterable[str]] = None) -> Optional[dict[str, Any]]:
    """Makes a database that's about to take the place of the one in use, ``current``, let in only who it should. Before the
    swap, so there's no moment when it lets in more. Browsers sign in again whatever they had. Returns what ``said`` does."""
    conn = db.open_copy(path, keys, isolation_level=None)
    try:
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute("BEGIN IMMEDIATE")
        there = read(conn)
        if current and same_server(there, current):
            _leave_out(conn, there, current)
        columns = {r["name"] for r in _rows(conn, "PRAGMA table_info(user_sessions)") or []}
        if columns:
            conn.execute("DELETE FROM user_sessions" + (" WHERE device_id IS NULL OR device_id NOT IN (SELECT id FROM devices)"
                                                        if "device_id" in columns else ""))
        # An owner's password in here can be another than the one that opens this computer's key now.
        for account_id in keystore.recovery_entries() if _rows(conn, "SELECT 1 FROM app_settings LIMIT 1") is not None else ():
            security.note_outdated_lock(conn, account_id)
        conn.execute("COMMIT")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")     # it's moved without its log
    finally:
        conn.close()
        for extra in ("-wal", "-shm"):
            db.remove_file(Path(f"{path}{extra}"))
    return said(there, current)


def _leave_out(conn: Any, there: Access, current: Access) -> None:
    """As removing each of them does (app.store.devices, screens, agents)."""
    gone = _gone(there, current)
    sources = [row for i in gone.get("devices", ()) for row in conn.execute("SELECT connection_id FROM devices WHERE id = ?", (i,)).fetchall()]
    conn.executemany("DELETE FROM devices WHERE id = ?", [(i,) for i in gone.get("devices", ())])
    conn.executemany("UPDATE connections SET status = 'disconnected' WHERE id = ? "
                     "AND NOT EXISTS (SELECT 1 FROM devices WHERE connection_id = connections.id)", sources)
    for screen in gone.get("screens", ()):
        conn.execute("DELETE FROM screen_cookies WHERE screen_id = ?", (screen,))
        conn.execute("DELETE FROM screens WHERE id = ?", (screen,))
    # The log names an AI app by its row, so that stays.
    conn.executemany("UPDATE agent_tokens SET revoked_at = ? WHERE id = ?", [(time.time(), i) for i in gone.get("agent_tokens", ())])
    for table, codes in there.codes.items():        # used or withdrawn since, or one to make again
        conn.executemany(f"DELETE FROM {table} WHERE code_hash = ?", [(c,) for c in codes - current.codes.get(table, set())])
    conn.executemany("UPDATE app_settings SET value = 'false' WHERE key = ?", [(key,) for key in current.no_ai_scans])
    _remember(conn, there.removed | current.removed | {i for ids in gone.values() for i in ids})


def _remember(conn: Any, removed: set[str]) -> None:
    if removed and removed != set(_setting(conn, REMOVED) or ()):
        conn.execute("INSERT INTO app_settings(key, value, updated_at) VALUES (?, ?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                     (REMOVED, json.dumps(sorted(removed)), time.time()))


def remember_removed(conn: Any, before: float) -> None:
    """When the log's entries from before then are about to go: only the ids, which say nothing about what they were."""
    if conn.execute(f"SELECT 1 FROM audit_log WHERE at < ? AND action IN ({_IN_LOG}) LIMIT 1", (before,)).fetchone():
        _remember(conn, read(conn).removed)
