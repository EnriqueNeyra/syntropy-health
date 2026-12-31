"""What reading the server's code through on 2026-12-30 found: each of these failed before its fix."""

from __future__ import annotations

import asyncio
import io
import os
import threading
import time
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import uvicorn

from app.api import waiting
from app.connectors import fhir_normalize as fn
from app.core import config, db, maintenance, private_files, settings
from app.services import backups, exports, imports, insights, lab_report, network
from app.services import door as door_module
from app.store import accounts, activity, biometrics, connections, imaging, imaging_objects, profiles, record_overrides, records, sample_counts
from tests.test_scans import _bring_in


@pytest.fixture()
def pid(client) -> str:
    return profiles.default_profile()["id"]


def _source(pid: str, name: str = "North Clinic") -> str:
    return connections.create(profile_id=pid, kind="ehr", provider="file", display_name=name, mode="file", status="active")["id"]


def _reading(sample_id: str, start: str, value: float = 100.0, metric: str = "step_count", source: str = "Watch", unit: str = "count") -> dict:
    return {"id": sample_id, "metric_type": metric, "value": value, "unit": unit, "start_date": start, "end_date": start, "source_name": source}


# ------------------------------------------------------------------ what a page leaves out

def test_a_timeline_full_of_renewals_still_reaches_what_s_older(client, pid):
    source = _source(pid)

    def med(rid: str, title: str, when: str) -> dict:
        return {**fn._base({"resourceType": "MedicationRequest", "id": rid}, "medications", title, effective_at=when, status="active"),
                "details": {}, "dedup_key": f"med|{title}"}
    renewed = [med(f"r{drug}-{month}", f"Renewed {drug}", f"{2016 + month // 12}-{month % 12 + 1:02d}-0{drug + 1}") for drug in range(5) for month in range(96)]
    older = [med(f"o{drug}", f"Older {drug}", f"2010-0{drug + 1}-01") for drug in range(9)]
    records.upsert_records(pid, source, "North Clinic", renewed + older)
    titles, before = [], None
    for _ in range(20):
        page = client.get("/api/timeline", params={"type": "medications", "limit": 10, "before": before}).json()
        titles += [i["title"] for i in page["items"]]
        before = page["next_before"]
        if not before:
            break
    assert {t for t in titles if t.startswith("Older")} == {f"Older {n}" for n in range(9)}


def test_the_year_offered_is_the_year_it_s_listed_under(client, pid):
    client.put("/api/settings/general", json={"timezone": "America/Los_Angeles"})
    records.upsert_records(pid, _source(pid), "North Clinic", [
        {**fn._base({"resourceType": "Encounter", "id": "v"}, "encounters", "Office visit", effective_at="2013-01-01T04:00:00Z", status="finished"), "details": {}}])
    client.post("/api/journal", json={"event_type": "custom", "category": "other", "name": "Fireworks", "start": "2013-01-01T05:00:00Z"}).raise_for_status()
    years = {o["value"]: o["count"] for o in client.get("/api/record-filters", params={"view": "timeline"}).json()["year"]}
    listed = client.get("/api/timeline", params={"since": "2012-01-01", "until": "2012-12-31"}).json()["items"]
    assert years == {"2012": 2} and len(listed) == 2


def _all_of(client, **chosen) -> list[dict]:
    items, before = [], None
    for _ in range(200):
        page = client.get("/api/timeline", params={"before": before, **chosen}).json()
        items += page["items"]
        before = page["next_before"]
        if not before:
            return items
    raise AssertionError("the Timeline never ends")


