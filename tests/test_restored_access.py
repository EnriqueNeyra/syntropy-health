"""A phone, a computer or an AI app that was taken off the list stays off it whichever backup is put back, and however many
times. What nothing here records as removed connects again, and it says how much that is."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import cli
from app.core import config, db, security, settings
from app.services import backup_file, backups, restored_access
from app.store import accounts, agents, connections, devices, screens
from tests.conftest import BASE, CSRF, LOCAL_CLIENT, PASSPHRASE
from tests.test_backups import SECRET, _check, _move_to


@pytest.fixture(autouse=True)
def quick_passphrases(monkeypatch):
    monkeypatch.setitem(backup_file._SCRYPT, "n", 2**10)


def _pair(client, name: str) -> dict:
    """One of each, all called ``name``."""
    person, owner = client.get("/api/profiles").json()["profiles"][0]["id"], accounts.first_owner()["id"]
    phone = devices.claim(devices.create_pairing_code(person, owner)["code"], name)
    computer = screens.claim(screens.create_code(owner)["code"], name, "app")
    app = agents.create(name, account_id=owner)
    session = client.post("/api/devices/web-session", headers={"Authorization": f"Bearer {phone['device_token']}"}).json()["cookie"]
    return {"phone": phone, "computer": computer, "app": app, "session": session["value"], "source": phone["connection_id"],
            "cookie": screens.token_for_cookie(computer["screen_id"])}


def _lets_in(client, made: dict) -> dict[str, bool]:
    with db.read() as conn:
        session = conn.execute("SELECT 1 FROM user_sessions WHERE token_hash = ?", (security.hash_token(made["session"]),)).fetchone()
    phone = client.post("/api/devices/web-session", headers={"Authorization": f"Bearer {made['phone']['device_token']}"})
    if phone.status_code == 200:        # in place of the one before
        made["session"] = phone.json()["cookie"]["value"]
    return {"phone": phone.status_code == 200, "computer": bool(screens.authenticate(made["computer"]["screen_token"])),
            "window": bool(screens.authenticate(made["cookie"])), "app": bool(agents.authenticate(made["app"]["token"])),
            "session": bool(session)}


ALL = {"phone": True, "computer": True, "window": True, "app": True, "session": True}
NONE = dict.fromkeys(ALL, False)
EVERYTHING = {"who": "2 devices, 1 AI app", "again": False}
AGAIN = {**EVERYTHING, "again": True}


def _remove(made: dict) -> None:
    devices.revoke(made["phone"]["device_id"])
    screens.revoke(made["computer"]["screen_id"])
    agents.revoke(made["app"]["id"])


def _backup(client) -> bytes:
    return client.get(client.post("/api/backups", json={"passphrase": SECRET}).json()["download"]).content


def _apply(client, report: dict) -> dict:
    done = client.post("/api/restore/apply", json={"id": report["id"]})
    assert done.status_code == 200, done.text
    return done.json()


def test_what_was_removed_since_the_backup_stays_removed(client):
    kept, lost = _pair(client, "Kept"), _pair(client, "Lost")
    assert _lets_in(client, kept) == _lets_in(client, lost) == ALL
    raw = _backup(client)
    _remove(lost)
    since = _pair(client, "Since")
    report = _check(client, raw).json()
    assert report["connects"] is None       # nothing comes back, so there's nothing to say
    assert _apply(client, report)["connects"] is None
    assert _lets_in(client, kept) == ALL and _lets_in(client, lost) == NONE
    assert _lets_in(client, since) == NONE      # not in the backup: these pair again, as it says
    assert connections.get(lost["source"])["status"] == "disconnected" and connections.get(kept["source"])["status"] == "active"
    with db.read() as conn:         # the log still has a name for it
        assert conn.execute("SELECT revoked_at FROM agent_tokens WHERE id = ?", (lost["app"]["id"],)).fetchone()[0]


def _connects(client, *made: dict) -> list[bool]:
    """Whether each still does, all of it or none. (Not its Syntropy tab's sign-in: a phone gets a new one whenever it asks.)"""
    found = [{v for k, v in _lets_in(client, m).items() if k != "session"} for m in made]
    assert all(len(f) == 1 for f in found), found
    return [f.pop() for f in found]


def _put_back(client, raw: bytes) -> tuple:
    """What it said would connect, and that it was the same afterwards."""
    report = _check(client, raw).json()
    done = _apply(client, report)
    assert done["connects"] == report["connects"]
    assert client.post("/api/auth/login", json={"account": accounts.first_owner()["id"], "password": PASSPHRASE}).status_code == 200
    return done["connects"], (Path(done["safety_copy"]) / "syntropy.db")


def _check_kept(client, copy: Path) -> dict:
    return client.post("/api/restore/check", files={"file": ("syntropy.db", copy.read_bytes())}).json()


def test_undoing_a_restore_connects_what_nobody_removed(client):
    first, lost = _pair(client, "First"), _pair(client, "Lost")
    older = _backup(client)
    second = _pair(client, "Second")
    _remove(lost)
    said, kept_copy = _put_back(client, older)
    assert said is None and _connects(client, first, second, lost) == [True, False, False]
    _remove(first)          # while the older one was in use
    report = _check_kept(client, kept_copy)
    assert report["connects"] == AGAIN      # the second's, and not the first's
    assert _apply(client, report)["connects"] == AGAIN
    assert _connects(client, first, second, lost) == [False, True, False]


def test_a_newer_backup_after_an_older_one(client):
    first, lost = _pair(client, "First"), _pair(client, "Lost")
    older = _backup(client)
    second = _pair(client, "Second")
    newer = _backup(client)
    _remove(lost)
    assert _put_back(client, older)[0] is None and _connects(client, first, second, lost) == [True, False, False]
    # That database's own log has never heard that it was removed.
    assert _put_back(client, newer)[0] == AGAIN
    assert _connects(client, first, second, lost) == [True, True, False]


def test_twice_in_a_row_with_an_older_one_each_time(client):
    lost, kept = _pair(client, "Lost"), _pair(client, "Kept")
    oldest = _backup(client)
    since = _pair(client, "Since")
    old = _backup(client)
    _remove(lost)
    _remove(since)
    for raw in (old, oldest, old, oldest):
        assert _put_back(client, raw)[0] is None
        assert _connects(client, kept, lost, since) == [True, False, False]


def test_the_final_backup_after_a_trial_with_an_early_one(client, tmp_path, monkeypatch):
    """Moving to a new computer, tried out first."""
    from app.main import create_app
    first, lost = _pair(client, "First"), _pair(client, "Lost")
    settings.server_id()
    early = _backup(client)
    second = _pair(client, "Second")
    _remove(lost)
    final = _backup(client)
    with monkeypatch.context() as m:
        _move_to(m, tmp_path / "new")
        with TestClient(create_app(), base_url=BASE, client=LOCAL_CLIENT) as fresh:
            fresh.headers.update(CSRF)
            report = _check(fresh, early).json()
            # The early one was made before it was removed, and nothing here can know: so it's said.
            assert _apply(fresh, report)["connects"] == {"who": "4 devices, 2 AI apps", "again": False}
            assert _connects(fresh, first, second, lost) == [True, False, True]
            assert fresh.post("/api/auth/login", json={"password": PASSPHRASE}).status_code == 200
            said, trial = _put_back(fresh, final)
            assert said == AGAIN
            assert _connects(fresh, first, second, lost) == [True, True, False]
            # And back to the trial's: the final one records what was removed.
            _apply(fresh, _check_kept(fresh, trial))
            assert _connects(fresh, first, second, lost) == [True, False, False]
        db.reset_migration_cache()
    db.reset_migration_cache()
    security.forget_key()


def test_a_removed_persons_phone_and_computer_stay_gone(client):
    """The log no longer says anything about them by name, and no removal of its own for what went with them."""
    from app.store import profiles
    from tests.test_accounts import _join
    their_id = client.post("/api/profiles", json={"name": "Maria", "relationship": "other"}).json()["id"]
    _join(client, their_id)
    theirs = next(a["id"] for a in accounts.list_accounts() if a["name"] == "Maria")
    phone = devices.claim(devices.create_pairing_code(their_id, theirs)["code"], "Maria's")
    computer = screens.claim(screens.create_code(theirs)["code"], "Maria's", "app")
    raw = _backup(client)
    profiles.delete_profile(their_id)
    for _ in range(2):
        assert _put_back(client, raw)[0] is None
        assert not devices.get_device(phone["device_id"]) and not screens.authenticate(computer["screen_token"])


def test_a_phone_that_went_with_all_of_someones_data_stays_gone(client):
    """However long ago it was paired: the log keeps a year."""
    from app.store import profiles
    lost = _pair(client, "Lost")
    raw = _backup(client)
    with db.db() as conn:
        conn.execute("DELETE FROM audit_log")
    profiles.delete_all_data(client.get("/api/profiles").json()["profiles"][0]["id"])
    assert not _lets_in(client, lost)["session"] and not devices.get_device(lost["phone"]["device_id"])
    _put_back(client, raw)
    found = _lets_in(client, lost)
    assert not found["phone"] and found["computer"]


def test_a_removal_is_remembered_when_the_log_has_been_cleared_of_it(client):
    from app.services import scheduler
    lost, kept = _pair(client, "Lost"), _pair(client, "Kept")
    raw = _backup(client)
    _remove(lost)
    scheduler.prune()
    assert settings.get(restored_access.REMOVED) is None        # the log has it
    with db.db() as conn:
        conn.execute("UPDATE audit_log SET at = at - 366 * 86400")
    scheduler.prune()
    with db.read() as conn:
        assert not conn.execute("SELECT 1 FROM audit_log").fetchone()
    assert set(settings.get(restored_access.REMOVED)) == {lost["phone"]["device_id"], lost["computer"]["screen_id"], lost["app"]["id"]}
    assert _put_back(client, raw)[0] is None and _connects(client, lost, kept) == [False, True]


def test_a_removal_the_log_was_cleared_of_by_an_earlier_version_can_not_be_known_and_is_said(client):
    lost = _pair(client, "Lost")
    raw = _backup(client)
    _remove(lost)
    with db.db() as conn:
        conn.execute("DELETE FROM audit_log")
    assert _put_back(client, raw)[0] == {"who": "2 devices", "again": True}         # an AI app's row stays, revoked
    assert _lets_in(client, lost)["phone"]


def test_codes_used_or_withdrawn_since_do_not_work_again(client):
    person, owner = client.get("/api/profiles").json()["profiles"][0]["id"], accounts.first_owner()["id"]
    used, waiting = (devices.create_pairing_code(person, owner)["code"] for _ in range(2))
    computers = screens.create_code(owner)["code"]
    raw = _backup(client)
    assert devices.claim(used, "Phone") and screens.claim(computers, "Computer", "app")
    _apply(client, _check(client, raw).json())
    assert devices.claim(used, "Someone else's") is None and screens.claim(computers, "Someone else's", "app") is None
    assert devices.claim(waiting, "Phone")


def test_a_backup_from_before_servers_had_an_id_is_known_by_its_people(client):
    lost = _pair(client, "Lost")
    settings.set(settings.SERVER_ID, None)
    raw = _backup(client)
    settings.server_id()
    _remove(lost)
    _apply(client, _check(client, raw).json())
    assert _lets_in(client, lost) == NONE


def test_on_another_computer_everything_connects_and_it_says_how_much(client, tmp_path, monkeypatch, capsys):
    from app.main import create_app
    made = _pair(client, "Mine")
    settings.server_id()
    raw = _backup(client)
    _remove(made)
    with monkeypatch.context() as m:
        _move_to(m, tmp_path / "new")
        with TestClient(create_app(), base_url=BASE, client=LOCAL_CLIENT) as fresh:
            fresh.headers.update(CSRF)
            report = _check(fresh, raw).json()
            assert report["connects"] == EVERYTHING
            assert _apply(fresh, report)["connects"] == EVERYTHING
            assert _lets_in(fresh, made) == ALL
        db.reset_migration_cache()
        # And over a server that's someone else's, with people and an id of its own.
        _move_to(m, tmp_path / "theirs")
        with TestClient(create_app(), base_url=BASE, client=LOCAL_CLIENT) as theirs:
            theirs.headers.update(CSRF)
            assert theirs.post("/api/setup", json={"password": PASSPHRASE, "profile_name": "Jordan", "accept_terms": True}).status_code == 200
            settings.server_id()
            assert _check(theirs, raw).json()["connects"] == EVERYTHING
        db.close_readers()
        file, pw = tmp_path / "b.syntropy", tmp_path / "pw"
        file.write_bytes(raw)
        pw.write_text(SECRET)
        capsys.readouterr()
        cli.main(["restore", str(file), "--passphrase-file", str(pw), "--yes"])
        said = capsys.readouterr().out
        assert "Will be able to connect: 2 devices, 1 AI app." in said and "Able to connect: 2 devices, 1 AI app." in said
        with db.db() as conn:       # as in a database that never held them
            for table in ("devices", "screens", "agent_tokens", "audit_log"):
                conn.execute(f"DELETE FROM {table}")
        db.close_readers()
        cli.main(["restore", str(file), "--passphrase-file", str(pw), "--yes"])
        said = capsys.readouterr().out
        assert "Will be able to connect again: 2 devices, 1 AI app." in said and "Able to connect again: 2 devices, 1 AI app." in said
        db.reset_migration_cache()
    db.reset_migration_cache()
    security.forget_key()


def test_over_a_database_that_can_not_be_read_the_backup_decides(client, tmp_path):
    made = _pair(client, "Mine")
    out = Path(backups.create(tmp_path / "out", passphrase=SECRET)["path"])
    db.close_readers()
    path = config.db_path()
    for extra in ("-wal", "-shm"):
        Path(f"{path}{extra}").unlink(missing_ok=True)
    path.write_bytes(b"not a database at all" * 500)
    item = backups.check(out, SECRET)
    assert item.report["connects"] == EVERYTHING
    assert backups.apply(item)["connects"] == EVERYTHING
    assert screens.authenticate(made["computer"]["screen_token"]) and agents.authenticate(made["app"]["token"])


def test_it_is_settled_before_the_swap(client, tmp_path, monkeypatch):
    """A power cut right after the swap mustn't leave the next start with everything let in again."""
    lost = _pair(client, "Lost")
    out = Path(backups.create(tmp_path / "out", passphrase=SECRET)["path"])
    _remove(lost)
    item = backups.check(out, SECRET)
    seen = {}

    def look(staged):
        conn = db.open_copy(staged.folder / "syntropy.db")
        seen["live"] = restored_access.read(conn).live
        conn.close()
        raise backups.BackupProblem("far enough")
    monkeypatch.setattr(backups, "_swap", look)
    db.close_readers()
    with pytest.raises(backups.BackupProblem, match="far enough"):
        backups.apply(item)
    assert not any(seen["live"].values())


def test_an_old_database_without_these_tables_is_left_as_it_is(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE profiles (id TEXT); INSERT INTO profiles VALUES ('prf_1');
        CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT, updated_at REAL);
        CREATE TABLE connections (id TEXT, status TEXT); CREATE TABLE devices (id TEXT, connection_id TEXT, token_hash TEXT);
        CREATE TABLE user_sessions (token_hash TEXT, expires_at REAL); INSERT INTO user_sessions VALUES ('s', 9e9);
        CREATE TABLE agent_tokens (id TEXT, token_hash TEXT, revoked_at REAL);
        INSERT INTO agent_tokens VALUES ('a', 'one', NULL), ('b', 'two', NULL), ('c', 'three', 5);""")
    conn.close()
    now = restored_access.Access("0" * 32, {"prf_1"}, {"agent_tokens": {"b": None}, "devices": {}}, removed={"a"})
    assert restored_access.settle(path, now) is None
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM user_sessions").fetchone()[0] == 0        # browsers, all of them back then
    left = dict(conn.execute("SELECT token_hash, revoked_at IS NULL FROM agent_tokens").fetchall())
    conn.close()
    assert left == {"one": 0, "two": 1, "three": 0}
    assert restored_access.settle(path, None) == {"who": "1 AI app", "again": False}


def test_what_has_run_out_is_not_counted():
    far = time.time() + 100
    conn = sqlite3.connect(":memory:")
    conn.executescript(f"""CREATE TABLE agent_tokens (id TEXT, revoked_at REAL, expires_at REAL);
        INSERT INTO agent_tokens VALUES ('a', NULL, NULL), ('b', NULL, {far}), ('c', NULL, 5), ('d', 5, NULL);""")
    assert restored_access.read(conn).live["agent_tokens"].keys() == {"a", "b"}
    conn.close()


def test_someone_who_turned_off_ai_seeing_their_scans_keeps_it_off(client):
    """A restore brings back what was agreed to when the backup was made. It doesn't agree again for anyone."""
    seen = lambda: client.get("/api/scans/ai").json()["on"]  # noqa: E731
    client.put("/api/scans/ai", json={"on": True})
    raw = _backup(client)
    client.put("/api/scans/ai", json={"on": False})
    _put_back(client, raw)
    assert seen() is False

    client.put("/api/scans/ai", json={"on": True})      # left on since: nothing to keep off
    raw = _backup(client)
    _put_back(client, raw)
    assert seen() is True
