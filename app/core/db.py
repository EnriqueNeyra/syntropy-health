"""
SQLite access layer.

* One short-lived connection per unit of work that writes (``with db() as conn``), which is the
  safest pattern for SQLite under an async server with background tasks. Reads (``with read() as conn``)
  borrow a kept connection from a small pool instead, since a page's requests read many times.
* WAL journaling + busy timeout so the scheduler, ingest and UI never block each other.
* Versioned migrations (``PRAGMA user_version``) from ``app/core/migrations``,
  including an upgrade path for databases created by the pre-1.0 prototype. Before an upgrade a copy goes to
  ``pre-upgrade/`` beside the database; a database this build can't use safely raises ``StartupProblem``.
"""

from __future__ import annotations

import calendar
import errno
import itertools
import json
import logging
import os
import math
import re
import shutil
import sys
import threading
import time
import uuid
from collections import deque
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional

from app.core import as_account, config
from app.core.sqlite import HAS_ENCRYPTION, sqlite3

log = logging.getLogger("syntropy.db")

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_migrated_paths: set[str] = set()
_just_copied: dict[str, tuple[int, Path]] = {}      # by database, what app.core.encryption kept: its version, and where
_migrate_lock = threading.Lock()

PRE_UPGRADE_DIR = "pre-upgrade"
PRE_RESTORE_DIR = "pre-restore"
SET_ASIDE = "set-aside-"        # and when: what was moved away so that a new database could start, or another take its place
WAITING_COPY_PREFIXES = (".backup-download-", ".restore-")      # a backup ready to download, or checked and ready to restore
PRE_UPGRADE_KEPT = 3            # versions; the newest copy of each
_COPY_NAME = re.compile(r"^syntropy-v(\d+)-(\d{8}-\d{6})\.db$")
_COPY_MARGIN = 16 * 1024 * 1024
# Another process may be copying and upgrading a large database. It finishes by itself, or its lock ends with it.
_UPGRADE_WAIT_SECONDS = 1800
RELEASES_URL = "https://github.com/EnriqueNeyra/syntropy-health/releases"
# Past this the log is truncated (app.core.maintenance), and it's what SQLite cuts it back to after any reset.
WAL_LIMIT = 64 * 1024 * 1024
_BIG_WRITE = 1000       # rows changed by one transaction
BUSY_TIMEOUT_MS = 15000     # how long a write waits for another to finish
SQLITE_MAGIC = b"SQLite format 3\0"
CIPHER_COMPATIBILITY = 4    # SQLCipher's page format: AES-256-CBC, HMAC-SHA512, 4096-byte pages
CIPHER_PAGE = 4096


def aside_folder(data: Path) -> Path:
    """A new one each time: what an earlier one holds is never mixed with this, or removed with it."""
    name = f"{SET_ASIDE}{time.strftime('%Y%m%d-%H%M%S')}"
    folder = next(f for n in itertools.count(1) if not (f := data / (name if n == 1 else f"{name}-{n}")).exists())
    folder.mkdir(parents=True)
    if os.name != "nt":
        folder.chmod(0o700)
    return folder


class StartupProblem(Exception):
    """Why this data can't be used as it is, in words for the person. ``kind``: too_new, no_copy, upgrade_failed,
    damaged, unavailable, no_encryption, or (from app.core.security) key and key_locked."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def is_encrypted(path: Path) -> bool:
    """A SQLite file begins with its name. An encrypted one begins with random bytes, and is a whole number of pages: anything
    else that doesn't begin with the name is just damage. Looked at for every connection, since the file can change from one to
    the other under a process (app.core.encryption): this costs less than the open itself."""
    try:
        with open(path, "rb") as fh:
            start = fh.read(len(SQLITE_MAGIC))
            size = os.fstat(fh.fileno()).st_size
    except OSError:
        return False
    return len(start) == len(SQLITE_MAGIC) and start != SQLITE_MAGIC and size % CIPHER_PAGE == 0


def encrypt_new_databases() -> bool:
    return HAS_ENCRYPTION and config.env_bool("SYNTROPY_DATABASE_ENCRYPTION", True)


def use_key(conn: sqlite3.Connection, key: str) -> None:
    """Has to come before anything else on the connection. The compatibility setting is so a later SQLCipher, whose
    defaults may differ, still reads what this one wrote. Temporary storage in memory, because unlike the database and its log
    SQLCipher doesn't encrypt temporary files, and a large sort would write one."""
    conn.execute(f'PRAGMA key = "{key}"')
    conn.execute(f"PRAGMA cipher_compatibility = {CIPHER_COMPATIBILITY}")
    conn.execute("PRAGMA temp_store = MEMORY")


def _key_for(path: Path, create: bool) -> Optional[str]:
    from app.core import security

    # Whether it's empty is looked at first. Another process making the database can write its first page in between,
    # and the other order could find it neither empty nor encrypted, and open it without a key (Windows CI did, with five
    # processes starting together).
    empty = create and (not path.exists() or not path.stat().st_size)
    if is_encrypted(path):
        if not HAS_ENCRYPTION:
            raise StartupProblem("no_encryption", f"The database at {path} is encrypted, and this copy of Syntropy Health was installed "
                                                  "without the part that reads encrypted databases (sqlcipher3). Install it again from "
                                                  f"{RELEASES_URL}. Nothing has been changed.")
        return security.database_key()
    if empty and encrypt_new_databases():
        return security.database_key()
    return None


