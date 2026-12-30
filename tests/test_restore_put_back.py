"""A restore that fails or is stopped partway: at every moment the records that were here, and a key that opens them, are on the
disk, what's in place opens, and trying again doesn't lose the only copy of what wasn't put back."""

from __future__ import annotations

import asyncio
import os
import random
import shutil
import subprocess
import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api import system
from app.core import config, db, keystore, maintenance, security, settings
from app.core.sqlite import HAS_ENCRYPTION, sqlite3
from app.services import backups, imports, scheduler
from app.store import biometrics, connections, devices, imaging, imaging_objects, profiles
from tests.conftest import BASE, LOCAL_CLIENT, PASSPHRASE, _background_finished
from tests.test_accounts import MARIA_PASSWORD, _join
from tests.test_keystore import _new_keychain
from tests.test_backups import SECRET, Held, _check, _ready_to_swap, quick_passphrases  # noqa: F401

NOTE = "test.note"


def _note_in(database: Path, tmp_path: Path) -> str:
    """Which records these are, read from a copy with whichever of this computer's keys opens it."""
    folder = tmp_path / f"look-{random.getrandbits(40):x}"
    folder.mkdir()
    for f in database.parent.glob(f"{database.name}*"):
        shutil.copy2(f, folder / f.name)
    conn = db.open_copy(folder / database.name)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        return conn.execute("SELECT value FROM app_settings WHERE key = ?", (NOTE,)).fetchone()[0].strip('"')
    finally:
        conn.close()
        shutil.rmtree(folder)


def _add_scan(says: str) -> None:
    """A scan whose one file says which records it belongs to."""
    person = profiles.create_profile("Alex")["id"]
    source = connections.create(person, "import", "manual", "Scans")["id"]
    name, size = imaging_objects.put(says.encode())
    with db.db() as conn:
        conn.execute("INSERT INTO imaging_studies(id, profile_id, connection_id, study_uid, created_at, updated_at) VALUES (?, ?, ?, ?, 1, 1)",
                     (says, person, source, says))
        conn.execute("INSERT INTO imaging_objects(id, study_id, role, media_type, size, object) VALUES (?, ?, 'original', 'x', ?, ?)", (says, says, size, name))


def _scans() -> set[str]:
    """What the scans of the database that's here say. Raises if one of their files isn't here or doesn't open."""
    with db.read() as conn:
        named = [r[0] for r in conn.execute("SELECT object FROM imaging_objects")]
    imaging.sweep()             # as a start does, which mustn't clear the other database's
    db.close_readers()          # one that's open would stop a restore here
    return {imaging_objects.read_all(name).decode() for name in named}


def _scan_files(data: Path) -> set[str]:
    return {f.name for f in imaging_objects.files_in(data / "imaging" / "objects")}


def _kept() -> list[Path]:
    root = config.data_dir() / db.PRE_RESTORE_DIR
    return sorted(root.iterdir()) if root.is_dir() else []


def _alerts() -> list[str]:
    """What the server's owner is told about it, for as long as it's so."""
    return [p["text"] for p in system.health_details()["problems"] if p["id"] == "restore-unfinished"]


# ---------------------------------------------------------------------------
# Killed at every step
# ---------------------------------------------------------------------------

# The protected storage of Windows, away from Windows: as far as this is concerned, a key that's only in key.json.
_STAND_IN = """
if os.name != "nt":
    keystore._dpapi = lambda data, protect: b"PROTECTED" + data[::-1] if protect else data[len(b"PROTECTED"):][::-1]
"""
_RESTORING = textwrap.dedent("""
    import os, shutil, sys, time
    from pathlib import Path
    from app.core import db, keystore
    from app.core.sqlite import sqlite3
    from app.services import backups
""") + _STAND_IN + textwrap.dedent("""
    backup, secret, phase, stop_after = Path(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4])
    item, steps, counting = backups.check(backup, secret), [], False

    def counted(name, real):
        def step(*args, **kwargs):
            out = real(*args, **kwargs)
            if counting:
                steps.append(name)
                if len(steps) == stop_after:
                    print("stopped after", name, *args, flush=True)
                    time.sleep(600)
            return out
        return step
    for module, name in ((os, "replace"), (os, "link"), (os, "unlink"), (os, "rmdir"), (shutil, "copy2"),
                         (keystore, "_keychain_write")):
        setattr(module, name, counted(name, getattr(module, name)))

    def during(real):
        def step(*args):
            global counting
            counting = True
            try:
                return real(*args)
            finally:
                counting = False
        return step

    def broken(*args):
        global counting
        db.ensure_migrated()
        counting = True
        raise sqlite3.DatabaseError("won't open")
    if phase == "swapping":
        backups._swap = during(backups._swap)
    elif phase == "finishing an earlier one":
        backups._finish_putting_back = during(backups._finish_putting_back)
    else:
        backups._settle = broken
    try:
        backups.apply(item)
    except backups.BackupProblem as exc:
        assert phase == "putting back", exc
    print("finished", len(steps), flush=True)
""")


@pytest.fixture(params=[keystore.FILE, keystore.DPAPI,
                        pytest.param(keystore.KEYCHAIN, marks=pytest.mark.skipif(sys.platform != "darwin", reason="the Keychain is on a Mac"))])
