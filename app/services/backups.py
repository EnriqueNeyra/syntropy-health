"""
Backups and restoring them. One kind of backup, from Settings, the command line and the schedule alike: a zip holding
manifest.json, syntropy.db (a consistent copy taken while the server runs), secret.key and uploads, so it brings back
everything on any computer, sign-ins included. It's encrypted with a passphrase (``app.services.backup_file``) unless
someone explicitly chooses otherwise. Inside that, the database is encrypted too and the key is alongside it, so the
passphrase alone restores it, wherever the key lives on this computer. A backup someone asked to have unencrypted holds an
ordinary SQLite database instead, so that it never needs a key to read.

Restoring is two steps. ``check`` unpacks a file into a private folder and tests everything without touching anything
else; ``apply`` then swaps it in, keeps what it replaces in ``pre-restore/``, and puts that back if the result doesn't
start. Older backups still work: a zip without a manifest, and a bare database as Settings used to download (which needs
the key from elsewhere, and says so). Their unencrypted database is encrypted on its way in.
"""

from __future__ import annotations

import calendar
import errno
import json
import logging
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
import zipfile
import zlib
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterable, Optional, Union

from app.core import config, db, encryption, keystore, maintenance, private_files, security, settings
from app.services import backup_file, restored_access
from app.store import accounts, imaging, imaging_objects
from app.services.backup_file import BackupFileError, Damaged, SealKey
from app.core.sqlite import sqlite3

log = logging.getLogger("syntropy.backups")

FORMAT = 2              # 2: the database inside is encrypted. A plain zip's isn't, and it stays 1 for older versions to read.
PLAIN_FORMAT = 1
SEALED_SUFFIX = ".syntropy"
PLAIN_SUFFIX = ".zip"
NAME_PREFIX = "syntropy-backup-"
LAST_KEY = "backup.last"
SAFETY_COPIES_KEPT = 2
_UNFINISHED = "unfinished.json"     # in a safety copy, for as long as it holds something that belongs in the data folder
_FINISHED = "finished"               # beside it, when it couldn't be removed though everything is where it belongs
_SINCE = "-since"       # ends the name of a copy of what was used between a restore that didn't finish and the next try
_WORK_PREFIX = ".backup-work-"
_DOWNLOAD_PREFIX, _RESTORE_PREFIX = db.WAITING_COPY_PREFIXES
_STAGED_LIFETIME = 3600
DOWNLOAD_GRACE = 300.0
WORK_LIFETIME = 6 * 3600
_MARGIN = 16 * 1024 * 1024
_SQLITE_MAGIC = b"SQLite format 3\0"
# Files on their way into an import, gone once it's processed: restored, nothing would ever finish them or clear them.
_TRANSIENT_UPLOAD = "upload_"

_lock = threading.Lock()
_staged: dict[str, "Staged"] = {}
_downloads: dict[str, dict[str, Any]] = {}


class BackupProblem(Exception):
    """Why a backup or restore can't go ahead, in words for the person."""


class NothingHere(BackupProblem):
    """Pointed at a folder with no records in it: an empty backup that looks like a real one is worse than an error."""


class NoRoom(BackupProblem):
    """`folder`'s disk is too full."""

    def __init__(self, folder: Path, message: str) -> None:
        super().__init__(message)
        self.folder = folder


class CheckExpired(BackupProblem):
    def __init__(self) -> None:
        super().__init__("That check has expired. Choose the backup again.")


def validate_passphrase(passphrase: Optional[str]) -> str:
    if not passphrase or len(passphrase) < backup_file.MIN_PASSPHRASE:
        raise BackupProblem(f"Choose a passphrase of at least {backup_file.MIN_PASSPHRASE} characters.")
    return passphrase


def key_source() -> str:
    """Where this computer's encryption key lives: ``setting`` is one chosen by hand, in the environment or a key file. Any
    key the data relies on counts, wherever it was found: a backup without it can't be opened anywhere else."""
    if security.explicit_source():
        return "setting"
    if security.key_in_use():
        return "file"
    return "none"


def _private_folder(prefix: str) -> Path:
    data = config.data_dir()
    folder = Path(tempfile.mkdtemp(dir=data, prefix=prefix))       # 0700, on the disk that has room for a copy of the database
    db.same_owner(folder, data)
    return folder


def clean_leftovers() -> None:
    """What a crash left behind in the data folder may hold everything in the clear. Nothing in use is this old."""
    now = time.time()
    data = config.data_dir()
    for folder in data.iterdir():
        if not folder.is_dir():
            continue
        limit = WORK_LIFETIME if folder.name.startswith(_WORK_PREFIX) else (
            _STAGED_LIFETIME if folder.name.startswith((_DOWNLOAD_PREFIX, _RESTORE_PREFIX)) else None)
        try:
            if limit is not None and now - folder.stat().st_mtime > limit:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass
    with _lock:
        for token, item in list(_downloads.items()):
            if now - item["created_at"] > _STAGED_LIFETIME or not Path(item["path"]).exists():
                del _downloads[token]
        for staged_id, staged in list(_staged.items()):
            if now - staged.created_at > _STAGED_LIFETIME or not staged.folder.exists():
                del _staged[staged_id]


# ---------------------------------------------------------------------------
# What's in a database
# ---------------------------------------------------------------------------

def _count(conn: sqlite3.Connection, table: str) -> int:
    """An older backup may not have every table yet."""
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    except sqlite3.OperationalError:
        return 0


def _describe(conn: sqlite3.Connection) -> dict[str, Any]:
    """Counting samples reads an index, about a second per million rows: fine for something this rare."""
    names = [r[0] for r in conn.execute("SELECT name FROM profiles ORDER BY is_default DESC, created_at")]
    try:
        accounts = [{"name": r[0], "has_password": bool(r[1]), "owner": r[2] == "owner"} for r in conn.execute(
            "SELECT p.name, a.password_hash, a.role FROM accounts a JOIN profiles p ON p.id = a.profile_id ORDER BY a.created_at")]
    except sqlite3.OperationalError:
        accounts = []
    setup = conn.execute("SELECT value FROM app_settings WHERE key = 'setup.completed'").fetchone()
    return {"people": names, "accounts": accounts, "setup_completed": bool(setup and json.loads(setup[0])),
            "counts": {"people": len(names), "sources": _count(conn, "connections"), "records": _count(conn, "clinical_records"),
                       "samples": _count(conn, "biometric_samples"), "workouts": _count(conn, "workouts"),
                       "journal": _count(conn, "health_events"), "chats": _count(conn, "chats"), "scans": _count(conn, "imaging_studies")}}


def _plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def holds_text(info: dict[str, Any]) -> str:
    counts = info["counts"]
    return ", ".join((_plural(counts["people"], "person") if counts["people"] == 1 else f"{counts['people']:,} people",
                      _plural(counts["records"], "record"), _plural(counts["samples"], "wearable sample"),
                      *([_plural(counts["scans"], "scan")] if counts.get("scans") else [])))


# ---------------------------------------------------------------------------
# Making one
# ---------------------------------------------------------------------------

def _room_for(folder: Path, size: int, what: str) -> None:
    free = shutil.disk_usage(folder).free
    if free < size + _MARGIN:
        raise NoRoom(folder, f"There isn't enough room in {folder} for {what}: it needs about {(size + _MARGIN) // 1048576:,} MB "
                             f"and {free // 1048576:,} MB is free.")


def about_size() -> int:
    """How large a backup made now would be, about. Nearly all of what goes in is encrypted, so it doesn't get smaller."""
    path, uploads = config.db_path(), config.data_dir() / "uploads"
    return ((path.stat().st_size if path.exists() else 0) + imaging_objects.stored_bytes()
            + sum(f.stat().st_size for f in uploads.rglob("*") if f.is_file() and not f.name.startswith(_TRANSIENT_UPLOAD)))