def test_a_timeline_of_one_kind_goes_on_to_its_end(client, pid):
    """The second page came one short, for what the first ended with, and that was taken for the end: 299 of 945 workouts."""
    first = datetime(2024, 1, 1, 10, tzinfo=timezone.utc)

    def run(n: int, start: datetime, source: str) -> dict:
        return {"id": f"{source}-{n}", "activity_type": "running", "start": f"{start:%Y-%m-%dT%H:%M:%SZ}", "end": f"{start + timedelta(minutes=40):%Y-%m-%dT%H:%M:%SZ}",
                "duration_s": 2400, "source_name": source, "avg_hr": 140 if source == "Watch" else None}
    # Each recorded by two devices, the second a few minutes before the first: one workout, also where a page ends between them.
    activity.insert_workouts(pid, None, [run(n, first + timedelta(days=n), "Watch") for n in range(25)]
                             + [run(n, first + timedelta(days=n, minutes=-5), "WHOOP") for n in range(25)])
    for n in range(25):
        client.post("/api/journal", json={"event_type": "custom", "category": "other", "name": "Note", "start": f"{first + timedelta(days=n // 3):%Y-%m-%dT%H:%M:%SZ}"}).raise_for_status()
    # Not shown, and not to be counted as if they were.
    activity.insert_events(pid, None, [{"id": f"wash-{n}", "event_type": "handwashing_event", "category": "other", "name": "Handwashing",
                                        "start": f"{first + timedelta(days=n % 25, hours=5, seconds=n):%Y-%m-%dT%H:%M:%SZ}", "source_name": "Watch"} for n in range(300)])
    offered = {o["value"]: o["count"] for o in client.get("/api/record-filters", params={"view": "timeline"}).json()["type"]}
    assert (offered["workouts"], offered["journal"]) == (25, 25)
    for kind in ("workouts", "journal"):
        for limit in (4, 7):
            items = _all_of(client, type=kind, limit=limit)
            assert len(items) == len({i["id"] for i in items}) == 25, (kind, limit)


def test_the_timeline_offers_workouts_and_every_year_a_prescription_was_renewed_in(client, pid):
    activity.insert_workouts(pid, None, [{"id": f"run-{y}", "activity_type": "running", "start": f"{y}-06-01T10:00:00Z", "end": f"{y}-06-01T10:40:00Z",
                                          "duration_s": 2400, "source_name": "Watch"} for y in (2024, 2025)])
    records.upsert_records(pid, _source(pid), "North Clinic", [
        {**fn._base({"resourceType": "MedicationRequest", "id": f"m{y}"}, "medications", "Renewed", effective_at=f"{y}-03-02", status="active"),
         "details": {}, "dedup_key": "med|Renewed"} for y in (2021, 2022, 2023)])
    offered = client.get("/api/record-filters", params={"view": "timeline"}).json()
    assert {"value": "workouts", "label": "Workouts", "count": 2} in offered["type"]
    assert {o["value"]: o["count"] for o in offered["year"]} == {"2023": 1, "2022": 1, "2021": 1}
    offered = client.get("/api/record-filters", params={"view": "timeline", "type": "workouts"}).json()
    assert {o["value"]: o["count"] for o in offered["year"]} == {"2025": 1, "2024": 1}
    for year in (2021, 2022, 2023):
        assert len(client.get("/api/timeline", params={"since": f"{year}-01-01", "until": f"{year}-12-31"}).json()["items"]) == 1


def test_one_visit_written_in_two_time_zones_is_one(client, pid):
    def visit(rid: str, start: str) -> dict:
        return fn.normalize_encounter({"resourceType": "Encounter", "id": rid, "status": "finished", "class": {"code": "AMB"},
                                       "type": [{"text": "Office visit"}], "period": {"start": start}})
    records.upsert_records(pid, _source(pid), "North Clinic", [visit("a", "2024-05-01T09:00:00-07:00")])
    records.upsert_records(pid, _source(pid, "South Hospital"), "South Hospital", [visit("b", "2024-05-01T16:00:00Z")])
    assert len(client.get("/api/records", params={"type": "encounters"}).json()["items"]) == 1


def test_a_visit_marked_as_wrong_comes_back_marked_from_an_archive_made_before_its_key_changed(client, pid):
    visit = fn.normalize_encounter({"resourceType": "Encounter", "id": "a", "status": "finished", "class": {"code": "AMB"},
                                    "type": [{"text": "Office visit"}], "period": {"start": "2024-05-01T09:00:00-07:00"}})
    records.upsert_records(pid, _source(pid), "North Clinic", [visit])
    now = visit["dedup_key"]
    then = now.replace("2024-05-01T16:00", "2024-05-01T09:00")
    assert then != now
    assert record_overrides.bring_in(pid, [{"dedup_key": then, "state": record_overrides.WRONG, "note": "Not me", "set_at": 1.0}]) == 1
    assert record_overrides.bring_in(pid, [{"dedup_key": now, "state": record_overrides.WRONG, "set_at": 2.0}]) == 0
    assert record_overrides.for_profile(pid)[now]["note"] == "Not me"


