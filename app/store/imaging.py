"""Scans in the database: studies, their series, and which files in the object store belong to each
(app.store.imaging_objects holds the files themselves).

A file in the store is kept while any row here names it. Rows go when their study does, and a study goes with its
person or its source (the database's own cascades), so the files are cleared by a sweep afterwards: whatever no row
names any more is deleted. The sweep is safe to run at any time and is run after every delete."""

from __future__ import annotations

import contextvars
import json
import logging
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterable, Iterator, Optional

from app.core import alone
from app.core.db import StartupProblem, db, dumps, new_id, read, rows_to_dicts
from app.store import imaging_objects

log = logging.getLogger("syntropy.imaging")

# Held while files are written and named by their rows, and while a sweep looks for files no row names: without it a
# sweep could remove a file an import has stored and is about to name.
store_lock = threading.RLock()
# Two imports of one disc at once, or an import and a scan being read again, take turns, series by series. Not store_lock, which a
# delete and a backup wait for: a large series takes a minute, or many on a small computer. What an import has stored and not named
# yet is safe while it holds the files (files_held).
import_turn = threading.RLock()
_holds = 0                          # backups copying the store and imports adding to it just now (files_held)
_sweep_after = False                # a sweep was due meanwhile

ORIGINAL, VOLUME, VOLUME_SMALL, PICTURE, POSTER = "original", "volume", "volume_small", "picture", "poster"
# A clip's frames (JPEG pictures one after another), a report's text (its outline, as JSON), a document as it came
# (a PDF), a 3D model, and a video. A video and a model are their originals: two rows naming one file.
CLIP, TEXT, DOCUMENT, MODEL, VIDEO = "clip", "text", "document", "model", "video"
# A stack's moving preview (slices from its middle, one under another), a volume turning in 3D (drawn by the first
# device that showed it that way), and surfaces made from a CT (skin, bone) for phones and AR.
LOOP, TURNTABLE, MESH = "loop", "turntable", "mesh"
# A stack laid out evenly and smoothed for drawing in 3D, for a desktop or a phone: made the first time it's asked for.
VOLUME_3D = "volume_3d"
_STUDY_JSON = ["modalities_json", "person_json", "details_json"]


def _study(row: Any) -> dict[str, Any]:
    return rows_to_dicts([row], _STUDY_JSON)[0]


def find_study(profile_id: str, study_uid: str) -> Optional[dict[str, Any]]:
    with read() as conn:
        row = conn.execute("SELECT * FROM imaging_studies WHERE profile_id = ? AND study_uid = ?", (profile_id, study_uid)).fetchone()
    return _study(row) if row else None


def get_study(study_id: str) -> Optional[dict[str, Any]]:
    with read() as conn:
        row = conn.execute("SELECT * FROM imaging_studies WHERE id = ?", (study_id,)).fetchone()
    return _study(row) if row else None


def study_for_record(record_id: str) -> Optional[dict[str, Any]]:
    """The study a record stands for, or the one whose report that record is."""
    with read() as conn:
        row = conn.execute("SELECT * FROM imaging_studies WHERE record_id = ? OR report_record_id = ? ORDER BY record_id = ? DESC LIMIT 1",
                           (record_id, record_id, record_id)).fetchone()
    return _study(row) if row else None


def new_study(profile_id: str, connection_id: str, facts: dict[str, Any], *, body_area: Optional[str], side: Optional[str]) -> dict[str, Any]:
    """A study that isn't kept yet: add_series keeps it with its first series, so there's never a study with no images."""
    return {"id": new_id("scan"), "profile_id": profile_id, "connection_id": connection_id, "study_uid": facts["study_uid"],
            "accession": facts.get("accession"), "study_date": facts.get("date"), "description": facts.get("description"),
            "place": facts.get("place"), "modalities_json": dumps(facts.get("modalities") or []), "body_area": body_area, "side": side,
            "person_json": dumps(facts.get("person") or {}), "details_json": dumps({"time": facts.get("time")})}


