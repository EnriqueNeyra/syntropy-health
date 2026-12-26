"""Scheduled backups: to a chosen folder, keeping the last few, restorable with the passphrase, and loud when they stop."""

from __future__ import annotations

import asyncio
import os
import shutil
import time

import pytest

from app.core import config, db, security, settings
from app.services import backup_file, backup_schedule, backups, scheduler

SECRET = "a passphrase for this backup"


@pytest.fixture(autouse=True)
def quick_passphrases(monkeypatch):
    monkeypatch.setitem(backup_file._SCRYPT, "n", 2**10)


def _turn_on(client, folder, **kw):
    return client.put("/api/backups/schedule", json={"folder": str(folder), "every_hours": 24, "keep": 3, "passphrase": SECRET, **kw})


def _shift(seconds: float) -> None:
    """As if everything saved happened this long ago."""
    state = settings.get(backup_schedule.STATE_KEY) or {}
    settings.set(backup_schedule.STATE_KEY, {k: (v - seconds if k.endswith("_at") and v else v) for k, v in state.items()})
    plan = settings.get(backup_schedule.SCHEDULE_KEY)
    settings.set(backup_schedule.SCHEDULE_KEY, {**plan, "enabled_at": plan["enabled_at"] - seconds})


def test_a_scheduled_backup_restores_with_the_passphrase_alone(client, tmp_path):
    assert _turn_on(client, tmp_path / "drive").status_code == 200
    assert client.post("/api/backups/schedule/run").status_code == 200
    made = list((tmp_path / "drive").glob("*.syntropy"))
    assert len(made) == 1
    item = backups.check(made[0], SECRET)
    assert item.report["key"]["ok"] and item.report["people"] == ["Alex"]
    backups.discard(item.id)
    with pytest.raises(backup_file.WrongPassphrase):
        backups.check(made[0], "the wrong passphrase")
    status = client.get("/api/backups").json()["schedule"]
    assert status["state"]["last_success_at"] and status["state"]["last_file"] == made[0].name
    assert client.get("/api/backups").json()["last"]["made_by"] == "schedule"


def test_the_passphrase_is_not_stored(client, tmp_path):
    _turn_on(client, tmp_path / "drive")
    with db.read() as conn:
        everything = " ".join(str(tuple(r)) for r in conn.execute("SELECT * FROM app_settings"))
    assert SECRET not in everything
    stored = settings.get(backup_schedule.SCHEDULE_KEY)
    assert "key_enc" in stored and "salt" in stored["kdf"]
    # The key is unreadable as stored, and doesn't go out to the page.
    answer = client.get("/api/backups").text
    assert "key_enc" not in answer and "salt" not in answer


def test_only_the_last_few_are_kept_and_nothing_else_is_touched(client, tmp_path, monkeypatch):
    folder = tmp_path / "drive"
    _turn_on(client, folder, keep=2)
    (folder / "my-holiday-photos.zip").write_bytes(b"not ours")
    (folder / "syntropy-backup-19990101-000000.zip").write_bytes(b"a plain one someone keeps on purpose")
    clock = iter(range(5))
    real = backups.time.strftime
    monkeypatch.setattr(backups.time, "strftime", lambda f, *a: f"2026010{next(clock)}-000000" if f == "%Y%m%d-%H%M%S" else real(f, *a))
    for _ in range(4):
        backup_schedule.run_now()
    names = sorted(f.name for f in folder.iterdir())
    assert names == ["my-holiday-photos.zip", "syntropy-backup-19990101-000000.zip",
                     "syntropy-backup-20260102-000000.syntropy", "syntropy-backup-20260103-000000.syntropy"]


def _named(monkeypatch, *stamps: str) -> None:
    """The next backups' names, in turn."""
    clock = iter(stamps)
    real = backups.time.strftime
    monkeypatch.setattr(backups.time, "strftime", lambda f, *a: next(clock) if f == "%Y%m%d-%H%M%S" else real(f, *a))


def test_backups_made_by_hand_in_the_same_folder_are_never_pruned(client, tmp_path, monkeypatch):
    """They're named as scheduled ones are, and were deleted as the oldest of them, even with the same passphrase."""
    folder = tmp_path / "drive"
    _turn_on(client, folder, keep=2)
    _named(monkeypatch, "20250101-000000", "20250102-000000", *(f"2026010{n}-000000" for n in range(5)))
    by_hand = [backups.create(folder, passphrase=SECRET, made_by="command")["filename"],
               backups.create(folder, passphrase="another passphrase entirely")["filename"]]
    for _ in range(4):
        backup_schedule.run_now()
    names = sorted(f.name for f in folder.iterdir())
    assert names == [*by_hand, "syntropy-backup-20260102-000000.syntropy", "syntropy-backup-20260103-000000.syntropy"]
    assert [f["name"] for f in client.get("/api/backups").json()["schedule"]["files"]] == names[:1:-1]