@pytest.mark.parametrize("then", ["m[iu]/ml", "mu/ml"])
def test_a_result_marked_as_wrong_comes_back_marked_from_an_archive_with_its_unit_s_old_key(client, pid, then):
    result = fn.normalize_observation({"resourceType": "Observation", "id": "a", "status": "final", "effectiveDateTime": "2024-05-01T09:00:00Z",
                                       "code": {"coding": [{"system": "http://loinc.org", "code": "15067-2"}], "text": "FSH"},
                                       "valueQuantity": {"value": 6.1, "unit": "m[IU]/mL"}})
    records.upsert_records(pid, _source(pid), "North Clinic", [result])
    now = result["dedup_key"]
    assert now.endswith("|6.1 u/l")
    old = now.replace("u/l", then)
    assert record_overrides.bring_in(pid, [{"dedup_key": old, "state": record_overrides.WRONG, "note": "Not me", "set_at": 1.0}]) == 1
    assert record_overrides.for_profile(pid)[now]["note"] == "Not me"
    # One that isn't here keeps the key it came with.
    elsewhere = now.replace("6.1", "7.2").replace("u/l", then)
    record_overrides.bring_in(pid, [{"dedup_key": elsewhere, "state": record_overrides.WRONG, "set_at": 1.0}])
    assert elsewhere in record_overrides.for_profile(pid)


# ------------------------------------------------------------------ the person's own day

def test_today_is_the_person_s_day_and_not_the_computer_s(client, pid, monkeypatch):
    """A server in Docker keeps UTC: every evening in America was already tomorrow there."""
    client.put("/api/settings/general", json={"timezone": "Pacific/Honolulu"})

    class Evening(datetime):
        @classmethod
        def now(cls, tz=None):
            moment = datetime(2026, 12, 30, 8, 35, tzinfo=timezone.utc)         # 22:35 on the 29th in Honolulu
            return moment.astimezone(tz) if tz else moment.replace(tzinfo=None)
    monkeypatch.setattr(profiles, "datetime", Evening)
    assert profiles.today(pid).isoformat() == "2026-12-29"
    client.patch(f"/api/profiles/{pid}", json={"timezone": "Asia/Tokyo"})
    assert profiles.today(pid).isoformat() == "2026-12-30"


def test_a_workout_done_while_away_is_on_the_same_day_everywhere(client, pid):
    client.put("/api/settings/general", json={"timezone": "America/Los_Angeles"})
    day = datetime.now(timezone.utc).date() - timedelta(days=3)
    start = f"{day - timedelta(days=1)}T22:00:00Z"          # 07:00 in Tokyo on ``day``, 14:00 the day before at home
    activity.insert_workouts(pid, None, [{"id": "run", "activity_type": "running", "start": start, "end": f"{day - timedelta(days=1)}T22:40:00Z",
                                          "duration_s": 2400, "source_name": "Watch", "tz_offset_min": 540}])
    minutes = insights.workout_daily(pid, day - timedelta(days=2), day + timedelta(days=1))["minutes"]
    assert minutes[day.isoformat()] == 40 and minutes[(day - timedelta(days=1)).isoformat()] == 0


# ------------------------------------------------------------------ nobody waits for years of readings

def test_a_new_time_zone_answers_before_every_year_is_worked_out_and_the_newest_come_first(client, pid, monkeypatch):
    client.put("/api/settings/general", json={"timezone": "America/New_York"})
    biometrics.insert_samples(pid, None, [_reading(f"z{m}", f"2025-{m:02d}-11T02:00:00Z") for m in range(1, 7)])       # the 10th in New York
    done, go = [], threading.Event()
    real = biometrics._rollup

    def slow(conn, profile, days, *rest):
        done.append(days[0][:7])
        if len(done) == 2:
            go.wait(20)
        return real(conn, profile, days, *rest)
    monkeypatch.setattr(biometrics, "_rollup", slow)
    monkeypatch.setattr(biometrics, "REBUILD_WAIT_S", 0.3)
    began = time.monotonic()
    try:
        assert client.put("/api/settings/general", json={"timezone": "Asia/Tokyo"}).status_code == 200
        assert time.monotonic() - began < 10 and not go.is_set()
    finally:
        go.set()
    for _ in range(200):
        with db.read() as conn:
            if not conn.execute("SELECT COUNT(*) FROM daily_rebuilds").fetchone()[0]:
                break
        time.sleep(0.05)
    assert done == sorted(done, reverse=True) and done[0] == "2025-06"
    with db.read() as conn:
        assert {r[0] for r in conn.execute("SELECT day FROM biometric_daily WHERE metric_type = 'step_count'")} == {f"2025-{m:02d}-11" for m in range(1, 7)}


