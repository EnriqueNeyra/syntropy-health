"""What a phone says was deleted is read one item at a time, like its samples: a batch that's refused is sent again on
every sync, so one malformed deletion would otherwise stop everything after it from ever arriving."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.core import config, db, maintenance
from app.core.db import read
from app.store import biometrics
from tests.test_accounts import _phone
from tests.test_wearable_corrections import TODAY, _profile, _set_zone

SAMPLE = {"metric_type": "heart_rate", "value": 60, "unit": "count/min",
          "start_date": "2026-01-02T08:00:00Z", "end_date": "2026-01-02T08:00:00Z"}


def test_a_malformed_deletion_is_left_out_and_the_rest_of_the_batch_arrives(client):
    paired, anon, token, _ = _phone(client)
    me = paired["profile_id"]
    first = {"device_id": "ios-1", "device_name": "iPhone", "samples": [{**SAMPLE, "id": "gone"},
                                                                      {**SAMPLE, "id": "kept", "value": 70, "start_date": "2026-01-02T09:00:00Z",
                                                                       "end_date": "2026-01-02T09:00:00Z"}]}
    assert anon.post("/api/ingest/wearables", json=first, headers=token).json()["inserted"] == 2
    batch = {"device_id": "ios-1", "device_name": "iPhone",
             "samples": [{**SAMPLE, "id": "new", "start_date": "2026-01-03T08:00:00Z", "end_date": "2026-01-03T08:00:00Z"}],
             "deleted": [{"id": "gone"}, {"kind": "sample"}, {"id": "x", "kind": "photo"}, {"id": "y" * 201}, "gone", None, 7,
                         {"id": ["a list"]}]}
    r = anon.post("/api/ingest/wearables", json=batch, headers=token)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["inserted"] == 1 and body["deleted"] == 1 and body["deleted_rejected"] == 7
    assert body["rejected_fields"]["deleted"] == {"id": 3, "kind": 1, "item": 3}      # which field, never what it held
    assert {s["id"] for s in biometrics.recent_samples(me)} == {"kept", "new"}


def test_a_batch_of_good_deletions_says_nothing_was_left_out(client):
    paired, anon, token, _ = _phone(client)
    r = anon.post("/api/ingest/wearables", json={"device_id": "ios-1", "device_name": "iPhone",
                                                 "deleted": [{"id": "a"}, {"id": "b", "kind": "workout"}]}, headers=token)
    assert r.status_code == 200, r.text
    assert "deleted_rejected" not in r.json() and "rejected_fields" not in r.json()


def _hc_stage(part: int, kind: str, start: str, end: str) -> dict:
    return {"id": f"hc-rec1-{part}", "metric_type": kind, "value": 3600, "unit": "s", "start_date": start, "end_date": end,
            "source_name": "Health Connect", "tz_offset_min": 0}


def _hc_parts(profile: str) -> dict[str, str]:
    with read() as conn:
        return dict(conn.execute("SELECT id, metric_type FROM biometric_samples WHERE profile_id = ? AND id LIKE 'hc-rec1%'",
                                 (profile,)).fetchall())


def test_a_night_android_sends_as_deleted_then_again_is_kept_and_an_edit_replaces_it(client):
    """The Android app sends a sleep session or meal as deleted (its record id) before its parts, so an edit leaves no
    old stages. The record id's tombstone mustn't stop the parts that follow."""
    profile = _profile(client)
    _set_zone(client, "UTC")
    day = (TODAY - timedelta(days=3)).isoformat()
    batch = {"device_id": "dev", "device_name": "Pixel", "profile_id": profile}
    gone = {**batch, "deleted": [{"id": "hc-rec1", "kind": "sample"}]}
    night = [_hc_stage(0, "sleep_analysis_core", f"{day}T00:00:00Z", f"{day}T01:00:00Z"),
             _hc_stage(1, "sleep_analysis_deep", f"{day}T01:00:00Z", f"{day}T02:00:00Z"),
             _hc_stage(2, "sleep_analysis_rem", f"{day}T02:00:00Z", f"{day}T03:00:00Z")]
    assert client.post("/api/ingest/wearables", json=gone).status_code == 200
    assert client.post("/api/ingest/wearables", json={**batch, "samples": night}).status_code == 200
    assert sorted(_hc_parts(profile)) == ["hc-rec1-0", "hc-rec1-1", "hc-rec1-2"]

    edited = [night[0], {**night[1], "metric_type": "sleep_analysis_core"}]     # two stages now, the second relabelled
    assert client.post("/api/ingest/wearables", json=gone).status_code == 200
    assert client.post("/api/ingest/wearables", json={**batch, "samples": edited}).status_code == 200
    assert _hc_parts(profile) == {"hc-rec1-0": "sleep_analysis_core", "hc-rec1-1": "sleep_analysis_core"}


# ---------------------------------------------------------------------------
# Not keeping other writes waiting
# ---------------------------------------------------------------------------

def _reading(i: int, day: date) -> dict:
    at = f"{day.isoformat()}T12:00:{i % 60:02d}Z"
    return {"id": f"r{i}", "metric_type": "heart_rate", "value": 50 + i % 40, "unit": "count/min", "start_date": at, "end_date": at,
            "source_name": "Watch"}


def _statements(monkeypatch, run) -> list[str]:
    """What ``run`` asks of the samples table, with its values filled in."""
    asked: list[str] = []
    real = db._writer

    def traced(path):
        conn = real(path)
        conn.set_trace_callback(asked.append)
        return conn
    with monkeypatch.context() as m:
        m.setattr(db, "_writer", traced)
        run()
    return [s for s in asked if s.startswith("SELECT") and "FROM biometric_samples" in s]


def _plans(statements: list[str]) -> list[str]:
    with read() as conn:
        return [" | ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + s)) for s in statements]


@pytest.mark.parametrize("statistics", [False, True])
def test_a_deletion_never_reads_everything_the_person_has(client, monkeypatch, statistics):
    """With 1.4 million samples, finding one deleted reading by its person rather than its id took 9 seconds, all of it
    under the write lock. A phone reports deletions every hour or so, and every other write failed meanwhile."""
    profile = _profile(client)
    record = "hc-12345678-1234-1234-1234-123456789012"
    parts = [{**_reading(i, TODAY - timedelta(days=3)), "id": f"{record}-{i}"} for i in range(3)]
    biometrics.insert_samples(profile, None, [*(_reading(i, TODAY - timedelta(days=i % 30 + 1)) for i in range(300)), *parts])
    if statistics:
        maintenance._optimize(config.db_path())

    asked = _statements(monkeypatch, lambda: biometrics.delete_from_phone(profile, [{"id": "r7"}, {"id": record}]))
    asked += _statements(monkeypatch, lambda: biometrics.insert_samples(profile, None, parts[:2]))
    plans = _plans(asked)
    assert len([p for p in plans if "(id>? AND id<?)" in p]) >= 3       # both deletions' families, and the record sent again
    for statement, plan in zip(asked, plans):
        # By id, or within a metric's or a source's dates: never only by whose it is.
        assert "SCAN" not in plan and "(profile_id=?)" not in plan, (statement, plan)


def _batches_of_one_size(monkeypatch) -> None:
    """write_in_batches sizes each transaction by how long the last one took, which a test can't know, and waits in between."""
    def batches(step, *, cursor, size, **_):
        while True:
            with db.db() as conn:
                cursor = step(conn, cursor, size)
            if cursor is None:
                return
    monkeypatch.setattr(biometrics, "write_in_batches", batches)


