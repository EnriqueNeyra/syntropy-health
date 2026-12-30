"""Opening a page never waits for something else that's writing to the database: a phone's upload, an import, a sync.

A phone opens its pages in the same moment as it sends new readings, so that's the ordinary case, not a rare one. When these
waited, a page came after the upload or, if that took more than db.BUSY_TIMEOUT_MS, not at all."""

from __future__ import annotations

import threading
import time

import pytest

from tests import pauses
from tests.test_accounts import _phone, _signed_in_owner

# Not part of a page: they send a file, wait for news, go to another site (feedback asks the relay), or sign a paired computer's window
# in, which has to be written down before it counts (as do signing in and a phone's own web session).
NOT_PAGES = ("/api/feedback", "/api/export", "/api/backups", "/api/restore", "/api/oauth", "/api/screens/enter", "/api/update", "/sim/", "/oauth")


@pytest.fixture
def writing():
    """Something else holds the write lock for as long as the test runs."""
    from app.core.db import db
    taken, done = threading.Event(), threading.Event()

    def hold() -> None:
        with db():
            taken.set()
            done.wait(60)

    holders: list[threading.Thread] = []

    def start() -> None:
        holders.append(threading.Thread(target=hold, name="a long upload"))
        holders[0].start()
        assert taken.wait(10)

    yield start
    done.set()
    for h in holders:
        h.join(10)


def _long_ago() -> None:
    """Everyone was last here an hour ago, so that whatever notes when someone was here has something to note."""
    from app.core.db import db
    with db() as conn:
        for table in ("user_sessions", "devices", "screens"):
            conn.execute(f"UPDATE {table} SET last_seen_at = ?", (time.time() - 3600,))


def _seen(table: str) -> float:
    from app.core.db import read
    with read() as conn:
        return conn.execute(f"SELECT MAX(last_seen_at) FROM {table}").fetchone()[0]


def test_every_page_answers_while_something_else_is_writing(raw_client, writing, monkeypatch):
    from app.core import db
    client = _signed_in_owner(raw_client)
    alex, bo = (client.post("/api/profiles", json={"name": name}).json()["id"] for name in ("Opened before", "Never opened"))
    monkeypatch.setattr(db, "BUSY_TIMEOUT_MS", 300)     # a page that waits after all fails soon
    asked = sorted(path for path, how in client.app.openapi()["paths"].items()
                   if "get" in how and "{" not in path and not path.startswith(NOT_PAGES))
    assert len(asked) > 40 and "/api/status" in asked and "/api/summary" in asked and "/api/biometrics/overview" in asked
    before = {path: client.get(path, params={"profile": alex}).status_code for path in asked}
    _long_ago()
    with db.db() as conn:               # and what's only written down the first time a person is opened is still to be
        assert conn.execute("DELETE FROM app_settings WHERE key LIKE '%' || ? || '%'", (bo,)).rowcount
    writing()
    for profile in (alex, bo):
        assert {path: client.get(path, params={"profile": profile}).status_code for path in asked} == before


def test_writes_take_turns(monkeypatch):
    """An upload saves batch after batch, and whoever else had something to save only got in by luck: SQLite has a waiting write try again
    every 100 ms or so, whoever was there first. On a slow computer signing in took over three seconds and a page eight."""
    from app.core import db
    going, over, order = threading.Event(), threading.Event(), []

    def batches() -> None:
        def step(conn, cursor, size):
            going.set()
            time.sleep(0.05)
            order.append("batch")
            return None if over.is_set() else 1
        db.write_in_batches(step, pause=0)

    def one(name: str) -> None:
        with db.db():
            order.append(name)

    db.ensure_migrated()
    upload = threading.Thread(target=batches)
    upload.start()
    assert going.wait(10)
    others = [threading.Thread(target=one, args=(name,)) for name in ("first", "second", "third")]
    for t in others:
        t.start()
        time.sleep(0.01)
    for t in others:
        t.join(10)
    over.set()
    upload.join(10)
    assert [x for x in order if x != "batch"] == ["first", "second", "third"]
    assert order.index("third") - order.index("first") <= 4       # at most a batch before each, not as many as luck would have it


def test_a_write_whose_turn_does_not_come_gives_the_others_theirs(writing, monkeypatch):
    from app.core import db
    from app.core.sqlite import sqlite3
    writing()
    monkeypatch.setattr(db, "BUSY_TIMEOUT_MS", 100)
    for _ in range(3):
        with pytest.raises(sqlite3.OperationalError, match="locked"), db.db():
            pass
    assert not db.note_if_free("DELETE FROM app_settings WHERE 0", ())
    turns = db._turns[str(db.config.db_path())]
    assert turns._taken and not turns._waiting           # the one that's writing, and nobody left behind in line