def update_study(study_id: str, **fields: Any) -> None:
    allowed = {"body_area", "side", "confirmed_at", "record_id", "report_record_id", "description", "study_date", "details_json", "modalities_json"}
    assert set(fields) <= allowed, set(fields) - allowed
    if not fields:
        return
    with db() as conn:
        conn.execute(f"UPDATE imaging_studies SET {', '.join(f'{k} = ?' for k in fields)}, updated_at = ? WHERE id = ?",
                     (*fields.values(), time.time(), study_id))


def move_study(conn: Any, study_id: str, profile_id: str, connection_id: str, record_id: Optional[str]) -> None:
    """To another person, in the step that files its record there. The report it was matched to was the first person's."""
    conn.execute("UPDATE imaging_studies SET profile_id = ?, connection_id = ?, record_id = ?, report_record_id = NULL, updated_at = ? WHERE id = ?",
                 (profile_id, connection_id, record_id, time.time(), study_id))


def studies_for_profile(profile_id: str) -> list[dict[str, Any]]:
    with read() as conn:
        rows = conn.execute("SELECT * FROM imaging_studies WHERE profile_id = ? ORDER BY study_date DESC, created_at DESC", (profile_id,)).fetchall()
    return rows_to_dicts(rows, _STUDY_JSON)


def studies_read_before(reading: int) -> list[str]:
    """The studies with a series read from its files an older way than `reading`, the newest scans first."""
    with read() as conn:
        rows = conn.execute("SELECT s.id FROM imaging_studies s WHERE EXISTS (SELECT 1 FROM imaging_series q WHERE q.study_id = s.id "
                            "AND coalesce(json_extract(q.details_json, '$.read'), 0) < ?) ORDER BY s.study_date DESC, s.created_at DESC", (reading,)).fetchall()
    return [r[0] for r in rows]


def series_of(study_id: str) -> list[dict[str, Any]]:
    with read() as conn:
        rows = conn.execute("SELECT * FROM imaging_series WHERE study_id = ? ORDER BY number, name, id", (study_id,)).fetchall()
    return rows_to_dicts(rows, ["details_json"])