def _write_scans(z: zipfile.ZipFile, plain: bool) -> set[str]:
    """The files scans are kept in (app.store.imaging_objects). As they're stored, each encrypted with a key the key in this
    backup opens; in a backup someone asked to have unencrypted, as what they hold, so that it needs no key to read. Each is
    read through first, and a damaged one is left out: the rest still goes in. Returns the names of those that did."""
    written = set()
    for name in sorted(imaging_objects.names()):
        try:
            pieces = imaging_objects.whole(name)
        except imaging_objects.Damaged as exc:
            log.warning("A scan's file was left out of the backup: %s", exc)
            continue
        if plain:
            with z.open(zipfile.ZipInfo(f"{imaging_objects.FOLDER}/plain/{name}", date_time=time.localtime()[:6]), "w", force_zip64=True) as member:
                for piece in pieces:
                    member.write(piece)
        else:
            z.write(imaging_objects.file_of(name), imaging_objects.path_in_backup(name), compress_type=zipfile.ZIP_STORED)
        written.add(name)
    return written


def _not_whole(conn: sqlite3.Connection, present: set[str]) -> Optional[str]:
    """The scans a database names files of that aren't `present`, in words, or None. Whose they are is said when there's more
    than one person here, and only that where an owner can't see them."""
    from app.services import imaging as scans

    conn.row_factory = sqlite3.Row
    try:
        studies = sorted({r[1] for r in conn.execute("SELECT object, study_id FROM imaging_objects") if r[0] not in present})
    except sqlite3.OperationalError:        # from a version before scans
        return None
    if not studies:
        return None
    people = dict(conn.execute("SELECT id, name FROM profiles").fetchall())
    owners = [accounts._access_in(conn, a) for a in conn.execute("SELECT id, profile_id, role FROM accounts WHERE role = 'owner'").fetchall()]
    names: list[str] = []
    for study in studies:
        whose, date, description, modalities, area, side = conn.execute(
            "SELECT profile_id, study_date, description, modalities_json, body_area, side FROM imaging_studies WHERE id = ?", (study,)).fetchone()
        name = scans.name_and_day({"modalities": json.loads(modalities or "[]"), "study_date": date, "description": description,
                                   "body_area": area, "side": side})
        if not all(whose in access for access in owners):
            name = f"a scan of {people[whose]}'s"
        elif len(people) > 1:
            name += f" ({people[whose]})"
        names.append(name)
    return scans.listed(names)


def _write_zip(out: Any, data: Path, snapshot: Path, manifest: dict[str, Any], key: Optional[bytes], plain: bool = False) -> set[str]:
    """Returns the names of the scans' files that went in."""
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        # An encrypted one can't get smaller: trying took most of the time, minutes on a small computer.
        z.write(snapshot, "syntropy.db", zipfile.ZIP_STORED if db.is_encrypted(snapshot) else None)
        if key:
            z.writestr("secret.key", security.key_as_file(key))
        uploads = data / "uploads"
        for f in sorted(uploads.rglob("*")) if uploads.exists() else []:
            if f.is_file() and not f.name.startswith(_TRANSIENT_UPLOAD):
                try:
                    z.write(f, (Path("uploads") / f.relative_to(uploads)).as_posix())
                except FileNotFoundError:
                    pass
        return _write_scans(z, plain)


def _sync_folder(folder: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _take_snapshot(snapshot: Path, unencrypted: bool) -> None:
    """Encrypted as the database is, unless someone asked for a backup that isn't: then ordinary SQLite, as what they get in
    the end is readable anyway."""
    if not unencrypted or not db.is_encrypted(config.db_path()):
        db.snapshot(snapshot)
        return
    try:
        encryption.plain_copy(snapshot)
        conn = sqlite3.connect(snapshot)
        try:
            found = "; ".join(r[0] for r in conn.execute("PRAGMA quick_check(5)").fetchall())
        finally:
            conn.close()
    except sqlite3.DatabaseError as exc:
        if not db.is_damage(exc):
            raise
        found = str(exc)
    if found != "ok":
        raise db.StartupProblem("damaged", f"The backup was stopped because the database has damage ({found[:200]}), so the copy "
                                           "couldn't be relied on. Keep your older backups: they may be the last good copies.")


def _key_for_backup(unencrypted: bool) -> tuple[Optional[bytes], str]:
    """The key and what the manifest says of it. A passphrase protects it, so an encrypted backup always carries it, even one
    chosen by hand: otherwise the backup is one more thing that can't be opened if that's lost. A plain zip of a server whose
    key was chosen by hand leaves it out, as it always has: the sign-ins in it stay locked, and the records are readable."""
    source = key_source()
    if source == "none":
        return None, "none"
    if unencrypted and source == "setting":
        return None, "setting"
    return security.master_key(), "included"


def create(folder: Path, *, passphrase: Optional[str] = None, seal_key: Optional[SealKey] = None, unencrypted: bool = False,
           made_by: str = "settings", progress: Optional[Callable[[str], None]] = None) -> dict[str, Any]:
    """A whole backup in ``folder``. It appears under its final name only once it's complete and has been read back, so a
    backup that exists is one that was written in full. Raises BackupProblem, OSError or StartupProblem (damage)."""
    # From the database's copy to the last scan written, no scan's file is deleted: each one the copy names is there.
    with imaging.files_held():
        return _create(folder, passphrase=passphrase, seal_key=seal_key, unencrypted=unencrypted, made_by=made_by, progress=progress)


def _create(folder: Path, *, passphrase: Optional[str], seal_key: Optional[SealKey], unencrypted: bool, made_by: str,
            progress: Optional[Callable[[str], None]]) -> dict[str, Any]:
    if not unencrypted and seal_key is None:
        seal_key = backup_file.new_seal_key(validate_passphrase(passphrase))
    path = config.db_path()
    data = config.data_dir()
    clean_leftovers()
    folder.mkdir(parents=True, exist_ok=True)
    work = _private_folder(_WORK_PREFIX)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    final = folder / f"{NAME_PREFIX}{stamp}{PLAIN_SUFFIX if unencrypted else SEALED_SUFFIX}"
    partial = final.with_name(final.name + ".partial")
    try:
        size = path.stat().st_size if path.exists() else 0
        _room_for(data, size, "a copy of the database")
        snapshot = work / "syntropy.db"
        if progress:
            progress("Copying the database…")
        _take_snapshot(snapshot, unencrypted)
        conn = db.open_copy(snapshot)
        try:
            info = _describe(conn)
            schema = conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()
        if not info["setup_completed"] and not info["counts"]["records"] and not info["counts"]["samples"]:
            raise NothingHere(f"There's nothing to back up in {data}: it hasn't been set up and holds no records. If your "
                              "data is somewhere else, say where with --data-dir.")
        key, key_note = _key_for_backup(unencrypted)
        created_at = time.time()
        manifest = {"format": FORMAT if db.is_encrypted(snapshot) else PLAIN_FORMAT, "app_version": config.APP_VERSION, "schema_version": schema,
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(created_at)), "made_by": made_by,
                    "key": key_note, **info}
        if progress:
            progress("Writing the backup…")
        _room_for(folder, snapshot.stat().st_size + imaging_objects.stored_bytes(), "the backup")
        # Private from the moment it exists: not created with the default permissions and tightened afterwards.
        fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as out:
            if unencrypted:
                written = _write_zip(out, data, snapshot, manifest, key, plain=True)
            else:
                sealer = backup_file.Sealer(out, seal_key)      # type: ignore[arg-type]
                written = _write_zip(sealer, data, snapshot, manifest, key)
                sealer.close()
            out.flush()
            os.fsync(out.fileno())
        _read_back(partial, seal_key, unencrypted)
        conn = db.open_copy(snapshot)
        try:
            not_whole = _not_whole(conn, written)
        finally:
            conn.close()
        os.replace(partial, final)
        _sync_folder(folder)
    except OSError as exc:
        partial.unlink(missing_ok=True)
        if exc.errno == errno.ENOSPC:
            raise NoRoom(folder, f"The disk ran out of room while writing the backup to {folder}. Free up some space and try again.") from exc
        raise
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    from app.services import imaging as scans

    result = {"path": str(final), "filename": final.name, "size_bytes": final.stat().st_size, "encrypted": not unencrypted,
              "created_at": created_at, "made_by": made_by, "key": manifest["key"], "holds": holds_text(info), "counts": info["counts"],
              "left_out": scans.left_out_text(not_whole) if not_whole else None}
    _remember(result)
    return result