def open_connection(path: Path, *, timeout: float = 15.0, create: bool = False, read_only: bool = False, **kwargs: Any) -> sqlite3.Connection:
    """Unless ``create``, a database that has gone missing (a folder moved, a drive unplugged) fails with "unable to open
    database file" instead of being replaced by an empty one. fullfsync, which matters on a Mac and does nothing elsewhere,
    because any connection can be the one that empties the log: it's what actually reaches the disk, and without it a
    power cut can lose what the log was the only durable copy of."""
    target, uri = (str(path), False) if create else (f"{path.resolve().as_uri()}?mode={'ro' if read_only else 'rw'}", True)
    key = _key_for(path, create)
    conn = sqlite3.connect(target, uri=uri, timeout=timeout, isolation_level=None, **kwargs)
    if key:
        use_key(conn, key)
    conn.execute("PRAGMA fullfsync = ON")
    return conn


def opens(path: Path, key: Optional[str]) -> bool:
    """Whether this key opens this database file. Reading its list of tables decrypts and checks the first page."""
    conn = sqlite3.connect(str(path), timeout=2.0)
    try:
        if key:
            use_key(conn, key)
        conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        return True
    except sqlite3.DatabaseError:
        return False
    finally:
        conn.close()


def open_copy(path: Path, keys: Optional[Iterable[str]] = None, **kwargs: Any) -> sqlite3.Connection:
    """A database file other than the one in use: a backup's, or a copy kept beside this one. It may be encrypted or not,
    and with any key this computer has had. Fails as SQLite does for a file that isn't a database."""
    if not is_encrypted(path):
        return sqlite3.connect(str(path), **kwargs)
    from app.core import security

    for key in keys if keys is not None else security.known_database_keys():
        if opens(path, key):
            conn = sqlite3.connect(str(path), **kwargs)
            use_key(conn, key)
            return conn
    raise sqlite3.DatabaseError("file is not a database")


def _connect(path: Path, *, check_same_thread: bool = True, create: bool = False) -> sqlite3.Connection:
    conn = open_connection(path, create=create, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {int(BUSY_TIMEOUT_MS)}")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute(f"PRAGMA journal_size_limit = {WAL_LIMIT}")
    conn.execute("PRAGMA secure_delete = ON")       # what's deleted is overwritten, not just marked free
    return conn


def _writer(path: Path) -> sqlite3.Connection:
    """For db(). A write can wait up to the busy timeout for the lock, so never on the event loop: that would stop every
    request (tests/conftest.py fails any test that does).

    FULL because in WAL mode NORMAL doesn't sync at each commit, so a power cut can undo what was already acknowledged:
    a phone moves on after its upload's 200 and never sends those samples again. It costs one sync per commit: about 5 ms
    on a Mac."""
    conn = _connect(path)
    conn.execute("PRAGMA synchronous = FULL")
    return conn


def error_code(exc: sqlite3.Error) -> int:
    return getattr(exc, "sqlite_errorcode", 0) & 0xff


def is_busy(exc: sqlite3.Error) -> bool:
    return error_code(exc) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def is_damage(exc: sqlite3.Error) -> bool:
    """The file itself is bad. The exception's class can't say: a broken constraint or a mistaken query is a DatabaseError
    too, and telling someone their records are damaged when they aren't is its own harm. The words as well, because VACUUM
    through SQLCipher reports a damaged page with this message and only a general error code."""
    return error_code(exc) in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB) or "malformed" in str(exc)


# Read connections are kept and reused: opening one costs about as much as a small query, and a page's request reads a
# dozen times (who's asking, settings, then the data). Each read takes one for itself (so nested reads, and a
# generator that reads across yields, never share one), and gives it back when done; a connection whose read failed
# is closed instead. Kept per database file, so tests that switch folders start afresh (see reset_migration_cache).
_READ_POOL_MAX = 16
_read_pool: dict[str, list[sqlite3.Connection]] = {}
_read_pool_lock = threading.Lock()


def _take_reader(path: Path) -> sqlite3.Connection:
    with _read_pool_lock:
        idle = _read_pool.get(str(path))
        if idle:
            return idle.pop()
    # Handed between threads (a streamed response's generator resumes in whichever worker is free), but only ever
    # used by one at a time: the pool gives each connection to one read.
    conn = _connect(path, check_same_thread=False)
    conn.execute("PRAGMA query_only = ON")
    conn.execute("PRAGMA cache_size = -8000")      # 8 MB of pages, kept between reads
    return conn


def _return_reader(path: Path, conn: sqlite3.Connection) -> None:
    with _read_pool_lock:
        idle = _read_pool.setdefault(str(path), [])
        if len(idle) < _READ_POOL_MAX:
            idle.append(conn)
            return
    conn.close()


def close_readers() -> None:
    with _read_pool_lock:
        pools = list(_read_pool.values())
        _read_pool.clear()
    for idle in pools:
        for conn in idle:
            try:
                conn.close()
            except sqlite3.Error:
                pass


# Restoring a backup swaps the database file under a running server, so everything that touches it passes through here:
# while paused, new work is refused in words, and work already going on is waited for.
_gate = threading.Condition()
_in_use = 0
_paused: Optional[str] = None


def _enter() -> None:
    global _in_use
    with _gate:
        if _paused:
            raise StartupProblem("restoring", _paused)
        _in_use += 1


def _leave() -> None:
    global _in_use
    with _gate:
        _in_use -= 1
        _gate.notify_all()


def pause(reason: str) -> None:
    global _paused
    with _gate:
        _paused = reason