def series_of_studies(study_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {s: [] for s in study_ids}
    if not study_ids:
        return out
    with read() as conn:
        rows = conn.execute(f"SELECT * FROM imaging_series WHERE study_id IN ({','.join('?' * len(study_ids))}) ORDER BY number, name, id",
                            study_ids).fetchall()
    for s in rows_to_dicts(rows, ["details_json"]):
        out[s["study_id"]].append(s)
    return out


def get_series(study_id: str, series_id: str) -> Optional[dict[str, Any]]:
    with read() as conn:
        row = conn.execute("SELECT * FROM imaging_series WHERE id = ? AND study_id = ?", (series_id, study_id)).fetchone()
    return rows_to_dicts([row], ["details_json"])[0] if row else None


def series_by_uid(study_id: str, series_uid: str) -> Optional[dict[str, Any]]:
    with read() as conn:
        row = conn.execute("SELECT * FROM imaging_series WHERE study_id = ? AND series_uid = ?", (study_id, series_uid)).fetchone()
    return rows_to_dicts([row], ["details_json"])[0] if row else None


def sop_uids_of(series_id: str) -> set[str]:
    """The scanner's ids of the images a series holds."""
    with read() as conn:
        rows = rows_to_dicts(conn.execute("SELECT details_json FROM imaging_objects WHERE series_id = ? AND role = ?", (series_id, ORIGINAL)).fetchall(),
                             ["details_json"])
    return {str(r["details"]["sop_uid"]) for r in rows if isinstance(r.get("details"), dict) and r["details"].get("sop_uid")}


def add_series(study: dict[str, Any], facts: dict[str, Any], objects: list[dict[str, Any]], replacing: Optional[str] = None,
               moved: Optional[dict[int, int]] = None) -> str:
    """One series and every file kept for it, in one step: a series is never there with half its files. Its study is kept in
    the same step when it's a new one (new_study). `replacing` names the series this one takes the place of (the same
    series, with images added), which goes in the same step, and `moved` where each of its images is counted now: a mark
    stays on its slice. One on a slice cut another way is counted across the images, and stays as it is."""
    series_id = replacing or new_id("ser")      # the same one still, for a page that has it open
    named = {"series_uid", "number", "modality", "kind", "name", "scanner_name", "plane", "images"}
    details = {k: v for k, v in facts.items() if k not in named and v not in (None, [], {})}
    note_whose()
    before: list[str] = []
    study_id = study["id"]
    with db() as conn:
        if "created_at" not in study:
            conn.execute(f"INSERT INTO imaging_studies({', '.join(study)}, created_at, updated_at) VALUES ({', '.join('?' * len(study))}, ?, ?) "
                         "ON CONFLICT(profile_id, study_uid) DO NOTHING", (*study.values(), time.time(), time.time()))
            study_id = conn.execute("SELECT id FROM imaging_studies WHERE profile_id = ? AND study_uid = ?",
                                    (study["profile_id"], study["study_uid"])).fetchone()[0]
        if replacing:
            before = [r[0] for r in conn.execute("SELECT object FROM imaging_objects WHERE series_id = ? AND study_id = ?", (replacing, study_id))]
            conn.execute("DELETE FROM imaging_objects WHERE series_id = ? AND study_id = ?", (replacing, study_id))
            conn.execute("DELETE FROM imaging_series WHERE id = ? AND study_id = ?", (replacing, study_id))
            marks = conn.execute("SELECT id, position FROM imaging_marks WHERE study_id = ? AND series_uid = ? AND (plane IS NULL OR plane = ?)",
                                 (study_id, facts["series_uid"], facts.get("plane"))).fetchall()
            conn.executemany("UPDATE imaging_marks SET position = ? WHERE id = ?", [((moved or {}).get(m[1], m[1]), m[0]) for m in marks])
        conn.execute("INSERT INTO imaging_series(id, study_id, series_uid, number, modality, kind, name, scanner_name, plane, images, details_json) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (series_id, study_id, facts["series_uid"], facts.get("number"), facts.get("modality"), facts["kind"], facts["name"],
                      facts.get("scanner_name"), facts.get("plane"), facts.get("images") or 0, dumps(details)))
        conn.executemany(
            "INSERT INTO imaging_objects(id, study_id, series_id, role, position, name, media_type, size, object, details_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(new_id("obj"), study_id, series_id, o["role"], o.get("position", 0), o.get("name"), o["media_type"], o["size"], o["object"],
              dumps(o.get("details"))) for o in objects])
        conn.execute("UPDATE imaging_studies SET updated_at = ? WHERE id = ?", (time.time(), study_id))
    if before:
        sweep(before)               # the old series' volume and poster, which nothing names now
    return series_id


def move_marks(study_id: str, to: str, places: dict[str, tuple[str, int]]) -> None:
    """A study's bookmarks to another copy of it. `places` says which series and image each is on there, by its id."""
    with db() as conn:
        conn.executemany("UPDATE imaging_marks SET series_uid = ?, position = ? WHERE id = ? AND study_id = ?",
                         [(uid, position, mark_id, study_id) for mark_id, (uid, position) in places.items()])
        conn.execute("UPDATE imaging_marks SET study_id = ?, updated_at = ? WHERE study_id = ?", (to, time.time(), study_id))

def remove_series(study_id: str, series_id: str) -> None:
    with db() as conn:
        gone = [r[0] for r in conn.execute("SELECT object FROM imaging_objects WHERE series_id = ? AND study_id = ?", (series_id, study_id))]
        conn.execute("DELETE FROM imaging_objects WHERE series_id = ? AND study_id = ?", (series_id, study_id))
        conn.execute("DELETE FROM imaging_series WHERE id = ? AND study_id = ?", (series_id, study_id))
    if gone:
        sweep(gone)