def _read_back(path: Path, seal_key: Optional[SealKey], unencrypted: bool) -> None:
    if unencrypted:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
        if bad:
            raise BackupProblem(f"The backup didn't read back correctly ({bad}). The disk may be failing. Try another folder.")
        return
    try:
        with open(path, "rb") as fh:
            for _ in backup_file.unseal(fh, key=seal_key):
                pass
    except Damaged as exc:
        raise BackupProblem("The backup didn't read back correctly. The disk may be failing. Try another folder.") from exc


def _remember(result: dict[str, Any]) -> None:
    """A database too busy to note it doesn't undo the backup."""
    try:
        settings.set(LAST_KEY, {k: result[k] for k in ("created_at", "filename", "size_bytes", "encrypted", "made_by", "key")})
        with db.db() as conn:
            db.audit(conn, "scheduler" if result["made_by"] == "schedule" else "cli" if result["made_by"] == "command" else "user",
                     "export.backup", {"file": result["filename"], "encrypted": result["encrypted"]})
    except (sqlite3.Error, db.StartupProblem) as exc:
        log.warning("Couldn't note the backup that was just made: %s", exc)


def last() -> Optional[dict[str, Any]]:
    return settings.get(LAST_KEY)


# ---------------------------------------------------------------------------
# Downloading one (Settings)
# ---------------------------------------------------------------------------

def prepare_download(passphrase: Optional[str], unencrypted: bool) -> dict[str, Any]:
    """Built on disk, then fetched with a one-time address, so a large backup isn't held in memory by the browser, and
    the passphrase never goes in an address."""
    folder = _private_folder(_DOWNLOAD_PREFIX)
    try:
        result = create(folder, passphrase=passphrase, unencrypted=unencrypted)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    token = secrets.token_urlsafe(24)
    with _lock:
        _downloads[token] = {"path": result["path"], "filename": result["filename"], "created_at": time.time()}
    return {**{k: v for k, v in result.items() if k != "path"}, "download": f"/api/backups/download/{token}"}


def download(token: str) -> Optional[dict[str, Any]]:
    with _lock:
        item = _downloads.get(token)
    return item if item and Path(item["path"]).exists() else None


def finish_download(token: str) -> None:
    """Not gone at once: the Android app's web view asks for it and gives up on seeing a download, then the app fetches it
    itself, and a dropped connection looks the same as a finished one."""
    with _lock:
        item = _downloads.get(token)
        if not item or item.get("ending"):
            return
        item["ending"] = True
    timer = threading.Timer(DOWNLOAD_GRACE, _end_download, (token,))
    timer.daemon = True
    timer.start()


def _end_download(token: str) -> None:
    with _lock:
        item = _downloads.pop(token, None)
    if item:
        shutil.rmtree(Path(item["path"]).parent, ignore_errors=True)


# ---------------------------------------------------------------------------
# Checking one
# ---------------------------------------------------------------------------

@dataclass
class Staged:
    id: str
    folder: Path
    report: dict[str, Any]
    created_at: float = field(default_factory=time.time)
    # The key it came with. Only here and never in the folder: that's in the data folder, which gets copied (Time Machine).
    key: Optional[bytes] = field(default=None, repr=False)


def _copy_limited(source: Any, target: Path, limit: int) -> None:
    written = 0
    with open(target, "wb") as out:
        while chunk := source.read(1024 * 1024):
            written += len(chunk)
            if written > limit:
                raise Damaged("a file in it is larger than it says")
            out.write(chunk)


# A scan's file as the store keeps it, or as it is in a backup made unencrypted (app.store.imaging_objects).
_SCAN_FILE = re.compile(r"imaging/(?:objects/[0-9a-f]{2}|plain)/[0-9a-f]{64}")


def _safe_member(name: str) -> bool:
    parts = name.split("/")
    return not ("\\" in name or ":" in name or ".." in parts or "" in parts)


KEY_FILE_LIMIT = 4096      # far more than a key takes, in any form it's written


def _unzip(archive: Any, folder: Path) -> tuple[dict[str, Any], Optional[bytes]]:
    """Only what a backup holds, and only inside ``folder``. Reading each file to its end checks its checksum. Returns its
    manifest and its key file, which is only read."""
    key = None
    try:
        with zipfile.ZipFile(archive) as z:
            members = [m for m in z.infolist() if not m.is_dir()]
            names = {m.filename for m in members}
            if "syntropy.db" not in names:
                raise BackupFileError("This zip isn't a Syntropy Health backup: it has no syntropy.db in it.")
            _room_for(folder, sum(m.file_size for m in members), "unpacking this backup")
            for m in members:
                name = m.filename
                allowed = (name in ("manifest.json", "syntropy.db", "secret.key") or (name.startswith("uploads/") and _safe_member(name))
                           or bool(_SCAN_FILE.fullmatch(name)))
                if not allowed:
                    raise BackupFileError(f"This zip isn't a Syntropy Health backup: it holds something unexpected ({name}).")
                if name == "secret.key":
                    with z.open(m) as source:
                        key = source.read(KEY_FILE_LIMIT)
                    continue
                target = folder / Path(*name.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(m) as source:
                    _copy_limited(source, target, m.file_size)
            return (_read_manifest(folder) if "manifest.json" in names else {}), key
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, zlib.error) as exc:
        raise Damaged(str(exc)) from exc
    except (RuntimeError, NotImplementedError) as exc:      # a zip with its own password, or an odd compression
        raise BackupFileError("This zip isn't a Syntropy Health backup: it can't be read as one.") from exc


def _read_manifest(folder: Path) -> dict[str, Any]:
    target = folder / "manifest.json"
    try:
        manifest = json.loads(target.read_text(encoding="utf-8"))
        newer = int(manifest.get("format") or 0) > FORMAT
    except (ValueError, TypeError, AttributeError) as exc:
        raise Damaged("its description can't be read") from exc
    if newer:
        raise BackupFileError("This backup was made by a newer version of Syntropy Health. Install the latest version from "
                              f"{db.RELEASES_URL} to restore it.")
    target.unlink()
    # Only what's shown or relied on, and only as what it should be: this came from a file.
    return {k: manifest[k] for k in ("created_at", "app_version", "key") if isinstance(manifest.get(k), str)} | {"format": FORMAT}


def _unpack(file: Union[Path, BinaryIO], folder: Path, passphrase: Optional[str]) -> tuple[str, bool, dict[str, Any], Optional[bytes]]:
    """Returns its kind (current, older-zip or database-only), whether it was encrypted, its manifest and its key file."""
    with open(file, "rb") if isinstance(file, Path) else file as fh:
        first = fh.read(32)
        fh.seek(0)
        if backup_file.is_sealed(first):
            if not passphrase:
                raise PassphraseNeeded()
            path = folder / "archive.zip"
            with private_files.create(path) as archive:
                for chunk in backup_file.unseal(fh, passphrase):
                    archive.write(chunk)
                fh.close()              # an upload is gone from the disk then, which leaves its room for what's unpacked
                manifest, key = _unzip(archive, folder)
            path.unlink()
            return ("current" if manifest else "older-zip"), True, manifest, key
        if not first.startswith(_SQLITE_MAGIC) and zipfile.is_zipfile(fh):
            manifest, key = _unzip(fh, folder)
            return ("current" if manifest else "older-zip"), False, manifest, key
        database = folder / "syntropy.db"
        _room_for(folder, fh.seek(0, os.SEEK_END), "unpacking this backup")
        fh.seek(0)
        with open(database, "wb") as out:
            shutil.copyfileobj(fh, out, 1024 * 1024)
    if first.startswith(_SQLITE_MAGIC) or _is_our_encrypted_copy(database):     # from pre-upgrade/, say
        return "database-only", False, {}, None
    raise BackupFileError("This isn't a Syntropy Health backup. It should be a .syntropy file, or a .zip or .db from an older version.")


def _is_our_encrypted_copy(file: Path) -> bool:
    try:
        keys = security.known_database_keys()
    except db.StartupProblem:
        return False
    return any(db.opens(file, key) for key in keys)


