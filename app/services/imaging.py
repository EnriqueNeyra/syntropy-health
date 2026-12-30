"""Bringing scans in: from the zip a hospital's portal gives, or the files of an imaging disc.

Every file is looked at for what it is, not what it's called: discs name their images IM000001 and bury them among
viewer programs. What is an image is grouped into studies and series by the ids the scanner wrote, kept byte for byte,
and turned once into what the viewer shows (app.services.imaging_dicom does the reading). The rest is counted and
left out. Bringing the same files in again adds nothing.

Each study is also filed among the person's records, beside the radiologist's report when a portal has sent one."""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import io
import json
import logging
import re
import secrets
import threading
import time
import zipfile
import zlib
from collections import Counter, OrderedDict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterable, Iterator, NamedTuple, Optional

import numpy as np

from app.connectors import fhir_normalize
from app.core import context, memory, private_files
from app.core.db import db, note_deleted, read, rows_to_dicts
from app.services import imaging_3d
from app.services import imaging_dicom as dicom
from app.services import imaging_files as files
from app.store import imaging, imaging_objects, profiles, records

log = logging.getLogger("syntropy.imaging")

HEAD = 256 * 1024                    # enough of a file to read everything before its pixels
MAX_FILE = 2 * 1024 ** 3             # one image file
MAX_FILES = 200_000
MAX_RATIO = 400                      # how far a file in a zip may unpack: images barely shrink, a zip bomb shrinks enormously
_RATIO_FROM = 1024 * 1024
SMALL_FROM = 24 * 1024 * 1024        # a volume beyond this also gets a half-size copy, for phones
PACKED = "application/gzip"         # how a volume is kept: gzip, which every browser unpacks by itself
BROKEN = "This zip couldn't be read: it may be damaged or cut short. Download it again, or copy it again."
NOT_A_SCAN = "No scans were found. Add the zip from your patient portal, or the whole folder or disc you were given."
MAX_INNER_ZIPS = 200                 # zips inside the zip, opened one inside another at most INNER_DEPTH deep
INNER_DEPTH = 3
_BROKEN_ZIP = (zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error, OSError, EOFError)


@dataclass
class Entry:
    """One file offered for import."""
    name: str
    size: int
    head: Callable[[], bytes]        # its first HEAD bytes
    read: Callable[[], bytes]        # all of it
    kept: Optional[str] = None       # its name in the store, when it's a file kept before
    open: Optional[Callable[[], Any]] = None   # all of it a part at a time, for a file too large to hold (a video)


class _Rewound:
    """The uploaded file from its start, as something to read and leave open: the upload is closed by its owner."""

    def __init__(self, file: BinaryIO) -> None:
        self.file = file
        file.seek(0)

    def read(self, size: int = -1) -> bytes:
        return self.file.read(size)

    def __enter__(self) -> "_Rewound":
        return self

    def __exit__(self, *_: Any) -> None:
        pass


def _pieces(entry: Entry) -> Iterator[bytes]:
    """A file a part at a time, so a large one is never held whole."""
    if entry.open is None:
        yield entry.read()
        return
    total = 0
    with entry.open() as source:
        while piece := source.read(8 << 20):
            total += len(piece)
            if total > MAX_FILE:
                raise ValueError("too large")
            yield piece


class NothingFound(ValueError):
    pass


class _Passing(Exception):
    """Not the files' fault (the disk is full, the server is stopping): it ends the import, and is raised again as
    itself once past the parts that would count it against a file."""

    def __init__(self, cause: BaseException) -> None:
        super().__init__(str(cause))
        self.cause = cause


class _Unreadable(Exception):
    """A file in the upload whose bytes couldn't be read again (a damaged or cut-short zip)."""


def _store(data: Any) -> tuple[str, int]:
    try:
        return imaging_objects.put(data)
    except OSError as exc:
        raise _Passing(exc) from exc


def zip_entries(archive: zipfile.ZipFile, prefix: str = "", named: str = "") -> Iterable[Entry]:
    """The files in a zip. `named` goes before each one's name: the zip's own, for a zip inside another."""
    count = 0
    for info in archive.infolist():
        if info.is_dir() or not info.filename.startswith(prefix):
            continue
        count += 1
        if count > MAX_FILES:
            raise ValueError("This zip holds more files than can be imported at once.")
        too_big = info.file_size > MAX_FILE or (info.file_size > _RATIO_FROM and info.file_size > max(info.compress_size, 1) * MAX_RATIO)

        def head(info: zipfile.ZipInfo = info, too_big: bool = too_big) -> bytes:
            if too_big:
                return b""
            with archive.open(info) as f:
                return f.read(HEAD)

        def whole(info: zipfile.ZipInfo = info) -> bytes:
            with archive.open(info) as f:
                data = f.read(MAX_FILE + 1)
            if len(data) > MAX_FILE:
                raise ValueError("too large")
            return data
        yield Entry(named + info.filename[len(prefix):], info.file_size, head, whole, open=lambda info=info: archive.open(info))


def holds_dicom(archive: zipfile.ZipFile) -> bool:
    """Whether a zip added where any file can be is one of scans: it has the index every imaging disc does, or one of its first
    files is DICOM."""
    held = [info for info in archive.infolist() if not info.is_dir()]
    if any(info.filename.replace("\\", "/").rsplit("/", 1)[-1].upper() == "DICOMDIR" for info in held):
        return True
    for info in held[:200]:
        try:
            with archive.open(info) as f:
                if dicom.looks_like_dicom(f.read(1024)):
                    return True
        except _BROKEN_ZIP:
            continue
    return False


def _inner_zips(spool: Path, held: contextlib.ExitStack) -> Callable[[Entry], Iterable[Entry]]:
    """Opens a zip found inside the upload (some portals give one zip per study, inside one for all). It's copied out
    first, kept private like the upload, and removed when the import ends."""
    def open_inner(entry: Entry) -> Iterable[Entry]:
        target = spool / f".scan-inner-{secrets.token_hex(8)}"
        out = private_files.create(target)
        held.callback(lambda: (private_files.forget(target), target.unlink(missing_ok=True)))
        try:
            for piece in _pieces(entry):
                out.write(piece)
            private_files.keep(target, out)
        except BaseException:
            out.close()
            raise
        file = private_files.open_read(target)
        held.callback(file.close)
        archive = zipfile.ZipFile(file)
        held.callback(archive.close)
        return zip_entries(archive, named=entry.name.rstrip("/") + "/")
    return open_inner


def import_upload(profile_id: str, connection_id: str, source_name: str, path: Any, filename: str,
                  progress: Callable[[int, int], None]) -> dict[str, Any]:
    """An uploaded file: a zip of images, or one image."""
    file = private_files.open_read(path)
    try:
        with contextlib.ExitStack() as held:
            inner = _inner_zips(Path(path).parent, held)
            if zipfile.is_zipfile(file):
                file.seek(0)
                try:
                    archive = zipfile.ZipFile(file)
                except _BROKEN_ZIP as exc:
                    raise ValueError(BROKEN) from exc
                with archive:
                    return bring_in(profile_id, connection_id, source_name, zip_entries(archive), progress, inner)
            file.seek(0, io.SEEK_END)
            size = file.tell()
            if size > MAX_FILE:
                raise NothingFound(NOT_A_SCAN)

            def part(length: int) -> bytes:
                file.seek(0)
                return file.read(length)
            one = Entry(filename, size, lambda: part(HEAD), lambda: part(-1), open=lambda: _Rewound(file))
            return bring_in(profile_id, connection_id, source_name, [one], progress, inner)
    finally:
        file.close()


def _header(entry: Entry, head: Optional[bytes] = None) -> Optional[dicom.Instance]:
    head = entry.head() if head is None else head
    if not dicom.looks_like_dicom(head):
        return None
    found = dicom.read_header(io.BytesIO(head), entry.name, entry.size)
    # Everything the import needs comes before the picture's size. A file whose start didn't reach that far is read
    # whole, and so is one whose list of frames goes on past it.
    if entry.size > len(head) and (found is None or "Rows" not in found.header or dicom.cut_short(found.header)):
        found = dicom.read_header(io.BytesIO(entry.read()), entry.name, entry.size)
    if found is not None:
        found.header.remove_private_tags()
        for held in ("IconImageSequence", "EncapsulatedDocument"):     # read again when the series is kept
            if held in found.header:
                del found.header[held]
    return found


def bring_in(profile_id: str, connection_id: str, source_name: str, entries: Iterable[Entry],
             progress: Callable[[int, int], None], inner: Optional[Callable[[Entry], Iterable[Entry]]] = None) -> dict[str, Any]:
    """Files into studies. `progress(done, total)` is called as it goes, and may raise to stop it. `inner` opens a zip
    found among the files."""
    try:
        return _bring_in(profile_id, connection_id, source_name, entries, progress, inner)
    except _Passing as exc:
        raise exc.cause from None


def _folded(name: str) -> str:
    """A file's place in the upload, as compared with the name a header gives another file."""
    parts: list[str] = []
    for part in name.replace("\\", "/").split("/"):
        if part == "..":
            parts = parts[:-1]
        elif part not in ("", "."):
            parts.append(part)
    return "/".join(parts).lower()


def name_in_zip(name: str, count: int, used: set[str]) -> str:
    """An original's name as it was brought in, made safe to write into a zip: its folders kept (a volume's header names
    its data file beside it) and its extension kept, nothing that climbs out of the zip. `used` collects the names given."""
    parts = []
    for part in (p for p in re.split(r"[\\/]+", name) if p not in ("", ".", "..")):
        part = re.sub(r"[^\w .()+-]", "_", part)
        if len(part) > 80:
            stem, dot, ext = part.partition(".")
            ext = (dot + ext)[-20:] if dot else ""
            part = stem[:80 - len(ext)] + ext
        parts.append(part)
    safe = "/".join(parts) or f"image-{count:05d}.dcm"
    while safe in used:
        folder, _, base = safe.rpartition("/")
        safe = f"{folder}/{count:05d}-{base}" if folder else f"{count:05d}-{base}"
    used.add(safe)
    return safe


def _folder(name: str) -> str:
    folded = name.replace("\\", "/").strip("/")
    return folded.rsplit("/", 1)[0] if "/" in folded else ""


def _stem(name: str) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return re.sub(r"(\.nii)?\.[A-Za-z0-9]{1,5}$", "", base, flags=re.I) or base


def _no_room(exc: BaseException) -> bool:
    return isinstance(exc, OSError) and exc.errno in (28, 122)         # ENOSPC, EDQUOT