def test_a_second_change_of_zone_reaches_the_days_the_first_had_just_done(client, pid):
    client.put("/api/settings/general", json={"timezone": "America/New_York"})
    biometrics.insert_samples(pid, None, [_reading("z", "2025-06-11T02:00:00Z")])
    with biometrics.days_worked_out_again(lambda: True, biometrics.queue_all_rebuilds):
        biometrics.run_queued_rebuilds()          # the change before this one, still at it, takes what's queued for this one
        settings.set("display.timezone", "Asia/Tokyo")
    biometrics.run_queued_rebuilds()
    with db.read() as conn:
        assert [r[0] for r in conn.execute("SELECT day FROM biometric_daily WHERE metric_type = 'step_count'")] == ["2025-06-11"]


def test_a_change_of_zone_and_straight_back_counts_as_two(client, pid, monkeypatch):
    """Whether it was a change was decided before the one before it was saved, so the way back worked nothing out again."""
    client.put("/api/settings/general", json={"timezone": "America/New_York"})
    biometrics.insert_samples(pid, None, [_reading("z", "2025-06-11T02:00:00Z")])
    real, saving, go = settings.set, threading.Event(), threading.Event()

    def slowly(key, value):
        if value == "Asia/Tokyo":
            saving.set()
            go.wait(20)
        real(key, value)
    monkeypatch.setattr(settings, "set", slowly)
    there = threading.Thread(target=lambda: client.put("/api/settings/general", json={"timezone": "Asia/Tokyo"}))
    back = threading.Thread(target=lambda: client.put("/api/settings/general", json={"timezone": "America/New_York"}))
    there.start()
    assert saving.wait(20)
    back.start()
    time.sleep(0.2)
    go.set()
    there.join(20)
    back.join(20)
    biometrics._rebuilding.join(20)
    with db.read() as conn:
        assert settings.timezone_name() == "America/New_York"
        assert [r[0] for r in conn.execute("SELECT day FROM biometric_daily WHERE metric_type = 'step_count'")] == ["2025-06-10"]


def test_days_that_stopped_being_worked_out_go_on_without_a_restart(client, pid, monkeypatch):
    client.put("/api/settings/general", json={"timezone": "America/New_York"})
    biometrics.insert_samples(pid, None, [_reading("z", "2025-06-11T02:00:00Z")])
    with monkeypatch.context() as broken:
        broken.setattr(biometrics, "_rollup", lambda *a, **k: (_ for _ in ()).throw(OSError("the disk went away")))
        assert client.put("/api/settings/general", json={"timezone": "Asia/Tokyo"}).status_code == 200
        biometrics._rebuilding.join(20)
    biometrics.resume_stopped_rebuilds()
    biometrics._rebuilding.join(20)
    with db.read() as conn:
        assert [r[0] for r in conn.execute("SELECT day FROM biometric_daily WHERE metric_type = 'step_count'")] == ["2025-06-11"]


def test_statistics_are_taken_an_index_at_a_time(client, pid, monkeypatch):
    """All at once, a save waited 12 seconds for them."""
    biometrics.insert_samples(pid, None, [_reading(f"s{i}", f"2025-01-{i % 28 + 1:02d}T12:00:00Z") for i in range(300)])
    with db.db() as conn:
        for table in ("sqlite_stat1", "sqlite_stat4"):
            conn.execute(f"DROP TABLE IF EXISTS {table}")
    rests = []

    def rest(_seconds):         # between two of them, somebody can save
        settings.set("test.saved", len(rests))
        rests.append(1)
        return False
    monkeypatch.setattr(maintenance._stop, "wait", rest)
    maintenance._optimize(config.db_path())
    with db.read() as conn:
        with_statistics = {r[0] for r in conn.execute("SELECT idx FROM sqlite_stat1 WHERE tbl = 'biometric_samples'")}
        indexes = {r[1] for r in conn.execute("SELECT * FROM pragma_index_list('biometric_samples')")}
    assert indexes and indexes <= with_statistics and len(rests) > len(indexes)