def _rolled_up(profile: str) -> list[tuple]:
    with read() as conn:
        return [tuple(r) for r in conn.execute("SELECT day, metric_type, source_name, value, sample_count FROM biometric_daily "
                                               "WHERE profile_id = ? ORDER BY day, metric_type, source_name", (profile,))]


def test_an_upload_or_deletion_over_years_lets_other_writes_in(client, monkeypatch):
    """Each transaction works out a limited number of days, and is complete by itself."""
    _batches_of_one_size(monkeypatch)
    profile = _profile(client)
    readings = [_reading(i, TODAY - timedelta(days=i + 1)) for i in range(400)]
    real, spans, consistent = biometrics._rollup, [], []

    def rollup(conn, profile_id, days, *a, **k):
        with read() as other:       # what's committed so far: every stored reading is in its day's numbers
            stored = other.execute("SELECT COUNT(*) FROM biometric_samples").fetchone()[0]
            counted = other.execute("SELECT COALESCE(SUM(sample_count), 0) FROM biometric_daily").fetchone()[0]
        consistent.append(stored == counted)
        spans.append(len(days))
        return real(conn, profile_id, days, *a, **k)
    monkeypatch.setattr(biometrics, "_rollup", rollup)

    r = biometrics.insert_samples(profile, None, readings, batch_meta={"batch_id": "b1", "device_id": "d", "device_name": "iPhone"})
    assert (r["received"], r["inserted"], r["duplicates"], r["days_updated"]) == (400, 400, 0, 400)
    assert len(spans) > 5 and max(spans) <= biometrics.DAYS_PER_WRITE and all(consistent)
    assert len(_rolled_up(profile)) == 400
    with read() as conn:
        assert [tuple(b) for b in conn.execute("SELECT batch_id, sample_count, inserted FROM sync_batches")] == [("b1", 400, 400)]

    spans.clear()
    mixed = sorted(readings[50:], key=lambda s: s["id"])        # in no order of date
    assert biometrics.delete_from_phone(profile, [{"id": s["id"]} for s in mixed]) == 350
    assert len(spans) > 4 and max(spans) <= biometrics.DAYS_PER_WRITE and all(consistent)
    assert len(_rolled_up(profile)) == 50