def two_computers(request, tmp_path, monkeypatch) -> tuple[Path, Path]:
    """This one's data, saying "here", and a backup of another's, with another key, saying "backup"."""
    if request.param != keystore.FILE and not HAS_ENCRYPTION:
        pytest.skip("needs sqlcipher3")
    if request.param == keystore.DPAPI:
        if os.name != "nt":
            exec(_STAND_IN, {"os": os, "keystore": _Patched(monkeypatch, keystore)})
    monkeypatch.setenv("SYNTROPY_KEY_STORE", request.param)
    out = None
    for says in ("backup", "here"):
        if request.param == keystore.KEYCHAIN:      # one of its own, in the folder, so that it's copied with it
            (tmp_path / says).mkdir()
            _new_keychain(_keychain_of(tmp_path / says))
        _look_at(monkeypatch, tmp_path / says)
        main._start_up()
        (tmp_path / says / "uploads").mkdir(exist_ok=True)      # after the start, which clears what's there
        (tmp_path / says / "uploads" / "scan.pdf").write_text(says)
        settings.set("setup.completed", True)
        settings.set(NOTE, says)
        _add_scan(says)
        if says == "backup":
            out = Path(backups.create(tmp_path / "out", passphrase=SECRET)["path"])
        _background_finished()      # the start's own counting has the database open, which would stop a restore here
        db.close_readers()
        db.checkpoint()
    yield tmp_path / "here", out
    _look_at(monkeypatch, tmp_path / "here")


class _Patched:
    def __init__(self, monkeypatch, module) -> None:
        self.__dict__.update(_set=lambda name, value: monkeypatch.setattr(module, name, value))

    def __setattr__(self, name, value) -> None:
        self._set(name, value)


def _keychain_of(data: Path) -> Path:
    """Only there when that's the store being tested. Named even so: one that doesn't exist is never the real one."""
    return data / "test.keychain-db"


def _unlock(data: Path) -> None:
    subprocess.run([keystore.SECURITY_TOOL, "unlock-keychain", "-p", "test", str(_keychain_of(data))], check=True, capture_output=True)


def _look_at(monkeypatch, data: Path) -> None:
    maintenance.stop()
    monkeypatch.setenv("SYNTROPY_DATA_DIR", str(data))
    monkeypatch.setenv("SYNTROPY_KEYCHAIN_FILE", str(_keychain_of(data)))
    if _keychain_of(data).exists():
        _unlock(data)
    db.close_readers()
    backups.forget_everything_kept()


def _restore_killed(data: Path, out: Path, phase: str, stop_after: int) -> str:
    if _keychain_of(data).exists():
        _unlock(data)
    child = subprocess.Popen([sys.executable, "-c", _RESTORING, str(out), SECRET, phase, str(stop_after)], cwd=config.REPO_ROOT,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             env={**os.environ, "SYNTROPY_DATA_DIR": str(data), "SYNTROPY_KEYCHAIN_FILE": str(_keychain_of(data)),
                                  "PYTHONPATH": str(config.REPO_ROOT)})
    try:
        said = child.stdout.readline().strip()
    finally:
        child.kill()        # not a tidy exit: nothing gets to clean up after itself
        err = child.communicate()[1]
    assert said, err[-3000:]
    return said


def _killed_after_each_step(monkeypatch, data: Path, out: Path, work: Path, phase: str) -> Iterator[str]:
    """Each from a copy of that data, which is the data folder here by the time this gives what the step was."""
    def one(stop_after: int) -> str:
        shutil.copytree(data, work / str(stop_after))
        return _restore_killed(work / str(stop_after), out, phase, stop_after)
    steps = int(one(0).removeprefix("finished "))
    assert steps > 5
    with ThreadPoolExecutor(4) as pool:
        said = list(pool.map(one, range(1, steps + 1)))
    for n, after in enumerate(said, start=1):
        assert after.startswith("stopped after"), after
        _look_at(monkeypatch, work / str(n))
        yield after


@pytest.mark.parametrize("phase", ["swapping", "putting back"])
def test_killed_after_any_step_nothing_is_lost_and_trying_again_works(two_computers, tmp_path, monkeypatch, phase):
    here, out = two_computers
    for after in _killed_after_each_step(monkeypatch, here, out, tmp_path / "work", phase):
        security.master_key()       # one that opens what's in place, or this raises
        in_place = _note_in(config.db_path(), tmp_path)
        kept = [_note_in(f / "syntropy.db", tmp_path) for f in _kept() if (f / "syntropy.db").exists()]
        assert in_place in ("here", "backup") and "here" in (in_place, *kept), after
        assert _scans() == {in_place}, after        # one or the other, with its own scans
        uploads = [f.read_text() for f in config.data_dir().rglob("uploads*/scan.pdf")]
        assert "here" in uploads, after
        assert in_place == "here" or _alerts(), after      # and it's said that this isn't what was here
        db.close_readers()

        # Another try. Whatever was left is put back first, so what this one keeps is what was here to begin with.
        safety = Path(backups.apply(backups.check(out, SECRET))["safety_copy"])
        assert _note_in(safety / "syntropy.db", tmp_path) == "here" and (safety / "uploads" / "scan.pdf").read_text() == "here", after
        assert _note_in(config.db_path(), tmp_path) == "backup"
        assert (config.data_dir() / "uploads" / "scan.pdf").read_text() == "backup"
        assert _scans() == {"backup"} and _scan_files(here) <= _scan_files(safety), after
        assert len(_scan_files(config.data_dir())) == 1, after      # nothing is unfinished: the old ones are only in the copy
        assert not _alerts() and len(_kept()) <= backups.SAFETY_COPIES_KEPT, after