def resume() -> None:
    global _paused
    with _gate:
        _paused = None


@contextmanager
def not_during_a_restore() -> Iterator[None]:
    """For work in several transactions that mustn't carry on in another database. Between them it holds nothing, and it can
    sleep for longer than a restore takes. A restore that begins meanwhile waits for this to end, which is soon: the next
    transaction is refused, like all new work."""
    _enter()
    try:
        yield
    finally:
        _leave()


def wait_until_idle(seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    with _gate:
        while _in_use:
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            _gate.wait(left)
    return True


# Who has the write lock through db(), by database file. SQLite only says that someone does.
_writing: dict[str, tuple[threading.Thread, float, bool]] = {}
_writing_lock = threading.Lock()


class _Turns:
    """Whoever asks first writes first. SQLite only has each waiting write try again every 100 ms or so, whoever was there before: against
    an upload that saves batch after batch, one write waited eight seconds on a slow computer. Only an order: the lock itself is
    SQLite's, which other processes and the few writes outside db() take as before, and so does a write whose turn didn't come in time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._waiting: deque[threading.Event] = deque()
        self._taken = False

    def take(self, seconds: float) -> bool:
        with self._lock:
            if not self._taken:
                self._taken = True
                return True
            if seconds <= 0:
                return False
            mine = threading.Event()
            self._waiting.append(mine)
        try:
            if mine.wait(seconds):
                return True
        except BaseException:       # stopped by hand: its turn is never given to nobody
            if not self._leave_line(mine):
                self.give()
            raise
        return not self._leave_line(mine)

    def _leave_line(self, mine: threading.Event) -> bool:
        """False when its turn came just now."""
        with self._lock:
            if mine.is_set():
                return False
            self._waiting.remove(mine)
            return True

    def give(self) -> None:
        with self._lock:
            if self._waiting:
                self._waiting.popleft().set()
            else:
                self._taken = False


_turns: dict[str, _Turns] = {}


def _where(thread: threading.Thread) -> str:
    """What a thread is doing right now: the app's own lines on its stack, innermost first. Names and line numbers only."""
    frame = sys._current_frames().get(thread.ident or 0)
    lines = []
    while frame and len(lines) < 4:
        module = frame.f_globals.get("__name__", "")
        if module.startswith("app.") and module != __name__:
            lines.append(f"{module}:{frame.f_lineno} {frame.f_code.co_name}")
        frame = frame.f_back
    return " < ".join(lines) or "somewhere outside the app's own code"


def _take_write_lock(conn: sqlite3.Connection, path: Path, wait_ms: Optional[int] = None) -> tuple[threading.Thread, float, bool]:
    """BEGIN IMMEDIATE when it's this write's turn, noting who has the lock; _let_go takes the note away and lets the next one go. If it
    gives up, the log says how long it waited and who has the lock: the error alone never led to the cause of one. With ``wait_ms``,
    for a write that may be left out, it doesn't."""
    started = time.monotonic()
    before = _writing.get(str(path))
    if before and before[0] is threading.current_thread():      # it would wait for itself, and everything else with it, until it gave up
        raise RuntimeError("A write inside another one: give it the connection that's open instead.")
    most = BUSY_TIMEOUT_MS if wait_ms is None else wait_ms
    turns = _turns.setdefault(str(path), _Turns())
    turn = turns.take(most / 1000)
    try:
        # What the wait for the turn has left. Never nothing at all, as what took the lock may be about to let go of it.
        left = most - int((time.monotonic() - started) * 1000)
        conn.execute(f"PRAGMA busy_timeout = {max(left, min(most, 100))}")
        conn.execute("BEGIN IMMEDIATE")
    except BaseException as exc:
        if turn:
            turns.give()
        if not isinstance(exc, sqlite3.OperationalError):
            raise
        quiet = wait_ms is not None
        if is_busy(exc) and not quiet:
            now = time.monotonic()
            holder = _writing.get(str(path))
            if holder:
                thread, since, _ = holder
                who = (f"{thread.name} has held it for {now - since:.1f} s"
                       f"{'' if holder is before else ', and another write had it before that'}. It's at {_where(thread)}")
            else:
                who = ("no write through db() holds it now"
                       f"{', though one did when the wait began' if before else ''}: a checkpoint, maintenance or another process may")
            log.warning("Gave up writing after waiting %.1f s for the database's write lock: %s", now - started, who)
        raise
    note = (threading.current_thread(), time.monotonic(), turn)
    with _writing_lock:
        _writing[str(path)] = note
    return note


def _let_go(path: Path, note: tuple[threading.Thread, float, bool]) -> None:
    with _writing_lock:
        if _writing.get(str(path)) is note:      # else the next writer has the lock already, and has said so
            _writing.pop(str(path), None)
    if note[2]:
        _turns[str(path)].give()


@contextmanager
def db(*, wait_ms: Optional[int] = None) -> Iterator[sqlite3.Connection]:
    """Yields a connection wrapped in a transaction (committed on success). ``wait_ms``: see note_if_free, its only use.

    Transactions start IMMEDIATE (write lock up front). Most blocks read and then write, and a
    deferred transaction that read an older snapshot cannot be upgraded to a writer once another
    connection has committed: SQLite fails that instantly with "database is locked", bypassing the
    busy timeout. Taking the lock first makes concurrent writers wait their turn instead. In WAL
    mode readers outside a transaction are never blocked.
    """
    path = config.db_path()
    _enter()
    try:
        ensure_migrated(path)
        conn = _writer(path)
    except BaseException:
        _leave()
        raise
    note = None
    try:
        note = _take_write_lock(conn, path, wait_ms=wait_ms)
        yield conn
        conn.execute("COMMIT")
        big = conn.total_changes >= _BIG_WRITE
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        try:
            conn.close()
        finally:        # whatever happens to the connection, the next write gets its turn
            if note:
                _let_go(path, note)
            _leave()
    if big:
        # Right after letting go of the lock it has the best chance of a checkpoint: from another thread it kept losing
        # to the next batch and the log reached gigabytes. And what fills the log waits for it to empty; a small
        # write never waits for this.
        checkpoint_if_large(path, wait_seconds=1.0)


def note_if_free(sql: str, params: tuple[Any, ...]) -> bool:
    """One small write that the next request can do as well, such as when someone was last here. Every request passes
    through these, so none of them may wait: while something else is writing it's left out (False). Waiting its turn, it
    held up every part of a page behind a phone's upload, and failed the page after BUSY_TIMEOUT_MS."""
    try:
        with db(wait_ms=0) as conn:
            conn.execute(sql, params)
        return True
    except sqlite3.OperationalError as exc:
        if not is_busy(exc):
            raise
        return False


@contextmanager
def read() -> Iterator[sqlite3.Connection]:
    """A connection for queries that only read. It takes a consistent snapshot without the write lock, so in WAL mode
    it never waits for the writer or other readers, and page requests run side by side. Writes are refused."""
    path = config.db_path()
    _enter()
    try:
        ensure_migrated(path)
        conn = _take_reader(path)
    except BaseException:
        _leave()
        raise
    done = False
    try:
        conn.execute("BEGIN")
        yield conn
        conn.execute("COMMIT")
        done = True
    finally:
        if done:
            _return_reader(path, conn)
        else:
            try:
                conn.close()          # closing ends any transaction left open
            except sqlite3.Error:
                pass
        _leave()


def _make_private(path: Path) -> None:
    """Health records: only this account may read the database (SQLite gives its -wal and -shm files the same
    permissions) and, when it's the usual data folder, that folder and what's in it."""
    from app.core import encryption

    encryption.make_private(path)


def ensure_migrated(path: Optional[Path] = None) -> None:
    path = path or config.db_path()
    if str(path) in _migrated_paths:        # first as it's asked for: finding where it really is takes longer than a short read
        return
    key = str(path.resolve())
    if key in _migrated_paths:
        if path.is_absolute():
            _migrated_paths.add(str(path))
        return
    with _migrate_lock:
        if key in _migrated_paths:
            return
        conn = None
        try:
            new = not path.exists() or path.stat().st_size == 0
            conn = _connect(path, create=True)
            _make_private(path)
            if new:     # has to be chosen before the first table; an existing file gets it from maintenance.reclaim
                conn.execute("PRAGMA auto_vacuum = INCREMENTAL")
            _use_wal(conn)
            _run_migrations(conn, path)
        except sqlite3.Error as exc:
            raise unusable(exc, path) from exc
        finally:
            if conn:
                conn.close()
        _migrated_paths.add(key)


def reset_migration_cache() -> None:
    _migrated_paths.clear()
    close_readers()


def unusable(exc: sqlite3.Error, path: Path) -> StartupProblem:
    if is_damage(exc) and is_encrypted(path):
        # A wrong key and a damaged first page look the same: either way that page doesn't check out.
        from app.core import security
        log.error("%s can't be opened with this key: %s", path, exc)
        return StartupProblem("key", "Your records are encrypted, and the key on this computer doesn't open them, or the database "
                                     f"file at {path} is damaged. {security.ENCRYPTED_KEY_ADVICE}")
    if is_damage(exc):
        log.error("%s can't be read: %s", path, exc)
        return StartupProblem("damaged", f"The database file at {path} is damaged and can't be opened. It hasn't been changed "
                                         f"or moved. Restore it with `syntropy-health restore BACKUP-FILE`{_copy_hint(path)}, then start Syntropy Health again.")
    log.error("%s can't be used: %s", path, exc)
    return StartupProblem("unavailable", unavailable_text(exc, path))


def unavailable_text(exc: sqlite3.Error, path: Path) -> str:
    advice = ("Check that the data folder and its disk are there, that the disk has room and that this account may write "
              "to that folder, then start it again." if isinstance(exc, sqlite3.OperationalError) else
              f"The file isn't damaged as far as this shows. Install the latest version from {RELEASES_URL}, or report this there.")
    return f"Syntropy Health can't use its database at {path}: {exc}. {advice}"


def same_owner(target: Path, like: Path) -> None:
    """Run as root (the updater, or an older install's command), what's made here must stay usable by the service's
    account. Some file systems don't do ownership at all, and that's fine."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        try:
            owner = like.stat()
            os.chown(target, owner.st_uid, owner.st_gid, follow_symlinks=False)
        except OSError as exc:
            log.warning("Couldn't give %s to the owner of %s: %s", target, like, exc)


def _copy_hint(path: Path) -> str:
    copies = pre_upgrade_copies(path)
    return f", or from the copy made before the last upgrade ({copies[0]['path']})" if copies else ""


def _use_wal(conn: sqlite3.Connection) -> None:
    """Changing the journal needs the file to itself, and that wait doesn't honor the busy timeout."""
    deadline = time.monotonic() + _UPGRADE_WAIT_SECONDS
    while True:
        try:
            if conn.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                conn.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError as exc:
            if not is_busy(exc) or time.monotonic() > deadline:
                raise
            time.sleep(0.1)


def _migration_files() -> list[tuple[int, Path]]:
    return sorted((int(f.name.split("_", 1)[0]), f) for f in MIGRATIONS_DIR.glob("*.sql"))


def newest_schema() -> int:
    return _migration_files()[-1][0]


def refuse_if_newer(version: int, newest: int) -> None:
    if version > newest:
        raise StartupProblem("too_new", f"This data was last used by a newer version of Syntropy Health (its database is at "
                                        f"version {version}; this version knows up to {newest}). Nothing has been changed. "
                                        f"Install the latest version from {RELEASES_URL} and start it again.")


def _begin_upgrade(conn: sqlite3.Connection) -> None:
    deadline = time.monotonic() + _UPGRADE_WAIT_SECONDS
    while True:
        try:
            conn.execute("BEGIN IMMEDIATE")
            return
        except sqlite3.OperationalError as exc:
            if not is_busy(exc) or time.monotonic() > deadline:
                raise
            log.info("Waiting for another Syntropy Health process using the database")


def _run_migrations(conn: sqlite3.Connection, path: Path) -> None:
    """Every pending migration in one transaction, under the write lock from before anything is read: another process
    waits here, then finds the work done. The copy is taken under that lock too, so only one of them takes it."""
    files = _migration_files()
    newest = files[-1][0]
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    refuse_if_newer(version, newest)
    if version == newest:
        return
    _begin_upgrade(conn)
    copy = None
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        refuse_if_newer(version, newest)
        pending = [(num, f) for num, f in files if num > version]
        if pending and conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
            copy = _copy_before_upgrade(path, version, newest)
        for num, f in pending:
            log.info("Applying migration %s", f.name)
            for statement in _split_sql(f.read_text(encoding="utf-8")):
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {num}")
        conn.execute("COMMIT")
    except BaseException as exc:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        if isinstance(exc, sqlite3.Error) and copy and not is_busy(exc):
            log.exception("The upgrade from database version %s failed", version)
            raise StartupProblem("upgrade_failed", f"Syntropy Health couldn't upgrade its database, so it has been left "
                                                   f"unchanged. A copy from before the attempt is at {copy}. Install the "
                                                   f"previous version, or report this at {RELEASES_URL}.") from exc
        raise


def _copy_before_upgrade(path: Path, version: int, newest: int) -> Path:
    """An online copy beside the database, or StartupProblem: without one, a migration that's valid SQL and wrong would
    leave no way back. If encrypting the database has just left one at this same version, that will do."""
    folder = path.parent / PRE_UPGRADE_DIR
    if str(path) in _just_copied and _just_copied[str(path)][0] == version and _just_copied[str(path)][1].exists():
        return _just_copied.pop(str(path))[1]
    try:
        copy = _save_copy(path, folder, version)
    except (OSError, sqlite3.Error) as exc:
        log.exception("Couldn't copy the database before upgrading it")
        raise StartupProblem("no_copy", f"Syntropy Health needs to upgrade its database and keeps a copy first, but couldn't "
                                        f"make one in {folder}: {exc}. Nothing has been changed. Free up some disk space "
                                        "and start it again.") from exc
    log.warning("Saved a copy of the database to %s before upgrading it from version %s to %s", copy, version, newest)
    _prune_copies(folder)
    return copy


def _file_size(conn: sqlite3.Connection) -> int:
    """SQLCipher answers the page size as text, where SQLite answers a number."""
    return int(conn.execute("PRAGMA page_count").fetchone()[0]) * int(conn.execute("PRAGMA page_size").fetchone()[0])


def _save_copy(path: Path, folder: Path, version: int) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    src = open_connection(path)
    try:
        needed = _file_size(src)
        free = shutil.disk_usage(folder).free
        if free < needed + _COPY_MARGIN:
            raise StartupProblem("no_copy", f"Syntropy Health needs to upgrade its database and keeps a copy first, but there "
                                            f"isn't room in {folder}: it needs about {_mb(needed + _COPY_MARGIN)} and "
                                            f"{_mb(free)} is free. Nothing has been changed. Free up some disk space and "
                                            "start it again.")
        if os.name != "nt":
            folder.chmod(0o700)
        same_owner(folder, path)
        final = folder / f"syntropy-v{version}-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}.db"
        tmp = final.with_name(final.name + ".tmp")
        os.close(os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600))
        try:
            dst = sqlite3.connect(str(tmp))
            try:
                if is_encrypted(path):      # the copy is as private as what it's a copy of
                    from app.core import security
                    use_key(dst, security.database_key())
                src.backup(dst)
                if dst.execute("PRAGMA user_version").fetchone()[0] != version or _file_size(dst) < needed:
                    raise sqlite3.DatabaseError("the copy doesn't match the database")
            finally:
                dst.close()
            with open(tmp, "rb+") as fh:
                os.fsync(fh.fileno())
            same_owner(tmp, path)
            os.replace(tmp, final)
        finally:
            for leftover in (tmp, Path(f"{tmp}-wal"), Path(f"{tmp}-shm")):
                leftover.unlink(missing_ok=True)
    finally:
        src.close()
    return final


