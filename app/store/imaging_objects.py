"""Where scans are kept: files on disk, outside the database, each encrypted with a key of its own.

A scan is too large for the database: a single CT runs to hundreds of megabytes, and everything in the database is
copied whole into each backup and each copy made before an upgrade. So the images live under ``<data dir>/imaging/objects``
and the database only says which file belongs to what (the imaging_objects table).

Each file is the same bytes whoever stores them, so it's named after its contents and kept once: bringing the same disc
in twice adds nothing. The name is a keyed hash, so a file's name says nothing about what's in it to someone who only
has the disk.

The layout of a file:
  8 bytes   "SYNIMG1\\n"
  12 + 56   a nonce, then the file's own key and its length, sealed with the store's key (from the master key)
  then      the contents in pieces of 256 KiB, each sealed with the file's key (AES-256-GCM; the piece's number is its
            nonce, so pieces can't be swapped or repeated, and the sealed length catches a file cut short)
Pieces of a fixed size mean any part of a file can be read without decrypting what comes before it, which is what lets
the viewer ask for a range."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import shutil
import struct
import time
from contextlib import suppress
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import BinaryIO, Iterable, Iterator, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core import config, db, security

log = logging.getLogger("syntropy.imaging")

MAGIC = b"SYNIMG1\n"
PIECE = 256 * 1024
HELD = 64 * PIECE                                # up to this much is held in memory rather than read twice
_TAG = 16
_HEADER = len(MAGIC) + 12 + 32 + 8 + _TAG        # 76 bytes
FOLDER = "imaging"


class Damaged(OSError):
    """The file isn't what was stored: cut short, changed, or sealed with another key."""


def folder(make: bool = True) -> Path:
    path = config.data_dir() / FOLDER / "objects"
    if make:
        path.mkdir(parents=True, exist_ok=True)
    return path


def _path(name: str) -> Path:
    if not is_name(name):
        raise ValueError("not an object name")
    return folder() / name[:2] / name


def _store_key() -> bytes:
    return security.derived_key("imaging-store")


def _name_of(digest: bytes) -> str:
    return hmac.new(security.derived_key("imaging-names"), digest, hashlib.sha256).hexdigest()


def _seal(pieces: Iterable[bytes], out: BinaryIO, store_key: bytes) -> tuple[bytes, int]:
    """Writes one file in the store's form. Returns the hash of what went in, and its length."""
    key, digest, length = secrets.token_bytes(32), hashlib.sha256(), 0
    sealer = AESGCM(key)
    out.write(b"\0" * _HEADER)                      # the header goes in last, once the length is known
    index, held = 0, bytearray()
    for piece in pieces:
        digest.update(piece)
        length += len(piece)
        held += piece
        while len(held) >= PIECE:
            out.write(sealer.encrypt(index.to_bytes(12, "big"), bytes(held[:PIECE]), None))
            del held[:PIECE]
            index += 1
    if held:
        out.write(sealer.encrypt(index.to_bytes(12, "big"), bytes(held), None))
    nonce = secrets.token_bytes(12)
    out.seek(0)
    out.write(MAGIC + nonce + AESGCM(store_key).encrypt(nonce, key + struct.pack(">Q", length), MAGIC))
    out.flush()
    os.fsync(out.fileno())
    return digest.digest(), length