def test_killed_while_putting_an_earlier_one_back_nothing_is_lost_either(two_computers, tmp_path, monkeypatch):
    """What was here is in the copy, and what's here has been in use since: both have to come through."""
    here, out = two_computers
    *_, last = _killed_after_each_step(monkeypatch, here, out, tmp_path / "work", "swapping")
    assert "uploads" in last
    settings.set(NOTE, "used since")
    _add_scan("used since")
    since = _scan_files(config.data_dir()) - _scan_files(here)
    (config.data_dir() / "uploads" / "since.pdf").write_text("used since")
    db.close_readers()
    db.checkpoint()
    data = config.data_dir()
    shutil.copytree(data, tmp_path / "not-killed")
    _look_at(monkeypatch, tmp_path / "not-killed")
    assert _note_in(Path(backups.apply(backups.check(out, SECRET))["safety_copy"]) / "syntropy.db", tmp_path) == "here"
    for after in _killed_after_each_step(monkeypatch, data, out, tmp_path / "again", "finishing an earlier one"):
        security.master_key()
        notes = [_note_in(f, tmp_path) for f in (config.db_path(), *(k / "syntropy.db" for k in _kept())) if f.exists()]
        assert {"here", "used since"} <= set(notes), after
        assert _scans() == ({"here"} if notes[0] == "here" else {"backup", "used since"}), after
        done = backups.apply(backups.check(out, SECRET))
        safety = Path(done["safety_copy"])
        assert _note_in(safety / "syntropy.db", tmp_path) == "here" and (safety / "uploads" / "scan.pdf").read_text() == "here", after
        others = [k for k in _kept() if k != safety]
        assert "used since" in [_note_in(k / "syntropy.db", tmp_path) for k in others if (k / "syntropy.db").exists()], after
        assert any((k / "uploads" / "since.pdf").exists() for k in others), after
        assert _scan_files(here) <= _scan_files(safety) and any(since <= _scan_files(k) for k in others), after
        assert not _alerts()


# ---------------------------------------------------------------------------
# Trying again
# ---------------------------------------------------------------------------

@pytest.fixture
def held_while_putting_back(client, tmp_path, monkeypatch):
    """A restore whose data doesn't open, and by then another program has its database open for good. Gives the backup, and
    what to call for that program to let go and restoring to work again."""
    settings.set(NOTE, "backup")
    item, _key = _ready_to_swap(client, tmp_path)
    backups.discard(item.id)
    out = next((tmp_path / "out").iterdir())
    settings.set(NOTE, "here")
    held = []
    with monkeypatch.context() as m:
        m.setattr(db, "_REPLACE_WAITS", (0.01, 0.01))

        def broken(*args, **kwargs):
            db.ensure_migrated()
            db.close_readers()
            held.append(Held(m, config.db_path()))
            raise sqlite3.DatabaseError("won't open")
        m.setattr(backups, "_settle", broken)

        def let_go(for_good: bool = True) -> None:
            for h in held:
                h.let_go()
            if for_good:
                m.undo()
        yield out, let_go
        for h in held:
            h.let_go()


def _restore(client, out: Path) -> tuple[int, dict]:
    checked = _check(client, out.read_bytes())
    assert checked.status_code == 200, checked.text
    r = client.post("/api/restore/apply", json={"id": checked.json()["id"]})
    client.post("/api/auth/login", json={"password": PASSPHRASE, "name": "Alex"})
    return r.status_code, r.json()


def test_the_only_copy_of_what_was_here_survives_any_number_of_tries(client, tmp_path, held_while_putting_back, caplog):
    out, let_go = held_while_putting_back
    status, said = _restore(client, out)
    [original] = _kept()
    assert status == 400 and str(original) in said["detail"] and "won't open" in said["detail"]
    assert str(original) in caplog.text
    assert _note_in(original / "syntropy.db", tmp_path) == "here"
    for _ in range(4):
        [alert] = _alerts()
        assert str(original) in alert and "To put it back" in alert
        status, said = _restore(client, out)
        assert status == 400 and "this one wasn't started" in said["detail"] and str(original) in said["detail"]
        assert _kept() == [original] and _note_in(original / "syntropy.db", tmp_path) == "here"
    settings.set(NOTE, "used since")

    let_go()
    status, done = _restore(client, out)
    assert status == 200 and _note_in(Path(done["safety_copy"]) / "syntropy.db", tmp_path) == "here"
    [used] = [f for f in _kept() if str(f) != done["safety_copy"]]
    assert str(used) in done["put_back_first"] and _note_in(used / "syntropy.db", tmp_path) == "used since"
    assert not _alerts()