def _bring_in(profile_id: str, connection_id: str, source_name: str, entries: Iterable[Entry],
              progress: Callable[[int, int], None], inner: Optional[Callable[[Entry], Iterable[Entry]]]) -> dict[str, Any]:
    source: dict[str, Entry] = {}
    studies: dict[str, dict[str, list[dicom.Instance]]] = {}
    loose: dict[str, list[tuple[files.Found, Entry, bytes]]] = {}       # files that aren't DICOM, by the folder they're in
    by_name: dict[str, Entry] = {}                                     # every file, for a header that names its data file
    passed_over: list[str] = []                                        # what isn't a scan
    seen: set[str] = set()
    left = {"not_images": 0, "unreadable": 0, "already_here": 0}
    pending: list[Iterator[Entry]] = [iter(entries)]
    count = opened = 0
    while pending:
        entry = next(pending[-1], None)
        if entry is None:
            pending.pop()
            continue
        count += 1
        if count > MAX_FILES:
            raise ValueError("This holds more files than can be imported at once.")
        if count % 50 == 0:
            progress(0, 0)
        try:
            head = entry.head()
            if head[:4] == b"PK\x03\x04" and inner and len(pending) <= INNER_DEPTH and opened < MAX_INNER_ZIPS:
                opened += 1
                pending.append(iter(inner(entry)))
                continue
            found = _header(entry, head)
        except (ValueError, *_BROKEN_ZIP) as exc:
            if _no_room(exc):
                raise
            left["unreadable"] += 1
            continue
        by_name[_folded(entry.name)] = entry
        if found is None:
            what = files.identify(head, entry.size)
            if what:
                loose.setdefault(_folder(entry.name), []).append((what, entry, hashlib.sha256(head).digest()))
            else:
                passed_over.append(entry.name)
            continue
        if found.sop_uid in seen:           # discs sometimes carry an image twice
            continue
        seen.add(found.sop_uid)
        found.key = str(count)              # a zip may hold two files under one name
        source[found.key] = entry
        studies.setdefault(found.study_uid, {}).setdefault(found.series_uid, []).append(found)

    # Pictures and videos beside DICOM files are the disc's viewer program's own (its buttons and splash screens), and a
    # header's data file is part of that header's volume.
    named = {_folded(f"{folder}/{files.data_file_of(what, entry.name)}") for folder, group in loose.items()
             for what, entry, _ in group if what.kind == files.VOLUME_FILE and files.data_file_of(what, entry.name)}
    for folder in list(loose):
        kept = [item for item in loose[folder] if _folded(item[1].name) not in named
                and not (studies and item[0].kind in (files.PICTURE_FILE, files.VIDEO_FILE))]
        passed_over += [item[1].name for item in loose[folder] if item not in kept and _folded(item[1].name) not in named]
        if kept:
            loose[folder] = kept
        else:
            del loose[folder]
    left["not_images"] = sum(1 for name in passed_over if _folded(name) not in named)
    total = len(source) + sum(len(group) for group in loose.values())
    if not total:
        raise NothingFound(BROKEN if left["unreadable"] and not left["not_images"] else NOT_A_SCAN)
    done, said = 0, 0.0
    progress(done, total)

    def tick(more: int) -> None:
        nonlocal said
        if time.monotonic() - said < 0.25:
            return
        said = time.monotonic()
        try:
            progress(done + more, total)
        except Exception as exc:  # noqa: BLE001 - asked to stop: past everything that would take it for a bad file
            raise _Passing(exc) from exc

    out = []
    for study_uid, series in studies.items():
        everything = [i for instances in series.values() for i in instances]
        whom = _who_has_it(profile_id, study_uid, everything)
        fresh = imaging.new_study(profile_id, connection_id, dicom.study_facts(everything), body_area=dicom.suggest_area(everything),
                                  side=dicom.suggest_side(everything))
        new, added = False, 0
        try:
            for instances in sorted(series.values(), key=lambda group: (int(group[0].header.get("SeriesNumber") or 0), group[0].series_uid)):
                with imaging.import_turn, imaging.files_held():
                    study = imaging.find_study(whom, study_uid) or fresh
                    try:
                        took, here, failed = _take_series(study, instances, source, tick)
                    except _Passing:
                        raise
                    except Exception as exc:  # noqa: BLE001 - what a scanner wrote that can't be understood costs that series, not the rest
                        log.warning("A series couldn't be brought in: %s", type(exc).__name__)
                        took, here, failed = 0, 0, len(instances)
                new = new or bool(took and study is fresh)
                added += took
                left["already_here"] += here
                left["unreadable"] += failed
                done += len(instances)
                progress(done, total)
        except BaseException:
            if added and (study := imaging.find_study(whom, study_uid)):
                try:                    # the series that were kept are whole: file what there is, the rest comes with the next try
                    file_record(study["id"], source_name)
                except Exception:  # noqa: BLE001 - the error that stopped the import is the one to report
                    log.warning("A scan's record couldn't be filed after its import stopped")
            raise
        study = imaging.find_study(whom, study_uid)
        if study is None:               # nothing of it could be read
            continue
        if new and nothing_to_ask(study, everything):
            imaging.update_study(study["id"], confirmed_at=time.time())
        if added or not study.get("record_id"):
            file_record(study["id"], source_name)
        if not study.get("report_record_id"):
            link_report(study["id"])
        out.append({**summary(imaging.get_study(study["id"])), "new": new, "series_added": added})   # type: ignore[arg-type]
    for folder, group in loose.items():
        found_study = _bring_in_files(profile_id, connection_id, source_name, folder, group, by_name, tick, left)
        if found_study:
            out.append(found_study)
        done += len(group)
        progress(done, total)
    if not out:
        raise NothingFound(BROKEN if left["unreadable"] else NOT_A_SCAN)
    return {"studies": out, "files": total, **left}


def _who_has_it(profile_id: str, study_uid: str, instances: list[dicom.Instance]) -> str:
    """Whose scans a study goes into: the person's it's added for, or, when the files are another person's here who has it
    already, theirs. What they have isn't kept twice, and what they lack of it is added to it."""
    if imaging.find_study(profile_id, study_uid):
        return profile_id
    other = named_person({"profile_id": profile_id, "person": dicom.study_facts(instances).get("person")})
    return other["id"] if other and imaging.find_study(other["id"], study_uid) else profile_id


def nothing_to_ask(study: dict[str, Any], instances: list[dicom.Instance]) -> bool:
    """Whether a study can be taken as its files say, with no question about it: they're clear on the part of the body, and
    there's only one person here it could be of."""
    return (dicom.area_is_certain(instances, study["body_area"], study["side"]) and not other_name(study)
            and sum(p["relationship"] != profiles.SAMPLE for p in profiles.list_profiles()) == 1)


def _take_series(study: dict[str, Any], instances: list[dicom.Instance], source: dict[str, Entry], tick: Callable[[int], None]) -> tuple[int, int, int]:
    """A series into a study: all of it when it's new, and only the images it lacks when part of it is here already
    (a download cut short, or a portal that splits a study). Returns whether it was added to, how many images were
    here already, and how many couldn't be read."""
    here = imaging.series_by_uid(study["id"], instances[0].series_uid)
    if not here:
        return 1, 0, _add_series(study, instances, source, tick)
    have = imaging.sop_uids_of(here["id"])
    fresh = [i for i in instances if i.sop_uid not in have]
    if not fresh and not not_drawn(here):
        return 0, len(instances), 0
    # The images kept before and the new ones: the series is drawn again from all of them.
    kept = kept_instances(study["id"], here["id"], source)
    failed = _add_series(study, kept + fresh, source, tick, replacing=here["id"], moved=lambda part: _moved(kept, kept + fresh, part))
    if not fresh and not_drawn(imaging.series_by_uid(study["id"], instances[0].series_uid)):       # nor can it be drawn now
        return 0, len(instances), 0
    return 1, len(instances) - len(fresh), failed


def join(study: dict[str, Any], theirs: dict[str, Any]) -> None:
    """A study that's moved to someone who has it already: whatever this copy has that theirs lacks goes into theirs, with its
    bookmarks, and then the copy goes."""
    added = 0
    places: dict[str, tuple[str, int]] = {}
    marks = imaging.marks_of(study["id"])
    try:
        with imaging.import_turn, imaging.files_held():
            for series in imaging.series_of(study["id"]) if not study["study_uid"].startswith(FROM_FILES) else []:
                source: dict[str, Entry] = {}
                if PART not in series["series_uid"] and (instances := kept_instances(study["id"], series["id"], source)):
                    marked = [m for m in marks if _whole(m["series_uid"]) == series["series_uid"]]
                    before = _counted(study["id"], series["series_uid"]) if marked else []
                    added += _take_series(theirs, instances, source, lambda _: None)[0]
                    if marked:
                        places |= _places_in(before, _counted(theirs["id"], series["series_uid"]), marked)
    except _Passing as exc:
        raise exc.cause from None
    imaging.move_marks(study["id"], theirs["id"], places)
    if study.get("record_id"):
        records.delete_record(study["record_id"])
    imaging.delete_study(study["id"])
    if added:
        file_record(theirs["id"])


class _Angle(NamedTuple):
    """One angle of a kept series, as its bookmarks count it: its id, the way it's cut, and its images in order."""
    uid: str
    plane: Optional[str]
    images: list[tuple[tuple[str, Optional[int]], Optional[float]]]


def _whole(series_uid: str) -> str:
    """The scanner's id of the series an angle belongs to."""
    return series_uid.split(PART)[0]


def _counted(study_id: str, series_uid: str) -> list[_Angle]:
    """Every angle of a kept series. Which stack of its images each one is, is told by how many it has and the way they lie."""
    here = [s for s in imaging.series_of(study_id) if _whole(s["series_uid"]) == series_uid]
    first = next((s for s in here if s["series_uid"] == series_uid), None)
    instances = kept_instances(study_id, first["id"], {}) if first else []
    if not instances:
        return []
    stacks = dicom.stacks_of(dicom.frames_of(instances))
    out = []
    for series in here:
        stack = None
        if series["kind"] in dicom.STACKS and stacks:
            n = int(series["series_uid"].partition(PART)[2] or 1) - 1
            like = [k for k, one in enumerate(stacks) if len(one.slices) == series["images"] and dicom.plane_of(one.slices[0].header) == series["plane"]]
            n = n if n in like or not like else like[0]
            if n >= len(stacks):
                continue
            stack = stacks[n]
        out.append(_Angle(series["series_uid"], series["plane"], dicom.order_of(instances, stack)))
    return out