def test_removed_readings_stay_removed_among_many_and_are_looked_up_by_id(client, pid):
    biometrics.insert_samples(pid, None, [_reading("keep", "2025-01-01T10:00:00Z"), _reading("gone", "2025-01-01T11:00:00Z"),
                                          _reading("typed", "2025-01-01T12:00:00Z", 7)])
    biometrics.delete_from_phone(pid, [{"id": "gone"}, *({"id": f"other-{i}"} for i in range(2000))])
    assert biometrics.delete_sample(pid, "typed")
    biometrics.insert_samples(pid, None, [_reading("keep", "2025-01-01T10:00:00Z"), _reading("gone", "2025-01-01T11:00:00Z"),
                                          _reading("another-id", "2025-01-01T12:00:00Z", 7), _reading("new", "2025-01-01T13:00:00Z")], as_of=1.0)
    with db.read() as conn:
        assert {r[0] for r in conn.execute("SELECT id FROM biometric_samples")} == {"keep", "new"}
        ids, readings = biometrics._tombstones(conn, pid, None, [_reading("gone", "2025-01-01T11:00:00Z")])
    assert ids == {"gone"} and not readings


def test_a_deleted_reading_is_taken_off_the_count_without_counting_again(client, pid, monkeypatch):
    source = connections.create(profile_id=pid, kind="wearable", provider="oura", display_name="Oura", mode="live", status="active")["id"]
    biometrics.insert_samples(pid, source, [_reading(f"c{i}", f"2025-01-01T1{i}:00:00Z") for i in range(5)])
    assert (sample_counts.for_connection(source), sample_counts.for_profile(pid)) == (5, 5)
    monkeypatch.setattr(sample_counts, "_count", lambda: pytest.fail("counted every reading again"))
    biometrics.delete_sample(pid, "c0")
    biometrics.delete_from_phone(pid, [{"id": "c1"}, {"id": "c2"}, {"id": "never-here"}])
    assert (sample_counts.for_connection(source), sample_counts.for_profile(pid)) == (2, 2)


# ------------------------------------------------------------------ starting, and staying reachable

def test_a_leftover_upload_that_can_t_be_deleted_doesn_t_stop_the_start(client, monkeypatch):
    """On Windows, any file another program has open: a virus scanner, say."""
    folder = config.data_dir() / "uploads"
    folder.mkdir(exist_ok=True)
    (folder / "held.zip").write_bytes(b"x")
    (folder / "loose.zip").write_bytes(b"x")
    real = Path.unlink

    def held(self, *a, **k):
        if self.name == "held.zip":
            raise PermissionError("in use")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", held)
    imports.recover_at_start_up()
    imports.sweep_uploads()
    assert [p.name for p in folder.iterdir()] == ["held.zip"]


def test_the_name_is_announced_once_the_network_is_there(monkeypatch):
    monkeypatch.setattr(network, "primary_address", lambda: "192.168.1.20")
    advertiser, tries = network.Advertiser(), []
    advertiser.zc = object()

    def register(addr, port):
        tries.append(addr)
        if len(tries) == 1:
            raise OSError("Network is unreachable")
        advertiser.name = "syntropyhealth"
    rounds = iter(range(5))
    monkeypatch.setattr(advertiser, "_unregister", lambda: None)
    monkeypatch.setattr(advertiser, "_register", register)
    monkeypatch.setattr(advertiser._stop, "wait", lambda _s: next(rounds, None) is None and advertiser._stop.set())
    advertiser._run(8443)
    assert len(tries) == 2 and advertiser.address == "192.168.1.20"


@pytest.mark.parametrize("turned_off", [False, True])
def test_a_door_that_didn_t_reopen_with_its_new_certificate_is_tried_again(monkeypatch, turned_off):
    door = door_module.Door()
    opened, slept = [], []

    async def scenario():
        door._lock = asyncio.Lock()
        door.host, door.port = "0.0.0.0", 8443

        async def shut():
            door.host = door.port = None

        async def open_(host):
            opened.append(host)
            if len(opened) == 1:
                raise OSError("no room on the disk")
            door.host, door.port = host, 8443

        async def sleep(seconds):
            slept.append(seconds)
            if turned_off and len(slept) == 2:
                await door.close()
            if len(slept) == 4:
                raise asyncio.CancelledError
        monkeypatch.setattr(door, "_close", shut)
        monkeypatch.setattr(door, "_open", open_)
        monkeypatch.setattr(door_module.asyncio, "sleep", sleep)
        monkeypatch.setattr("app.core.tls.renewal_due", lambda: len(opened) < 2)
        with pytest.raises(asyncio.CancelledError):
            await door._keep_fresh()
    asyncio.run(scenario())
    if turned_off:
        assert opened == ["0.0.0.0"] and door.port is None
    else:
        assert opened == ["0.0.0.0", "0.0.0.0"] and door.port == 8443 and slept == [43200, 60, 43200, 43200]