def test_a_new_passphrase_still_keeps_only_the_last_few(client, tmp_path, monkeypatch):
    folder = tmp_path / "drive"
    _turn_on(client, folder, keep=2)
    _named(monkeypatch, *(f"2026010{n}-000000" for n in range(5)))
    backup_schedule.run_now()
    backup_schedule.run_now()
    _turn_on(client, folder, keep=2, passphrase="a new passphrase for these")
    backup_schedule.run_now()
    assert sorted(f.name for f in folder.iterdir()) == ["syntropy-backup-20260101-000000.syntropy", "syntropy-backup-20260102-000000.syntropy"]


def test_a_schedule_from_an_earlier_version_knows_its_own_backups(client, tmp_path, monkeypatch):
    folder = tmp_path / "drive"
    _turn_on(client, folder, keep=1)
    plan = settings.get(backup_schedule.SCHEDULE_KEY)
    settings.set(backup_schedule.SCHEDULE_KEY, {k: v for k, v in plan.items() if k not in ("check", "earlier_checks")})
    _named(monkeypatch, *(f"2026010{n}-000000" for n in range(5)))
    backup_schedule.run_now()
    backup_schedule.run_now()
    assert [f.name for f in folder.iterdir()] == ["syntropy-backup-20260101-000000.syntropy"]


def test_an_unfinished_file_from_a_power_cut_does_not_stay_for_ever(tmp_path):
    folder = tmp_path / "drive"
    folder.mkdir()
    stale = folder / "syntropy-backup-20200101-000000.syntropy.partial"
    current = folder / "syntropy-backup-20990101-000000.syntropy.partial"
    stale.write_bytes(b"x")
    current.write_bytes(b"x")
    os.utime(stale, (1, 1))
    backup_schedule._prune(folder, 3, {})
    assert not stale.exists() and current.exists()


def test_when_it_is_due(client, tmp_path):
    _turn_on(client, tmp_path / "drive")
    backup_schedule.run_if_due()
    assert len(list((tmp_path / "drive").glob("*.syntropy"))) == 1
    backup_schedule.run_if_due()       # not yet
    assert len(list((tmp_path / "drive").glob("*.syntropy"))) == 1
    _shift(25 * 3600)
    time.sleep(1.1)                    # names are by the second
    backup_schedule.run_if_due()
    assert len(list((tmp_path / "drive").glob("*.syntropy"))) == 2


def test_the_schedule_runs_from_the_scheduler_without_holding_it_up(client, tmp_path, monkeypatch):
    _turn_on(client, tmp_path / "drive")
    monkeypatch.setattr(scheduler, "_due", list)
    asyncio.run(scheduler.run_once())
    for _ in range(100):
        if list((tmp_path / "drive").glob("*.syntropy")) and not backup_schedule._running.locked():
            break
        time.sleep(0.05)
    assert list((tmp_path / "drive").glob("*.syntropy"))


def test_a_missing_drive_is_reported_and_does_not_write_to_what_is_underneath(client, tmp_path):
    folder = tmp_path / "drive"
    _turn_on(client, folder)
    folder.rmdir()
    client.post("/api/backups/schedule/run")
    assert not folder.exists()
    status = client.get("/api/status").json()
    problem = next(p for p in status["problems"] if p["id"] == "backups-failing")
    assert "plug it in" in problem["text"] and "No backup has been made yet" in problem["text"]
    # And a failure is tried again in an hour, not every tick.
    state = settings.get(backup_schedule.STATE_KEY)
    assert not backup_schedule._due(settings.get(backup_schedule.SCHEDULE_KEY), state, time.time() + 60)
    assert backup_schedule._due(settings.get(backup_schedule.SCHEDULE_KEY), state, time.time() + 3700)
    # Back again, the alert goes.
    folder.mkdir()
    client.post("/api/backups/schedule/run")
    assert not [p for p in client.get("/api/status").json()["problems"] if p["id"].startswith("backups")]


def test_backups_that_quietly_stop_are_reported(client, tmp_path):
    _turn_on(client, tmp_path / "drive")
    client.post("/api/backups/schedule/run")
    assert not backup_schedule.problems()
    _shift(3 * 86400)
    problem = backup_schedule.problems()[0]
    assert problem["id"] == "backups-stopped" and "3 days ago" in problem["text"] and "SYNTROPY_SCHEDULER" in problem["text"]