def test_the_only_copy_survives_tries_that_each_get_as_far(client, tmp_path, held_while_putting_back):
    """The database is free again by the next try, and held once more when that one is to be put back: each kept a copy of what
    the one before had left, and only the newest two were kept."""
    out, let_go = held_while_putting_back
    everything = {"here"}
    for n in range(4):
        status, said = _restore(client, out)
        notes = {str(k): _note_in(k / "syntropy.db", tmp_path) for k in _kept() if (k / "syntropy.db").exists()}
        assert status == 400 and everything <= set(notes.values())
        assert all(notes[k] in ("here", f"used after {n - 1}") for k in notes if k in said["detail"])
        settings.set(NOTE, f"used after {n}")       # the server runs on, with the backup's data
        everything.add(f"used after {n}")
        let_go(for_good=False)
    let_go()
    status, done = _restore(client, out)
    assert status == 200 and _note_in(Path(done["safety_copy"]) / "syntropy.db", tmp_path) == "here" and not _alerts()
    assert everything == {_note_in(k / "syntropy.db", tmp_path) for k in _kept()}
    for _ in range(2):      # and in time they go, like any safety copy
        status, done = _restore(client, out)
        assert status == 200
    assert len(_kept()) == backups.SAFETY_COPIES_KEPT


# ---------------------------------------------------------------------------
# Deleting for good clears the copies kept here, so it waits while one of them is the only one
# ---------------------------------------------------------------------------

@pytest.fixture
def only_copy(client, held_while_putting_back) -> Path:
    """The restore failed and what was here couldn't be put back. The server runs on, with the backup's data."""
    out, let_go = held_while_putting_back
    assert _restore(client, out)[0] == 400
    let_go()
    [original] = _kept()
    return original


def _someone(client, samples: int = 1) -> tuple[str, str]:
    """A person, and a source of theirs that brought something in."""
    person = client.post("/api/profiles", json={"name": "Robin", "relationship": "child"}).json()["id"]
    source = connections.create(person, "import", "apple_health_export", "Watch")["id"]
    biometrics.insert_samples(person, source, [{"id": f"s{n}", "metric_type": "step_count", "value": 10, "unit": "count",
                                                "start_date": f"2026-01-02T{n:02d}:00:00Z", "end_date": f"2026-01-02T{n:02d}:05:00Z"}
                                               for n in range(samples)])
    return person, source


DELETES = ["a person", "a person's data", "a source and its data", "their own account"]


def _delete(client, what: str, person: str, source: str):
    if what == "a person":
        return client.delete(f"/api/profiles/{person}")
    if what == "a person's data":
        return client.delete(f"/api/profiles/{person}/data")
    if what == "a source and its data":
        return client.delete(f"/api/connections/{source}", params={"delete_data": True})
    return client.post("/api/accounts/me/delete", json={"password": MARIA_PASSWORD})


def _rows_of(person: str) -> int:
    with db.read() as conn:
        return conn.execute("SELECT COUNT(*) FROM biometric_samples WHERE profile_id = ?", (person,)).fetchone()[0]


def _days_of(person: str) -> int:
    with db.read() as conn:
        return conn.execute("SELECT COUNT(*) FROM biometric_daily WHERE profile_id = ?", (person,)).fetchone()[0]


@pytest.mark.parametrize("what", DELETES)
def test_nothing_is_deleted_for_good_while_the_only_copy_is_still_needed(client, tmp_path, only_copy, what):
    person, source = _someone(client)
    theirs = _join(client, person)[0] if what == "their own account" else client
    [alert] = _alerts()
    refused = _delete(theirs, what, person, source)
    assert only_copy.exists() and _note_in(only_copy / "syntropy.db", tmp_path) == "here"
    said = refused.json()["detail"]
    assert refused.status_code == 409 and "can't be deleted yet" in said
    if what == "their own account":     # only the owner is told where everyone's records are
        assert "The server's owner can see in Alerts" in said and str(tmp_path) not in said
    else:       # all of it: an alert someone has closed is hidden until the next day
        assert alert in said and str(only_copy) in alert and "To put it back" in alert and "To keep what's here now instead" in alert
    assert profiles.get_profile(person) and connections.get(source)["status"] == "active" and _rows_of(person) == 1

    # Keeping what's here now, as Alerts says to: then it's deleted, and so are the copies it's in.
    only_copy.rename(tmp_path / "somewhere-else")
    assert not _alerts()
    done = _delete(theirs, what, person, source)
    assert done.status_code == 200, done.text
    assert not _rows_of(person) and not connections.get(source) and not _kept()


def test_disconnecting_a_source_and_keeping_its_data_doesnt_wait(client, only_copy):
    person, source = _someone(client)
    assert client.delete(f"/api/connections/{source}").status_code == 200
    assert only_copy.exists() and _rows_of(person) == 1