class PassphraseNeeded(BackupFileError):
    def __init__(self) -> None:
        super().__init__("This backup is encrypted. Enter the passphrase it was made with.")


def _keys_to_try(in_backup: Optional[bytes]) -> list[str]:
    """The backup's own key first, then any this computer has had."""
    keys = []
    if in_backup:
        keys.append(security.database_key(in_backup))
    try:
        keys += security.known_database_keys()
    except db.StartupProblem:
        pass
    return keys


def _test_database(path: Path, keys: Optional[list[str]] = None, scan_files: Iterable[str] = ()) -> dict[str, Any]:
    conn = None
    try:
        if db.is_encrypted(path) and not any(db.opens(path, k) for k in keys or []):
            raise BackupFileError("The database in this file is encrypted, and the key that opens it isn't with it or on this "
                                  "computer. If you still have the key file, add it and check again.")
        conn = db.open_copy(path, keys)
        conn.execute("PRAGMA trusted_schema = OFF")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if not version or not {"profiles", "app_settings"} <= tables:
            raise BackupFileError("The database in this file isn't a Syntropy Health database.")
        db.refuse_if_newer(version, db.newest_schema())
        found = "; ".join(r[0] for r in conn.execute("PRAGMA integrity_check(5)").fetchall())
        if found != "ok":
            raise Damaged(found[:200])
        return {"schema_version": version, "access": restored_access.read(conn), "not_whole": _not_whole(conn, set(scan_files)), **_describe(conn)}
    except db.StartupProblem as exc:
        raise BackupFileError(str(exc)) from exc
    except sqlite3.DatabaseError as exc:
        if db.is_damage(exc):
            raise Damaged(str(exc)) from exc
        raise BackupFileError(f"The database in this file can't be read: {exc}") from exc
    except UnicodeDecodeError as exc:       # what should be a name in its own list of tables isn't text
        raise Damaged(str(exc)) from exc
    finally:
        if conn:
            conn.close()
        for extra in ("-wal", "-shm"):      # never to travel with it
            Path(f"{path}{extra}").unlink(missing_ok=True)


def _key_to_use(in_backup: Optional[bytes], chosen: Union[Path, bytes, None]) -> Optional[bytes]:
    """From the key file in the backup, or the one chosen to go with it."""
    if chosen is not None:
        key = security.key_from_file(chosen if isinstance(chosen, bytes) else chosen.read_bytes())
        if key is None:
            raise BackupFileError("That key file isn't valid: it should hold a 32-byte key.")
        return key
    key = security.key_from_file(in_backup) if in_backup is not None else None
    if in_backup is not None and key is None:
        raise Damaged("the encryption key in it isn't valid")
    return key


def _encrypted_key_report(database: Path, in_backup: Optional[bytes]) -> dict[str, Any]:
    """An encrypted database has only one question: which key opens it? There's no restoring without it, so a chosen key that
    doesn't fit stops this rather than being something to accept."""
    if security.explicit_source():
        here = security.existing_key()
        if here and security.opens(database, here):
            return {"status": "setting", "ok": True, "included": in_backup is not None,
                    "message": "The encryption key you've set on this computer opens this backup."}
        return {"status": "setting-differs", "ok": False, "blocking": True, "included": in_backup is not None,
                "message": "This computer's SYNTROPY_SECRET_KEY or SYNTROPY_KEY_FILE setting takes priority and doesn't open this backup. Set "
                           "it to the value used when the backup was made, or remove it" + (" to use the key inside the backup" if in_backup else "")
                           + ", then check again."}
    if in_backup is not None and security.opens(database, in_backup):
        return {"status": "included", "ok": True, "included": True,
                "message": "The encryption key is in this backup, so your records, passwords and saved sign-ins all come back."}
    return {"status": "here", "ok": True, "included": False,
            "message": "The encryption key already on this computer opens this backup."}


def _key_report(folder: Path, manifest: dict[str, Any], in_backup: Optional[bytes]) -> dict[str, Any]:
    """Will the restored data's passwords and sign-ins open? ``ok`` false means they won't, and restoring takes an explicit yes."""
    database = folder / "syntropy.db"
    # The scans' files open with the key that comes with them, or with this computer's (app.store.imaging_objects).
    if imaging_objects.opens(folder / imaging_objects.FOLDER / "objects", [k for k in (in_backup, security.existing_key()) if k]) is False:
        return {"status": "scans-key", "ok": False, "included": in_backup is not None,
                "message": "The scans in this backup were stored under another computer's encryption key, and it isn't in the "
                           "backup. Restoring it would bring every scan back unreadable. Add that computer's secret.key file, "
                           "or set SYNTROPY_SECRET_KEY to the value used there, then check again."}
    if db.is_encrypted(database):
        return _encrypted_key_report(database, in_backup)
    env = config.env("SYNTROPY_SECRET_KEY")
    here = security.existing_key()
    needed = security.opens(database, here) if here else None
    has_secrets = security.has_secrets(database)
    if not has_secrets:
        return {"status": "not-needed", "ok": True, "included": in_backup is not None,
                "message": "Nothing in this backup needs its encryption key."}
    if env:
        if needed:
            return {"status": "setting", "ok": True, "included": in_backup is not None,
                    "message": "The SYNTROPY_SECRET_KEY setting on this computer opens the passwords and sign-ins in this backup."}
        return {"status": "setting-differs", "ok": False, "included": in_backup is not None,
                "message": "This computer's SYNTROPY_SECRET_KEY setting takes priority and doesn't open the passwords and sign-ins "
                           "in this backup. Set it to the value used when the backup was made, or remove it"
                           + (" to use the key inside the backup" if in_backup else "") + ", then check again."}
    if in_backup is not None:
        if security.opens(database, in_backup):
            return {"status": "included", "ok": True, "included": True,
                    "message": "The encryption key is in this backup, so passwords and saved sign-ins come back too."}
        return {"status": "wrong-key", "ok": False, "included": True,
                "message": "The encryption key with this backup doesn't open the passwords and sign-ins in it."}
    if needed:
        return {"status": "here", "ok": True, "included": False,
                "message": "The encryption key already on this computer opens the passwords and sign-ins in this backup."}
    if manifest.get("key") == "setting":
        return {"status": "missing", "ok": False, "included": False,
                "message": "This backup was made with the SYNTROPY_SECRET_KEY setting, so its key isn't inside it. Set "
                           "SYNTROPY_SECRET_KEY to the same value on this computer, then check again."}
    return {"status": "missing", "ok": False, "included": False,
            "message": "This older backup holds only the database, not the encryption key (secret.key). Without that file nobody can "
                       "sign in with their old password and saved sign-ins are lost: everyone would set a new password with "
                       "`syntropy-health accounts reset-password NAME` after `syntropy-health key new`. If you still have the "
                       "secret.key file, add it and check again."}


def check(file: Union[Path, BinaryIO], passphrase: Optional[str] = None, key_file: Union[Path, bytes, None] = None,
          name: Optional[str] = None) -> Staged:
    """Unpacks and tests a backup, changing nothing. The result stays ready for ``apply`` until it's used, discarded or an
    hour has passed. An upload, called ``name``, is read where it is and closed: a large one kept twice may not fit."""
    clean_leftovers()
    folder = _private_folder(_RESTORE_PREFIX)
    try:
        kind, encrypted, manifest, in_backup = _unpack(file, folder, passphrase)
        its_key = _key_to_use(in_backup, key_file)
        kept = folder / imaging_objects.FOLDER
        in_it = {f.name for f in kept.rglob("*") if f.is_file()} if kept.exists() else set()
        info = _test_database(folder / "syntropy.db", _keys_to_try(its_key), in_it)
        key = _key_report(folder, manifest, its_key)
        uploads = sum(1 for f in (folder / "uploads").rglob("*") if f.is_file()) if (folder / "uploads").exists() else 0
        report = {
            "id": secrets.token_urlsafe(16), "kind": kind, "encrypted": encrypted, "file": name or getattr(file, "name", "backup"),
            "created_at": manifest.get("created_at"), "app_version": manifest.get("app_version"),
            "schema_version": info["schema_version"], "upgrade_needed": info["schema_version"] < db.newest_schema(),
            "people": info["people"], "accounts": info["accounts"], "counts": info["counts"], "uploads": uploads, "scan_files": len(in_it),
            "left_out": f"Some files of {info['not_whole']} aren't in it." if info["not_whole"] else None,
            "holds": holds_text(info), "key": key, "replaces": _what_is_here(), "sign_in": _sign_in_text(info, manifest),
            "connects": restored_access.said(info["access"], restored_access.here()),
        }
    except OSError as exc:
        shutil.rmtree(folder, ignore_errors=True)
        if exc.errno == errno.ENOSPC:
            raise BackupProblem("The disk ran out of room while unpacking this backup. Free up some space and try again.") from exc
        raise
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    item = Staged(report["id"], folder, report, key=its_key)
    with _lock:
        _staged[item.id] = item
    return item