def _mb(size: int) -> str:
    return f"{size / 1024 / 1024:,.0f} MB"


def _prune_copies(folder: Path) -> None:
    """A failed upgrade retried at every start copies the same version again: that mustn't push out older ones."""
    newest_of: dict[int, tuple[str, Path]] = {}
    for f in folder.iterdir():
        match = _COPY_NAME.match(f.name)
        if not match:
            if f.name.endswith((".tmp", ".tmp-wal", ".tmp-shm")):
                f.unlink(missing_ok=True)
            continue
        version, stamp = int(match[1]), match[2]
        if version not in newest_of or stamp > newest_of[version][0]:
            if version in newest_of:
                newest_of[version][1].unlink(missing_ok=True)
            newest_of[version] = (stamp, f)
        else:
            f.unlink(missing_ok=True)
    for version in sorted(newest_of, reverse=True)[PRE_UPGRADE_KEPT:]:
        newest_of[version][1].unlink(missing_ok=True)


WINDOWS = os.name == "nt"
_REPLACE_WAITS = (0.1, 0.2, 0.5, 1.0, 2.0, 3.0, 3.0)


def _given_a_moment(what: Path, step: Callable[[], None]) -> None:
    """On Windows, whatever opened a file just after it was written or let go of (an antivirus scanner, the search indexer, a
    connection still closing) can hold it, and Windows refuses to move or remove it until that lets go. Seen on CI, encrypting
    at start-up, restoring and putting a database back. A connection of our own that's kept for reuse would hold it for good,
    so those are closed. Elsewhere a refusal is the folder's permissions, and waiting wouldn't change it."""
    for wait in _REPLACE_WAITS:
        try:
            return step()
        except PermissionError:
            if not WINDOWS:
                raise
            log.info("%s is in use for a moment, so it's being tried again", what)
            close_readers()
            time.sleep(wait)
    step()