def update_series(series_id: str, facts: dict[str, Any]) -> None:
    """What's said of a kept series, read from its files again: `facts` as add_series takes them, over what's there."""
    named = {"number", "modality", "kind", "name", "scanner_name", "plane", "images"}
    with db() as conn:
        row = conn.execute("SELECT details_json FROM imaging_series WHERE id = ?", (series_id,)).fetchone()
        if not row:                             # deleted meanwhile
            return
        details = {**(json.loads(row[0] or "{}") or {}), **{k: v for k, v in facts.items() if k not in named | {"series_uid"}}}
        columns = {k: v for k, v in facts.items() if k in named} | {"details_json": dumps({k: v for k, v in details.items() if v not in (None, [], {})})}
        conn.execute(f"UPDATE imaging_series SET {', '.join(f'{k} = ?' for k in columns)} WHERE id = ?", (*columns.values(), series_id))


def add_object(study_id: str, series_id: str, role: str, media_type: str, size: int, name: str, details: Optional[dict[str, Any]] = None) -> None:
    """One more file for a series that's kept already (a poster made by the viewer). Call with store_lock held, from
    putting the file in the store to here."""
    with db() as conn:
        conn.execute("INSERT INTO imaging_objects(id, study_id, series_id, role, position, name, media_type, size, object, details_json) "
                     "VALUES (?, ?, ?, ?, 0, NULL, ?, ?, ?, ?)", (new_id("obj"), study_id, series_id, role, media_type, size, name, dumps(details)))


def choose_report(study_id: str, report: Optional[str], record_id: Optional[str] = None) -> None:
    """The report a person put beside a study (its id), that they said none is for it, or, with neither, that nobody has said."""
    with db() as conn:
        row = conn.execute("SELECT details_json FROM imaging_studies WHERE id = ?", (study_id,)).fetchone()
        if not row:
            return
        details = {k: v for k, v in (json.loads(row[0] or "{}") or {}).items() if k != "report"}
        conn.execute("UPDATE imaging_studies SET details_json = ?, report_record_id = ?, updated_at = ? WHERE id = ?",
                     (dumps({**details, **({"report": report} if report else {})}), record_id, time.time(), study_id))


def note_try(series_id: str, what: str, tries: int) -> None:
    """How many times making `what` for a series' 3D view was begun and not finished, kept with the series: 0 forgets it."""
    with db() as conn:
        row = conn.execute("SELECT details_json FROM imaging_series WHERE id = ?", (series_id,)).fetchone()
        if not row:                             # deleted meanwhile
            return
        details = json.loads(row[0] or "{}") or {}
        tried = {**(details.get("tried_3d") or {}), what: tries}
        details["tried_3d"] = {k: n for k, n in tried.items() if n}
        conn.execute("UPDATE imaging_series SET details_json = ? WHERE id = ?", (dumps({k: v for k, v in details.items() if v != {}}), series_id))


def set_modality(study_id: str, modality: Optional[str]) -> None:
    """The kind of scan, for a study whose files don't say: the person chose it."""
    with db() as conn:
        conn.execute("UPDATE imaging_studies SET modalities_json = ?, updated_at = ? WHERE id = ?", (dumps([modality] if modality else []), time.time(), study_id))
        conn.execute("UPDATE imaging_series SET modality = ? WHERE study_id = ?", (modality, study_id))


def objects_of(study_id: str, *, series_id: Optional[str] = None, role: Optional[str] = None, position: Optional[int] = None,
               but: Optional[str] = None) -> list[dict[str, Any]]:
    """``but``: every role but this one. A CT has thousands of originals, which only an import and a download need."""
    where, args = ["study_id = ?"], [study_id]
    if series_id:
        where.append("series_id = ?")
        args.append(series_id)
    if role:
        where.append("role = ?")
        args.append(role)
    if position is not None:
        where.append("position = ?")
        args.append(position)       # type: ignore[arg-type]
    if but:
        where.append("role != ?")
        args.append(but)
    with read() as conn:
        rows = conn.execute(f"SELECT * FROM imaging_objects WHERE {' AND '.join(where)} ORDER BY series_id, role, position", args).fetchall()
    return rows_to_dicts(rows, ["details_json"])