def _what_is_here() -> Optional[dict[str, Any]]:
    path = config.db_path()
    if not path.exists() or not path.stat().st_size:
        return None
    conn = None
    try:
        conn = db.open_connection(path, timeout=2.0)
        info = _describe(conn)
        return None if not info["setup_completed"] and not info["counts"]["records"] else {"holds": holds_text(info), **info}
    except (sqlite3.Error, db.StartupProblem):      # without the key is the very time a backup is wanted
        return {"holds": "a database that can't be read", "people": [], "accounts": [], "counts": {}}
    finally:
        if conn:
            conn.close()


def _local_date(created_at: Optional[str]) -> Optional[str]:
    """The manifest says UTC. In the evening in America that's already tomorrow, beside a report showing today."""
    try:
        return time.strftime("%Y-%m-%d", time.localtime(calendar.timegm(time.strptime(created_at or "", "%Y-%m-%dT%H:%M:%SZ"))))
    except ValueError:
        return None


def _sign_in_text(info: dict[str, Any], manifest: dict[str, Any]) -> str:
    made = _local_date(manifest.get("created_at"))
    when = f" ({made})" if made else ""
    if not any(a["has_password"] for a in info["accounts"]):
        return "Nobody needed a password when this backup was made."
    return (f"After restoring, sign in with the password that was current when this backup was made{when}, not one you've set "
            "since. Each person uses their own.")


def staged(staged_id: str) -> Optional[Staged]:
    """None too once its database has been moved into place, whatever became of it there."""
    with _lock:
        item = _staged.get(staged_id)
    return item if item and (item.folder / "syntropy.db").exists() else None


def discard(staged_id: str) -> None:
    with _lock:
        item = _staged.pop(staged_id, None)
    if item:
        shutil.rmtree(item.folder, ignore_errors=True)


# ---------------------------------------------------------------------------
# Applying one
# ---------------------------------------------------------------------------

def _link_or_copy(source: Path, target: Path) -> None:
    # A link a killed restore left may be to a safety copy, and copying onto it would write over that.
    db.remove_file(target)
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def add_scans(source: Path, target: Path, *, move: bool = False, missing: bool = False) -> None:
    """The scans' files in ``source`` go in ``target`` as well, or only those ``missing`` there. A file is named after what's in
    it and with which key, so those of two databases can be in one folder: whichever database is here, all of its scans are."""
    source, target = source / "objects", target / "objects"
    for file in imaging_objects.files_in(source):
        there = target / file.relative_to(source)
        # One file by two names is left alone: moving one onto the other would leave both.
        if _same_file(file, there) or (missing and there.exists()):
            continue
        there.parent.mkdir(parents=True, exist_ok=True)
        if move:
            with open(file, "rb+") as fh:       # on the disk before the database that names it is
                os.fsync(fh.fileno())
        else:
            whole = target / f".new-{file.name}"        # what a start clears, if this is cut off
            _link_or_copy(file, whole)
            file = whole
        db.replace_file(file, there)


def _prune_safety_copies(folder: Path) -> None:
    """All that's older than the copies made by the last restores that went through. Those that failed don't count: trying a few
    times would delete the copy the first of them pointed to."""
    copies = sorted((f for f in folder.iterdir() if f.is_dir() and not _is_unfinished(f)), key=lambda f: f.name)
    replaced = [f.name for f in copies if not f.name.endswith(_SINCE)][-SAFETY_COPIES_KEPT:]
    for old in copies:
        if len(replaced) == SAFETY_COPIES_KEPT and old.name < replaced[0]:
            shutil.rmtree(old, ignore_errors=True)


def _new_safety_folder(suffix: str = "") -> Path:
    data, root = config.data_dir(), config.db_path().parent / db.PRE_RESTORE_DIR
    root.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        root.chmod(0o700)
    db.same_owner(root, data)
    folder = Path(tempfile.mkdtemp(dir=root, prefix=db.to_the_millisecond(time.time()), suffix=suffix))
    db.same_owner(folder, data)
    return folder


def _keep_whats_here(folder: Path) -> None:
    """The database, its log, the key's file and the scans. The uploads are moved there when their turn comes."""
    path, key = config.db_path(), config.data_dir() / keystore.KEY_FILE
    if path.exists():
        db.checkpoint(path)      # so the copy kept is complete by itself, where possible
    for f in _database_files(path):
        if f.exists():
            _link_or_copy(f, folder / f.name)
    # Only where the key is beside the data anyway. Otherwise it stays in the system's store, with the keys it has replaced.
    if key.exists() and keystore.store_of_record() not in keystore.PROTECTED_STORES:
        shutil.copy2(key, folder / key.name)
    add_scans(config.data_dir() / imaging_objects.FOLDER, folder / imaging_objects.FOLDER)


def _database_files(path: Path) -> list[Path]:
    return [path, *(Path(f"{path}{extra}") for extra in ("-wal", "-shm"))]


def _note_unfinished(aside: Path, **said: Any) -> None:
    """Beside the copy rather than in memory: the server may be killed, and the next one has to know that what's in this
    folder isn't one of several copies but the only one."""
    note = aside / _UNFINISHED
    said = {**_read_note(aside), **said}
    tmp = note.with_suffix(".tmp")
    tmp.write_text(json.dumps(said), encoding="utf-8")
    db.same_owner(tmp, aside)
    db.replace_file(tmp, note)


def _read_note(aside: Path) -> dict[str, Any]:
    try:
        said = json.loads((aside / _UNFINISHED).read_text(encoding="utf-8"))
        return said if isinstance(said, dict) else {}
    except (OSError, ValueError):
        return {}


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _needed(aside: Path, said: dict[str, Any]) -> list[str]:
    """What in this copy belongs in the data folder and isn't there: it couldn't be put back, or the server was stopped partway.
    Nothing, once someone has moved it back by hand."""
    path = config.db_path()
    database = [f.name for f in _database_files(path)]
    kept, log_kept = aside / database[0], aside / database[1]
    has_log = log_kept.exists() and log_kept.stat().st_size > 0
    uploads = ["uploads"] if (aside / "uploads").exists() else []
    if said.get("left"):
        files = [f for f in said.get("files", []) if f != "uploads"]
        still = [f for f in files if (has_log if f == log_kept.name else f != database[2] and (aside / f).exists())]
        return (files if still else []) + uploads
    if kept.exists() and said.get("replaced", True) and not _same_file(kept, path):
        return database + uploads
    # Stopped with the old database here but not its log, which holds what was saved last.
    if has_log and not Path(f"{path}-wal").exists() and _untouched(path, said):
        return database + uploads
    return uploads


def _untouched(path: Path, said: dict[str, Any]) -> bool:
    try:
        return path.stat().st_mtime_ns == said.get("changed")
    except OSError:
        return False


def _unfinished() -> list[tuple[Path, dict[str, Any]]]:
    root = config.db_path().parent / db.PRE_RESTORE_DIR
    return [(note.parent, _read_note(note.parent)) for note in sorted(root.glob(f"*/{_UNFINISHED}")) if _is_unfinished(note.parent)]


def unfinished() -> bool:
    """Whether what was here before a restore is still to be put back. Nothing may be cleared meanwhile by what the database here
    doesn't name: it may be the other one."""
    return bool(_unfinished())