def test_a_door_opened_by_hand_isn_t_closed_and_opened_again(monkeypatch):
    door = door_module.Door()
    door.app = object()

    async def scenario():
        door._lock, door._reopen_at = asyncio.Lock(), "0.0.0.0"

        async def open_(host):
            door.host, door.port = host, 8443
            return 8443
        monkeypatch.setattr(door, "_open", open_)
        await door.open("0.0.0.0")
    asyncio.run(scenario())
    assert door.port == 8443 and door._reopen_at is None


# ------------------------------------------------------------------ work that takes minutes

def _slow(monkeypatch, soon=0.05, sign=0.05):
    monkeypatch.setattr(waiting, "SOON", soon)
    monkeypatch.setattr(waiting, "SIGN_OF_LIFE", sign)


def test_a_backup_that_takes_long_sends_a_sign_of_life_and_then_its_answer(client, monkeypatch):
    real = backups.prepare_download
    monkeypatch.setattr(backups, "prepare_download", lambda *a: (time.sleep(0.6), real(*a))[1])
    _slow(monkeypatch)
    r = client.post("/api/backups", json={"passphrase": "a long made up phrase"})
    assert r.status_code == 200 and r.text.startswith("   ") and r.json()["filename"]
    assert client.get(r.json()["download"]).status_code == 200


def test_a_long_backup_that_fails_says_so_inside_its_answer(client, monkeypatch):
    def full(*_a):
        time.sleep(0.3)
        raise backups.BackupProblem("There isn't room for it.")
    monkeypatch.setattr(backups, "prepare_download", full)
    late = 200
    _slow(monkeypatch, soon=5)
    r = client.post("/api/backups", json={"passphrase": "a long made up phrase"})
    assert r.status_code >= 400 and "room" in r.json()["detail"]          # in time to say it as any other answer
    _slow(monkeypatch)
    r = client.post("/api/backups", json={"passphrase": "a long made up phrase"})
    assert r.status_code == late and "room" in r.json()["detail"] and r.json()["failed"] >= 400

    def damaged(*_a):
        time.sleep(0.3)
        raise db.sqlite3.DatabaseError("database disk image is malformed")
    monkeypatch.setattr(backups, "prepare_download", damaged)
    r = client.post("/api/backups", json={"passphrase": "a long made up phrase"})
    assert r.json()["failed"] == 500 and "found damage in its database file" in r.json()["detail"]

    def stopped(*_a):
        time.sleep(0.3)
        raise db.StartupProblem("damaged", "The backup was stopped because /home/someone/health.db is damaged.")
    monkeypatch.setattr(backups, "prepare_download", stopped)
    for here in (True, False):
        monkeypatch.setattr(network, "from_this_computer", lambda _request, here=here: here)
        r = client.post("/api/backups", json={"passphrase": "a long made up phrase"})
        assert r.json()["failed"] == 503 and ("/home/someone" in r.json()["detail"]) is here


@pytest.mark.parametrize("encrypted", [True, False])
def test_an_encrypted_database_isn_t_squeezed_into_a_backup(client, tmp_path, encrypted):
    """It can't get smaller, and trying took most of the time."""
    snapshot = tmp_path / "syntropy.db"
    snapshot.write_bytes((b"\x91" * 16 if encrypted else b"SQLite format 3\0") * 4096)
    out = io.BytesIO()
    backups._write_zip(out, tmp_path, snapshot, {}, None)
    with zipfile.ZipFile(out) as z:
        assert z.getinfo("syntropy.db").compress_type == (zipfile.ZIP_STORED if encrypted else zipfile.ZIP_DEFLATED)


def test_everything_in_one_file_starts_coming_before_it_s_all_made(client, pid, monkeypatch):
    go, real = threading.Event(), exports._write_scans
    monkeypatch.setattr(waiting, "finished", lambda done, within, had=waiting.finished: had(done, 0.05 if within == 2 else within))

    def later(z, profile_id):
        go.wait(20)
        return real(z, profile_id)
    monkeypatch.setattr(exports, "_write_scans", later)
    threading.Timer(0.5, go.set).start()
    r = client.get("/api/export/archive", params={"ask": "long"})
    assert r.status_code == 200 and "content-length" not in r.headers and ".zip" in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert z.testzip() is None and "manifest.json" in z.namelist() and "README.txt" in z.namelist()
    assert client.get("/api/export/left-out/long").json()["made"]
    assert not list(config.data_dir().glob(".backup-work-*"))