def test_a_start_leaves_an_interrupted_delete_for_later_while_the_only_copy_is_still_needed(client, tmp_path, only_copy):
    person, _source = _someone(client)
    with db.db() as conn:       # as a stop partway through removing them leaves it
        conn.execute("DELETE FROM profiles WHERE id = ?", (person,))

    def start() -> None:
        with TestClient(client.app, base_url=BASE, client=LOCAL_CLIENT) as c:
            assert c.get("/health").status_code == 200
            for t in threading.enumerate():
                if t.name == "finish-deletes":
                    t.join(20)
    start()
    assert only_copy.exists() and _note_in(only_copy / "syntropy.db", tmp_path) == "here"
    assert _rows_of(person) == 1
    only_copy.rename(tmp_path / "somewhere-else")
    start()
    assert not _rows_of(person)


def test_what_a_start_left_for_later_is_deleted_once_the_copy_is_dealt_with(client, tmp_path, only_copy):
    person, _source = _someone(client)
    with db.db() as conn:
        conn.execute("DELETE FROM profiles WHERE id = ?", (person,))
    main._finish_deletes()
    asyncio.run(scheduler.run_once())
    assert _rows_of(person) == 1 and only_copy.exists()
    only_copy.rename(tmp_path / "somewhere-else")
    asyncio.run(scheduler.run_once())
    assert not _rows_of(person)


# ---------------------------------------------------------------------------
# A delete that's still going when a restore begins: it sleeps between its steps, long enough for the database to be another by
# the next one
# ---------------------------------------------------------------------------

SAMPLES = 7
STARTS_LEFTOVERS = "what a start found left over"
SAMPLE_PERSON = "the made-up person"


@pytest.fixture
def step_by_step(monkeypatch) -> Iterator[tuple[threading.Event, threading.Event]]:
    """Deletes go two rows at a time to begin with. After its first step (the first event), one waits until a restore is waiting
    for it, or until it's told to go on (the second)."""
    reached, go = threading.Event(), threading.Event()
    in_steps, idle, checkpoint = db.write_in_batches, db.wait_until_idle, db.checkpoint_if_large

    def between() -> None:
        checkpoint()
        if threading.current_thread().name not in ("data-fixes", "daily-rebuild"):
            reached.set()
            assert go.wait(30)

    def wait(seconds: float) -> bool:
        if db._in_use:
            go.set()
        return idle(seconds)
    monkeypatch.setattr(db, "write_in_batches", lambda step, **k: in_steps(step, **{"size": 2, **k}))
    monkeypatch.setattr(db, "checkpoint_if_large", between)
    monkeypatch.setattr(db, "wait_until_idle", wait)
    yield reached, go
    go.set()


def _background_work_done(*also: str) -> None:
    for t in threading.enumerate():
        if t.name in ("finish-deletes", *also):
            t.join(20)


@pytest.mark.parametrize("ends", ["fails", "works"])
@pytest.mark.parametrize("what", [*DELETES, STARTS_LEFTOVERS, SAMPLE_PERSON])
def test_a_delete_thats_running_never_reaches_what_a_restore_brings_in(client, tmp_path, monkeypatch, step_by_step, what, ends):
    reached, go_on = step_by_step
    person, source = _someone(client, SAMPLES)
    theirs = _join(client, person)[0] if what == "their own account" else client
    if what == SAMPLE_PERSON:
        with db.db() as conn:
            conn.execute("UPDATE profiles SET relationship = ? WHERE id = ?", (profiles.SAMPLE, person))
    settings.set(NOTE, "backup")
    item, _key = _ready_to_swap(client, tmp_path)
    backups.discard(item.id)
    out = next((tmp_path / "out").iterdir())
    settings.set(NOTE, "here")
    answers = []

    def delete() -> None:
        if what == STARTS_LEFTOVERS:
            main._finish_deletes()
        elif what == SAMPLE_PERSON:
            answers.append(theirs.delete("/api/profiles/sample"))
        else:
            answers.append(_delete(theirs, what, person, source))
    if what == STARTS_LEFTOVERS:
        with db.db() as conn:
            conn.execute("DELETE FROM profiles WHERE id = ?", (person,))
    deleting = threading.Thread(target=delete)

    def broken(*args) -> None:
        db.ensure_migrated()
        go_on.set()
        deleting.join(20)       # with all the time it needs
        raise sqlite3.DatabaseError("won't open")
    with monkeypatch.context() as m:
        if ends == "fails":
            m.setattr(backups, "_settle", broken)
        deleting.start()
        assert reached.wait(20)
        status, said = _restore(client, out)
    go_on.set()
    deleting.join(20)
    _background_work_done()
    if ends == "fails":
        assert status == 400 and "everything has been put back as it was" in said["detail"]
        assert settings.get(NOTE) == "here" and not _kept()
        assert not _rows_of(person)     # and the delete is finished, without waiting for the next start
        assert not _days_of(person)     # nor is any of it left in the daily totals
        assert bool(profiles.get_profile(person)) == (what in ("a person's data", "a source and its data"))
        assert settings.get(profiles._UNFINISHED) is None
    else:
        assert status == 200 and settings.get(NOTE) == "backup"
        assert _rows_of(person) == SAMPLES and profiles.get_profile(person) and connections.get(source)
        assert _note_in(Path(said["safety_copy"]) / "syntropy.db", tmp_path) == "here"
    assert [(a.status_code, a.json().get("detail")) for a in answers] == [(503, backups.RESTORING_TEXT)] * len(answers)
    with db.read() as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_a_restore_says_that_a_delete_is_in_the_way_and_changes_nothing(client, tmp_path, monkeypatch):
    """One step of it can take longer than a restore waits: a person with a great many records."""
    person, source = _someone(client)
    settings.set(NOTE, "backup")
    item, _key = _ready_to_swap(client, tmp_path)
    settings.set(NOTE, "here")
    reached, go_on, answers = threading.Event(), threading.Event(), []
    real = devices.revoke_paired_in

    def slow(*args) -> None:        # with the write lock
        reached.set()
        assert go_on.wait(60)
        real(*args)
    monkeypatch.setattr(devices, "revoke_paired_in", slow)
    monkeypatch.setattr(backups, "_BUSY_SECONDS", 0.2)
    deleting = threading.Thread(target=lambda: answers.append(_delete(client, "a person's data", person, source)))
    deleting.start()
    assert reached.wait(20)
    began = time.monotonic()
    with pytest.raises(backups.BackupProblem, match="busy with a long task, .*deleting.* Try again when"):
        backups.restore_in_server(client.app, item)
    assert time.monotonic() - began < 5 and client.app.state.problem is None        # the server carries on as before
    assert client.get("/api/profiles").status_code == 200
    go_on.set()
    deleting.join(20)
    _background_work_done()
    assert answers[0].status_code == 200 and not _rows_of(person)
    assert settings.get(NOTE) == "here" and not _kept()