def _places_in(before: list[_Angle], after: list[_Angle], marks: list[dict[str, Any]]) -> dict[str, tuple[str, int]]:
    """Where bookmarks on one copy of a series go on another: each to the same image, whichever angle it's in there and
    however many come before it. One on an image that isn't drawn there goes to the slice nearest to it. A slice cut
    another way is counted across the images, so that one only finds its angle. By the bookmark's id."""
    at = {image: (angle, n) for angle in reversed(after) for n, (image, _) in enumerate(angle.images)}
    places = {}
    for angle in before:
        homes = Counter(at[image][0].uid for image, _ in angle.images if image in at)
        home = next((a for a in after if homes and a.uid == homes.most_common(1)[0][0]), None)
        for mark in marks:
            if mark["series_uid"] != angle.uid or home is None:
                continue
            if mark["plane"] not in (None, angle.plane) or not 0 <= mark["position"] < len(angle.images):
                places[mark["id"]] = (home.uid, mark["position"])
                continue
            image, place = angle.images[mark["position"]]
            if image in at:
                places[mark["id"]] = (at[image][0].uid, at[image][1])
            else:
                near = [(abs(there - place), n) for n, (_, there) in enumerate(home.images) if there is not None and place is not None]
                places[mark["id"]] = (home.uid, min(near)[1] if near else mark["position"])
    return places


def not_drawn(series: Optional[dict[str, Any]]) -> bool:
    """Whether a series is kept without anything of it to show, since nothing here could draw it when it came in."""
    return any(n.get("kind") == "not_drawn" for n in ((series or {}).get("details") or {}).get("notes") or [])


def kept_instances(study_id: str, series_id: str, source: dict[str, Entry], most: Optional[int] = None) -> list[dicom.Instance]:
    """A series' images read back from the store, by their headers: all of them, or the first few. `source` is given what
    finds each one's bytes again."""
    kept = []
    for original in imaging.objects_of(study_id, series_id=series_id, role=imaging.ORIGINAL)[:most]:
        name = original["object"]
        entry = Entry(original["name"] or "", original["size"], lambda name=name: b"".join(imaging_objects.read(name, 0, HEAD)),
                      lambda name=name: imaging_objects.read_all(name), kept=name)
        found = _header(entry)
        if found is None:
            raise ValueError("a kept image couldn't be read again")
        found.key = f"kept:{original['id']}"
        source[found.key] = entry
        kept.append(found)
    return kept


def _moved(before: list[dicom.Instance], after: list[dicom.Instance], part: int = 0) -> dict[int, int]:
    """Where each image of a series is counted once more of it is here, for the bookmarks on them: the same image, or the
    slice nearest to where one that's drawn from another file now was. `part` is which of the series' angles, from 0."""
    was, now = dicom.stacks_of(dicom.frames_of(before)), angles_of(after, dicom.frames_of(after))
    if part and part >= min(len(was), len(now)):
        return {}
    old, new = dicom.order_of(before, was[part] if was else None), dicom.order_of(after, now[part] if now else None)
    at = {image: n for n, (image, _) in enumerate(new)}
    slices = bool(old and new) and old[0][1] is not None and new[0][1] is not None
    return {n: at[image] if image in at else min(range(len(new)), key=lambda k: abs(new[k][1] - place)) if slices else n
            for n, (image, place) in enumerate(old)}


def _volume_parts(volume: Any, affine: Any, window: Any) -> tuple[Iterable[bytes], int]:
    """A volume as it's kept: a NIfTI file, packed with gzip, which takes about half the room on disk and half the time to
    reach a phone (the browser unpacks it as it arrives). Written out a part at a time, so the numbers are never copied
    whole. Returns the parts and the unpacked size."""
    header, numbers = dicom.nifti_parts(volume, affine, window)

    def packed() -> Iterable[bytes]:
        packer = zlib.compressobj(4, zlib.DEFLATED, 31)
        yield packer.compress(header)
        flat = numbers.reshape(-1).view("u1")
        for start in range(0, flat.size, 8 << 20):
            yield packer.compress(flat[start:start + (8 << 20)])
        yield packer.flush()
    return packed(), len(header) + numbers.nbytes