def test_an_archive_nobody_waits_for_any_more_stops_being_made(client, pid):
    built = exports.begin_archive()
    held, let_go = threading.Event(), threading.Event()

    def make():
        built.file.write(b"x" * private_files.CHUNK * 2)
        held.set()
        let_go.wait(20)
        try:
            built.file.write(b"more")
        except private_files.Unwanted:
            built.file.close()
            raise
    done = waiting.in_background(make, "archive")
    coming = exports.as_its_made(built, done)
    assert next(coming) == b"x" * private_files.CHUNK
    held.wait(20)
    coming.close()          # the browser's download was cancelled
    let_go.set()
    assert isinstance(done.exception(20), private_files.Unwanted)


def test_an_archive_that_fails_partway_ends_the_download_as_failed(client, pid):
    built = exports.begin_archive()

    def make():
        built.file.write(b"x" * private_files.CHUNK)
        raise OSError("no room on the disk")
    done = waiting.in_background(make, "archive")
    coming = exports.as_its_made(built, done)
    assert next(coming)
    with pytest.raises(OSError, match="no room"):
        list(coming)
    assert not built.folder.exists()


def test_what_is_still_being_downloaded_can_t_be_deleted(client, pid, monkeypatch):
    """The dialog that deletes everything says to download it first. Deleted meanwhile, it was missing from a file that looked whole."""
    source, go, begun = _source(pid), threading.Event(), threading.Event()
    real = exports._write_scans
    monkeypatch.setattr(exports, "_write_scans", lambda *a: (begun.set(), go.wait(20), real(*a))[2])
    got = []
    download = threading.Thread(target=lambda: got.append(client.get("/api/export/archive")))
    download.start()
    try:
        assert begun.wait(20)
        for address in (f"/api/profiles/{pid}/data", f"/api/connections/{source}?delete_data=true"):
            r = client.delete(address)
            assert r.status_code == 409 and "still being downloaded" in r.json()["detail"]
    finally:
        go.set()
        download.join(20)
    assert zipfile.ZipFile(io.BytesIO(got[0].content)).testzip() is None
    assert client.delete(f"/api/profiles/{pid}/data").status_code == 200


@pytest.mark.parametrize("what", ["archive", "scan"])
def test_a_download_that_stops_partway_looks_broken_off(client, pid, monkeypatch, what):
    """Over a real connection: the app's own layers used to end the answer as if it were whole, and browsers kept half a file."""
    from tests import dicom_phantom as ph
    _bring_in(client, ph.disc(ph.chest_xray()[1]))
    if what == "archive":
        monkeypatch.setattr(waiting, "finished", lambda done, within, had=waiting.finished: had(done, 0.05 if within == 2 else within))

        def stops(z, _profile):
            with z.open("scans/one", "w") as f:
                f.write(os.urandom(private_files.CHUNK * 2))
            time.sleep(0.3)
            raise OSError("no room on the disk")
        monkeypatch.setattr(exports, "_write_scans", stops)
        address = "/api/export/archive?ask=broken"
    else:
        monkeypatch.setattr(imaging_objects, "whole", lambda _name: (yield_ for yield_ in _then_fails()))
        address = f"/api/scans/{client.get('/api/scans').json()['studies'][0]['id']}/export?ask=broken"
    with _over_a_connection(client) as browser:
        with browser.stream("GET", address) as answer:
            assert answer.status_code == 200
            with pytest.raises(httpx.RemoteProtocolError):
                for _ in answer.iter_bytes():
                    pass
        assert browser.get("/api/export/left-out/broken").json() == {"made": False, "left_out": None, "stopped": True}
        assert browser.get("/api/profiles").status_code == 200


def test_a_cancelled_download_stops_being_made(client, pid, monkeypatch):
    """It went on for as long as making it took, and until then nothing of this person's could be deleted."""
    monkeypatch.setattr(waiting, "finished", lambda done, within, had=waiting.finished: had(done, 0.05 if within == 2 else within))
    written, stop = [], threading.Event()

    def endless(z, _profile):
        with z.open("scans/one", "w") as f:
            while not stop.is_set():
                f.write(os.urandom(private_files.CHUNK))
                written.append(1)
                time.sleep(0.01)
        return 0, None
    monkeypatch.setattr(exports, "_write_scans", endless)
    try:
        with _over_a_connection(client) as browser:
            with browser.stream("GET", "/api/export/archive") as answer:
                arriving = answer.iter_bytes()     # kept: once it's gone the connection closes, and the download is cancelled
                next(arriving)
                assert client.delete(f"/api/profiles/{pid}/data").status_code == 409
            for _ in range(100):
                if not exports.is_being_made(pid):
                    break
                time.sleep(0.05)
            assert not exports.is_being_made(pid) and written
            assert client.delete(f"/api/profiles/{pid}/data").status_code == 200
    finally:
        stop.set()