def test_a_check_that_a_delete_cleared_while_the_restore_waited_for_it_has_to_be_made_again(client, tmp_path, monkeypatch):
    settings.set(NOTE, "backup")
    item, _key = _ready_to_swap(client, tmp_path)
    backups.discard(item.id)
    out = next((tmp_path / "out").iterdir())
    settings.set(NOTE, "here")
    real = db.wait_until_idle
    with monkeypatch.context() as m:
        m.setattr(db, "wait_until_idle", lambda seconds: (db.discard_pre_upgrade_copies(), real(seconds))[1])
        status, said = _restore(client, out)
    assert status == 404 and said["detail"] == "That check has expired. Choose the backup again."
    assert settings.get(NOTE) == "here" and not _kept()


@pytest.mark.parametrize("left", ["a person", "a person's data"])
def test_a_delete_that_a_backup_caught_halfway_is_finished_and_what_was_here_is_still_kept(client, tmp_path, left):
    """It would otherwise clear the copies kept here, the one this restore has just made and said is there among them."""
    person, _source = _someone(client)
    with db.db() as conn:
        if left == "a person":
            db.audit(conn, "user", "profile.removed")
            conn.execute("DELETE FROM profiles WHERE id = ?", (person,))
        else:
            profiles.note_unfinished(conn, f"profile:{person}")
    settings.set(NOTE, "backup")
    item, _key = _ready_to_swap(client, tmp_path)
    backups.discard(item.id)
    out = next((tmp_path / "out").iterdir())
    main._finish_deletes()
    settings.set(NOTE, "here")
    time.sleep(0.002)       # the copies' names are to the millisecond
    status, done = _restore(client, out)
    assert status == 200 and settings.get(NOTE) == "backup"
    _background_work_done()
    assert not _rows_of(person) and settings.get(profiles._UNFINISHED) is None
    assert _note_in(Path(done["safety_copy"]) / "syntropy.db", tmp_path) == "here"

    # One made before the delete began has all of that person in it, and goes.
    time.sleep(0.002)
    other, _source = _someone(client)
    with db.db() as conn:
        profiles.note_unfinished(conn, f"profile:{other}")
    main._finish_deletes()
    assert not _rows_of(other) and not _kept()


# ---------------------------------------------------------------------------
# The copy itself is gone
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("gone", ["the folder", "the database in it"])
def test_what_came_in_stays_when_the_copy_from_before_is_gone(two_computers, tmp_path, monkeypatch, gone):
    """Whoever removed it, there's nothing to put back: taking the backup's data out as well would leave nothing at all."""
    _here, out = two_computers

    def broken(*args) -> None:
        db.ensure_migrated()
        [aside] = _kept()
        shutil.rmtree(aside) if gone == "the folder" else (aside / "syntropy.db").unlink()
        raise sqlite3.DatabaseError("won't open")
    with monkeypatch.context() as m, pytest.raises(backups.BackupProblem) as said:
        m.setattr(backups, "_settle", broken)
        backups.apply(backups.check(out, SECRET))
    assert "won't open" in str(said.value) and "is gone" in str(said.value) and "still here" in str(said.value)
    assert "To put it back" not in str(said.value) and "has been put back" not in str(said.value)
    assert (config.data_dir() / "uploads" / "scan.pdf").read_text() == "backup"
    db.close_readers()
    backups.forget_everything_kept()
    main._start_up()        # with the key that came in
    assert _note_in(config.db_path(), tmp_path) == "backup" and settings.get(NOTE) == "backup"