def test_the_next_write_gets_its_turn_whatever_happens_to_this_one(monkeypatch):
    """A turn that isn't given back leaves every later write waiting until it gives up, for as long as the server runs."""
    from app.core import db
    db.ensure_migrated()
    monkeypatch.setattr(db, "BUSY_TIMEOUT_MS", 2000)
    turns = db._turns.setdefault(str(db.config.db_path()), db._Turns())
    open_one = db._writer

    class ClosesBadly:
        def __init__(self, conn): self._conn = conn
        def __getattr__(self, name): return getattr(self._conn, name)
        def close(self):
            self._conn.close()
            raise OSError("the disk went away")
    monkeypatch.setattr(db, "_writer", lambda path: ClosesBadly(open_one(path)))
    with pytest.raises(OSError), db.db():
        pass
    monkeypatch.setattr(db, "_writer", open_one)
    assert not turns._taken and db.wait_until_idle(0)

    class Stopped(threading.Event):      # Ctrl-C while it waits in line
        def wait(self, timeout=None): raise KeyboardInterrupt
    with db.db():
        with monkeypatch.context() as m:
            m.setattr(db.threading, "Event", Stopped)
            with pytest.raises(KeyboardInterrupt):
                turns.take(1)
        assert not turns._waiting
    assert not turns._taken

    class ComesAsItStops(threading.Event):      # its turn had just come
        def wait(self, timeout=None):
            turns.give()
            raise KeyboardInterrupt
    turns._taken = True
    with monkeypatch.context() as m:
        m.setattr(db.threading, "Event", ComesAsItStops)
        with pytest.raises(KeyboardInterrupt):
            turns.take(1)
    assert not turns._taken and not turns._waiting


def test_a_write_inside_another_says_so_at_once():
    """It would wait for itself, with everything else behind it, and then say the database is busy."""
    from app.core import db
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="inside another"), db.db(), db.db():
        pass
    assert time.monotonic() - started < 2
    with db.db():           # and the turn is free again
        pass


def test_counting_what_is_new_starts_at_the_first_look_even_during_an_upload(raw_client):
    """The first look wasn't kept while something was writing, so what came in during a first sync was never new."""
    from app.core import settings
    from app.core.db import db
    from app.store import records
    client = _signed_in_owner(raw_client)
    pid = client.post("/api/profiles", json={"name": "Opened during an upload"}).json()["id"]
    account = client.get("/api/status").json()["account"]["id"]
    key = records.seen_key(pid, account)
    assert settings.get(key) is None
    taken, done = threading.Event(), threading.Event()

    def hold() -> None:
        with db():
            taken.set()
            done.wait(30)
    upload = threading.Thread(target=hold)
    upload.start()
    assert taken.wait(10)
    try:
        before = time.time()
        assert client.get("/api/new-records", params={"profile": pid}).status_code == 200
        after = time.time()
        assert settings.get(key) is None
        time.sleep(0.05)
    finally:
        done.set()
        upload.join(10)
    assert client.get("/api/new-records", params={"profile": pid}).status_code == 200
    assert before <= settings.get(key) <= after


def test_a_browser_signed_in_too_long_ago_is_told_so_at_once(raw_client, writing, monkeypatch):
    """Its session is over after half a year whatever else happens. Tidying it up waited, and the page said the database was busy."""
    from app.core import auth, db
    client = _signed_in_owner(raw_client)
    monkeypatch.setattr(db, "BUSY_TIMEOUT_MS", 300)
    with db.db() as conn:
        conn.execute("UPDATE user_sessions SET created_at = ?", (time.time() - auth.SESSION_MAX_AGE - 60,))
    writing()
    assert client.get("/api/status").json()["authenticated"] is False
    assert client.get("/api/summary").status_code == 401


def test_a_phone_coming_back_does_not_wait_for_its_own_upload(raw_client, writing):
    client = _signed_in_owner(raw_client)
    _, anon, auth, screens = _phone(client)
    _long_ago()
    writing()
    started = time.monotonic()
    assert screens.get("/api/status").status_code == 200
    assert anon.get("/api/wearables/summary", headers=auth).status_code == 200
    assert pauses.elapsed(started) < 5


def test_when_someone_was_last_here_is_noted_once_nothing_is_writing(raw_client):
    client = _signed_in_owner(raw_client)
    _, anon, auth, screens = _phone(client)
    _long_ago()
    assert screens.get("/api/status").status_code == 200
    assert anon.get("/api/wearables/summary", headers=auth).status_code == 200
    assert time.time() - _seen("user_sessions") < 600 and time.time() - _seen("devices") < 600


def test_a_note_that_fails_for_another_reason_says_so(client):
    from app.core.db import note_if_free
    from app.core.sqlite import sqlite3
    with pytest.raises(sqlite3.OperationalError):
        note_if_free("UPDATE no_such_table SET x = ?", (1,))