def put(data: bytes | Iterable[bytes]) -> tuple[str, int]:
    """Keeps the bytes and returns the file's name and length. The same bytes again are the same file."""
    pieces = [data] if isinstance(data, (bytes, bytearray, memoryview)) else data
    waiting = folder() / f".new-{secrets.token_hex(8)}"
    fd = os.open(waiting, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            digest, length = _seal(pieces, out, _store_key())
        name = _name_of(digest)
        target = _path(name)
        if target.exists() and _sound(name):
            waiting.unlink()
        else:
            made = not target.parent.exists()
            target.parent.mkdir(exist_ok=True)
            os.replace(waiting, target)
            # The database names the file as soon as this returns: the rename has to survive a power cut too.
            _sync_folder(target.parent)
            if made:
                _sync_folder(target.parent.parent)
        return name, length
    except BaseException:
        waiting.unlink(missing_ok=True)
        raise


def _sound(name: str) -> bool:
    try:
        whole(name)
        return True
    except Damaged:         # so what was just brought in takes its place
        return False


def _sync_folder(path: Path) -> None:
    if os.name == "nt":             # Windows can't open a folder to flush it; NTFS logs the rename itself
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def seal_plain_copies(plain: Path, objects: Path, master: Optional[bytes] = None) -> int:
    """For a backup that was made unencrypted: each file in `plain`, named as it was in the store, is put into
    `objects` in the store's form, under the key the server will have (`master`, or the one in use). The plain copies
    are removed as they go."""
    store_key = security.derived_key("imaging-store", master)
    done = 0
    for source in sorted(plain.iterdir()) if plain.is_dir() else []:
        name = source.name
        if not is_name(name):
            continue
        target = objects / name[:2] / name
        target.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(source, "rb") as file, os.fdopen(fd, "wb") as out:
            _seal(iter(lambda: file.read(PIECE), b""), out, store_key)
        source.unlink()
        done += 1
    return done


def is_name(name: str) -> bool:
    return len(name) == 64 and all(c in "0123456789abcdef" for c in name)


def files_in(objects: Path) -> Iterator[Path]:
    """The files of a store, this one or one that came in a backup."""
    for file in sorted(objects.glob("??/*")) if objects.is_dir() else []:
        if is_name(file.name):
            yield file


def _header_key(head: bytes, store_keys: list[bytes]) -> Optional[tuple[bytes, bytes]]:
    """The file's own key and length, opened with whichever of `store_keys` it was sealed with, and that store key."""
    if len(head) != _HEADER or head[:8] != MAGIC:
        return None
    for store_key in store_keys:
        try:
            return AESGCM(store_key).decrypt(head[8:20], head[20:], MAGIC), store_key
        except InvalidTag:
            continue
    return None


def opens(objects: Path, masters: list[bytes]) -> Optional[bool]:
    """Whether a store's files (a backup's, before it's restored) open with one of these master keys: None when it has
    none. One file is enough to tell, since they're all sealed with the key in use when they were stored."""
    first = next(files_in(objects), None)
    if first is None:
        return None
    with open(first, "rb") as file:
        return _header_key(file.read(_HEADER), [security.derived_key("imaging-store", m) for m in masters if m]) is not None


def reseal(objects: Path, master: bytes, others: list[bytes]) -> int:
    """For a backup restored on a server that keeps its own key: each file sealed under one of `others` is sealed again
    under `master`. Only the header changes (the file's own key, wrapped again); its pieces stay as they are."""
    keep = security.derived_key("imaging-store", master)
    known = [keep, *(security.derived_key("imaging-store", m) for m in others if m and m != master)]
    done = 0
    for path in files_in(objects):
        with open(path, "r+b") as file:
            found = _header_key(file.read(_HEADER), known)
            if found is None or found[1] == keep:       # under no key known here, or under the right one already
                continue
            nonce = secrets.token_bytes(12)
            file.seek(0)
            file.write(MAGIC + nonce + AESGCM(keep).encrypt(nonce, found[0], MAGIC))
            file.flush()
            os.fsync(file.fileno())
        done += 1
    return done


# Beside the files, here and in a folder they were set aside in: which database they belong to.
_WHOSE = "whose.json"
# In a folder of scans that were set aside, where a setting keeps the database somewhere else than the scans: the folder it went to.
_DATABASE = ".database"


@dataclass
class Whose:
    """``id``: what the database they belong to calls itself (imaging.called), or None when that isn't known. ``others``: the
    files that belong to another one, and to which ("" when that isn't known). ``never``: in a folder where it isn't known,
    the databases that were here meanwhile, so it's none of those."""
    id: Optional[str] = None
    others: dict[str, str] = field(default_factory=dict)
    never: list[str] = field(default_factory=list)
    readable: bool = True


def whose(place: Optional[Path] = None) -> Whose:
    try:
        noted = Whose(**json.loads(((place or config.data_dir()) / FOLDER / _WHOSE).read_text()))
        if not isinstance(noted.others, dict) or not isinstance(noted.never, list):
            raise ValueError("not a note")
        return noted
    except FileNotFoundError:
        return Whose()
    except (OSError, ValueError, TypeError) as exc:
        log.warning("Whose scans these are couldn't be read, so none are deleted: %s", type(exc).__name__)
        return Whose(readable=False)


def note_whose(noted: Whose, place: Optional[Path] = None) -> None:
    note = (place or config.data_dir()) / FOLDER / _WHOSE
    note.parent.mkdir(parents=True, exist_ok=True)
    new = note.with_name(f".new-{_WHOSE}")
    with open(new, "w") as file:
        json.dump({"id": noted.id, "others": noted.others, "never": noted.never}, file)
        file.flush()
        os.fsync(file.fileno())
    os.replace(new, note)


def belongs_to(database: Optional[str]) -> None:
    """After a restore, which has kept a copy of everything: what isn't in the backup can go, as it always has. None: to whichever
    database is here at the next start."""
    noted = whose()
    if noted.readable and noted.id != database and (noted.id or next(names(), None)):
        note_whose(replace(noted, id=database))


def set_aside(others: dict[str, str], shared: set[str], database: Optional[str]) -> dict[str, str]:
    """Files that belong to another database than this one (``database``) go to a folder of their own, and those this one has as
    well (``shared``) are in both. Returns the ones that couldn't be put there yet: held open, say."""
    left: dict[str, str] = {}
    for owner in sorted(set(others.values())):
        place = next((p for p in places_kept() if owner and whose(p).id == owner and not _has_its_database(p)), None) or db.aside_folder(config.data_dir())
        noted = whose(place)
        note_whose(replace(noted, id=owner) if owner else replace(noted, never=[*noted.never, database or ""]), place)
        for name in (n for n, o in others.items() if o == owner):
            target = place / FOLDER / "objects" / name[:2] / name
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                if name in shared:
                    _link(_path(name), target)
                else:
                    os.replace(_path(name), target)
            except FileNotFoundError:
                pass
            except OSError as exc:
                log.warning("A scan's file from another database couldn't be moved yet: %s", exc.strerror)
                left[name] = owner
        _remove_empty(place)
        if place.is_dir():
            log.warning("There were scans here from another database. They're kept in %s", place)
    return left


def _remove_empty(place: Path) -> None:
    """A folder that scans were moved to or from, where nothing is left in it."""
    objects = place / FOLDER / "objects"
    for folder in (*(objects.iterdir() if objects.is_dir() else ()), objects):
        with suppress(OSError):         # something's in it
            folder.rmdir()
    if objects.is_dir():
        return
    (objects.parent / _WHOSE).unlink(missing_ok=True)
    with suppress(OSError):
        objects.parent.rmdir()
    if {f.name for f in place.iterdir()} <= {_DATABASE}:
        shutil.rmtree(place, ignore_errors=True)


def its_database_is_in(place: Path, folder: Path) -> None:
    """Notes where the database went that the scans in ``place`` are kept for."""
    (place / _DATABASE).write_text(str(folder))


def _has_its_database(place: Path) -> bool:
    name, note = config.db_path().name, place / _DATABASE
    return (place / name).exists() or note.exists() and (Path(note.read_text()) / name).exists()


def places_kept(aside: bool = True) -> list[Path]:
    """Folders with scans in them, the newest first: those set aside, or the copies made before a restore."""
    found = config.data_dir().glob(f"{db.SET_ASIDE}*") if aside else (config.db_path().parent / db.PRE_RESTORE_DIR).glob("*")
    return [place for place in sorted(found, reverse=True) if (place / FOLDER / "objects").is_dir()]


def _is_for(place: Path, database: str, new: bool) -> bool:
    """Whether the scans in this folder are kept for the database that's here, and no longer for one that's in the folder itself."""
    noted, has_its_own = whose(place), _has_its_database(place)
    if noted.id or not noted.readable:
        return noted.id == database and not has_its_own
    if database in noted.never:
        return False
    # From before there was a note. The database they belong to wasn't here since, so any that was is another one.
    if new or has_its_own:
        noted.never.append(database)
    else:
        noted.id = database
    note_whose(noted, place)
    return noted.id == database


def take_back(names: set[str], database: str, new: bool) -> int:
    """Files this database names that aren't here, from what was kept when another took its place: a set-aside folder, or the copy
    made before a restore. From a folder that was kept for this very database they're moved, not copied: what's deleted from now on
    has to be gone from there as well. ``new``: nobody has been in this database. Returns how many were found."""
    missing, found = {name for name in names if not _path(name).exists()}, 0
    places = []
    for place in places_kept():
        try:
            places.append((place, _is_for(place, database, new)))
        except OSError as exc:
            log.warning("Scans kept in %s were left as they are: %s", place, exc.strerror)
    places.sort(key=lambda p: not p[1])         # its own first
    for place, its in (*places, *((p, False) for p in places_kept(aside=False))):
        if not its and not missing:
            continue
        for there in list(files_in(place / FOLDER / "objects")):
            if there.name not in names or not its and there.name not in missing:
                continue
            try:                    # each by itself: one that's held open doesn't keep the rest from coming back
                if there.name not in missing:
                    there.unlink()
                    continue
                if its:
                    _path(there.name).parent.mkdir(parents=True, exist_ok=True)
                    os.replace(there, _path(there.name))
                else:
                    _link(there, _path(there.name))
                missing.discard(there.name)
                found += 1
            except OSError as exc:
                log.warning("A scan's file kept beside the database couldn't be brought back yet: %s", exc.strerror)
        if its:
            _remove_empty(place)
    return found


def _link(there: Path, target: Path) -> None:
    """The same file in a second place, taking no more room where the drive can do that."""
    target.parent.mkdir(parents=True, exist_ok=True)
    waiting = target.parent.parent / f".new-{secrets.token_hex(8)}"
    try:
        os.link(there, waiting)
    except FileNotFoundError:
        raise
    except OSError:             # a drive without links
        shutil.copyfile(there, waiting)
    os.replace(waiting, target)


def path_in_backup(name: str) -> str:
    return f"{FOLDER}/objects/{name[:2]}/{name}"


def file_of(name: str) -> Path:
    """Where a file is on disk, as stored (encrypted): for copying it whole into a backup."""
    return _path(name)


def _open(name: str) -> tuple[object, AESGCM, int]:
    try:
        file = open(_path(name), "rb")
    except FileNotFoundError as exc:
        raise Damaged("A scan's file is missing from this computer.") from exc
    head = file.read(_HEADER)
    try:
        if len(head) != _HEADER or head[:8] != MAGIC:
            raise Damaged("A scan's file isn't in the form it was stored in.")
        opened = AESGCM(_store_key()).decrypt(head[8:20], head[20:], MAGIC)
    except InvalidTag as exc:
        file.close()
        raise Damaged("A scan's file was stored with a different encryption key.") from exc
    except Damaged:
        file.close()
        raise
    return file, AESGCM(opened[:32]), struct.unpack(">Q", opened[32:])[0]


def size(name: str) -> int:
    file, _, length = _open(name)
    file.close()
    return length


def read(name: str, start: int = 0, end: Optional[int] = None) -> Iterator[bytes]:
    """The file's bytes from `start` up to (not including) `end`, a piece at a time. Only the pieces asked for are
    read and decrypted."""
    file, opener, length = _open(name)
    try:
        end = length if end is None else min(end, length)
        index = start // PIECE
        while index * PIECE < end:
            file.seek(_HEADER + index * (PIECE + _TAG))
            sealed = file.read(min(PIECE, length - index * PIECE) + _TAG)
            try:
                plain = opener.decrypt(index.to_bytes(12, "big"), sealed, None)
            except InvalidTag as exc:
                raise Damaged("A scan's file is damaged.") from exc
            first = index * PIECE
            yield plain[max(start - first, 0): end - first]
            index += 1
    finally:
        file.close()


def read_all(name: str) -> bytes:
    return b"".join(read(name))


def whole(name: str) -> Iterable[bytes]:
    """The file's bytes for a zip, read through before the first is handed out: a damaged file raises here, while none of
    it is in the zip yet. A large one is read twice, and never held."""
    try:
        if size(name) <= HELD:
            return [read_all(name)]
        for _ in read(name):
            pass
    except Damaged:
        raise
    except OSError as exc:              # a bad place on the disk
        raise Damaged("A scan's file can't be read from the disk.") from exc
    return read(name)


def delete(names: Iterable[str]) -> tuple[int, list[str]]:
    """Removes files, and says how many went and which couldn't. The caller has made sure nothing refers to them any more."""
    gone, left = 0, []
    for name in names:
        try:
            _path(name).unlink()
            gone += 1
        except (FileNotFoundError, ValueError):
            pass
        except OSError as exc:              # Windows won't remove a file while anything has it open
            log.info("A scan's file couldn't be removed yet: %s", exc.strerror)
            left.append(name)
    return gone, left


def names() -> Iterator[str]:
    """Every file in the store."""
    home = folder(make=False)
    if not home.is_dir():
        return
    for shelf in home.iterdir():
        if shelf.is_dir():
            for f in shelf.iterdir():
                if len(f.name) == 64:
                    yield f.name


def clear_unfinished(older_than: float = 3600.0) -> None:
    """Files a stopped import left half written."""
    home = folder(make=False)
    for f in home.glob(".new-*") if home.is_dir() else []:
        try:
            if time.time() - f.stat().st_mtime > older_than:
                f.unlink()
        except OSError:
            pass


def stored_bytes() -> int:
    """How much disk the store takes."""
    total = 0
    for name in names():
        try:
            total += _path(name).stat().st_size
        except OSError:
            pass
    return total