def _is_unfinished(aside: Path) -> bool:
    return (aside / _UNFINISHED).exists() and not (aside / _FINISHED).exists()


def problems() -> list[dict[str, str]]:
    """For Alerts: what a restore that failed or was stopped has left to be put back."""
    out = []
    for aside, said in _unfinished():
        if files := _needed(aside, said):
            text = said.get("left") or f"Restoring a backup was interrupted. {_how_to_put_back(aside, files)}"
            out.append({"id": "restore-unfinished", "title": "A restore didn't finish",
                        "text": f"{text} To keep what's here now instead, move {aside} somewhere else."})
    return out


def _finish_putting_back() -> Optional[str]:
    """What an earlier restore left to be put back goes back before another begins. The next one would otherwise keep a copy of
    the half that's here, and count the only copy of the rest among those it may delete. What's here now has been in use since,
    so it's kept as well. Returns what to tell the person, or None if there was nothing to do."""
    told = None
    for aside, said in _unfinished():
        if not _needed(aside, said):
            _no_longer_needed(aside)
            continue
        used, left = _put_back_later(aside, said)
        forget_everything_kept()
        since = f" What was in use since then is kept in {used}." if used.exists() else ""
        if left:
            raise BackupProblem(f"An earlier restore still has to be put back, so this one wasn't started. {left}{since}")
        told = f"What was here before an earlier restore that didn't finish was put back first.{since}"
        log.warning(told)
    return told


def _put_back_later(aside: Path, said: dict[str, Any]) -> tuple[Path, Optional[str]]:
    """_put_back, when the server may have run since. Returns where what was in use went, if any of it had to, and what's left."""
    path = config.db_path()
    kept, key_kept = aside / path.name, aside / keystore.KEY_FILE
    replaced = kept.exists() and not _same_file(kept, path)
    used = aside.parent / said["used"] if said.get("used") else None
    if used is None or not used.is_dir() or (replaced and (used / path.name).exists()):
        used = _new_safety_folder(_SINCE)
        _note_unfinished(aside, used=used.name)     # so that a try that gets further finds it
    if replaced:
        _keep_whats_here(used)
    elif not _untouched(path, said):       # it's back, and has been written to since: the log kept isn't its log any more
        for f in _database_files(path):
            with suppress(OSError):
                (aside / f.name).unlink(missing_ok=True)
    old_key = ((security.key_from_file(key_kept.read_bytes()) if key_kept.exists() else None)
               or (security.key_that_opens(kept) if kept.exists() else None) or security.existing_key(strict=True))
    left = _put_back(aside, old_key, replaced, used)
    if _same_file(used / path.name, path):      # still here, so there's nothing to keep a copy of
        for name in (*(f.name for f in _database_files(path)), keystore.KEY_FILE):
            with suppress(OSError):
                (used / name).unlink(missing_ok=True)
        shutil.rmtree(used / imaging_objects.FOLDER, ignore_errors=True)
    with suppress(OSError):
        used.rmdir()        # only when it's empty
    return used, left


def _no_longer_needed(aside: Path) -> None:
    """An ordinary safety copy from now on, or nothing if all it has is what's here."""
    path = config.db_path()
    log_kept = aside / f"{path.name}-wal"
    with suppress(OSError):
        db.remove_file(aside / _UNFINISHED)
        if _same_file(aside / path.name, path) and not (log_kept.exists() and log_kept.stat().st_size):
            shutil.rmtree(aside, ignore_errors=True)
        else:
            aside.rmdir()       # only when it's empty


def seal_scans(scans: Path, its_key: Optional[bytes]) -> None:
    """Scans' files that came in a backup, under the key this server will have: ``its_key`` came with them."""
    key = None if security.explicit_source() else its_key
    # From a backup made unencrypted: files are always kept encrypted, whatever the database's setting.
    if (scans / "plain").is_dir():       # only then: asking for the key makes one where there's none
        imaging_objects.seal_plain_copies(scans / "plain", scans / "objects", key or security.master_key())
        shutil.rmtree(scans / "plain", ignore_errors=True)
    # Sealed with the key that came with the backup, on a server that keeps its own (SYNTROPY_SECRET_KEY or a key file):
    # sealed again with that one, or the scans would never open.
    if key is None and its_key and imaging_objects.opens(scans / "objects", [security.master_key()]) is False:
        imaging_objects.reseal(scans / "objects", security.master_key(), [its_key])


def _encrypt_what_came_in(item: Staged) -> None:
    """A database from before encryption, or from a plain zip, is encrypted before it takes the place of the one in use, with
    the key it will have from then on. If it can't be, the next start tries again, as for any unencrypted database."""
    database = item.folder / "syntropy.db"
    key = None if security.explicit_source() else item.key
    seal_scans(item.folder / imaging_objects.FOLDER, item.key)
    if db.is_encrypted(database) or not encryption.enabled():
        return
    try:
        encryption.encrypt_copy(database, security.database_key(key or security.master_key()))
    except (sqlite3.Error, OSError, db.StartupProblem) as exc:
        log.warning("The restored database will be encrypted at the next start instead: %s", exc)


def _swap(item: Staged) -> tuple[Optional[Path], Optional[bytes]]:
    """Puts the staged files in place, and returns where what was here went, with its key. There's a database under the real
    name at every moment (a crash here must not leave the next start to make an empty one), and the old log is never left
    beside the new file: SQLite would replay it onto the wrong database, which is how unzipping a backup over a folder
    corrupted it. The key is saved first, keeping the old one, so that a crash midway still has one for whichever database is
    here. An OSError means everything is as it was, and a BackupProblem says what isn't."""
    data, path = config.data_dir(), config.db_path()
    key, uploads, scans = data / keystore.KEY_FILE, data / "uploads", data / imaging_objects.FOLDER
    # Without it, putting things back if this fails couldn't open them. Its file may be gone while the server still has it.
    old_key = security.existing_key(strict=True) or security.key_remembered()
    aside = None
    if path.exists() or key.exists() or uploads.exists() or scans.exists():
        aside = _new_safety_folder()
        try:
            _note_unfinished(aside, replaced=False)     # first, so that half a copy never passes for a whole one
            _keep_whats_here(aside)
            _note_unfinished(aside, changed=path.stat().st_mtime_ns if path.exists() else None)
        except OSError:
            shutil.rmtree(aside, ignore_errors=True)
            raise
        log.info("What's here now is kept in %s while a backup is restored", aside)
    replaced = False
    try:
        # Beside those that are here, which go once a start finds that the database doesn't name them (imaging.sweep).
        add_scans(item.folder / scans.name, scans, move=True, missing=True)
        if item.key and not security.explicit_source():
            security.adopt_key(item.key)
        # One kept for reuse holds the files open on Windows. Elsewhere it would take the new database's log for its own.
        db.close_readers()
        for f in _database_files(path)[1:]:
            db.remove_file(f)
        restored = item.folder / "syntropy.db"
        if os.name != "nt":
            restored.chmod(0o600)
        db.same_owner(restored, data)
        with open(restored, "rb+") as fh:
            os.fsync(fh.fileno())
        if aside:
            _note_unfinished(aside, replaced=True)
        db.replace_file(restored, path)
        replaced = True
        add_scans(item.folder / scans.name, scans, move=True)      # the rest are here already, and may be damaged
        if aside and uploads.exists():
            db.replace_file(uploads, aside / "uploads")
        if (item.folder / "uploads").exists():
            db.replace_file(item.folder / "uploads", uploads)
        _sync_folder(path.parent)
    except OSError as exc:
        if left := _put_back(aside, old_key, replaced):
            raise BackupProblem(f"The backup couldn't be restored: {str(exc).rstrip('.')}. {left}") from exc
        raise
    return aside, old_key


def _put_back_alone(aside: Optional[Path], old_key: Optional[bytes]) -> Optional[str]:
    """_put_back once the restored database has been in use, if only for a moment. Whatever else has it open would write to the
    old one as if it were the new, which is how a database is corrupted, so again nothing may be using it."""
    db.pause(RESTORING_TEXT)
    try:
        if db.wait_until_idle(_BUSY_SECONDS):
            db.close_readers()
            left = _put_back(aside, old_key)
        else:
            files = [f.name for f in _database_files(config.db_path())]
            left = _nothing_to_put_back(aside) or _whats_left(
                {"the database": (OSError("Syntropy Health is still busy with it"), files)}, aside)
        forget_everything_kept()
        return left
    finally:
        db.resume()


