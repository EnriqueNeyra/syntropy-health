"""Opening a page never waits for something else that's writing to the database: a phone's upload, an import, a sync.

A phone opens its pages in the same moment as it sends new readings, so that's the ordinary case, not a rare one. When these
waited, a page came after the upload or, if that took more than db.BUSY_TIMEOUT_MS, not at all."""

from __future__ import annotations

import threading
import time

import pytest

from tests import pauses
from tests.test_accounts import _ids, _phone, _signed_in_owner

# Not part of a page: they send a file, wait for news, or go to another site (feedback asks the relay).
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
    profile = _ids(client)["Alex"]["id"]
    monkeypatch.setattr(db, "BUSY_TIMEOUT_MS", 300)     # a page that waits after all fails soon
    asked = sorted(path for path, how in client.app.openapi()["paths"].items()
                   if "get" in how and "{" not in path and not path.startswith(NOT_PAGES))
    assert len(asked) > 40 and "/api/status" in asked and "/api/summary" in asked and "/api/biometrics/overview" in asked
    before = {path: client.get(path, params={"profile": profile}).status_code for path in asked}
    _long_ago()
    writing()
    after = {path: client.get(path, params={"profile": profile}).status_code for path in asked}
    assert after == before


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