def study_sizes(study_ids: list[str]) -> dict[str, dict[str, int]]:
    """For each study: how many original files it has and how many bytes they are."""
    if not study_ids:
        return {}
    with read() as conn:
        rows = conn.execute(f"SELECT study_id, COUNT(*) AS files, SUM(size) AS bytes FROM imaging_objects WHERE role = ? "
                            f"AND study_id IN ({','.join('?' * len(study_ids))}) GROUP BY study_id", (ORIGINAL, *study_ids)).fetchall()
    return {r["study_id"]: {"files": r["files"], "bytes": r["bytes"] or 0} for r in rows}


def delete_study(study_id: str) -> None:
    with db() as conn:
        conn.execute("DELETE FROM imaging_studies WHERE id = ?", (study_id,))
    sweep()


def remove_objects(study_id: str, roles: Iterable[str]) -> None:
    """A study's files of these kinds (ones made from the others, to be made again), and the files themselves."""
    roles = list(roles)
    marks = ",".join("?" * len(roles))
    with db() as conn:
        gone = [r[0] for r in conn.execute(f"SELECT object FROM imaging_objects WHERE study_id = ? AND role IN ({marks})", (study_id, *roles))]
        conn.execute(f"DELETE FROM imaging_objects WHERE study_id = ? AND role IN ({marks})", (study_id, *roles))
    if gone:
        sweep(gone)


def remove_object(study_id: str, series_id: str, role: str, name: str) -> None:
    """One of a series' files made from the others (made the old way, to be made again), and the file itself."""
    with db() as conn:
        conn.execute("DELETE FROM imaging_objects WHERE study_id = ? AND series_id = ? AND role = ? AND object = ?",
                     (study_id, series_id, role, name))
    sweep([name])


@contextmanager
def files_held() -> Iterator[None]:
    """While a backup copies the store, or an import adds to it: nothing is deleted, so every file a copy of the database names is
    still there to copy, and one that isn't named yet stays. What a sweep would have removed meanwhile goes right after."""
    global _holds, _sweep_after
    with store_lock:
        _holds += 1
    try:
        yield
    finally:
        with store_lock:
            _holds -= 1
            if _sweep_after and not _holds:
                _sweep_after = False
                sweep()


def sweep(candidates: Optional[Iterable[str]] = None) -> int:
    """Deletes the files nothing refers to any more: `candidates` if given, otherwise everything in the store."""
    global _sweep_after
    with store_lock:
        if _holds:
            _sweep_after = True
            return 0
        if candidates is None:
            from app.services import backups
            if backups.unfinished():
                return 0
        not_ours = _not_ours()
        names = [n for n in (candidates if candidates is not None else imaging_objects.names()) if n not in not_ours]
        if not names:
            return 0
        kept: set[str] = set()
        with read() as conn:
            for start in range(0, len(names), 500):
                part = names[start:start + 500]
                kept.update(r[0] for r in conn.execute(f"SELECT DISTINCT object FROM imaging_objects WHERE object IN ({','.join('?' * len(part))})", part))
        gone, left = imaging_objects.delete(n for n in names if n not in kept)
        if left:
            _again_later(left)
        return gone


# Windows won't remove a file while anything reads it, which a scan's 3D view being made can do for a minute. Those files
# are tried again after each of these waits (seconds), and by the next start if they're still held then.
_WAITS = (2, 10, 30, 60, 300, 900)
_left: set[str] = set()
_again_thread: Optional[threading.Thread] = None


def _again_later(names: Iterable[str]) -> None:
    """Call with store_lock held."""
    global _again_thread
    _left.update(names)
    if _again_thread is None:
        _again_thread = threading.Thread(target=contextvars.copy_context().run, args=(_until_removed,), daemon=True, name="scans-sweep")
        _again_thread.start()