def replace_file(source: Path, target: Path) -> None:
    """os.replace, given a moment on Windows."""
    _given_a_moment(source, lambda: os.replace(source, target))


def remove_file(path: Path) -> None:
    """Gone when this returns, given a moment on Windows. One that isn't there is fine."""
    _given_a_moment(path, lambda: path.unlink(missing_ok=True))


def remove_folder(path: Path) -> None:
    """Gone with what's in it when this returns, given a moment on Windows. One that isn't there is fine."""
    def remove() -> None:
        with suppress(FileNotFoundError):
            shutil.rmtree(path)
    _given_a_moment(path, remove)


def restore_pre_upgrade(since: float, path: Optional[Path] = None) -> Optional[Path]:
    """Puts back the copy made by an upgrade after ``since``, for a release that won't start. The server must be stopped.
    The files it replaces are kept, in pre-upgrade/replaced-*. Root may ask for it, and the data's owner does it. An OSError
    means the database is still as it was, or says which file has to be moved back.

    A full disk is often why the release didn't start, and only root may have a little room left on one. So this needs none:
    whatever takes room is tried, and there's a way without it that only moves files."""
    path = path or config.db_path()
    copy = as_account.run(as_account.owner_of(path.parent, path), lambda: _put_back_pre_upgrade(since, path))
    return Path(copy) if copy else None