def _put_back(aside: Optional[Path], old_key: Optional[bytes] = None, replaced: bool = True,
              used: Optional[Path] = None) -> Optional[str]:
    """Back to what was there, from the copy kept, or to an empty folder if nothing was. ``replaced``: whether the database
    that came in got as far as its place. ``used``: where to keep the uploads that came in, if people have used them since.
    Each part goes back whatever becomes of the others. Returns None once everything is as it was. Otherwise the copy keeps what
    isn't, and this is what to tell the person."""
    data, path = config.data_dir(), config.db_path()
    if replaced and (gone := _nothing_to_put_back(aside)):
        return gone
    database = [f.name for f in _database_files(path)]
    left: dict[str, tuple[OSError, list[str]]] = {}

    def part(name: str, files: list[str], step: Callable[[], None]) -> None:
        try:
            step()
        except OSError as exc:
            log.error("Couldn't put %s back as it was: %s", name, exc)
            left[name] = exc, files
            return
        if aside:       # it may be the same file by another name, and isn't what it was once it's in use again
            for f in files:
                with suppress(OSError):
                    (aside / f).unlink(missing_ok=True)

    key_problem: Optional[OSError] = None
    if old_key and not security.explicit_source():
        try:
            security.adopt_key(old_key, keep_replaced=False)
        except keystore.Unreachable as exc:     # the key that came in keeps it among the keys it replaced
            log.warning("Couldn't make the earlier key current again: %s", exc)
        except OSError as exc:
            key_problem = exc
    if aside is None:
        for name in reversed(database):
            part("the database", [], lambda f=path.with_name(name): db.remove_file(f))
        if "the database" not in left:      # what's still there needs its key, or the next start stops at it
            part("the encryption key", [], lambda: db.remove_file(data / keystore.KEY_FILE))
            part("the encryption key", [], keystore.forget)
        part("the uploaded files", [], lambda: db.remove_folder(data / "uploads"))
        part("the scans", [], lambda: db.remove_folder(data / imaging_objects.FOLDER))
        return _whats_left(left, aside) if left else None
    part("the database", database, lambda: _put_database_back(aside, path, replaced))
    needs_the_new_key = not old_key and "the database" in left
    part("the encryption key", [keystore.KEY_FILE], lambda: _put_key_file_back(aside, data, had_key=bool(old_key) or needs_the_new_key))
    if key_problem and security.existing_key() != old_key:
        left.setdefault("the encryption key", (key_problem, [keystore.KEY_FILE]))
    part("the uploaded files", [], lambda: _put_uploads_back(aside, data / "uploads", used))
    part("the scans", [imaging_objects.FOLDER], lambda: add_scans(aside / imaging_objects.FOLDER, data / imaging_objects.FOLDER))
    if left:
        return _whats_left(left, aside)
    with suppress(OSError):     # first: with only this left behind, the folder would say it's still needed
        db.remove_file(aside / _UNFINISHED)
    shutil.rmtree(aside, ignore_errors=True)
    return None


def _nothing_to_put_back(aside: Optional[Path]) -> Optional[str]:
    """What to say when there was a database here and the copy of it is gone. What came in is then all there is: it stays, with its
    key and its files."""
    if aside is None or (aside / config.db_path().name).exists() or _read_note(aside).get("changed", "unknown") is None:
        return None
    text = f"What was here before can't be put back, because the copy of it is gone from {aside}. What came in from the backup is still here."
    log.error(text)
    return text


def _put_database_back(aside: Path, path: Path, replaced: bool) -> None:
    kept, logs = aside / path.name, [Path(f"{path}{extra}") for extra in ("-wal", "-shm")]
    if replaced:
        for f in logs:      # no going on without this: beside the old file, the new one's log would be replayed onto it
            db.remove_file(f)
        if kept.exists():
            back = path.with_name(path.name + ".back")
            try:
                _link_or_copy(kept, back)
                db.replace_file(back, path)
            except OSError:
                with suppress(OSError):
                    back.unlink(missing_ok=True)
                raise
        elif _nothing_to_put_back(aside):       # gone since _put_back looked
            raise FileNotFoundError(errno.ENOENT, "the copy of it is gone", str(kept))
        else:
            db.remove_file(path)
    for f in logs:
        if (aside / f.name).exists() and not f.exists():
            _link_or_copy(aside / f.name, f)


def _put_key_file_back(aside: Path, data: Path, had_key: bool) -> None:
    kept, here = aside / keystore.KEY_FILE, data / keystore.KEY_FILE
    if kept.exists():
        if not here.exists() or here.read_bytes() != kept.read_bytes():
            back = here.with_name(f"{here.name}.back")      # whole or not at all
            try:
                shutil.copy2(kept, back)
                db.replace_file(back, here)
            finally:
                with suppress(OSError):
                    back.unlink(missing_ok=True)
    elif not had_key:
        db.remove_file(here)


def _put_uploads_back(aside: Path, uploads: Path, used: Optional[Path]) -> None:
    if (aside / "uploads").exists():
        if uploads.exists():    # out of the way in one move: removed file by file, one that's open would leave the folder there
            away, n = (used / "uploads" if used else aside / "uploads-from-the-backup"), 1
            while away.exists():        # an earlier try got this far, and there have been uploads since
                n += 1
                away = away.with_name(f"uploads-{n}")
            db.replace_file(uploads, away)
        db.replace_file(aside / "uploads", uploads)


def _whats_left(left: dict[str, tuple[OSError, list[str]]], aside: Optional[Path]) -> str:
    """What to tell the person, which goes in the log too and stays in Alerts for as long as it's so."""
    why = "; ".join(f"{name} ({exc})" for name, (exc, _files) in left.items())
    if aside is None:
        text = f"Nothing was here before, and not everything that came in could be removed from {config.data_dir()} again: {why}."
        log.error(text)
        return text
    path = config.db_path()
    if "the database" in left and _same_file(aside / path.name, path):
        # What's here is the old database short of its log, and the next start will write to it: the copy mustn't change with it.
        own = aside / f"{path.name}.own"
        try:
            shutil.copy2(path, own)
            os.replace(own, aside / path.name)
        except OSError as exc:
            log.error("Couldn't make %s a copy of its own: %s", aside / path.name, exc)
            with suppress(OSError):
                own.unlink(missing_ok=True)
    files = [f for _exc, names in left.values() for f in names if f != keystore.KEY_FILE or (aside / f).exists()]
    if (aside / "uploads").exists():
        files.append("uploads")
    text = f"Not everything could be put back as it was: {why}. {_how_to_put_back(aside, files)}"
    log.error(text)
    try:
        _note_unfinished(aside, left=text, files=files)
    except OSError as exc:      # it still says that this copy is needed, from before anything was changed
        log.error("Couldn't note in %s what's left: %s", aside, exc)
    return text


def _how_to_put_back(aside: Path, files: list[str]) -> str:
    if not files:       # only the store's key, which has the old one in its list
        return "The records that were here before are back, and still open."
    return (f"What was here before is kept in {aside}. To put it back, close Syntropy Health, delete {', '.join(files)} from "
            f"{config.db_path().parent} if they're there, and move what {aside.name} has of them there.")


def forget_everything_kept() -> None:
    """What's kept in memory describes the database that just went: the next read of each starts afresh."""
    from app.store import biometrics, sample_counts

    db.reset_migration_cache()
    security.forget_key()
    sample_counts.forget()
    biometrics.forget_derived()
    maintenance.forget_damage()


def _settle(report: dict[str, Any], accept_key_problem: bool, actor: str) -> None:
    """Brings it up to this version."""
    db.ensure_migrated()
    with db.db() as conn:
        db.audit(conn, actor, "backup.restored", {"file": report["file"], "made": report.get("created_at"), "key": report["key"]["status"]})
    try:
        security.check_key()
    except db.StartupProblem as exc:
        if exc.kind != "key" or not accept_key_problem:
            raise