def test_a_new_encryption_key_asks_for_the_passphrase_again(plain_database, client, tmp_path):
    _turn_on(client, tmp_path / "drive")
    security.start_new_key()
    client.post("/api/backups/schedule/run")
    problem = next(p for p in backup_schedule.problems() if p["id"] == "backups-failing")
    assert "passphrase again" in problem["text"]
    assert _turn_on(client, tmp_path / "drive").status_code == 200
    client.post("/api/backups/schedule/run")
    assert not backup_schedule.problems()


def test_settings_checks_what_it_is_given(client, tmp_path):
    good = {"folder": str(tmp_path / "d"), "every_hours": 24, "keep": 3, "passphrase": SECRET}
    for change, words in (({"folder": "relative/path"}, "full path"), ({"folder": ""}, "full path"), ({"every_hours": 5}, "daily"),
                          ({"keep": 0}, "Keep"), ({"passphrase": "short"}, "passphrase"), ({"passphrase": None}, "passphrase")):
        r = client.put("/api/backups/schedule", json={**good, **change})
        assert r.status_code == 400 and words in r.json()["detail"], change
    blocked = tmp_path / "a-file"
    blocked.write_text("x")
    r = client.put("/api/backups/schedule", json={**good, "folder": str(blocked / "inside")})
    assert r.status_code == 400 and "can't write" in r.json()["detail"]
    assert not client.get("/api/backups").json()["schedule"]["enabled"]


def test_changing_the_plan_keeps_the_passphrase_and_stopping_keeps_the_files(client, tmp_path):
    _turn_on(client, tmp_path / "drive")
    assert client.put("/api/backups/schedule", json={"folder": str(tmp_path / "drive"), "every_hours": 168, "keep": 9}).status_code == 200
    client.post("/api/backups/schedule/run")
    made = list((tmp_path / "drive").glob("*.syntropy"))
    backups.discard(backups.check(made[0], SECRET).id)
    status = client.get("/api/backups").json()["schedule"]
    assert status["every_hours"] == 168 and status["keep"] == 9 and status["files"][0]["name"] == made[0].name
    assert client.delete("/api/backups/schedule").json()["schedule"]["enabled"] is False
    assert list((tmp_path / "drive").glob("*.syntropy")) == made
    assert not backup_schedule.problems()


def test_it_says_when_the_folder_is_on_the_same_disk(client, tmp_path):
    _turn_on(client, config.data_dir() / "backups")
    assert client.get("/api/backups").json()["schedule"]["same_disk"] is True


def test_settings_suggests_a_folder_that_fits_this_install(client, monkeypatch):
    with monkeypatch.context() as m:
        m.setenv("SYNTROPY_INSTALL", "docker")
        info = client.get("/api/backups").json()
        assert info["folder_example"] == "/data/backups" and info["in_container"] is True
    assert client.get("/api/backups").json()["in_container"] is False


def test_only_the_owner_sets_the_schedule(client, tmp_path):
    from tests.test_accounts import _join
    pid = client.post("/api/profiles", json={"name": "Maria", "relationship": "other"}).json()["id"]
    member, _ = _join(client, pid)
    assert _turn_on(member, tmp_path / "x").status_code == 403
    assert member.post("/api/backups/schedule/run").status_code == 403
    assert member.get("/api/status").json().get("problems") is None


def test_damage_found_by_a_scheduled_backup_is_noted(client, tmp_path, monkeypatch):
    _turn_on(client, tmp_path / "drive")

    def damaged(*a, **k):
        raise db.StartupProblem("damaged", "The backup was stopped because the file has damage") from __import__("sqlite3").DatabaseError("found")
    monkeypatch.setattr(backups, "create", damaged)
    backup_schedule.run_now()
    assert backup_schedule.problems()[0]["id"] == "backups-failing"
    from app.core import maintenance
    assert maintenance.integrity()["ok"] is False
    maintenance.forget_damage()


def test_with_no_plan_the_tick_starts_nothing(client, monkeypatch):
    started = []
    # threading is the one module everything shares: put Thread back before the server shuts down, which may need a
    # thread of its own (on a slow Windows runner it did, and got None).
    with monkeypatch.context() as m:
        m.setattr(backup_schedule.threading, "Thread", lambda *a, **k: started.append(k))
        backup_schedule.start_if_due()
    assert started == []


def _owner_is_reminded(client) -> bool:
    return client.get("/api/status").json().get("never_backed_up", False)


def _a_day_passes() -> None:
    with db.db() as conn:
        for table in ("connections", "health_events"):
            conn.execute(f"UPDATE {table} SET created_at = created_at - ?", (backup_schedule.REMIND_AFTER + 60,))