def _no_room(exc: OSError) -> bool:
    return exc.errno in (errno.ENOSPC, errno.EDQUOT)


def _second_copy(copy: Path, target: Path) -> bool:
    """Whether there was room for one."""
    try:
        os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
        shutil.copyfile(copy, target)
        with open(target, "rb+") as fh:
            os.fsync(fh.fileno())
        return True
    except OSError as exc:
        target.unlink(missing_ok=True)      # the room it did take may be all there is for what comes next
        if not _no_room(exc):
            raise
        log.warning("No room to copy %s, so moving it into place instead", copy)
        return False


def _place_for_replaced(folder: Path) -> Callable[[str], Path]:
    """Where a file that's being replaced goes, by its name: a folder of their own or, with no room for one, beside the copies."""
    aside = folder / f"replaced-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}"
    try:
        aside.mkdir(mode=0o700, exist_ok=True)
        return lambda name: aside / name
    except OSError as exc:
        if not _no_room(exc):
            raise
        return lambda name: folder / f"{aside.name}-{name}"


def _put_back_pre_upgrade(since: float, path: Path) -> Optional[str]:
    copies = [c for c in pre_upgrade_copies(path) if c["created_at"] >= math.floor(since)]     # names are to the second
    if not copies:
        return None
    copy = Path(copies[0]["path"])
    restoring = path.with_name(f"{path.name}.restoring")
    try:
        source = restoring
        if not _second_copy(copy, restoring):
            source = copy
            if os.name != "nt":
                with suppress(OSError):
                    copy.chmod(0o600)
        aside = _place_for_replaced(copy.parent)
        moved = []
        try:
            for f in (path, Path(f"{path}-wal"), Path(f"{path}-shm")):
                if f.exists():
                    replace_file(f, aside(f.name))
                    moved.append(f)
            replace_file(source, path)
        except OSError as exc:
            left = []
            for f in moved:     # with no database here at all, the next start would make an empty one
                try:
                    replace_file(aside(f.name), f)
                except OSError as also:
                    log.error("Couldn't move %s back from %s: %s", f, aside(f.name), also)
                    left.append(f"{aside(f.name)} belongs at {f}")
            if left:
                raise OSError(f"{exc}. Not everything could be moved back either: {', and '.join(left)}") from exc
            raise
    finally:
        try:
            remove_file(restoring)
        except OSError as exc:      # the next time writes over it
            log.warning("Couldn't remove %s: %s", restoring, exc)
    log.warning("Put the database back from %s; what it replaced is at %s", copy, aside(path.name))
    return str(copy)