def test_a_folder_that_had_no_database_has_none_again(two_computers, tmp_path, monkeypatch):
    """Its uploads were there, so there's a copy, without a database in it."""
    _here, out = two_computers
    db.close_readers()
    for f in config.data_dir().glob("syntropy.db*"):
        f.unlink()
    with monkeypatch.context() as m, pytest.raises(backups.BackupProblem, match="everything has been put back as it was"):
        m.setattr(backups, "_settle", lambda *a: (_ for _ in ()).throw(sqlite3.DatabaseError("won't open")))
        backups.apply(backups.check(out, SECRET))
    assert not config.db_path().exists() and (config.data_dir() / "uploads" / "scan.pdf").read_text() == "here" and not _kept()


# ---------------------------------------------------------------------------

def test_a_restore_that_worked_isnt_said_to_be_unfinished_because_a_note_stayed(client, tmp_path, monkeypatch):
    settings.set(NOTE, "backup")
    item, _key = _ready_to_swap(client, tmp_path)
    backups.discard(item.id)
    out = next((tmp_path / "out").iterdir())
    settings.set(NOTE, "here")
    with monkeypatch.context() as m:
        m.setattr(db, "_REPLACE_WAITS", (0.01, 0.01))
        real = db.remove_file

        def held(path) -> None:
            if Path(path).name == "unfinished.json":
                raise PermissionError(13, "in use", str(path))
            real(path)
        m.setattr(db, "remove_file", held)
        status, done = _restore(client, out)
        assert status == 200 and not _alerts()
    first = Path(done["safety_copy"])
    assert (first / "unfinished.json").exists() and _note_in(first / "syntropy.db", tmp_path) == "here"
    for _ in range(backups.SAFETY_COPIES_KEPT):     # an ordinary copy: nothing to put back first, and in time it goes
        status, done = _restore(client, out)
        assert status == 200 and not done["put_back_first"]
    assert len(_kept()) == backups.SAFETY_COPIES_KEPT and not first.exists()


def test_a_restore_that_cant_begin_leaves_the_server_working(client, tmp_path, monkeypatch):
    item, _key = _ready_to_swap(client, tmp_path)

    def broken() -> None:
        raise RuntimeError("cannot join thread before it is started")
    with monkeypatch.context() as m:
        m.setattr(imports, "stop_running", broken)
        with pytest.raises(RuntimeError):
            backups.restore_in_server(client.app, item)
    assert client.app.state.problem is None and client.get("/api/profiles").status_code == 200
    settings.set(NOTE, "still saves")


def test_a_try_that_fails_after_putting_an_earlier_one_back_says_both(client, tmp_path, held_while_putting_back, monkeypatch):
    out, let_go = held_while_putting_back
    _restore(client, out)
    settings.set(NOTE, "used since")
    let_go()
    with monkeypatch.context() as m:
        m.setattr(backups, "_settle", lambda *a: (_ for _ in ()).throw(sqlite3.DatabaseError("won't open")))
        status, said = _restore(client, out)
    [used] = _kept()
    assert status == 400 and "everything has been put back as it was" in said["detail"] and str(used) in said["detail"]
    assert _note_in(config.db_path(), tmp_path) == "here" and _note_in(used / "syntropy.db", tmp_path) == "used since"


def test_a_copy_moved_back_by_hand_is_no_longer_waited_for(client, tmp_path, held_while_putting_back):
    out, let_go = held_while_putting_back
    _restore(client, out)
    [original] = _kept()
    let_go()
    # As with the app closed: Windows moves no file that's still open.
    _background_work_done("data-fixes", "daily-rebuild", "sample-count", "sample-recount")
    maintenance.stop()
    db.close_readers()
    for name in ("syntropy.db", "syntropy.db-wal", "syntropy.db-shm", "uploads"):
        here = config.data_dir() / name
        if (original / name).exists():
            shutil.rmtree(here) if here.is_dir() else here.unlink(missing_ok=True)
            shutil.move(original / name, here)
        elif name != "uploads":
            here.unlink(missing_ok=True)
    backups.forget_everything_kept()
    assert not _alerts() and settings.get(NOTE) == "here"
    db.close_readers()
    done = backups.apply(backups.check(out, SECRET))
    assert not done.get("put_back_first") and _note_in(Path(done["safety_copy"]) / "syntropy.db", tmp_path) == "here"


def test_a_spent_check_is_not_offered_again(client, held_while_putting_back):
    out, _let_go = held_while_putting_back
    checked = _check(client, out.read_bytes()).json()["id"]
    assert client.post("/api/restore/apply", json={"id": checked}).status_code == 400
    assert backups.staged(checked) is None


@pytest.mark.parametrize("held", ["syntropy.db", "secret.key"])
def test_an_empty_folder_keeps_the_key_of_a_database_that_cant_be_removed(client, tmp_path, monkeypatch, held):
    settings.set(NOTE, "backup")
    item, _key = _ready_to_swap(client, tmp_path)
    backups.discard(item.id)
    out = next((tmp_path / "out").iterdir())
    holding = []
    with monkeypatch.context() as m:
        (tmp_path / "new").mkdir()
        _look_at(m, tmp_path / "new")
        m.setattr(db, "_REPLACE_WAITS", (0.01, 0.01))

        def broken(*args):
            db.close_readers()
            holding.append(Held(m, tmp_path / "new" / held))
            raise sqlite3.DatabaseError("won't open")
        m.setattr(backups, "_settle", broken)
        with pytest.raises(backups.BackupProblem, match="not everything that came in could be removed"):
            backups.apply(backups.check(out, SECRET))
        holding[0].let_go()
        backups.forget_everything_kept()
        assert config.db_path().exists() == (held == "syntropy.db")
        main._start_up()        # the next start isn't stopped by a database without its key
        maintenance.stop()
        db.close_readers()
        backups.forget_everything_kept()