def _png_of(image: Any, side: Optional[int] = None) -> tuple[bytes, int, int]:
    from PIL import Image

    if side and max(image.size) > side:
        image = image.copy()
        image.thumbnail((side, side), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue(), image.width, image.height


def _cda_outline(data: bytes) -> tuple[Optional[dict[str, Any]], Optional[bytes]]:
    """A CDA document's sections as an outline, or the PDF it wraps."""
    import base64

    from app.services import ccda

    root, _ = ccda.parse_xml(data)
    body = root.find("component/nonXMLBody/text")
    if body is not None and (body.get("mediaType") or "").lower() == "application/pdf" and (body.get("representation") or "").upper() == "B64":
        return None, base64.b64decode("".join(body.itertext()), validate=False)

    def sections(parent: Any, depth: int) -> list[dict[str, Any]]:
        out = []
        for section in parent.findall("component/section") if depth < 8 else []:
            entry: dict[str, Any] = {"label": (section.findtext("title") or "").strip()[:200], "text": ccda._prose(section.find("text"))[:20000]}
            if inner := sections(section, depth + 1):
                entry["items"] = inner
            if entry["text"] or inner:
                out.append(entry)
        return out
    body = root.find("component/structuredBody")
    return {"title": (root.findtext("title") or "").strip()[:200] or "Report", "items": sections(body, 0) if body is not None else []}, None


PART = "#"                          # a series' second stack and on, each a series of its own here: the scanner's id, then "#2"


def angles_of(instances: list[dicom.Instance], frames: list[dicom.Instance]) -> list[dicom.Stack]:
    """A series' stacks, the one the series itself shows first. Images added to a series kept before leave its stacks in the
    order they had, whichever is the largest now: what's bookmarked is in the same one."""
    stacks = dicom.stacks_of(frames)
    if len(stacks) > 1 and any(i.key.startswith("kept:") for i in instances):
        before = dicom.stacks_of([f for f in frames if f.key.startswith("kept:")])
        stacks.sort(key=lambda stack: next((n for n, old in enumerate(before) if dicom.same_way(stack, old)), len(before)))
    return stacks


def _add_series(study: dict[str, Any], instances: list[dicom.Instance], source: dict[str, Entry], tick: Callable[[int], None],
                replacing: Optional[str] = None, moved: Optional[Callable[[int], dict[int, int]]] = None, drawn: bool = False) -> int:
    """Keeps one series: its originals, and what the viewer shows of it. Slices taken at more than one angle are a series
    for each angle, one after another in the list. Returns how many of its files couldn't be read. `drawn`: one that can't
    be drawn is an error, and what's there stays. `moved` says where the images of each angle are counted now, for bookmarks."""
    frames = dicom.frames_of(instances)
    stacks = angles_of(instances, frames)
    stack = stacks[0] if stacks else None
    kind = dicom.classify(frames, stack)
    facts = dicom.series_facts(frames, kind, stack)
    parts: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    objects: list[dict[str, Any]] = []
    stored: set[str] = set()
    failed = 0

    def original(instance: dicom.Instance, data: Optional[bytes]) -> None:
        if instance.key in stored:
            return
        entry = source[instance.key]
        name, size = (entry.kept, entry.size) if entry.kept else _store(data)
        stored.add(instance.key)
        objects.append({"role": imaging.ORIGINAL, "position": len(stored) - 1, "name": instance.name[-400:], "media_type": "application/dicom",
                        "size": size, "object": name, "details": {"sop_uid": instance.sop_uid}})

    def raw(instance: dicom.Instance) -> bytes:
        tick(len(stored))
        try:
            data = source[instance.key].read()
        except (ValueError, *_BROKEN_ZIP) as exc:
            raise _Unreadable(instance.name) from exc
        original(instance, data)
        return data

    held: dict[str, Any] = {}

    def pixels_of(instance: dicom.Instance) -> Any:
        # The file last opened stays open: a file of many frames is read once for all of them, not once a frame.
        if held.get("key") != instance.key:
            held.clear()
            held.update(key=instance.key, ds=dicom.open_file(raw(instance)))
        return held["ds"]

    def keep(role: str, data: Any, media_type: str, position: int = 0, details: Optional[dict] = None, among: Optional[list] = None) -> None:
        name, size = _store(data)
        (objects if among is None else among).append({"role": role, "position": position, "media_type": media_type, "size": size, "object": name,
                                                      "details": details})

    def keep_stack(stack: dicom.Stack, facts: dict[str, Any], among: list[dict[str, Any]]) -> None:
        volume, affine, window = dicom.build_volume(stack, pixels_of)

        def keep_volume(role: str, volume: Any, affine: Any) -> None:
            pieces, full = _volume_parts(volume, affine, window)
            keep(role, pieces, PACKED, details={"full_size": full}, among=among)
        keep_volume(imaging.VOLUME, volume, affine)
        if volume.nbytes > SMALL_FROM:
            small, small_affine = dicom.smaller(volume, affine)
            if small.nbytes < volume.nbytes:
                keep_volume(imaging.VOLUME_SMALL, small, small_affine)
            del small
        png, width, height = dicom.poster_of_volume(volume, affine, window)
        keep(imaging.POSTER, png, "image/png", details={"width": width, "height": height}, among=among)
        if volume.shape[0] > 1:
            loop, shown = dicom.loop_of_volume(volume, affine, window)
            keep(imaging.LOOP, loop, "image/webp", details=shown, among=among)
        facts["window"] = [round(float(v), 2) for v in window] if window else None
        facts["range"] = [float(volume.min()), float(volume.max())]
        facts["shape"] = [int(n) for n in volume.shape]

    def keep_poster(make: Callable[[], tuple[bytes, int, int]]) -> None:
        if not any(o["role"] == imaging.POSTER for o in objects):
            png, width, height = make()
            keep(imaging.POSTER, png, "image/png", details={"width": width, "height": height})

    def keep_items(ordered: list[dicom.Instance]) -> None:
        """Everything else shown one item at a time: pictures, clips, a document's pages, a report's text, a model."""
        position = 0
        for instance in ordered:
            if position >= dicom.MAX_PAGES:
                break
            sop = str(instance.header.get("SOPClassUID", ""))
            if sop in dicom.ENCAPSULATED:
                found = dicom.document(pixels_of(instance))
                if not found:
                    continue
                media, data = found
                if media == "text/xml":
                    outline, data = _cda_outline(data)
                    if outline:
                        keep(imaging.TEXT, dumps_outline(outline), "application/json", position)
                        position += 1
                        continue
                    media = "application/pdf" if data else media
                if media == "application/pdf" and data:
                    from app.services import lab_report
                    pages = lab_report.pdf_pages(data)
                    keep(imaging.DOCUMENT, data, media, position, {"pages": len(pages)})
                    for page in pages:
                        png, width, height = _png_of(page)
                        keep(imaging.PICTURE, png, "image/png", position, {"width": width, "height": height})
                        keep_poster(lambda page=page: _png_of(page, dicom.POSTER_SIDE))
                        position += 1
                elif media in ("model/stl", "model/obj"):
                    keep(imaging.MODEL, data, media, position, {"format": media.split("/")[1]})
                    position += 1
            elif sop.startswith(dicom.STRUCTURED):
                if sop != dicom.KEY_IMAGES:
                    keep(imaging.TEXT, dumps_outline(dicom.report_outline(instance.header)), "application/json", position)
                    position += 1
            elif "Rows" in instance.header:
                if kind == dicom.CINE and dicom.is_clip(instance.header):
                    clip: dict[str, Any] = {}
                    keep(imaging.CLIP, dicom.clip(pixels_of, instance, clip), "image/jpeg", position, clip)
                    keep_poster(lambda: dicom.picture(pixels_of, instance, side=dicom.POSTER_SIDE, frame=0))
                    position += 1
                    continue
                count = dicom.frame_count(instance.header)
                for frame in range(count) if count > 1 else [None]:
                    if position >= dicom.MAX_PAGES:
                        break
                    png, width, height = dicom.picture(pixels_of, instance, frame=frame)
                    keep(imaging.PICTURE, png, "image/png", position, {"width": width, "height": height})
                    keep_poster(lambda: dicom.picture(pixels_of, instance, side=dicom.POSTER_SIDE, frame=frame))
                    position += 1

    with imaging.import_turn, imaging.files_held():
        try:
            if kind in dicom.STACKS and stack:
                keep_stack(stack, facts, objects)
            elif kind in dicom.PICTURES or kind in (dicom.CINE, dicom.REPORT, dicom.MODEL):
                keep_items(sorted(instances, key=lambda i: int(i.header.get("InstanceNumber") or 0)))
        except _Passing:
            raise
        except Exception as exc:  # noqa: BLE001 - whatever a scanner wrote that can't be drawn, the originals are still kept
            if drawn:
                raise
            log.info("A series couldn't be drawn (%s): %s", kind, type(exc).__name__)
            objects[:] = [o for o in objects if o["role"] == imaging.ORIGINAL]
            facts["notes"].append({"kind": "not_drawn"})
        for number, other in enumerate(stacks[1:] if kind in dicom.STACKS else [], 2):
            part = {**dicom.series_facts(frames, dicom.classify(frames, other), other), "series_uid": f"{facts['series_uid']}{PART}{number}"}
            made: list[dict[str, Any]] = []
            try:
                keep_stack(other, part, made)
            except _Passing:
                raise
            except Exception as exc:  # noqa: BLE001 - its images are kept with the series' originals all the same
                log.info("A series' other angle couldn't be drawn: %s", type(exc).__name__)
                continue
            parts.append((part, made))
        for number, one in enumerate([facts, *(part for part, _ in parts)] if parts else [], 1):
            one["name"] += f", part {number} of {len(parts) + 1}"
        held.clear()
        for instance in instances:
            if instance.key in stored:
                continue
            if source[instance.key].kept:
                original(instance, None)
                continue
            try:
                raw(instance)
            except _Unreadable:
                failed += 1
        if not stored:
            raise ValueError("none of the series' files could be read")
        # The series itself last, with every original: until it's there the series counts as not brought in, and is tried again.
        before = {s["series_uid"]: s["id"] for s in imaging.series_of(study["id"]) if s["series_uid"].startswith(facts["series_uid"] + PART)}
        for n, (part, made) in enumerate(parts, 1):
            imaging.add_series(study, part, made, replacing=before.pop(part["series_uid"], None), moved=moved and moved(n))
        imaging.add_series(study, facts, objects, replacing=replacing, moved=moved and moved(0))
        for gone in before.values():
            imaging.remove_series(study["id"], gone)
    return failed


# ---------------------------------------------------------------- files that aren't DICOM

FROM_FILES = "files:"               # a study made from files that aren't DICOM: the person says its kind and its date


def _bring_in_files(profile_id: str, connection_id: str, source_name: str, folder: str, group: list[tuple[files.Found, Entry, bytes]],
                    by_name: dict[str, Entry], tick: Callable[[int], None], left: dict[str, int]) -> Optional[dict[str, Any]]:
    """One folder's files that aren't DICOM, as one study: each volume, model and video a series of its own, and the
    pictures one series together. The same files brought in again are the same study, and add nothing."""
    study_uid = FROM_FILES + hashlib.sha256(b"".join(sorted(digest + e.size.to_bytes(8, "big") for _, e, digest in group))).hexdigest()[:40]
    words = f"{folder} {' '.join(_stem(e.name) for _, e, _ in group)}"
    sides = {side for side, pattern in (("left", r"\b(left|lt)\b"), ("right", r"\b(right|rt)\b")) if re.search(pattern, words.lower().replace("_", " "))}
    pictures = [(what, entry, digest) for what, entry, digest in group if what.kind == files.PICTURE_FILE]
    singles = sorted(((what, entry) for what, entry, _ in group if what.kind != files.PICTURE_FILE), key=lambda item: item[1].name)
    facts = {"study_uid": study_uid, "description": re.sub(r"[_\s]+", " ", folder.rsplit("/", 1)[-1]).strip()[:120] or None}
    fresh = imaging.new_study(profile_id, connection_id, facts, body_area=dicom.area_of_text(words), side=next(iter(sides)) if len(sides) == 1 else None)
    new, added, taken = False, 0, None

    def data_file(entry: Entry, used: dict[str, bytes]) -> Callable[[str], Optional[bytes]]:
        def find(name: str) -> Optional[bytes]:
            other = by_name.get(_folded(f"{_folder(entry.name)}/{name}"))
            if other is None:
                return None
            used[other.name] = data = other.read()
            return data
        return find

    def take(work: Callable[[dict[str, Any]], tuple[int, int, int]]) -> None:
        nonlocal new, added
        with imaging.import_turn, imaging.files_held():
            study = imaging.find_study(profile_id, study_uid) or fresh
            try:
                took, here, failed = work(study)
            except _Passing:
                raise
            except Exception as exc:  # noqa: BLE001 - a file that can't be understood costs that file, not the rest
                log.warning("A file couldn't be brought in: %s", type(exc).__name__)
                took, here, failed = 0, 0, 1
        new = new or bool(took and study is fresh)
        added += took
        left["already_here"] += here
        left["unreadable"] += failed

    try:
        for number, (what, entry) in enumerate(singles, 1):
            take(lambda study, what=what, entry=entry, number=number: _take_file(study, what, entry, number, data_file, tick))
        if pictures:
            def take_pictures(study: dict[str, Any]) -> tuple[int, int, int]:
                nonlocal taken
                took, here, failed, taken = _take_pictures(study, folder, pictures, len(singles) + 1, tick, left)
                return took, here, failed
            take(take_pictures)
    except BaseException:
        if added and (study := imaging.find_study(profile_id, study_uid)):
            try:
                file_record(study["id"], source_name)
            except Exception:  # noqa: BLE001 - the error that stopped the import is the one to report
                log.warning("A scan's record couldn't be filed after its import stopped")
        raise
    study = imaging.find_study(profile_id, study_uid)
    if study is None:
        return None
    if taken and not study.get("study_date"):
        imaging.update_study(study["id"], study_date=taken)
    if added or not study.get("record_id"):
        file_record(study["id"], source_name)
    if not study.get("report_record_id"):
        link_report(study["id"])
    return {**summary(imaging.get_study(study["id"])), "new": new, "series_added": added}   # type: ignore[arg-type]


def _original(name: str, size: int, entry_name: str, media_type: str, position: int = 0) -> dict[str, Any]:
    return {"role": imaging.ORIGINAL, "position": position, "name": entry_name[-400:], "media_type": media_type, "size": size, "object": name}


def _take_file(study: dict[str, Any], what: files.Found, entry: Entry, number: int,
               data_file: Callable[[Entry, dict[str, bytes]], Callable[[str], Optional[bytes]]], tick: Callable[[int], None]) -> tuple[int, int, int]:
    """A volume, a model or a video, as a series. Returns whether it was added, whether it was here already, and
    whether it couldn't be read."""
    tick(0)
    stem = _stem(entry.name)
    if what.kind == files.VOLUME_FILE:
        data = entry.read()
        name, size = _store(data)
    else:
        name, size = _store(_pieces(entry))
    series_uid = f"file:{name[:40]}"                   # the file's name in the store says what's in it, and nothing else
    if imaging.series_by_uid(study["id"], series_uid):
        return 0, 1, 0
    objects = [_original(name, size, entry.name, what.media_type)]
    facts: dict[str, Any] = {"series_uid": series_uid, "number": number, "modality": None, "scanner_name": stem[:120], "notes": [], "format": what.format}
    if what.kind == files.VIDEO_FILE:
        facts.update(kind=dicom.CINE, name=files.plain_name(stem, "Video"), images=0, video=True)
        objects.append({"role": imaging.VIDEO, "media_type": what.media_type, "size": size, "object": name, "details": {"format": what.format}})
    elif what.kind == files.MODEL_FILE:
        facts.update(kind=dicom.MODEL, name=files.plain_name(stem, "3D model"), images=0)
        if size <= files.MAX_MODEL:
            objects.append({"role": imaging.MODEL, "media_type": what.media_type, "size": size, "object": name, "details": {"format": what.format}})
        else:
            facts["notes"].append({"kind": "not_drawn"})
    else:
        used: dict[str, bytes] = {}
        try:
            volume = files.read_volume(what, data, data_file(entry, used), entry.name)
            numbers, affine = volume.numbers, volume.affine
            steps = [float(np.linalg.norm(affine[:3, k])) for k in range(3)]
            plane = files.plane_of(affine)
            count, rows, cols = numbers.shape
            facts.update(kind=dicom.VOLUME if count >= dicom.VOLUME_MIN_SLICES and steps[2] <= dicom.VOLUME_MAX_SPACING_MM else dicom.SLAB,
                         name=files.volume_name(stem, plane), plane=plane, rows=rows, columns=cols, images=count,
                         pixel_mm=[round(steps[1], 4), round(steps[0], 4)], slice_mm=round(steps[2], 4), notes=volume.notes,
                         window=[round(v, 2) for v in volume.window] if volume.window else None,
                         range=[float(numbers.min()), float(numbers.max())], shape=[int(n) for n in numbers.shape])
            parts, full = _volume_parts(numbers, affine, volume.window)
            kept, kept_size = _store(parts)
            objects.append({"role": imaging.VOLUME, "media_type": PACKED, "size": kept_size, "object": kept, "details": {"full_size": full}})
            if numbers.nbytes > SMALL_FROM:
                small, small_affine = dicom.smaller(numbers, affine)
                if small.nbytes < numbers.nbytes:
                    parts, full = _volume_parts(small, small_affine, volume.window)
                    kept, kept_size = _store(parts)
                    objects.append({"role": imaging.VOLUME_SMALL, "media_type": PACKED, "size": kept_size, "object": kept, "details": {"full_size": full}})
                del small
            png, width, height = dicom.poster_of_volume(numbers, affine, volume.window)
            kept, kept_size = _store(png)
            objects.append({"role": imaging.POSTER, "media_type": "image/png", "size": kept_size, "object": kept, "details": {"width": width, "height": height}})
            if count > 1:
                loop, frames = dicom.loop_of_volume(numbers, affine, volume.window)
                kept, kept_size = _store(loop)
                objects.append({"role": imaging.LOOP, "media_type": "image/webp", "size": kept_size, "object": kept, "details": frames})
            del numbers, volume
        except _Passing:
            raise
        except Exception as exc:  # noqa: BLE001 - a file written in a way this can't show is still kept as it came
            log.info("A volume file couldn't be drawn: %s", type(exc).__name__)
            objects = objects[:1]
            facts.update(kind=dicom.SLAB, name=files.plain_name(stem, "Volume"), images=0)
            facts["notes"].append({"kind": "not_drawn"})
        for position, (other, data_bytes) in enumerate(used.items(), 1):
            kept, kept_size = _store(data_bytes)
            objects.append(_original(kept, kept_size, other, "application/octet-stream", position))
    imaging.add_series(study, facts, objects)
    return 1, 0, 0


def _take_pictures(study: dict[str, Any], folder: str, pictures: list[tuple[files.Found, Entry, bytes]], number: int, tick: Callable[[int], None],
                   left: dict[str, int]) -> tuple[int, int, int, Optional[str]]:
    """A folder's pictures as one series, in the order of their names. Returns as _take_file does, and the day the
    earliest was taken."""
    ordered = sorted(pictures, key=lambda item: item[1].name.lower())
    series_uid = "pictures:" + hashlib.sha256(b"".join(digest + e.size.to_bytes(8, "big") for _, e, digest in ordered)).hexdigest()[:40]
    if imaging.series_by_uid(study["id"], series_uid):
        return 0, len(ordered), 0, None
    objects: list[dict[str, Any]] = []
    failed, position, days = 0, 0, []
    for index, (what, entry, _) in enumerate(ordered):
        tick(index)
        try:
            data = entry.read()
            shown, taken = files.pictures(data, what)
        except _Passing:
            raise
        except Exception:  # noqa: BLE001 - a damaged picture, or one in a form this can't open
            failed += 1
            continue
        if not shown:                   # an icon
            left["not_images"] += 1
            continue
        name, size = _store(data)
        objects.append(_original(name, size, entry.name, what.media_type, index))
        if taken:
            days.append(taken)
        for picture in shown:
            if position >= dicom.MAX_PAGES:
                break
            kept, kept_size = _store(picture.data)
            objects.append({"role": imaging.PICTURE, "position": position, "media_type": picture.media_type, "size": kept_size, "object": kept,
                            "details": {"width": picture.width, "height": picture.height}})
            if position == 0:
                png, width, height = files.poster_of(picture)
                kept, kept_size = _store(png)
                objects.append({"role": imaging.POSTER, "media_type": "image/png", "size": kept_size, "object": kept, "details": {"width": width, "height": height}})
            position += 1
    if not position:
        return 0, 0, failed, None
    stems = [_stem(e.name) for _, e, _ in ordered]
    name = files.plain_name(stems[0], "Picture") if len(stems) == 1 else files.plain_name(folder.rsplit("/", 1)[-1], "Pictures")
    facts = {"series_uid": series_uid, "number": number, "modality": None, "kind": dicom.PROJECTION, "name": name, "images": position, "notes": []}
    imaging.add_series(study, facts, objects)
    return 1, 0, failed, min(days) if days else None


def dumps_outline(outline: dict[str, Any]) -> bytes:
    return json.dumps(outline, ensure_ascii=False, separators=(",", ":")).encode()


# ---------------------------------------------------------------- among the person's records

def _resource(study: dict[str, Any], series: list[dict[str, Any]]) -> dict[str, Any]:
    """The study as a FHIR R4 ImagingStudy, so it's filed, searched, exported and brought back like a record from a portal."""
    from_files = study["study_uid"].startswith(FROM_FILES)
    series = _as_scanned(series)
    res: dict[str, Any] = {
        "resourceType": "ImagingStudy", "id": f"scan-{hashlib.sha256(study['study_uid'].encode()).hexdigest()[:16]}", "status": "available",
        "identifier": [] if from_files else [{"system": fhir_normalize.DICOM_UID, "value": f"urn:oid:{study['study_uid']}"}],
        "modality": [{"system": "http://dicom.nema.org/resources/ontology/DCM", "code": m} for m in study.get("modalities") or []],
        "numberOfSeries": len(series), "numberOfInstances": sum(s["images"] or 0 for s in series),
        # A FHIR id holds letters, digits, dots and dashes: a DICOM id already is one, a file's isn't.
        "series": [{"uid": s["series_uid"] if not from_files else re.sub(r"[^A-Za-z0-9.-]", "-", s["series_uid"])[:64], "number": s["number"],
                    "description": s["scanner_name"] or s["name"], "numberOfInstances": s["images"],
                    # A series always says its kind: "OT", DICOM's "other", until the person says what a file's scan was.
                    "modality": {"system": "http://dicom.nema.org/resources/ontology/DCM", "code": s["modality"] or "OT"}}
                   for s in series],
    }
    if study.get("accession"):
        res["identifier"].append({"type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0203", "code": "ACSN"}]},
                                  "value": study["accession"]})
    for empty in ("identifier", "modality"):
        if not res[empty]:
            del res[empty]                            # FHIR has no empty lists
    if study.get("study_date"):
        res["started"] = study["study_date"]
    if from_files:
        res["description"] = files_title(study)       # as Scans names it, not "OT images"
    else:
        res["description"] = study.get("description") or title_of(study)
    if study.get("place"):
        res["location"] = {"display": study["place"]}
    return res