def apply(item: Staged, accept_key_problem: bool = False, *, actor: str = "cli",
          when_swapped: Optional[Callable[[], None]] = None) -> dict[str, Any]:
    """Swaps it in. If the result doesn't open, what was there goes back and this raises. The server must not be using the
    database: the command line checks that first, and in the server ``restore_in_server`` stops everything else."""
    report = item.report
    if not report["key"]["ok"] and (not accept_key_problem or report["key"].get("blocking")):
        raise BackupProblem(report["key"]["message"])
    if uses := in_use_elsewhere():
        raise BackupProblem(uses)
    try:
        security.existing_key(strict=True)
    except keystore.Unreachable as exc:
        raise BackupProblem(f"{security.locked_text(exc)} The backup wasn't restored.") from exc
    put_back_first = _finish_putting_back()
    try:
        return {**_replace_whats_here(item, accept_key_problem, actor, when_swapped), "put_back_first": put_back_first}
    except (BackupProblem, sqlite3.Error, OSError) as exc:
        if not put_back_first:
            raise
        why = str(exc) if isinstance(exc, BackupProblem) else f"The backup couldn't be restored: {exc}"
        raise BackupProblem(f"{why.rstrip('.')}. {put_back_first}") from exc


def _replace_whats_here(item: Staged, accept_key_problem: bool, actor: str, when_swapped: Optional[Callable[[], None]]) -> dict[str, Any]:
    report = item.report
    try:
        connects = restored_access.settle(item.folder / "syntropy.db", restored_access.here(), _keys_to_try(item.key))
    except sqlite3.Error as exc:
        raise BackupProblem(f"This backup couldn't be made ready, so it wasn't restored: {exc}") from exc
    _encrypt_what_came_in(item)
    aside, old_key = _swap(item)
    try:
        forget_everything_kept()
        if when_swapped:
            when_swapped()
        _settle(report, accept_key_problem, actor)
        imaging.belong_here()
    except (db.StartupProblem, sqlite3.Error, OSError) as exc:
        log.exception("The restored database didn't open")
        if left := _put_back_alone(aside, old_key):
            raise BackupProblem(f"The restored data wouldn't open: {str(exc).rstrip('.')}. {left}") from exc
        raise BackupProblem(f"The restored data wouldn't open, so everything has been put back as it was: {exc}") from exc
    if aside:
        try:
            db.remove_file(aside / _UNFINISHED)
        except OSError as exc:
            log.warning("Couldn't remove %s: %s", aside / _UNFINISHED, exc)
            with suppress(OSError):
                (aside / _FINISHED).touch()
        _prune_safety_copies(aside.parent)
    with _lock:
        _staged.pop(item.id, None)
    shutil.rmtree(item.folder, ignore_errors=True)
    return {**report, "connects": connects, "safety_copy": str(aside) if aside else None}


IN_USE_TEXT = ("Another program is using the database: the Syntropy Health app or server, the command line, or an AI app using "
               "its MCP server. Close it, then try again.")
CANT_TELL_TEXT = ("Syntropy Health couldn't tell whether another program is using the database ({}), so it hasn't been "
                  "replaced. Close the Syntropy Health app or server, and any AI app using its MCP server, then try again.")
# Where SQLite locks a database file, on every system: a reader holds a shared lock on part of this range, a writer the whole.
_SHARED_FIRST = 0x40000000 + 2
_SHARED_SIZE = 510


def in_use_elsewhere() -> Optional[str]:
    """Another program with the database open, in words for the person, or None. In WAL mode every open connection holds a
    shared lock on the file, so an exclusive lock can only be had when nothing else has it open, however idle. SQLite asks
    for that lock only once it has read the file, which it can't without the key, or when the file is damaged: both are when
    a backup is wanted, so then the system's lock is tried directly. If that can't be had either, the answer is that it
    can't be told, and nothing is replaced."""
    path = config.db_path()
    if not path.exists() or not path.stat().st_size:
        return None
    conn = None
    unread: Optional[Exception] = None
    try:
        try:
            conn = db.open_connection(path, timeout=0.2)
        except db.StartupProblem:       # no key: this is only about who has the file open
            conn = sqlite3.connect(str(path), timeout=0.2, isolation_level=None)
        conn.execute("PRAGMA busy_timeout = 200")
        conn.execute("PRAGMA locking_mode = EXCLUSIVE")
        conn.execute("BEGIN EXCLUSIVE")
        conn.execute("COMMIT")
    except sqlite3.OperationalError as exc:
        if db.is_busy(exc):
            return IN_USE_TEXT
        unread = exc
    except sqlite3.DatabaseError as exc:
        unread = exc
    finally:
        if conn:
            conn.close()
    if unread is None:
        return None
    try:
        return IN_USE_TEXT if _locked_by_another_program(path) else None
    except OSError as exc:
        log.warning("Couldn't tell whether the database is in use: %s (and SQLite: %s)", exc, unread)
        return CANT_TELL_TEXT.format(exc.strerror or exc)


def _locked_by_another_program(path: Path) -> bool:
    """Whether another program holds SQLite's lock on this file, asked of the system rather than of SQLite. The lock is held
    for an instant if it can be had. Raises OSError when the question can't be asked. This process's own connections are
    closed first: on a Mac or Linux closing any handle on a file lets go of every lock this process has on it."""
    db.close_readers()
    fd = os.open(path, os.O_RDWR | getattr(os, "O_BINARY", 0))
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, _SHARED_FIRST, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, _SHARED_SIZE)
            except PermissionError:
                return True
            except OSError as exc:
                if exc.errno in (errno.EACCES, errno.EDEADLOCK):
                    return True
                raise
            os.lseek(fd, _SHARED_FIRST, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, _SHARED_SIZE)
            return False
        import fcntl
        try:
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB, _SHARED_SIZE, _SHARED_FIRST, os.SEEK_SET)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                return True
            raise
        fcntl.lockf(fd, fcntl.LOCK_UN, _SHARED_SIZE, _SHARED_FIRST, os.SEEK_SET)
        return False
    finally:
        os.close(fd)


RESTORING_TEXT = "Syntropy Health is putting a backup back. This usually takes a minute, then you can sign in again."
_BUSY_SECONDS = 30.0


def restore_in_server(app: Any, item: Staged, accept_key_problem: bool = False) -> dict[str, Any]:
    """From Settings or the first-run screen: every other request is told to wait, background work stops, and only when
    nothing is touching the database does the swap happen. If that can't be had, nothing has changed."""
    from app import main
    from app.core import data_fixes
    from app.services import imports, updates
    from app.store import biometrics

    if not item.report["key"]["ok"] and (not accept_key_problem or item.report["key"].get("blocking")):
        raise BackupProblem(item.report["key"]["message"])
    before, app.state.problem = app.state.problem, RESTORING_TEXT
    try:
        imports.stop_running()      # before the pause, which an import's next batch would wait out and then write to what's restored
        db.pause(RESTORING_TEXT)
    except BaseException:
        app.state.problem = before
        raise
    begun = False
    try:
        data_fixes.stop()
        maintenance.stop()
        if not db.wait_until_idle(_BUSY_SECONDS):
            raise BackupProblem("Syntropy Health is busy with a long task, such as another backup, a download or deleting someone's "
                                "data. Try again when it has finished.")
        if not staged(item.id):     # cleared by a delete this was waiting for
            raise CheckExpired()
        begun = True
        db.close_readers()
        return apply(item, accept_key_problem, actor="user", when_swapped=db.resume)
    finally:
        db.resume()
        try:
            if begun:
                main._start_up()
            else:       # what's still busy may hold the write lock, which a start-up needs
                biometrics.resume_rebuilds()
            app.state.problem = None
            maintenance.start()
            data_fixes.start()
            main.finish_deletes()       # what this interrupted, if the records from before are back, or what the backup caught halfway
            updates.now_working()
        except db.StartupProblem as exc:
            app.state.problem = str(exc)
        except (sqlite3.Error, OSError) as exc:
            log.exception("Couldn't start again after restoring")
            app.state.problem = f"Syntropy Health couldn't start again after restoring: {exc}. Restart it."