def test_records_never_backed_up_are_mentioned_until_there_is_a_backup(client, tmp_path):
    assert not _owner_is_reminded(client)                    # nothing here to lose
    assert client.post("/api/labs", json={"collected": "2026-01-15", "results": [{"test": "Glucose", "value": 92, "unit": "mg/dL"}]}).status_code == 200
    assert not _owner_is_reminded(client)                    # not in the first minutes
    _a_day_passes()
    assert _owner_is_reminded(client)
    # It isn't a fault: what's wrong with the server is a different list.
    assert not [p for p in client.get("/api/status").json()["problems"] if "backup" in p["id"]]
    backups.create(tmp_path, passphrase=SECRET)
    assert not _owner_is_reminded(client)


def test_a_schedule_is_enough_not_to_mention_it(client, tmp_path):
    client.post("/api/journal", json={"event_type": "headache", "name": "Headache", "category": "symptoms", "start": "2026-01-15T10:00:00Z"}).raise_for_status()
    _a_day_passes()
    assert _owner_is_reminded(client)
    assert _turn_on(client, tmp_path / "drive").status_code == 200
    assert not _owner_is_reminded(client)


def test_only_the_owner_is_told_there_is_no_backup(raw_client, monkeypatch):
    from tests.test_exposure import _join, _person, _signed_in_owner
    client = _signed_in_owner(raw_client)
    maria, _ = _join(client, _person(client, "Maria"))
    monkeypatch.setattr(backup_schedule, "never_made", lambda: True)
    assert _owner_is_reminded(client)
    assert "never_backed_up" not in maria.get("/api/status").json()


def test_demo_data_alone_needs_no_backup(client):
    assert client.post("/api/connections/wearable", json={"provider": "oura", "mode": "simulated"}).status_code == 200
    _a_day_passes()
    assert not _owner_is_reminded(client)


def test_a_backup_made_without_a_damaged_scan_counts_and_says_so(client, tmp_path):
    from tests import dicom_phantom as phantom
    from tests.test_scans import _bring_in, _damage
    _bring_in(client, phantom.disc(phantom.ct_series(phantom.study("CT HEAD", "20240311", "ACC-1"), 2, "AXIAL"), junk=False))
    _turn_on(client, tmp_path / "drive")
    assert client.post("/api/backups/schedule/run").json()["schedule"]["state"]["left_out"] is None
    _damage(client.get("/api/scans").json()["studies"][0]["id"])
    state = client.post("/api/backups/schedule/run").json()["schedule"]["state"]
    assert state["last_success_at"] and not state["last_error"] and "Head CT, Mar 11, 2024" in state["left_out"]
    [alert] = backup_schedule.problems()
    assert alert["title"] == "The last backup is missing part of a scan" and alert["text"] == state["left_out"]


def test_the_dialog_can_say_how_much_room_backups_take(client, tmp_path):
    from tests import dicom_phantom as phantom
    from tests.test_scans import _bring_in
    _bring_in(client, phantom.disc(phantom.ct_series(phantom.study("CT HEAD", "20240311", "ACC-1"), 2, "AXIAL"), junk=False))
    about = client.get("/api/backups").json()["about_bytes"]
    _turn_on(client, tmp_path / "drive")
    real = client.post("/api/backups/schedule/run").json()["schedule"]["state"]["last_size_bytes"]
    assert 0.8 * real < about < 1.25 * real


def _full(monkeypatch, folder, room):
    """The drive `folder` is on has room for `room` backups in all."""
    real = shutil.disk_usage

    def usage(path):
        if str(path) != str(folder):
            return real(path)
        used = sum(1 for f in folder.glob("*.syntropy"))
        return real(path)._replace(free=(room - used) * (backups._MARGIN + backups.about_size() * 2))
    monkeypatch.setattr(backups.shutil, "disk_usage", usage)


def test_with_no_room_left_it_says_to_keep_fewer_and_keeping_fewer_makes_room(client, tmp_path, monkeypatch):
    folder = tmp_path / "drive"
    _turn_on(client, folder, keep=4)
    _named(monkeypatch, *(f"202601{n}-000000" for n in range(10, 20)))
    _full(monkeypatch, folder, 4)
    for _ in range(4):
        assert not backup_schedule.run_now()["state"]["last_error"]
    failed = backup_schedule.run_now()["state"]["last_error"]
    assert "There isn't enough room" in failed and failed.endswith("is free. Keep fewer, or choose another drive.")
    assert len(list(folder.glob("*.syntropy"))) == 4         # none goes that was to be kept
    _turn_on(client, folder, keep=2)
    assert not backup_schedule.run_now()["state"]["last_error"]
    assert len(list(folder.glob("*.syntropy"))) == 2