def _as_scanned(series: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The series as the scanner made them: one's angles are together again."""
    whole = {s["series_uid"]: dict(s) for s in series if PART not in s["series_uid"]}
    for s in series:
        if PART in s["series_uid"] and (first := whole.get(s["series_uid"].split(PART)[0])):
            first["images"] = (first["images"] or 0) + (s["images"] or 0)
            first["name"] = re.sub(r", part \d+ of \d+$", "", first["name"])
    return list(whole.values())


ADDED = "Added by you"              # where a scan's record says it's from, when its files don't say where it was made


def file_record(study_id: str, source_name: str = ADDED) -> None:
    study = imaging.get_study(study_id)
    if not study:
        return
    name, recs = _as_record(study)
    if not recs:
        return
    records.upsert_records(study["profile_id"], study["connection_id"], study.get("place") or source_name, recs)
    imaging.update_study(study_id, record_id=records.record_id(study["connection_id"], "ImagingStudy", name))


def _as_record(study: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    res = _resource(study, imaging.series_of(study["id"]))
    return res["id"], fhir_normalize.normalize_resources([res])[1]


def move(study: dict[str, Any], profile_id: str, connection_id: str) -> None:
    """To another person, with its record, in one step: cut off anywhere, all of it is one person's or the other's."""
    name, recs = _as_record(study)
    with db() as conn:
        conn.execute("DELETE FROM clinical_records WHERE id = ?", (study.get("record_id"),))
        records._upsert_batch(conn, profile_id, connection_id, study.get("place") or ADDED, recs, time.time())
        imaging.move_study(conn, study["id"], profile_id, connection_id, records.record_id(connection_id, "ImagingStudy", name) if recs else None)
    note_deleted()


NO_REPORT = "none"                  # what a person chose, in place of a report's id, when none of them is for these images


def _reports_near(study: dict[str, Any], days: int) -> list[dict[str, Any]]:
    """The person's reports that aren't a lab's, from within so many days of a scan."""
    day = study["study_date"]
    with read() as conn:
        rows = rows_to_dicts(conn.execute(
            "SELECT id, title, code_display, effective_at, source_name, details_json, raw_json FROM clinical_records "
            "WHERE profile_id = ? AND category = 'reports' AND resource_type = 'DiagnosticReport' AND missing_since IS NULL "
            "AND substr(effective_at, 1, 10) BETWEEN date(?, ?) AND date(?, ?) ORDER BY abs(julianday(substr(effective_at, 1, 10)) - julianday(?)), title",
            (study["profile_id"], day, f"-{days} day", day, f"+{days} day", day)).fetchall(), ["details_json"])
    return [r for r in rows if (r.get("details") or {}).get("kind") != "lab"]


def reports_to_choose(study: dict[str, Any], days: int = 60, most: int = 20) -> list[dict[str, Any]]:
    """The reports a person can put beside a scan: those from around its date, the nearest first, with the one that's there
    now."""
    found = [{"id": r["id"], "title": r["title"], "date": r["effective_at"], "source": r["source_name"]}
             for r in (_reports_near(study, days) if study.get("study_date") else [])][:most]
    now = report_of(study["report_record_id"], study["profile_id"]) if study.get("report_record_id") else None
    if now and now["id"] not in {r["id"] for r in found}:
        found.insert(0, {"id": now["id"], "title": now["title"], "date": now["date"], "source": now["source"]})
    return found


def link_report(study_id: str) -> Optional[str]:
    """The radiologist's report for these images, when the person's records hold exactly one that fits: the same order
    number, or the same day and kind of scan. A report about another part of the body, under another order number, or
    already beside other images is never taken. Anything less certain is left for the person to see side by side, and once
    they've said that none is for these, so is everything."""
    study = imaging.get_study(study_id)
    if not study or not study.get("study_date") or (study.get("details") or {}).get("report") == NO_REPORT:
        return None
    accession, area = study.get("accession") or "", study.get("body_area")
    rows = _reports_near(study, 1)
    with read() as conn:
        taken = {r[0] for r in conn.execute("SELECT report_record_id FROM imaging_studies WHERE profile_id = ? AND id != ? AND report_record_id IS NOT NULL",
                                            (study["profile_id"], study_id))}
    for r in rows:
        raw = r.pop("raw_json") or ""
        r["ordered"] = len(accession) >= 5 and f'"{accession}"' in raw
        r["elsewhere"] = bool(accession) and bool(numbers := _accessions(raw)) and accession not in numbers
        r["area"] = dicom.area_of_text(f"{r['title']} {r['code_display'] or ''}")
    ordered = [r for r in rows if r["ordered"] and r["id"] not in taken]
    named = [r for r in rows if r["id"] not in taken and not r["elsewhere"] and (not area or r["area"] in (None, area))
             and dicom.speaks_of(f"{r['title']} {r['code_display'] or ''}", study.get("modalities") or [])]
    same_area = [r for r in named if area and r["area"] == area]
    found = next((group[0] for group in (ordered, same_area, named) if len({_same(r) for r in group}) == 1), None)
    if found:
        imaging.update_study(study_id, report_record_id=found["id"])
    return found["id"] if found else None


def _accessions(raw: str) -> set[str]:
    """The order numbers a report names itself by, where it says which of its numbers that is."""
    try:
        resource = json.loads(raw) if raw else {}
    except ValueError:
        return set()
    found = set()
    idents = resource.get("identifier") if isinstance(resource, dict) else None
    for ident in idents if isinstance(idents, list) else []:
        kind = ident.get("type") if isinstance(ident, dict) else None
        coding = kind.get("coding") if isinstance(kind, dict) else None
        if isinstance(coding, list) and any(isinstance(c, dict) and c.get("code") == "ACSN" for c in coding) and ident.get("value"):
            found.add(str(ident["value"]))
    return found


def _same(row: dict[str, Any]) -> str:
    """Two portals' copies of one report count as one."""
    return re.sub(r"\W+", " ", (row["title"] or "").lower()).strip()


# ---------------------------------------------------------------- what the pages show

def files_title(study: dict[str, Any]) -> str:
    """What Scans calls a study made from files (views/scans.js titleOf): its folder's name until the person says what
    kind of scan it was, then the part of the body and the kind ("Head MRI", "Left knee X-ray")."""
    if not study.get("modalities") and study.get("description"):
        return study["description"]
    return title_of(study)


def side_of(study: dict[str, Any]) -> Optional[str]:
    """Which side was scanned, for the parts of the body that have two. Files can name a side for a back as well."""
    return study.get("side") if study.get("body_area") in dicom.SIDED_AREAS and study.get("side") in ("left", "right") else None


def title_of(study: dict[str, Any]) -> str:
    """A study as Scans names it: the part of the body and the kind of scan, "Head CT" or "Left knee MRI"."""
    kind = modality_name(study.get("modalities") or [])
    area = dict(dicom.BODY_AREAS).get(study.get("body_area") or "")
    side = side_of(study)
    kind = "scan" if area and kind == "Scan" else kind           # "Left knee scan" until the person says what kind
    return f"{side.title()} {area.lower()} {kind}" if area and side else f"{area} {kind}" if area else kind


def mark_title(mark: dict[str, Any]) -> str:
    """The study a mark is in, for the Journal: "Head CT", or what its files are called until the person says."""
    study = {"modalities": mark.get("modalities") or [], "description": mark.get("description"), "body_area": mark.get("body_area"),
             "side": mark.get("side")}
    return study["description"] if not study["modalities"] and study["description"] else title_of(study)


def called(series: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A study's series under the names the pages give them. Pictures of several parts of the body say which each is of
    ("Left knee · Front view"), and those that would still read the same are numbered."""
    pictures = [s for s in series if s["kind"] == dicom.PROJECTION]

    def part_of(s: dict[str, Any]) -> Optional[str]:
        details = s.get("details") or {}
        area, side = dict(dicom.BODY_AREAS).get(details.get("area") or ""), side_of({"body_area": details.get("area"), "side": details.get("side")})
        return f"{side.title()} {area.lower()}" if area and side else area
    several = len({part_of(s) for s in pictures} - {None}) > 1
    names = {}
    for s in pictures:
        part = part_of(s) if several and dicom.area_of_text(s["name"]) is None else None
        names[s["id"]] = f"{part} · {s['name']}" if part else s["name"]
    said, seen = list(names.values()), {}
    for key, name in names.items():
        if said.count(name) > 1:
            seen[name] = seen.get(name, 0) + 1
            names[key] = f"{name} {seen[name]}"
    return [{**s, "name": names.get(s["id"], s["name"])} for s in series]


def name_and_day(study: dict[str, Any]) -> str:
    try:
        day = date.fromisoformat(study.get("study_date") or "")
    except ValueError:
        return mark_title(study)
    return f"{mark_title(study)}, {day:%b} {day.day}, {day.year}"


def listed(names: list[str]) -> str:
    """Up to three by name, and how many more."""
    shown = names[:3] + ([f"{len(names) - 3} more"] if len(names) > 3 else [])
    return shown[0] if len(shown) == 1 else f"{'; '.join(shown[:-1])} and {shown[-1]}"


def left_out_text(names: str) -> str:
    """For a backup, an archive or a zip of a scan's own files, made without what can't be read."""
    return f"Some files of {names} are damaged, so they aren't in it. To put that right, delete the scan and add it again."


def modality_name(modalities: list[str]) -> str:
    words = list(dict.fromkeys(dicom.MODALITY_NAMES.get(m, m) for m in modalities or []))
    return " and ".join(words) or "Scan"


def other_name(study: dict[str, Any]) -> Optional[str]:
    """The name in the files, when it doesn't look like the person these are filed under. A birth date settles it either way;
    without one, sharing any name is enough, since people go by a middle name or half a surname."""
    person = study.get("person") or {}
    profile = profiles.get_profile(study["profile_id"]) or {}
    if not re.search(r"[^\W\d_]", person.get("name") or ""):       # none, or a number in place of one
        return None
    if person.get("birth_date") and profile.get("birth_date"):
        return None if person["birth_date"] == profile["birth_date"][:10] else person["name"]
    return None if _names_in(person) & _names_of(profile) else person["name"]


def _names_in(person: dict[str, Any]) -> set[str]:
    return set(person.get("names") or re.findall(r"[^\W\d_]{2,}", (person.get("name") or "").lower()))


def _names_of(profile: dict[str, Any]) -> set[str]:
    return set(re.findall(r"[^\W\d_]{2,}", (profile.get("name") or "").lower()))


def named_person(study: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The other person here whose name and birth date are the ones in a study's files, when there's exactly one and whoever
    is signed in may add to their records. Anyone else isn't spoken of."""
    person = study.get("person") or {}
    if not person.get("birth_date") or not other_name(study):
        return None
    signed_in, theirs = context.principal(), _names_in(person)
    found = [p for p in profiles.list_profiles() if p["id"] != study["profile_id"] and p["relationship"] != profiles.SAMPLE
             and (p.get("birth_date") or "")[:10] == person["birth_date"] and (mine := _names_of(p)) and (mine <= theirs or theirs <= mine)
             and (signed_in is None or signed_in.can_manage(p["id"]))]
    return {"id": found[0]["id"], "name": found[0]["name"]} if len(found) == 1 else None


def summary(study: dict[str, Any], series: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    series = imaging.series_of(study["id"]) if series is None else series
    shown = [s for s in series if s["kind"] in dicom.SHOWN]
    # The first series scanned stands for the study: later ones are mostly the same pictures cut or sharpened another way.
    # Only one with a poster can: a video's or a model's is drawn by the viewer the first time it's shown.
    posters = {o["series_id"] for o in imaging.objects_of(study["id"], role=imaging.POSTER)}
    pictured = [s for s in shown if s["id"] in posters]
    cover = (next((s for s in pictured if s["kind"] in dicom.STACKS), None) or next((s for s in pictured if s["kind"] in dicom.PICTURES), None)
             or (pictured[0] if pictured else None))
    return {
        "id": study["id"], "profile_id": study["profile_id"], "date": study["study_date"], "description": study["description"],
        "kind": modality_name(study.get("modalities") or []), "modalities": study.get("modalities") or [], "place": study["place"],
        "body_area": study["body_area"], "side": side_of(study), "confirmed": bool(study["confirmed_at"]),
        "other_name": other_name(study), "named": named_person(study), "record_id": study["record_id"], "report_record_id": study["report_record_id"],
        "series": len(shown), "images": sum(s["images"] or 0 for s in shown), "cover_series_id": cover["id"] if cover else None,
        "models": sum(s["kind"] == dicom.MODEL for s in shown), "videos": sum(bool((s.get("details") or {}).get("video")) for s in shown),
        "from_files": study["study_uid"].startswith(FROM_FILES),        # the files don't say what kind of scan it is, or when
        "three_d": any(turns(s) for s in shown),
    }


def figure_for(profile_id: str, studies: Optional[list[dict[str, Any]]] = None) -> str:
    """Which body the Scans page draws for a person: the sex in their profile, else what most of their scans' files say,
    else the male one. Only the choice of figure leaves here, never what the files say."""
    sex = str((profiles.get_profile(profile_id) or {}).get("sex") or "").strip().lower()
    if sex in ("female", "f"):
        return "female"
    if sex in ("male", "m"):
        return "male"
    said = [str((s.get("person") or {}).get("sex") or "").upper()[:1] for s in (studies if studies is not None else imaging.studies_for_profile(profile_id))]
    return "female" if said.count("F") > said.count("M") else "male"


# ---------------------------------------------------------------- previews made later

_making = threading.Lock()


def kept_volume(obj: dict[str, Any]) -> dicom.Kept:
    """A volume as the server kept it, its slices read as they're asked for."""
    return dicom.Kept(lambda: imaging_objects.read(obj["object"]))


def viewing_volume(study_id: str, series_id: str, small: bool = True) -> Optional[dict[str, Any]]:
    """The kept volume to read a series from: the half-size copy when there is one and ``small`` is asked for."""
    kept = {o["role"]: o for o in imaging.objects_of(study_id, series_id=series_id) if o["role"] in (imaging.VOLUME, imaging.VOLUME_SMALL)}
    return (kept.get(imaging.VOLUME_SMALL) if small else None) or kept.get(imaging.VOLUME)


def loop_of(study_id: str, series_id: str) -> Optional[dict[str, Any]]:
    """A stack's moving preview: kept when it came in, or made now for one brought in before they were made."""
    def kept() -> Optional[dict[str, Any]]:
        return next(iter(imaging.objects_of(study_id, series_id=series_id, role=imaging.LOOP)), None)
    if found := kept():
        return found
    with _making:
        if found := kept():
            return found
        source = viewing_volume(study_id, series_id)
        if not source:
            return None
        volume = kept_volume(source)
        if volume.shape[0] < 2:
            return None
        data, frames = dicom.loop_of_volume(volume[:], volume.affine, volume.window)
        with imaging.store_lock:
            if not imaging.get_series(study_id, series_id):       # deleted meanwhile
                return None
            name, size = imaging_objects.put(data)
            imaging.add_object(study_id, series_id, imaging.LOOP, "image/webp", size, name, frames)
        return kept()


# ---------------------------------------------------------------- 3D

THREE_D_LEVELS = ("desktop", "phone")
MESH_TISSUES = tuple(imaging_3d.TISSUES)
# How a 3D copy and a surface are made, so one made an older way is made again when it's next asked for.
VOLUME_3D_WAY = 3
MESH_WAY = 3                # 2: from the body alone, without a table or holder apart from it; 3: softened first, and finer on a phone


def _kept_shapes(series: dict[str, Any], small: bool) -> Optional[tuple[tuple[int, int, int], tuple[float, float, float]]]:
    """The shape and steps of a series' kept volume (or of its half-size copy), from what was noted when it came in."""
    details = series.get("details") or {}
    shape, pixels, between = details.get("shape"), details.get("pixel_mm"), details.get("slice_mm")
    if not (shape and len(shape) == 3 and pixels and len(pixels) == 2 and between):
        return None
    steps = (float(pixels[1]), float(pixels[0]), float(between))
    if small:                                            # as dicom.smaller keeps it: every second (or third…) number
        strides = [max(1, -(-int(n) // 256)) for n in shape]
        return tuple(-(-int(n) // s) for n, s in zip(shape, strides)), tuple(st * s for st, s in zip(steps, strides[::-1]))  # type: ignore[return-value]
    return (int(shape[0]), int(shape[1]), int(shape[2])), steps


def slices_far_apart(series: dict[str, Any]) -> bool:
    """Whether a series' slices are far enough apart, against its pixels, to draw as terraces in 3D."""
    found = _kept_shapes(series, False)
    return bool(found) and imaging_3d.thick(found[1])


THINNEST = 0.4                      # an MRI block's depth against its slices' longer side, for 3D to show more than its slices do


def turns(series: dict[str, Any]) -> bool:
    """Whether a series is drawn in 3D: a whole volume, and for an MRI one deep enough to be a part of the body. A thin block
    of an MRI is a grey slab from every side."""
    if series.get("kind") != dicom.VOLUME:
        return False
    found = _kept_shapes(series, False) if series.get("modality") == "MR" else None
    if not found:
        return True
    (count, rows, cols), (across, down, between) = found
    return count * between >= THINNEST * max(rows * down, cols * across)


def three_d_plan(series: dict[str, Any], has_small: bool) -> dict[str, str]:
    """What each kind of device draws a series from in 3D: its kept volume ("full"), the half-size copy ("small"), or a
    3D copy of its own ("own", made the first time it's asked for). Empty for a series that isn't drawn in 3D. A CT always
    has a copy of its own, with only the body in it: a head holder or a table drawn in 3D would hide what's cut into."""
    if not turns(series):
        return {}
    plan = {}
    for level in THREE_D_LEVELS:
        name = "small" if level == "phone" and has_small else "full"
        found = _kept_shapes(series, name == "small")
        will_do = series.get("modality") != "CT" and found and imaging_3d.kept_will_do(found[0], found[1], level)
        plan[level] = name if will_do else "own"
    return plan


class NoMemory(Exception):
    """There isn't the memory to make what a scan is drawn from in 3D: said in words for the person."""

    def __init__(self) -> None:
        super().__init__("There isn't enough free memory for 3D on the computer Syntropy Health runs on. Close other programs there, then try again.")


def _tries(series: dict[str, Any], what: str, level: str) -> tuple[str, int]:
    """What a try at making this is noted as, and how many were cut off before."""
    note = f"{what} {level} {VOLUME_3D_WAY if what == 'volume' else MESH_WAY}"
    return note, int(((series.get("details") or {}).get("tried_3d") or {}).get(note) or 0)


def memory_enough(study_id: str, series: dict[str, Any], what: str, level: str) -> bool:
    """Whether there's the memory to make this now. Each try that was cut off doubles what's asked for."""
    small = level == "phone" and bool(imaging.objects_of(study_id, series_id=series["id"], role=imaging.VOLUME_SMALL))
    found, free = _kept_shapes(series, small), memory.free()
    return free is None or found is None or imaging_3d.memory_for(*found, what, level) * 2 ** _tries(series, what, level)[1] <= free


_trying: dict[tuple[str, str], int] = {}        # what's being made for 3D now, and how many tries at it were cut off before
_trying_lock = threading.Lock()
_leaving = False


def begin_3d() -> None:
    global _leaving
    _leaving = False


def leave_3d() -> None:
    """The server is stopping because it was asked to: what's half made for 3D wasn't cut off for want of memory, so it
    doesn't count as a try. Nothing more is made ahead."""
    global _leaving
    with _ahead_lock:
        _ahead.clear()
    with _trying_lock:
        _leaving = True
        for (series_id, note), before in _trying.items():
            imaging.note_try(series_id, note, before)
        _trying.clear()


@contextlib.contextmanager
def _memory_for(study_id: str, series_id: str, what: str, level: str) -> Iterator[None]:
    """Around making something for 3D: NoMemory instead of beginning, when there isn't the memory. Where the system stops a
    program that takes too much, the whole server goes with it, and opening the scan again would only do the same again.
    So a try is noted before it begins, and the note is taken away as it ends: one still there was cut off."""
    series = imaging.get_series(study_id, series_id)
    if not series:
        yield
        return
    if not memory_enough(study_id, series, what, level):
        raise NoMemory()
    note, before = _tries(series, what, level)
    with _trying_lock:
        if not _leaving:
            _trying[series_id, note] = before
            imaging.note_try(series_id, note, before + 1)
    try:
        yield
    except MemoryError as exc:
        raise NoMemory() from exc
    except BaseException:
        imaging.note_try(series_id, note, before)
        raise
    else:
        imaging.note_try(series_id, note, 0)
    finally:
        with _trying_lock:
            _trying.pop((series_id, note), None)


def _source(study_id: str, series_id: str, level: str) -> Optional[dict[str, Any]]:
    """The kept volume a 3D copy or a surface is made from: a phone's from the half-size copy when there is one."""
    return viewing_volume(study_id, series_id, small=level == "phone")


def volume_3d_of(study_id: str, series_id: str, level: str) -> Optional[dict[str, Any]]:
    """The volume a series is drawn from in 3D on this kind of device: a kept one when it will do, else its 3D copy,
    made now if it hasn't been yet."""
    series = imaging.get_series(study_id, series_id)
    if not series or level not in THREE_D_LEVELS:
        return None
    objects = imaging.objects_of(study_id, series_id=series_id)
    kept = {o["role"]: o for o in objects if o["role"] in (imaging.VOLUME, imaging.VOLUME_SMALL)}
    plan = three_d_plan(series, imaging.VOLUME_SMALL in kept).get(level)
    if plan in ("full", "small"):
        return kept.get(imaging.VOLUME_SMALL if plan == "small" else imaging.VOLUME) or kept.get(imaging.VOLUME)
    if plan != "own":
        return None

    def made() -> Optional[dict[str, Any]]:
        return next((o for o in imaging.objects_of(study_id, series_id=series_id, role=imaging.VOLUME_3D)
                     if (o.get("details") or {}).get("level") == level), None)

    def current(found: Optional[dict[str, Any]]) -> bool:
        return found is not None and (found.get("details") or {}).get("way") == VOLUME_3D_WAY
    if current(found := made()):
        return found
    with _making:
        if current(found := made()):
            return found
        if found:
            imaging.remove_object(study_id, series_id, imaging.VOLUME_3D, found["object"])
        source = _source(study_id, series_id, level)
        if not source:
            return None
        volume = kept_volume(source)
        with _memory_for(study_id, series_id, "volume", level):
            block, placed = imaging_3d.volume_copy(volume, volume.affine, series["modality"], level)
        parts, full = _volume_parts(block, placed, volume.window)
        with imaging.store_lock:
            now = imaging.get_series(study_id, series_id)
            if not now or now["modality"] != series["modality"]:  # deleted meanwhile, or its kind was corrected
                return None
            name, size = _store(parts)
            imaging.add_object(study_id, series_id, imaging.VOLUME_3D, PACKED, size, name,
                               {"level": level, "full_size": full, "way": VOLUME_3D_WAY})
        return made()


def mesh_of(study_id: str, series_id: str, tissue: str, level: str) -> Optional[dict[str, Any]]:
    """A CT's surface of skin or bone for this kind of device (NiiVue's MZ3, packed), made now if it hasn't been yet.
    None for anything but a CT drawn in 3D."""
    series = imaging.get_series(study_id, series_id)
    if not series or series["kind"] != dicom.VOLUME or series["modality"] != "CT" or tissue not in MESH_TISSUES or level not in THREE_D_LEVELS:
        return None

    def made() -> Optional[dict[str, Any]]:
        return next((o for o in imaging.objects_of(study_id, series_id=series_id, role=imaging.MESH)
                     if (o.get("details") or {}).get("tissue") == tissue and (o.get("details") or {}).get("level") == level), None)

    def current(found: Optional[dict[str, Any]]) -> bool:
        return found is not None and (found.get("details") or {}).get("way") == MESH_WAY
    if current(found := made()):
        return found
    with _making:
        if current(found := made()):
            return found
        if found:
            imaging.remove_object(study_id, series_id, imaging.MESH, found["object"])
        source = _source(study_id, series_id, level)
        if not source:
            return None
        volume = kept_volume(source)
        with _memory_for(study_id, series_id, tissue, level):
            points, triangles = imaging_3d.surface(volume, volume.affine, tissue, level)
        data = imaging_3d.mz3(points, triangles)
        details = {"tissue": tissue, "level": level, "triangles": int(len(triangles)), "full_size": 16 + 12 * (len(triangles) + len(points)),
                   "way": MESH_WAY}
        with imaging.store_lock:
            now = imaging.get_series(study_id, series_id)
            if not now or now["modality"] != series["modality"]:
                return None
            name, size = imaging_objects.put(data)
            imaging.add_object(study_id, series_id, imaging.MESH, PACKED, size, name, details)
        return made()


# Making a large CT's takes several seconds, so it's begun when a scan comes in or is opened, not when 3D is asked for.
# One at a time, and what's waiting is done in the order it was asked for.
# The skin is drawn for a head only.
AHEAD = {"desktop": ("volume", "skin"), "phone": ("bone", "skin", "volume")}
_ahead: "OrderedDict[tuple[str, str, str], None]" = OrderedDict()
_ahead_lock = threading.Lock()
_ahead_thread: Optional[threading.Thread] = None


def _ahead_of(series: dict[str, Any], level: str, has_small: bool) -> list[str]:
    """What a kind of device draws a series from in 3D that has to be made: none of it for one it has everything for."""
    if three_d_plan(series, has_small).get(level) != "own":
        return []
    head = ((imaging.get_study(series["study_id"]) or {}).get("body_area") or "") == "head"
    return [what for what in AHEAD[level] if what == "volume" or (series["modality"] == "CT" and (what != "skin" or head))]


def made_3d(study_id: str, series_id: str, level: str) -> bool:
    """Whether everything this kind of device draws a series from in 3D is there already."""
    series = imaging.get_series(study_id, series_id)
    if not series:
        return False
    objects = imaging.objects_of(study_id, series_id=series_id)
    there = set()
    for o in objects:
        details = o.get("details") or {}
        if details.get("level") != level:
            continue
        if o["role"] == imaging.VOLUME_3D and details.get("way") == VOLUME_3D_WAY:
            there.add("volume")
        elif o["role"] == imaging.MESH and details.get("way") == MESH_WAY:
            there.add(details.get("tissue"))
    return set(_ahead_of(series, level, any(o["role"] == imaging.VOLUME_SMALL for o in objects))) <= there


def make_3d_ahead(study_id: str, series_id: str, level: str) -> bool:
    """Begins making what a series is drawn from in 3D, in the background, where there's the memory for it. True when
    there's nothing left to make."""
    global _ahead_thread
    if level not in THREE_D_LEVELS or made_3d(study_id, series_id, level):
        return True
    with _ahead_lock:
        _ahead.setdefault((study_id, series_id, level))
        if _ahead_thread is None or not _ahead_thread.is_alive():
            _ahead_thread = threading.Thread(target=contextvars.copy_context().run, args=(_make_ahead,), daemon=True, name="scans-3d")
            _ahead_thread.start()
    return False


def _make_ahead() -> None:
    global _ahead_thread
    while True:
        with _ahead_lock:
            if not _ahead:
                _ahead_thread = None            # under the lock, so whatever is asked for next starts another
                return
            (study_id, series_id, level), _ = _ahead.popitem(last=False)
        try:
            series = imaging.get_series(study_id, series_id)
            small = bool(imaging.objects_of(study_id, series_id=series_id, role=imaging.VOLUME_SMALL))
            for what in _ahead_of(series, level, small) if series else []:
                if what == "volume":
                    volume_3d_of(study_id, series_id, level)
                else:
                    mesh_of(study_id, series_id, what, level)
        except NoMemory:
            log.info("There isn't the memory to make a scan's 3D view ahead")
        except Exception:  # noqa: BLE001 - it's made when 3D is opened instead, which says what went wrong
            log.info("A scan's 3D view couldn't be made ahead", exc_info=True)


def forget_3d(study_id: str) -> None:
    """Drops a study's 3D copies and surfaces, to be made again: what they're made from has changed (its kind, say,
    which decides whether its numbers are a CT's)."""
    with imaging.store_lock:
        imaging.remove_objects(study_id, (imaging.VOLUME_3D, imaging.MESH, imaging.TURNTABLE))


# ---------------------------------------------------------------- the report beside a study

_REPORT_HEADING = re.compile(r"(?im)^[ \t]*(?:final[ \t]+)?(impressions?|conclusions?)[ \t]*:?[ \t]*")
_HEADED = re.compile(r"(?i)\A(?:final[ \t]+)?(?:impressions?|conclusions?)[ \t]*(?::|\n)")       # the panel has this heading of its own
# Where the impression ends: the next heading in capitals ("FINDINGS:", "RECOMMENDATION:"), or the signature lines.
_REPORT_NEXT = re.compile(r"(?m)^[ \t]*[A-Z][A-Z /&()-]{2,40}:")
_REPORT_FOOT = re.compile(r"(?im)^[ \t]*(electronically signed|signed by|dictated by|transcribed by|i have personally reviewed|"
                          r"attending radiologist|reading radiologist|radiologist:)")


def impression_of(text: str) -> str:
    """The report's impression (or conclusion) as written: what a radiologist puts first for whoever reads the report."""
    start = _REPORT_HEADING.search(text or "")
    if not start:
        return ""
    rest = text[start.end():]
    ends = [m.start() for m in (_REPORT_NEXT.search(rest), _REPORT_FOOT.search(rest)) if m and m.start() > 0]
    return rest[:min(ends)].strip() if ends else rest.strip()


def _signer(raw: dict[str, Any]) -> Optional[str]:
    for field in ("resultsInterpreter", "performer"):
        for who in raw.get(field) or []:
            if isinstance(who, dict) and str(who.get("display") or "").strip():
                return str(who["display"]).strip()[:120]
    return None


def report_of(record_id: str, profile_id: str) -> Optional[dict[str, Any]]:
    """The radiologist's report beside a study, for the viewer's report panel: its impression first, then all of it."""
    rec = records.get_record(record_id, profile_id)
    if not rec:
        return None
    raw = rec.get("raw") if isinstance(rec.get("raw"), dict) else {}
    full = str((rec.get("details") or {}).get("full_text") or rec.get("narrative") or "").strip()
    impression = _HEADED.sub("", str(raw.get("conclusion") or "").strip()).strip() or impression_of(full)
    return {"id": rec["id"], "title": rec.get("title") or "Report", "date": (rec.get("effective_at") or "")[:10] or None,
            "issued": str(raw.get("issued") or "")[:10] or None, "source": rec.get("source_name"), "signed_by": _signer(raw),
            "impression": impression[:6000], "text": full[:80000] if _HEADED.sub("", full).strip() != impression else ""}


# ---------------------------------------------------------------- AI and a person's scans

AI_SETTING = "scans.ai."            # + a person's id: they've let AI see their scans' pictures


def ai_allowed(profile_id: str) -> bool:
    from app.core import settings
    return settings.get(AI_SETTING + profile_id) is True


def set_ai_allowed(profile_id: str, on: bool) -> None:
    from app.core import settings
    settings.set(AI_SETTING + profile_id, bool(on))


AI_SIDE = 768                       # the pictures AI is shown: about a screen's worth, never the originals


def _jpeg(image: Any, side: int = AI_SIDE) -> bytes:
    from PIL import Image
    image = image.convert("RGB") if image.mode not in ("RGB", "L") else image
    if max(image.size) > side:
        image = image.copy()
        image.thumbnail((side, side), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=86)
    return out.getvalue()


def key_images(study_id: str, series_id: str, count: int = 4, positions: Optional[list[int]] = None) -> list[dict[str, Any]]:
    """Pictures of a series for an AI to look at, at about a screen's size: slices evenly through a stack's middle (or the
    ones asked for, counted from 1), or a series' pictures. Each with what it is, in words, and for a slice which side of
    the person each edge is."""
    from PIL import Image
    series = next((s for s in called(imaging.series_of(study_id)) if s["id"] == series_id), None)
    if not series:
        return []
    out: list[dict[str, Any]] = []
    source = viewing_volume(study_id, series_id, small=False)
    if source:
        volume = kept_volume(source)
        total = volume.shape[0]
        picks = ([p - 1 for p in positions if 1 <= p <= total] if positions
                 else sorted({int(round(total * 0.1 + i * (total * 0.8 - 1) / max(count - 1, 1))) for i in range(count)} if total > 1 else [0]))
        window = volume.window or dicom._spread(volume[::max(1, total // 64)])
        edges = dicom.edges_of(volume.affine)
        where = (f"the person's {edges['left']} is at the picture's left edge, {edges['right']} at its right, {edges['top']} at the top "
                 f"and {edges['bottom']} at the bottom")
        cols, rows = (float(np.linalg.norm(volume.affine[:3, k])) for k in (0, 1))
        for k in picks[:12]:
            image = Image.fromarray(dicom._to_bytes(volume[k], window))
            w_mm, h_mm = cols * image.width, rows * image.height
            scale = min(AI_SIDE / max(w_mm, h_mm), 1 / max(min(cols, rows), 1e-6))     # square pixels, never larger than its own
            image = image.resize((max(1, round(w_mm * scale)), max(1, round(h_mm * scale))), Image.LANCZOS)
            out.append({"jpeg": _jpeg(image), "caption": f"{series['name']}, slice {k + 1} of {total}: {where}"})
        return out
    pictures = imaging.objects_of(study_id, series_id=series_id, role=imaging.PICTURE)
    if pictures:
        total = len(pictures)
        picks = ([p - 1 for p in positions if 1 <= p <= total] if positions
                 else sorted({int(round(i * (total - 1) / max(count - 1, 1))) for i in range(min(count, total))}))
        for k in picks[:12]:
            image = Image.open(io.BytesIO(imaging_objects.read_all(pictures[k]["object"])))
            out.append({"jpeg": _jpeg(image), "caption": f"{series['name']}, picture {k + 1} of {total}" if total > 1 else series["name"]})
        return out
    poster = next(iter(imaging.objects_of(study_id, series_id=series_id, role=imaging.POSTER)), None)
    if poster:
        out.append({"jpeg": _jpeg(Image.open(io.BytesIO(imaging_objects.read_all(poster["object"])))), "caption": f"{series['name']}, its cover picture"})
    return out


def picture_for_ai(data: bytes) -> bytes:
    """A picture of the viewer sent with a question, made plain: a JPEG of about a screen's size, with nothing else
    the file held (its own name, place or camera notes). Raises ValueError for what isn't a picture."""
    from PIL import Image
    image = Image.open(io.BytesIO(data))
    if image.format not in ("PNG", "JPEG", "WEBP") or image.width * image.height > 40_000_000:
        raise ValueError("not a picture")
    image.load()
    return _jpeg(image, 1280)