@contextmanager
def _over_a_connection(client):
    server = uvicorn.Server(uvicorn.Config(client.app, host="127.0.0.1", port=0, lifespan="off", log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", cookies=dict(client.cookies)) as browser:
            yield browser
    finally:
        server.should_exit = True
        thread.join(10)


def _then_fails():
    yield b"x" * 200_000
    raise OSError("the disk went away")


# ------------------------------------------------------------------ scans and pages

def test_a_scan_can_be_deleted_while_another_is_brought_in(client, monkeypatch):
    from app.services import imaging as imaging_service
    from tests import dicom_phantom as ph
    _bring_in(client, ph.disc(ph.chest_xray()[1]))
    more = ph.disc(ph.ct_series(ph.study("CT HEAD WO CONTRAST", "20240311", "ACC-CT"), 2, "AXIAL SOFT", slices=2))
    study = client.get("/api/scans").json()["studies"][0]["id"]
    inside, go = threading.Event(), threading.Event()
    real = imaging_service._add_series

    def slow(*a, **k):
        inside.set()
        assert go.wait(20)
        return real(*a, **k)
    monkeypatch.setattr(imaging_service, "_add_series", slow)
    thread = threading.Thread(target=_bring_in, args=(client, more), daemon=True)
    thread.start()
    try:
        assert inside.wait(20)
        began = time.monotonic()
        assert client.delete(f"/api/scans/{study}").status_code == 200
        assert time.monotonic() - began < 10 and not go.is_set()
    finally:
        go.set()
        thread.join(60)
    (left,) = client.get("/api/scans").json()["studies"]
    assert (rows := imaging.objects_of(left["id"]))
    for row in rows:                # nothing it names went with the deleted one
        assert imaging.imaging_objects.file_of(row["object"]).exists()


def test_a_long_scan_of_a_report_is_opened_a_page_at_a_time():
    from PIL import Image
    pages = [Image.new("L", (400, 500), 255 - n) for n in range(12)]
    buf = io.BytesIO()
    pages[0].save(buf, "TIFF", save_all=True, append_images=pages[1:])
    opened = lab_report._open_images(buf.getvalue(), "image/tiff")
    assert len(opened) == 12 and not [v for v in vars(opened).values() if isinstance(v, list)]
    assert [p.getpixel((0, 0)) for p in opened] == [255 - n for n in range(12)]
    assert opened[3].mode == "L"            # a third of the room


# ------------------------------------------------------------------ two devices at the same moment

def _at_once(*jobs) -> None:
    gate = threading.Barrier(len(jobs))

    def run(job):
        gate.wait()
        job()
    threads = [threading.Thread(target=run, args=(j,)) for j in jobs]
    [t.start() for t in threads]
    [t.join(30) for t in threads]


def test_changes_made_on_two_devices_at_once_both_count(client, pid):
    account = accounts.list_accounts()[0]["id"]
    for n in range(10):
        _at_once(lambda n=n: accounts.set_pref(account, f"a{n}", 1), lambda n=n: accounts.set_pref(account, f"b{n}", 1))
        _at_once(lambda n=n: settings.change("test.list", lambda had, n=n: (had or []) + [f"a{n}"]),
                 lambda n=n: settings.change("test.list", lambda had, n=n: (had or []) + [f"b{n}"]))
    prefs = accounts.get(account)["prefs"]
    assert {f"{side}{n}" for side in "ab" for n in range(10)} <= set(prefs)
    assert sorted(settings.get("test.list")) == sorted(f"{side}{n}" for side in "ab" for n in range(10))
    client.post(f"/api/profiles/{pid}/alerts", json={"seen": ["one"], "dismissed": []})
    client.post(f"/api/profiles/{pid}/alerts", json={"seen": ["two", "one"], "dismissed": ["three"]})
    state = client.get(f"/api/profiles/{pid}/alerts").json()
    assert set(state["seen"]) == {"one", "two"} and state["dismissed"] == ["three"]