def to_the_millisecond(at: float) -> str:
    """How the name of a copy kept from before a restore begins, so that the names say which is older."""
    return f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime(at))}-{int(at % 1 * 1000):03d}-"


def discard_pre_upgrade_copies(path: Optional[Path] = None, *, begun: Optional[float] = None) -> None:
    """When someone's data is deleted, it has to go from the copies kept here too, and soon from the log and free space.
    ``begun``: when the delete did, if it was interrupted. A copy a restore has made since stays: that restore brought in the
    half-deleted data, so what it kept isn't what was being deleted."""
    parent = (path or config.db_path()).parent
    waiting = [f for f in parent.iterdir() if f.name.startswith(WAITING_COPY_PREFIXES)]
    before_restores = parent / PRE_RESTORE_DIR
    if begun is not None and before_restores.is_dir():
        kept = [f for f in before_restores.iterdir() if f.name < to_the_millisecond(begun)]
    else:
        kept = [before_restores]
    for folder in (parent / PRE_UPGRADE_DIR, *kept, *waiting):
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
    note_deleted()


def pre_upgrade_copies(path: Optional[Path] = None) -> list[dict[str, Any]]:
    """The copies kept from before upgrades, newest first. When each was made is in its name (UTC, to the second), which
    nothing changes: encrypting a copy where it lies (app.core.encryption.finish_up) writes a new file in its place."""
    folder = (path or config.db_path()).parent / PRE_UPGRADE_DIR
    out = []
    for f in folder.glob("*.db") if folder.is_dir() else []:
        if match := _COPY_NAME.match(f.name):
            try:
                made = float(calendar.timegm(time.strptime(match[2], "%Y%m%d-%H%M%S")))
            except ValueError:
                continue
            info = f.stat()
            out.append({"path": str(f), "version": int(match[1]), "created_at": made, "size_bytes": info.st_size})
    return sorted(out, key=lambda c: (-c["created_at"], -c["version"]))


def _split_sql(script: str) -> list[str]:
    """Splits a migration script into statements (no triggers/procedures are used)."""
    statements, buf = [], []
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            continue
        buf.append(line)
        if stripped.endswith(";"):
            statements.append("\n".join(buf))
            buf = []
    if buf:
        statements.append("\n".join(buf))
    return statements


# ---------------------------------------------------------------------------
# Long rewrites
# ---------------------------------------------------------------------------

BATCH_TARGET_SECONDS = 0.25
BATCH_MAX = 100_000
_pace: dict[str, int] = {}      # for work that comes again and again, the size its last batch ended up with


def write_in_batches(step: Callable[[sqlite3.Connection, Any, int], Any], *, cursor: Any = None, size: int = 1000,
                     pause: Optional[float] = None, should_stop: Optional[Callable[[], bool]] = None, pace: str = "",
                     target: Optional[float] = None) -> Any:
    """The one way to rewrite a lot of rows: each batch is its own transaction, sized to hold the write lock for a
    fraction of a second, with a gap after it so phone uploads and page saves get their turn. Never on the event loop.

    ``step(conn, cursor, size)`` does up to ``size`` rows in the open transaction and returns where to carry on next, or
    ``None`` when there's nothing left. ``size`` adapts to how long batches take. A batch that raises is rolled back and
    the exception comes out here, so what earlier batches did stays done: make steps safe to run again from their cursor.
    Returns ``None`` when finished, or the cursor to resume from if ``should_stop`` ended it first.

    ``pace`` names work that comes in pieces, such as a phone's upload: each starts with what the last one learned. One that's a
    single batch never got to use it, and on a slow computer every upload of a first sync kept the lock for over three seconds.
    ``target`` is how long a batch should take, where more of them cost more."""
    target = target or BATCH_TARGET_SECONDS
    size = min(size, _pace.get(pace, size))
    while not (should_stop and should_stop()):
        with db() as conn:
            started = time.monotonic()      # waiting for the lock doesn't count
            cursor = step(conn, cursor, size)
        held = time.monotonic() - started
        if held > 2 * target:
            size = max(1, int(size * target / held))
        elif held < target / 2 and cursor is not None:      # a last one with little in it says nothing about a full one
            size = min(BATCH_MAX, size * 2)
        if pace:
            _pace[pace] = size
        if cursor is None:
            return None
        checkpoint_if_large()
        # What waits for its turn has gone in between already. Another process tries again every 100 ms or so, and needs to find the lock
        # free; and pages being read meanwhile get the processor.
        time.sleep(pause if pause is not None else max(0.12, held / 2))
    return cursor


# ---------------------------------------------------------------------------
# Keeping the file healthy (the thread that uses these is in app.core.maintenance)
# ---------------------------------------------------------------------------

_deleted = threading.Event()


def note_deleted() -> None:
    """Something was permanently deleted: until the log is emptied (maintenance.reclaim, within seconds) it's still in there."""
    _deleted.set()


def take_deleted() -> bool:
    if _deleted.is_set():
        _deleted.clear()
        return True
    return False


CHECKPOINT_TRY_MS = 50      # how long one try at emptying the log may keep the write lock while a reader finishes
CHECKPOINT_GAP = 0.15       # between tries: a writer waiting on SQLite's busy handler retries every 100 ms or so