# ---------------------------------------------------------------------------
# With other threads at work
# ---------------------------------------------------------------------------

def test_nothing_is_using_the_database_when_the_old_one_goes_back(client, tmp_path, monkeypatch):
    """By the time restored data turns out not to open, anything may have it open: requests are let in once it's in place."""
    item, key = _ready_to_swap(client, tmp_path)
    writing, during = threading.Event(), []

    def write() -> None:
        with db.db() as conn:
            conn.execute("INSERT INTO app_settings(key, value, updated_at) VALUES ('test.write', '1', 0)")
            writing.set()
            threading.Event().wait(0.5)
            conn.execute("UPDATE app_settings SET value = '2' WHERE key = 'test.write'")
    writer = threading.Thread(target=write)

    def broken(*args) -> None:
        db.ensure_migrated()
        writer.start()
        assert writing.wait(10)
        raise sqlite3.DatabaseError("won't open")
    real = backups._put_back

    def look(*args, **kwargs):
        try:
            with db.read():
                let_in = True
        except db.StartupProblem:
            let_in = False
        during.append((db._in_use, let_in))
        return real(*args, **kwargs)
    monkeypatch.setattr(backups, "_settle", broken)
    monkeypatch.setattr(backups, "_put_back", look)
    with pytest.raises(backups.BackupProblem, match="everything has been put back as it was"):
        backups.restore_in_server(client.app, item)
    writer.join(10)
    assert during == [(0, False)] and security.existing_key() == key
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM health_events").fetchone()[0] == 0
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not conn.execute("SELECT 1 FROM app_settings WHERE key = 'test.write'").fetchone()


def test_a_database_too_busy_to_be_put_back_is_left_alone_and_said_to_be(client, tmp_path, monkeypatch):
    item, _key = _ready_to_swap(client, tmp_path)
    out = next((tmp_path / "out").iterdir())
    monkeypatch.setattr(backups, "_BUSY_SECONDS", 0.2)
    reading, stop = threading.Event(), threading.Event()

    def read() -> None:
        with db.read() as conn:
            conn.execute("SELECT COUNT(*) FROM app_settings").fetchone()
            reading.set()
            stop.wait(30)
    reader = threading.Thread(target=read)

    def broken(*args) -> None:
        reader.start()
        assert reading.wait(10)
        raise sqlite3.DatabaseError("won't open")
    with monkeypatch.context() as m:
        m.setattr(backups, "_settle", broken)
        with pytest.raises(backups.BackupProblem, match="still busy with it"):
            backups.restore_in_server(client.app, item)
    [original] = _kept()
    assert _alerts() and (original / "syntropy.db").exists() and (original / "uploads" / "scan.pdf").read_bytes() == b"since then"
    stop.set()
    reader.join(10)
    maintenance.stop()
    _background_finished()      # counting that ends after the connections are closed leaves its own open
    db.close_readers()
    assert backups.apply(backups.check(out, SECRET))["put_back_first"]


def test_restores_that_fail_while_others_read_and_write_never_damage_the_database(client, tmp_path, monkeypatch):
    item, _key = _ready_to_swap(client, tmp_path)
    backups.discard(item.id)
    out = next((tmp_path / "out").iterdir())
    settings.set(NOTE, "here")
    stop, odd = threading.Event(), []

    def work(step) -> None:
        while not stop.is_set():
            try:
                step()
            except db.StartupProblem:       # told to wait
                stop.wait(0.002)
            except Exception as exc:
                odd.append(repr(exc))

    def write() -> None:
        with db.db() as conn:
            conn.execute("INSERT OR REPLACE INTO app_settings(key, value, updated_at) VALUES ('test.write', ?, 0)", ("x" * 20000,))
            stop.wait(0.005)
            conn.execute("DELETE FROM app_settings WHERE key = 'test.write'")
    monkeypatch.setattr(backups, "_settle", lambda *a: (db.ensure_migrated(), stop.wait(random.random() * 0.03),
                                                        (_ for _ in ()).throw(sqlite3.DatabaseError("won't open"))))
    threads = [threading.Thread(target=work, args=(step,), daemon=True)
               for step in (write, write, lambda: settings.get(NOTE), lambda: settings.get(NOTE))]
    for t in threads:
        t.start()
    try:
        for _ in range(12):
            item = backups.check(out, SECRET)
            db.pause("restoring")
            try:
                assert db.wait_until_idle(10)
                db.close_readers()
                with pytest.raises(backups.BackupProblem, match="everything has been put back as it was"):
                    backups.apply(item, when_swapped=db.resume)
            finally:
                db.resume()
            with db.read() as conn:
                assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert settings.get(NOTE) == "here"
    finally:
        stop.set()
        for t in threads:
            t.join(10)
    assert not odd