def test_a_slow_server_works_a_day_out_once_and_not_after_each_of_its_readings(client, monkeypatch):
    """A slow transaction makes the next ones smaller. Down at one day each, they held one reading each, and an upload with
    20,000 readings of one day never ended."""
    _batches_of_one_size(monkeypatch)
    monkeypatch.setattr(biometrics, "DAYS_PER_WRITE", 1)
    profile = _profile(client)
    readings = [_reading(i, TODAY - timedelta(days=3 - i // 40)) for i in range(120)]
    real, spans = biometrics._rollup, []
    monkeypatch.setattr(biometrics, "_rollup", lambda conn, profile_id, days, *a, **k: (spans.append(len(days)), real(conn, profile_id, days, *a, **k))[1])
    assert biometrics.insert_samples(profile, None, readings)["inserted"] == 120
    assert 2 <= len(spans) <= 4 and max(spans) == 2, spans
    slow = _rolled_up(profile)
    # Mixed days: sorted when their order doesn't matter, and many to a transaction when it does.
    for name, more in (("mixed", {}), ("replacing", {"replaces": True})):
        spans.clear()
        mixed = [{**readings[i // 3 + 40 * (i % 3)], "id": f"{name}-{i}", "source_name": name, **more} for i in range(120)]
        assert biometrics.insert_samples(profile, None, mixed)["inserted"] == 120
        assert len(spans) <= 4 and [r[3:] for r in _rolled_up(profile) if r[2] == name] == [r[3:] for r in slow], (name, spans)
        biometrics.delete_from_phone(profile, [{"id": r["id"]} for r in mixed])
    assert [r[4] for r in slow] == [40, 40, 40]
    spans.clear()
    assert biometrics.delete_from_phone(profile, [{"id": f"r{i}"} for i in range(120)]) == 120
    assert 2 <= len(spans) <= 4 and _rolled_up(profile) == [], spans
    monkeypatch.setattr(biometrics, "DAYS_PER_WRITE", 60)
    other = [{**r, "id": f"again-{r['id']}"} for r in readings]      # what was deleted doesn't come back under its own id
    assert biometrics.insert_samples(profile, None, other)["inserted"] == 120 and _rolled_up(profile) == slow
    # The same through a phone's upload that also reports deletions.
    monkeypatch.setattr(biometrics, "DAYS_PER_WRITE", 1)
    spans.clear()
    biometrics.insert_samples(profile, None, [], deleted_ids=[other[i // 3 + 40 * (i % 3)]["id"] for i in range(120)])
    assert 2 <= len(spans) <= 4 and _rolled_up(profile) == [], spans


def test_an_upload_in_no_order_of_date_is_stored_in_order_of_date_unless_its_own_order_matters(client, monkeypatch):
    """Days scattered over years cost a reading of each one's neighbours too: in order, a transaction takes a run of them."""
    _batches_of_one_size(monkeypatch)
    profile = _profile(client)
    readings = sorted((_reading(i, TODAY - timedelta(days=i + 1)) for i in range(200)), key=lambda s: s["id"])
    real, runs = biometrics._rollup, []
    monkeypatch.setattr(biometrics, "_rollup", lambda conn, pid, days, *a, **k: (runs.append(days), real(conn, pid, days, *a, **k))[1])
    biometrics.insert_samples(profile, None, readings)
    assert len(runs) > 2
    for days in runs:
        assert (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days == len(days) - 1

    # The same reading twice: the one sent last stands, though it's dated earlier.
    moved = [{**readings[0], "value": 90, "start_date": f"{(TODAY - timedelta(days=300)).isoformat()}T12:00:00Z"}]
    moved[0]["end_date"] = moved[0]["start_date"]
    biometrics.insert_samples(profile, None, [*readings, *moved])
    with read() as conn:
        assert conn.execute("SELECT value FROM biometric_samples WHERE id = ?", (readings[0]["id"],)).fetchone()[0] == 90


def test_what_a_source_is_goes_by_the_reading_sent_last_and_not_by_its_date(client):
    """Newest first, with only the older reading saying what it's from: in order of date, a watch became something else, and a
    day's combined steps went with it."""
    profile = _profile(client)
    def steps(day, value, source, **more):      # noqa: E306
        at = (TODAY - timedelta(days=day)).isoformat()
        return {"id": f"{source}-{day}", "metric_type": "step_count", "value": value, "unit": "count", "start_date": f"{at}T10:00:00Z",
                "end_date": f"{at}T11:00:00Z", "source_name": source, **more}
    sent = [steps(1, 700, "Band"), steps(2, 700, "Band", device_name="Apple Watch")]
    biometrics.insert_samples(profile, None, sent)
    with read() as conn:
        assert conn.execute("SELECT device_kind FROM data_sources WHERE profile_id = ? AND source_name = 'Band'", (profile,)).fetchone()[0] == "watch"


def test_an_upload_stopped_partway_is_finished_by_sending_it_again(client, monkeypatch):
    _batches_of_one_size(monkeypatch)
    profile = _profile(client)
    readings = [_reading(i, TODAY - timedelta(days=i + 1)) for i in range(200)]
    real, calls = biometrics._rollup, []

    def fails_second(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise db.sqlite3.OperationalError("database is locked")
        return real(*a, **k)
    with monkeypatch.context() as m:
        m.setattr(biometrics, "_rollup", fails_second)
        with pytest.raises(db.sqlite3.OperationalError):
            biometrics.insert_samples(profile, None, readings)
    stored = len(biometrics.recent_samples(profile, limit=1000))
    assert 0 < stored < 200 and len(_rolled_up(profile)) == stored
    r = biometrics.insert_samples(profile, None, readings)
    assert r["inserted"] == 200 - stored and r["server_total_samples"] == 200
    assert len(_rolled_up(profile)) == 200