def checkpoint(path: Optional[Path] = None, wait_seconds: float = 2.0) -> bool:
    """Moves the write-ahead log into the database and empties it. True if it did; if writers or readers are busy
    (``wait_seconds``), the next try will. Most of the copying happens first, without holding up writers.

    Emptying the log takes the write lock, and SQLite keeps it for as long as it then waits for a reader to finish. Asked
    to wait the whole of ``wait_seconds`` in one go, a single read left open kept every write waiting that long (a save
    behind two of these in a row waited 3.3 s in a test on Windows, 2026-12-01). So each try waits only a moment, and
    the lock is free between tries."""
    path = path or config.db_path()
    deadline = time.monotonic() + wait_seconds
    try:
        conn = open_connection(path, timeout=wait_seconds)
    except (sqlite3.Error, StartupProblem):
        return False
    try:
        conn.execute(f"PRAGMA busy_timeout = {max(0, min(CHECKPOINT_TRY_MS, int(wait_seconds * 1000)))}")
        conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
        while conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] != 0:
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            time.sleep(min(CHECKPOINT_GAP, left))
        return True
    except sqlite3.Error as exc:
        log.info("Couldn't check-point the database right now: %s", exc)
        return False
    finally:
        conn.close()


def checkpoint_if_large(path: Optional[Path] = None, wait_seconds: float = 2.0) -> bool:
    path = path or config.db_path()
    try:
        if Path(f"{path}-wal").stat().st_size <= WAL_LIMIT:
            return False
    except OSError:
        return False
    return checkpoint(path, wait_seconds)



def probe(path: Path) -> dict[str, Any]:
    """Reads the database and starts a write that changes nothing, on a connection of its own that doesn't wait: a long
    write in progress is "busy", not a failure. BEGIN IMMEDIATE alone isn't enough, since on a read-only file SQLite
    quietly makes it a read. The statement that matches no rows writes no pages, so this leaves the disk alone."""
    out: dict[str, Any] = {"journal_mode": None, "schema_version": None, "database": "ok"}
    wait = 0 if _writing.get(str(path)) else 200       # this server is writing right now: that says it
    conn = open_connection(path, timeout=wait / 1000)
    try:
        conn.execute(f"PRAGMA busy_timeout = {wait}")
        out["journal_mode"] = conn.execute("PRAGMA journal_mode").fetchone()[0]
        out["schema_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
        conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE app_settings SET updated_at = updated_at WHERE 0")
        conn.execute("ROLLBACK")
    except sqlite3.OperationalError as exc:
        if is_busy(exc):
            out["database"] = "busy"
        elif error_code(exc) == sqlite3.SQLITE_READONLY:
            out["database"] = "read-only"
        else:
            raise
    finally:
        conn.close()
    return out


def snapshot(dest: Path, path: Optional[Path] = None) -> None:
    """A consistent copy of the database made while it's in use, read back before anyone relies on it. VACUUM INTO, like
    SQLite's backup API, takes no write lock; unlike it, it leaves free space behind, so what was deleted isn't carried
    into the copy. The copy has the same key as the database. A damaged file raises StartupProblem: a backup that looks
    fine and isn't is worse than none."""
    path = path or config.db_path()
    _enter()
    try:
        src = open_connection(path)
        os.close(os.open(dest, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600))     # the empty file it may write into, and private
        dst = None
        try:
            try:
                src.execute("VACUUM INTO ?", (str(dest),))
                dst = open_copy(dest)
                found = "; ".join(r[0] for r in dst.execute("PRAGMA quick_check(5)").fetchall())
            except sqlite3.DatabaseError as exc:
                if not is_damage(exc):
                    raise
                found = str(exc)
            if found != "ok":
                raise StartupProblem("damaged", f"The backup was stopped because the database file at {path} has damage ({found[:200]}), "
                                                "so the copy couldn't be relied on. Keep your older backups: they may be the "
                                                "last good copies.") from sqlite3.DatabaseError(found)
        finally:
            if dst:
                dst.close()
            src.close()
    finally:
        _leave()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def new_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex[:20]
    return f"{prefix}_{raw}" if prefix else raw


def row_to_dict(row: Optional[sqlite3.Row], json_fields: Iterable[str] = ()) -> Optional[dict[str, Any]]:
    if row is None:
        return None
    d = dict(row)
    for f in json_fields:
        raw = d.pop(f, None)
        key = f[:-5] if f.endswith("_json") else f
        if raw:
            try:
                d[key] = json.loads(raw)
            except (TypeError, ValueError):
                d[key] = None
        else:
            d[key] = None
    return d


def rows_to_dicts(rows: Iterable[sqlite3.Row], json_fields: Iterable[str] = ()) -> list[dict[str, Any]]:
    fields = list(json_fields)
    return [row_to_dict(r, fields) for r in rows]  # type: ignore[misc]


def finite(value: Any) -> Any:
    """Replaces NaN/Infinity (not valid JSON) with None, recursively."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [finite(v) for v in value]
    return value


def dumps(value: Any) -> Optional[str]:
    """JSON for storage. NaN/Infinity become null: they are not valid JSON and would break API responses."""
    if value is None:
        return None
    return json.dumps(finite(value), separators=(",", ":"), default=str)


def audit(conn: sqlite3.Connection, actor: str, action: str, detail: Any = None, profile_id: Optional[str] = None) -> None:
    if actor == "user":         # the account signed in for this request
        from app.core import context
        actor = context.actor()
    conn.execute(
        "INSERT INTO audit_log(at, actor, action, profile_id, detail) VALUES (?, ?, ?, ?, ?)",
        (time.time(), actor, action, profile_id, detail if isinstance(detail, str) or detail is None else dumps(detail)),
    )