def _until_removed() -> None:
    from app.services import backups
    global _again_thread
    for wait in _WAITS:
        time.sleep(wait)
        with store_lock:
            if backups.unfinished():        # what was here before a restore may need them
                continue
            names = set(_left)
            _left.clear()
            try:
                sweep(names)                # the ones still held come back to _left
            except (sqlite3.Error, StartupProblem, OSError):        # a restore has the database just now
                _left.update(names)
            if not _left:
                _again_thread = None
                return
    with store_lock:
        log.warning("%d files of deleted scans couldn't be removed. The next start tries again.", len(_left))
        _again_thread = None
        _left.clear()


# ---------------------------------------------------------------- marks

_MARK_JSON = ["view_json"]


def marks_of(study_id: str) -> list[dict[str, Any]]:
    with read() as conn:
        rows = conn.execute("SELECT * FROM imaging_marks WHERE study_id = ? ORDER BY created_at", (study_id,)).fetchall()
    return rows_to_dicts(rows, _MARK_JSON)


def get_mark(study_id: str, mark_id: str) -> Optional[dict[str, Any]]:
    with read() as conn:
        row = conn.execute("SELECT * FROM imaging_marks WHERE id = ? AND study_id = ?", (mark_id, study_id)).fetchone()
    return rows_to_dicts([row], _MARK_JSON)[0] if row else None


def add_mark(study_id: str, series_uid: str, plane: Optional[str], position: int, view: Optional[dict[str, Any]], note: Optional[str]) -> dict[str, Any]:
    mark_id, now = new_id("mark"), time.time()
    with db() as conn:
        conn.execute("INSERT INTO imaging_marks(id, study_id, series_uid, plane, position, view_json, note, created_at, updated_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (mark_id, study_id, series_uid, plane, position, dumps(view), note, now, now))
    return get_mark(study_id, mark_id) or {}


def change_mark(study_id: str, mark_id: str, note: Optional[str]) -> Optional[dict[str, Any]]:
    with db() as conn:
        conn.execute("UPDATE imaging_marks SET note = ?, updated_at = ? WHERE id = ? AND study_id = ?", (note, time.time(), mark_id, study_id))
    return get_mark(study_id, mark_id)


def set_mark_time(mark_id: str, when: float) -> None:
    """When a mark brought back from an archive was first made."""
    with db() as conn:
        conn.execute("UPDATE imaging_marks SET created_at = ?, updated_at = ? WHERE id = ?", (when, when, mark_id))


def delete_mark(study_id: str, mark_id: str) -> bool:
    with db() as conn:
        return conn.execute("DELETE FROM imaging_marks WHERE id = ? AND study_id = ?", (mark_id, study_id)).rowcount > 0


def mark_counts(study_ids: list[str]) -> dict[str, int]:
    if not study_ids:
        return {}
    with read() as conn:
        rows = conn.execute(f"SELECT study_id, COUNT(*) AS n FROM imaging_marks WHERE study_id IN ({','.join('?' * len(study_ids))}) "
                            "GROUP BY study_id", study_ids).fetchall()
    return {r["study_id"]: r["n"] for r in rows}


def marks_of_profile(profile_id: str, since: Optional[float] = None, until: Optional[float] = None) -> list[dict[str, Any]]:
    """A person's marks with the study each is in, newest first: for the Journal."""
    where, args = ["s.profile_id = ?"], [profile_id]
    if since is not None:
        where.append("m.created_at >= ?")
        args.append(since)
    if until is not None:
        where.append("m.created_at < ?")
        args.append(until)
    with read() as conn:
        rows = conn.execute("SELECT m.*, s.study_date, s.description, s.modalities_json, s.body_area, s.side FROM imaging_marks m "
                            f"JOIN imaging_studies s ON s.id = m.study_id WHERE {' AND '.join(where)} ORDER BY m.created_at DESC", args).fetchall()
    return rows_to_dicts(rows, [*_MARK_JSON, "modalities_json"])


_CALLED = "imaging.called"          # what this database calls itself, for the note of whose the scans are (imaging_objects.Whose)


def _is_new(conn: Any) -> bool:
    """Nobody has been in this database."""
    return conn.execute("SELECT 1 FROM profiles UNION ALL SELECT 1 FROM audit_log WHERE action = 'profile.removed' LIMIT 1").fetchone() is None


def _called(conn: Any) -> Optional[str]:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (_CALLED,)).fetchone()
    return json.loads(row[0]) if row else None


def _call_it() -> str:
    with read() as conn:
        called = _called(conn)
    if called:
        return called
    with db() as conn:
        conn.execute("INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT (key) DO NOTHING",
                     (_CALLED, json.dumps(new_id("store")), time.time()))
        return _called(conn) or ""


def _named(conn: Any) -> set[str]:
    return {r[0] for r in conn.execute("SELECT DISTINCT object FROM imaging_objects")}


def _not_ours() -> set[str]:
    """Files in the store that aren't deleted from here: another database's, which may come back."""
    noted = imaging_objects.whose()
    with read() as conn:
        settled = noted.readable and (noted.id == _called(conn) if noted.id else not _is_new(conn))
    return set(noted.others) if settled else set(imaging_objects.names())


def belong_here() -> None:
    """After a restore: the scans here are the restored database's, whatever is put in its place before the next start."""
    with store_lock:
        imaging_objects.belongs_to(_call_it())


def note_whose(coming: bool = False) -> None:
    """That the scans here are this database's, from now on, and which of them aren't: those of the one that was here before, if
    it was another. Before it has anyone in it, and so scans of its own, and before any come back (``coming``)."""
    with store_lock:
        noted, names = imaging_objects.whose(), set(imaging_objects.names())
        if not names and not coming and not noted.id and noted.readable:
            return
        me = _call_it()
        if noted.id == me:
            return
        with read() as conn:
            named, new = _named(conn), _is_new(conn)
        others = {name: owner for name, owner in noted.others.items() if name in names}
        if noted.id:                    # those both have as well
            others |= {name: noted.id for name in names if name not in others}
        elif new or not noted.readable:
            others |= {name: "" for name in names - named if name not in others}
        imaging_objects.note_whose(imaging_objects.Whose(me, others))


def _keep_others() -> None:
    """The scans of a database that was here before go to a folder of their own. They were noted first, so what can't be moved now
    stays whatever happens to it here. Call with store_lock held."""
    noted = imaging_objects.whose()
    if noted.others:
        with read() as conn:
            named = _named(conn)
        noted.others = imaging_objects.set_aside(noted.others, named & set(noted.others), noted.id)
        imaging_objects.note_whose(noted)


def take_back_missing() -> None:
    """A database that was set aside and is here again has its scans again too."""
    if not (imaging_objects.places_kept() or imaging_objects.places_kept(aside=False)):
        return
    with read() as conn:
        named, new = _named(conn), _is_new(conn)
    if named:
        note_whose(coming=True)
    if found := imaging_objects.take_back(named, _call_it(), new):
        log.warning("%d missing scan files were found in a copy kept beside the database", found)


def at_start_up() -> None:
    """Nothing is importing when the server starts, so any file no row names is left from an import or a delete that
    was cut off. Skipped while the store is empty, which is every start for someone with no scans."""
    alone_here = alone.only_server()
    try:
        with store_lock:
            note_whose()
            if alone_here:
                _keep_others()
    except OSError as exc:
        log.warning("Scans from another database couldn't be set aside: %s", exc)
    if not alone_here:
        return
    with db() as conn:              # one with no images, from when a study was kept before its first series was read and an import was cut off there
        conn.execute("DELETE FROM imaging_studies WHERE record_id IS NULL AND id NOT IN (SELECT study_id FROM imaging_series)")
    try:
        with store_lock:
            imaging_objects.clear_unfinished(0)
            take_back_missing()
            sweep()
    except OSError:
        pass
