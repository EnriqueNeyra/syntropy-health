"""An archive brought back in: every figure as it was kept, whichever version made the archive, and nothing here changed."""

from __future__ import annotations

import base64
import io
import json
import zipfile
from typing import Any, Callable

import pytest

from app.core import db
from app.services import exports, sync
from app.store import activity, biometrics, connections, record_files, records
from tests.test_data import _wait
from tests.test_exports import _bring_in, _bundle, _import, _other
from tests.test_record_files import pdf_with

FRACTIONS = sorted(biometrics.FRACTION_METRICS)
AT = "2026-02-01T08:00:00Z"


def _raw(client, pid: str) -> bytes:
    r = client.get("/api/export/archive", params={"profile": pid})
    assert r.status_code == 200, r.text
    return r.content


def _rewrite(raw: bytes, name: str, change: Callable[[bytes], bytes]) -> bytes:
    """The same archive with one part changed."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as was, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as now:
        for info in was.infolist():
            data = was.read(info)
            now.writestr(info.filename, change(data) if info.filename == name else data)
    return out.getvalue()


def _each_line(change: Callable[[dict[str, Any]], dict[str, Any]]) -> Callable[[bytes], bytes]:
    return lambda data: "\n".join(json.dumps(change(json.loads(line))) for line in data.decode().splitlines()).encode()


def _as_1_9_4_wrote_it(raw: bytes) -> bytes:
    """Readings labelled "%", with neither where they were taken nor why one was left out."""
    def before(row: dict[str, Any]) -> dict[str, Any]:
        return {**{k: v for k, v in row.items() if k not in ("tz_offset_min", "flag")}, "unit": "%" if row["unit"] == "percent" else row["unit"]}
    return _rewrite(raw, "samples.ndjson", _each_line(before))


def _source(pid: str, provider: str = "apple_health_export", kind: str = "import") -> str:
    return connections.create(pid, kind, provider, "Watch")["id"]


def _reading(rid: str, metric: str, value: float, unit: str, at: str = AT, **more: Any) -> dict[str, Any]:
    return {"id": rid, "metric_type": metric, "value": value, "unit": unit, "start_date": at, "end_date": at, "source_name": "Watch", **more}


def _stored(pid: str, columns: str = "value, unit") -> dict[str, tuple]:
    """By the id each came with: a second person here gets their own copy of it."""
    with db.read() as conn:
        return {r["id"].split("@")[0]: tuple(r)[1:] for r in conn.execute(
            f"SELECT id, {columns} FROM biometric_samples WHERE profile_id = ?", (pid,))}


def _daily(pid: str) -> list[tuple]:
    with db.read() as conn:
        return [tuple(r) for r in conn.execute(
            "SELECT metric_type, day, value FROM biometric_daily WHERE profile_id = ? AND source_name = 'Watch' ORDER BY 1, 2", (pid,))]


# ---------------------------------------------------------------------------
# Percentages
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("made_by", [lambda raw: raw, _as_1_9_4_wrote_it], ids=["this version", "1.9.4"])
def test_a_percentage_of_one_or_less_comes_back_as_it_was(client, made_by):
    pid = _other(client, "First")
    # As the phones send them: a fraction, labelled "%".
    biometrics.insert_samples(pid, _source(pid), [_reading(f"{metric}-{percent}", metric, percent / 100, "%", f"2026-02-0{day}T08:00:00Z")
                                                  for metric in FRACTIONS for day, percent in enumerate((0, 0.04, 0.5, 1, 97), 1)])
    before, days = _stored(pid), _daily(pid)
    assert before["blood_alcohol_content-0.04"] == (0.04, "%") and before["oxygen_saturation-97"] == (97, "%")
    raw = made_by(_raw(client, pid))
    target = _other(client, "Second")
    assert _bring_in(client, raw, target)["samples"] == len(FRACTIONS) * 5
    assert _stored(target) == before and _daily(target) == days
    _bring_in(client, raw, pid)         # and into the person it came from
    assert _stored(pid) == before and _daily(pid) == days


def test_what_a_phone_calls_a_percentage_is_still_a_fraction(client):
    pid = _other(client)
    biometrics.insert_samples(pid, _source(pid, "ios", "device"), [_reading("a", "blood_alcohol_content", 0.0004, "%"),
                                                                    _reading("b", "atrial_fibrillation_burden", 0.4, "percent")])
    assert _stored(pid) == {"a": (0.04, "%"), "b": (0.4, "%")}


def test_a_value_an_earlier_version_brought_in_wrong_is_right_once_its_source_is_removed_and_imported_again(client):
    pid = _other(client, "First")
    biometrics.insert_samples(pid, _source(pid), [_reading("a", "blood_alcohol_content", 0.0004, "%")])
    raw, target = _raw(client, pid), _other(client, "Second")
    _bring_in(client, raw, target)
    with db.db() as conn:
        conn.execute("UPDATE biometric_samples SET value = 4 WHERE profile_id = ?", (target,))
    source = connections.list_for_profile(target, "import")[0]["id"]
    assert client.delete(f"/api/connections/{source}", params={"delete_data": True}).status_code == 200
    _bring_in(client, raw, target)
    assert _stored(target) == {"a": (0.04, "%")}


# ---------------------------------------------------------------------------
# Nothing here is changed
# ---------------------------------------------------------------------------

def _everything(pid: str) -> dict[str, list[tuple]]:
    with db.read() as conn:
        return {table: sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table} WHERE profile_id = ?", (pid,)))
                for table in ("biometric_samples", "biometric_daily", "workouts", "health_events", "clinical_records", "patient_identities")}


WORKOUT = {"id": "w1", "start": "2026-02-01T10:00:00Z", "end": "2026-02-01T11:00:00Z", "name": "Run", "source_name": "Watch", "distance_m": 1000}
EVENT = {"id": "e1", "event_type": "headache", "category": "symptoms", "name": "Headache", "start": AT, "end": AT, "source_name": "Watch",
         "value_label": "Mild"}


def test_an_older_archive_leaves_newer_figures_as_they_are(client):
    pid = _other(client)
    source = _source(pid, "ios", "device")
    steps = _reading("s1", "step_count", 3000, "count")
    biometrics.insert_samples(pid, source, [steps])
    activity.insert_workouts(pid, source, [WORKOUT])
    activity.insert_events(pid, source, [EVENT])
    raw = _raw(client, pid)
    biometrics.insert_samples(pid, source, [{**steps, "value": 9000}])
    activity.insert_workouts(pid, source, [{**WORKOUT, "distance_m": 5000}])
    activity.insert_events(pid, source, [{**EVENT, "value_label": "Severe"}])
    before = _everything(pid)
    result = _bring_in(client, raw, pid)
    assert _everything(pid) == before
    assert (result["samples"], result["workouts"], result["journal"]) == (0, 0, 0)
    # What was deleted here since comes back, and only that.
    with db.db() as conn:
        conn.execute("DELETE FROM workouts WHERE profile_id = ?", (pid,))
    assert _bring_in(client, raw, pid)["workouts"] == 1


def test_an_older_archive_doesnt_take_away_stages_a_night_has_gained(client):
    """A phone sends a Health Connect night whole, so a stage it leaves out is gone. An archive leaves out what it's too old for."""
    night = "hc-0f6b1b5e-1111-4222-8333-444455556666-"
    pid = _other(client)
    source = _source(pid, "android", "device")
    stages = [_reading(f"{night}{i}", "sleep_core", 1800, "seconds", f"2026-02-01T0{i}:00:00Z") for i in range(3)]
    biometrics.insert_samples(pid, source, stages[:2])
    raw = _raw(client, pid)
    biometrics.insert_samples(pid, source, stages)
    _bring_in(client, raw, pid)
    assert sorted(_stored(pid)) == [s["id"] for s in stages]


def test_an_older_archive_leaves_health_records_and_who_they_are_about(client):
    def file(name: str, value: float) -> dict:
        return _bundle({"resourceType": "Patient", "id": "p", "name": [{"text": "Alex Rivera"}], "birthDate": "1980-01-01", "address": [{"city": name}]},
                       {"resourceType": "Medication", "id": "m", "code": {"text": name}},
                       {"resourceType": "Observation", "id": "o", "status": "final", "code": {"text": "Glucose"}, "effectiveDateTime": "2026-01-01",
                        "subject": {"reference": "Patient/p"}, "valueQuantity": {"value": value, "unit": "mg/dL"}})

    first, target = _other(client, "First"), _other(client, "Second")
    _import(client, file("Older", 90), first)
    older = _raw(client, first)
    source = connections.list_for_profile(first, "import")[0]["id"]
    with db.db() as conn:       # the same source, as a later archive has it
        for table in ("clinical_records", "patient_identities", "fhir_references"):
            conn.execute(f"UPDATE {table} SET raw_json = replace(raw_json, 'Older', 'Newer') WHERE connection_id = ?", (source,))
        conn.execute("UPDATE patient_identities SET address_json = replace(address_json, 'Older', 'Newer') WHERE connection_id = ?", (source,))
    _bring_in(client, _raw(client, first), target)
    made = connections.list_for_profile(target, "import")[0]["id"]

    def held() -> list:
        with db.read() as conn:
            return [[tuple(r) for r in conn.execute(f"SELECT * FROM {table} WHERE connection_id = ?", (made,))]
                    for table in ("clinical_records", "patient_identities", "fhir_references")]
    before = held()
    assert "Newer" in str(before) and "Older" not in str(before)
    assert _bring_in(client, older, target)["clinical"]["inserted"] == 0
    assert held() == before and len(records.list_records(target)["items"]) == 1


# ---------------------------------------------------------------------------
# Where a reading was taken, and whether it counts
# ---------------------------------------------------------------------------

def _travelled(client) -> str:
    pid = _other(client, "First")
    biometrics.insert_samples(pid, _source(pid), [
        _reading("tokyo", "step_count", 4000, "count", "2026-02-01T18:00:00Z", tz_offset_min=540),
        _reading("odd-unit", "blood_glucose", 100, "furlongs", strict_units=True),
        _reading("impossible", "heart_rate", 900, "count/min"),
        _reading("good", "heart_rate", 60, "count/min")])
    biometrics.insert_samples(pid, _source(pid, "ios", "device"), [_reading("a-phones-own-label", "blood_glucose", 95, "mg per dL", "2026-02-03T08:00:00Z")])
    return pid


def test_a_reading_keeps_its_time_zone_and_whether_it_was_left_out(client):
    pid = _travelled(client)
    kept, days = _stored(pid, "flag, tz_offset_min"), _daily(pid)
    assert kept["tokyo"] == (None, 540) and kept["odd-unit"][0] == "unit" and kept["impossible"][0] == "range"
    assert ("step_count", "2026-02-02", 4000) in days
    target = _other(client, "Second")
    _bring_in(client, _raw(client, pid), target)
    assert _stored(target, "flag, tz_offset_min") == kept and _daily(target) == days


def test_an_archive_from_before_it_said_so_still_leaves_out_what_an_export_would(client):
    pid = _travelled(client)
    target = _other(client, "Second")
    result = _bring_in(client, _as_1_9_4_wrote_it(_raw(client, pid)), target)
    flags = {k: v[0] for k, v in _stored(target, "flag").items()}
    assert result["samples"] == 5
    assert flags == {"tokyo": None, "odd-unit": "unit", "impossible": "range", "good": None, "a-phones-own-label": None}


# ---------------------------------------------------------------------------
# What's here says what it said before
# ---------------------------------------------------------------------------

NIGHT, SERIES = "hc-0f6b1b5e-1111-4222-8333-444455556666-", "hc-1f6b1b5e-1111-4222-8333-444455556666-"


def _stage(n: int, kind: str, start: int, end: int, night: str = NIGHT) -> dict[str, Any]:
    """From ``start`` to ``end``, in hours after 22:00."""
    at = [f"2026-02-0{2 + (22 + h) // 24}T{(22 + h) % 24:02d}:00:00Z" for h in (start, end)]
    return {"id": f"{night}{n}", "metric_type": f"sleep_analysis_{kind}", "value": (end - start) * 3600, "unit": "s", "start_date": at[0], "end_date": at[1],
            "source_name": "Watch"}


def _sent(pid: str, source: str, *rows: dict[str, Any], **kw: Any) -> None:
    biometrics.insert_samples(pid, source, list(rows), **kw)


def _phone(client) -> tuple[str, str]:
    pid = _other(client, "First")
    return pid, _source(pid, "health_connect", "device")


def _adds_nothing(client, pid: str, raw: bytes) -> None:
    before = _stored(pid, "metric_type, value, start_date, end_date"), _daily(pid)
    assert _bring_in(client, raw, pid)["samples"] == 0
    assert (_stored(pid, "metric_type, value, start_date, end_date"), _daily(pid)) == before


def test_a_record_edited_to_fewer_parts_doesnt_get_the_old_ones_back(client):
    pid, phone = _phone(client)
    _sent(pid, phone, _stage(0, "core", 0, 1), _stage(1, "deep", 1, 3), _stage(2, "rem", 3, 5), _stage(3, "core", 5, 8),
          *(_reading(f"{SERIES}{i}", "heart_rate", 60 + i, "count/min", f"2026-02-03T10:0{i}:00Z") for i in range(6)))
    raw = _raw(client, pid)
    _sent(pid, phone, _stage(0, "core", 0, 4), _stage(1, "deep", 4, 8), *(_reading(f"{SERIES}{i}", "heart_rate", 60 + i, "count/min", f"2026-02-03T10:0{i}:00Z") for i in range(3)))
    assert ("sleep_duration", "2026-02-03", 8.0) in _daily(pid)
    _adds_nothing(client, pid, raw)
    # To someone who has none of it, all of it comes.
    fresh = _other(client, "Second")
    assert _bring_in(client, raw, fresh)["samples"] == 10 and ("sleep_duration", "2026-02-03", 8.0) in _daily(fresh)


def test_a_record_deleted_on_the_phone_doesnt_come_back(client):
    pid, phone = _phone(client)
    _sent(pid, phone, _stage(0, "core", 0, 4), _stage(1, "deep", 4, 8), _reading(f"{SERIES[:-1]}", "body_mass", 70, "kg"))
    raw = _raw(client, pid)
    biometrics.delete_from_phone(pid, [{"id": NIGHT[3:-1]}, {"id": SERIES[3:-1]}])
    assert _stored(pid) == {}
    _adds_nothing(client, pid, raw)


@pytest.mark.parametrize("new_id", ["ring-b", "ring-a"], ids=["under a new id", "with one figure less"])
def test_a_night_its_source_worked_out_again_isnt_added_to(client, new_id):
    pid = _other(client, "First")
    ring = _source(pid, "oura", "wearable")

    def night(name: str, **hours: float) -> list[dict[str, Any]]:
        return [{"id": f"{name}-{m}", "metric_type": m, "value": h * 3600, "unit": "s", "start_date": "2026-02-02T22:00:00Z", "end_date": "2026-02-03T06:00:00Z",
                 "source_name": "Watch", "metadata": {"day": "2026-02-03"}} for m, h in hours.items()]
    _sent(pid, ring, *night("ring-a", sleep_total_duration=8, sleep_deep=2, sleep_rem=2), _reading("nap", "sleep_nap", 1800, "s", "2026-02-03T13:00:00Z", metadata={"day": "2026-02-03"}))
    raw = _raw(client, pid)
    _sent(pid, ring, *night(new_id, sleep_total_duration=7, sleep_deep=1), deleted_prefixes=["ring-a-"])
    _adds_nothing(client, pid, raw)


def test_a_night_that_lost_a_figure_doesnt_get_the_old_one_back(client):
    """Each source's own way of naming the rows one record makes."""
    pid = _other(client, "First")
    strap = _source(pid, "whoop", "wearable")
    records = ["oura-0f6b1b5e-1111-4222-8333-444455556666-", "whoop-slp-77-", "gh-sleep-88-", "garmin-sleep-2026-02-09-"]
    rows = [_reading(f"{r}{m}", metric, 50 + i, unit, f"2026-02-{3 + 2 * i:02d}T06:00:00Z", source_name=f"Source {i}")
            for i, r in enumerate(records) for m, metric, unit in (("resp", "respiratory_rate", "count/min"), ("hrv", "hrv_rmssd", "ms"))]
    beats = [_reading(f"oura-hr-2026-02-20T08:0{i}:00+00:00", "heart_rate", 60 + i, "count/min", f"2026-02-20T08:0{i}:00Z") for i in range(4)]
    _sent(pid, strap, *rows, *beats)
    raw = _raw(client, pid)
    biometrics.insert_samples(pid, strap, [], deleted_ids=[r["id"] for r in rows if r["id"].endswith("hrv")] + [beats[0]["id"]])
    with db.db() as conn:
        conn.execute("DELETE FROM sample_tombstones")
    assert _bring_in(client, raw, pid)["samples"] == 1      # a heartbeat is a reading by itself
    assert sorted(_stored(pid)) == sorted([r["id"] for r in rows if r["id"].endswith("resp")] + [b["id"] for b in beats])


def test_another_sleep_on_the_same_day_is_added(client):
    pid = _other(client, "First")
    strap = _source(pid, "whoop", "wearable")

    def sleep(name: str, start: str, end: str, hours: float) -> dict[str, Any]:
        return {"id": f"whoop-slp-{name}-total", "metric_type": "sleep_total_duration", "value": hours * 3600, "unit": "s", "start_date": start, "end_date": end, "source_name": "Watch"}
    evening = sleep("2", "2026-02-03T17:00:00Z", "2026-02-03T19:00:00Z", 2)
    _sent(pid, strap, sleep("1", "2026-02-03T08:00:00Z", "2026-02-03T15:00:00Z", 6), evening)
    raw, target = _raw(client, pid), _other(client, "Second")
    _sent(target, _source(target, "whoop", "wearable"), sleep("3", "2026-02-03T08:30:00Z", "2026-02-03T15:00:00Z", 5))
    assert _bring_in(client, raw, target)["samples"] == 1
    assert ("sleep_duration", "2026-02-03", 7.0) in _daily(target)


def test_an_older_sum_doesnt_stand_in_for_what_it_was_the_sum_of(client):
    """A day's total and a night's summary count instead of the readings they're made of, which here say more by now."""
    pid, target = _other(client, "First"), _other(client, "Second")
    _sent(pid, _source(pid), _reading("hx_total", "step_count", 4000, "count", "2026-02-09T08:00:00Z", metadata={"daily_total": True}),
          {**_stage(0, "core", 0, 5), "id": "hx_night", "metric_type": "sleep_total_duration", "metadata": {"day": "2026-02-03"}})
    raw = _raw(client, pid)
    _sent(target, _source(target, kind="device"), *(_reading(f"p{i}", "step_count", 3000, "count", f"2026-02-09T1{i}:00:00Z") for i in range(3)),
          _stage(0, "core", 0, 4), _stage(1, "deep", 4, 8))
    assert {("step_count", "2026-02-09", 9000.0), ("sleep_duration", "2026-02-03", 8.0)} <= set(_daily(target))
    _adds_nothing(client, target, raw)


def test_hours_arent_added_to_a_day_whose_total_is_here(client):
    pid, target = _other(client, "First"), _other(client, "Second")
    _sent(pid, _source(pid), *(_reading(f"hx_{i}", "step_count", 500, "count", f"2026-02-09T1{i}:00:00Z") for i in range(3)))
    raw = _raw(client, pid)
    _sent(target, _source(target), _reading("hx_day", "step_count", 9000, "count", "2026-02-09T08:00:00Z", metadata={"daily_total_if_alone": True}))
    assert _daily(target) == [("step_count", "2026-02-09", 9000.0)]
    _adds_nothing(client, target, raw)


def test_a_days_total_sent_again_from_another_time_zone_stays(client):
    def total(value: int, offset: str) -> None:
        r = client.post("/api/ingest/healthkit-export", headers={"automation-aggregation": "Days"}, json={"data": {"metrics": [
            {"name": "step_count", "units": "count", "data": [{"date": f"2026-02-09 00:00:00 {offset}", "qty": value, "source": "Watch"}]}]}})
        assert r.status_code == 200, r.text
    pid = client.get("/api/profiles").json()["profiles"][0]["id"]
    total(4000, "-0500")
    raw = _raw(client, pid)
    total(9000, "+0100")
    assert _daily(pid) == [("step_count", "2026-02-09", 9000.0)]
    _adds_nothing(client, pid, raw)


def test_what_a_source_is_stays(client):
    pid, phone = _phone(client)
    _sent(pid, phone, _reading("a", "step_count", 1000, "count", device_name="iPhone 15"))
    raw = _raw(client, pid)
    _sent(pid, phone, _reading("b", "step_count", 2000, "count", "2026-02-02T08:00:00Z", device_name="Apple Watch Series 9"))
    assert biometrics.source_kinds(pid) == {"Watch": "watch"}
    _bring_in(client, _rewrite(raw, "samples.ndjson", _each_line(lambda r: {**r, "id": "c", "start_date": "2026-02-03T08:00:00Z", "end_date": "2026-02-03T08:00:00Z"})), pid)
    assert biometrics.source_kinds(pid) == {"Watch": "watch"} and len(_stored(pid)) == 3
    fresh = _other(client, "Second")
    _bring_in(client, raw, fresh)
    assert biometrics.source_kinds(fresh) == {"Watch": "phone"}


def test_an_import_that_was_cut_off_is_finished_by_the_next(client, monkeypatch):
    """Its own first half isn't what was here before."""
    pid, phone = _phone(client)
    _sent(pid, phone, *(_stage(i, "deep" if i % 2 else "core", i, i + 1) for i in range(8)))
    raw, target = _raw(client, pid), _other(client, "Second")
    by_source, insert, calls = exports._by_source, biometrics.insert_samples, []
    monkeypatch.setattr(exports, "_by_source", lambda rows, size: by_source(rows, 3))

    def stops(*args: Any, **kw: Any) -> dict[str, Any]:
        calls.append(1)
        if len(calls) == 2:
            raise OSError("the computer went to sleep")
        return insert(*args, **kw)
    monkeypatch.setattr(biometrics, "insert_samples", stops)
    r = client.post("/api/imports/archive", files={"file": ("archive.zip", raw, "application/zip")}, data={"profile_id": target})
    assert _wait(client, r.json()["job_id"])["status"] == "error" and len(_stored(target)) == 3
    assert _bring_in(client, raw, target)["samples"] == 5
    assert _daily(target) == _daily(pid) and len(_stored(target)) == 8
    assert all("readings_unfinished" not in (c["metadata"] or {}) for c in connections.list_for_profile(target))


# ---------------------------------------------------------------------------
# Whose file is whose
# ---------------------------------------------------------------------------

def _letter(rid: str) -> dict[str, Any]:
    """A note whose file its portal keeps behind a link, so it's stored beside the note and not inside it."""
    return {"resourceType": "DocumentReference", "id": rid, "status": "current", "type": {"text": "Letter"}, "description": f"Letter {rid[:12]}", "date": "2025-02-01T00:00:00Z",
            "content": [{"attachment": {"contentType": "application/pdf", "url": f"Binary/{rid[:5]}", "title": "Letter"}}]}


def _files(pid: str) -> dict[str, list[bytes]]:
    """By the title of the record each is with."""
    out: dict[str, list[bytes]] = {}
    with db.read() as conn:
        for title, data in conn.execute("SELECT r.title, f.data FROM record_files f JOIN clinical_records r ON r.connection_id = f.connection_id "
                                        "AND r.resource_type = f.resource_type AND r.resource_id = f.resource_id WHERE f.profile_id = ?", (pid,)):
            out.setdefault(title, []).append(data)
    return out


def _with_files(pid: str, name: str, ids: list[str], words: str = "") -> str:
    source = sync.import_fhir_resources(pid, name, [{**_letter(i), "description": f"{name} {i[:12]}"} for i in ids])["connection_id"]
    for i in ids:
        record_files.save(pid, source, "DocumentReference", i, "Letter", "application/pdf", pdf_with(f"{name} {i} {words}"))
    return source


def _before_the_index_said_whose(raw: bytes, ids: dict[str, str]) -> bytes:
    """As 1.9.4 and earlier wrote it: the id the record has here, whatever fhir.json calls it."""
    return _rewrite(raw, "documents.json", lambda data: json.dumps([{**{k: v for k, v in item.items() if k != "source"}, "resource_id": ids[item["resource_id"]]}
                                                                    for item in json.loads(data)]).encode())


@pytest.mark.parametrize("old", [False, True], ids=["this version", "1.9.4"])
def test_a_file_comes_with_its_record_whatever_the_records_id(client, old):
    pid, ids = _other(client, "First"), ["plain-1", "with_underscore", "L" * 80]
    _with_files(pid, "Clinic", ids)
    raw = _raw(client, pid)
    if old:
        raw = _before_the_index_said_whose(raw, {exports._fhir_id(i): i for i in ids})
    target = _other(client, "Second")
    out = _bring_in(client, raw, target)
    assert "unread" not in out and out["documents"] == 3
    assert _files(target) == _files(pid) and len(_files(target)) == 3


def test_two_hospitals_files_under_one_id_each_stay_with_their_own(client):
    pid = _other(client, "First")
    _with_files(pid, "North", ["1", "a"]), _with_files(pid, "South", ["1", "b"])
    raw, target = _raw(client, pid), _other(client, "Second")
    assert "unread" not in _bring_in(client, raw, target) and _files(target) == _files(pid)
    # An archive that doesn't say whose is only believed where there's one answer.
    raw, target = _before_the_index_said_whose(raw, {i: i for i in ("1", "a", "b")}), _other(client, "Third")
    assert _bring_in(client, raw, target)["unread"] == "2 documents (Letter, Letter)"
    assert sorted(_files(target)) == ["North a", "South b"]


@pytest.mark.parametrize("inside", [False, True], ids=["beside it", "inside it"])
def test_an_earlier_file_isnt_put_with_a_corrected_report(client, inside):
    def report(status: str, words: str) -> dict[str, Any]:
        pdf = pdf_with(words)
        form = {"contentType": "application/pdf", "title": "report", **({"data": base64.b64encode(pdf).decode()} if inside else {"url": "Binary/r1"})}
        return {"resourceType": "DiagnosticReport", "id": "r1", "status": status, "code": {"text": f"Chemistry {status}"}, "effectiveDateTime": "2026-01-01", "presentedForm": [form]}
    pid, archives = _other(client, "First"), []
    for status in ("preliminary", "corrected"):
        source = sync.import_fhir_resources(pid, "Clinic", [report(status, status)], reuse=connections.find_import(pid, "file:Clinic"))["connection_id"]
        record_files.delete_for_record(source, "DiagnosticReport", "r1")
        record_files.save(pid, source, "DiagnosticReport", "r1", "report", "application/pdf", pdf_with(status))
        archives.append(_raw(client, pid))
    target = _other(client, "Second")
    for raw in (archives[1], archives[0]):
        assert "unread" not in _bring_in(client, raw, target)
        _bring_in(client, raw, pid)
    expected = {"Chemistry corrected": pdf_with("corrected"), "Chemistry preliminary": pdf_with("preliminary")}
    for person in (target, pid):
        assert {title: set(files) for title, files in _files(person).items()} == {title: {pdf} for title, pdf in expected.items()}


def test_a_file_that_was_damaged_joins_its_record_from_a_good_copy(client):
    pid = _other(client, "First")
    source = _with_files(pid, "Clinic", ["a"])
    record_files.save(pid, source, "DocumentReference", "a", "Second page", "application/pdf", pdf_with("page two"))
    raw, target = _raw(client, pid), _other(client, "Second")
    page = next(i["path"] for i in json.loads(zipfile.ZipFile(io.BytesIO(raw)).read("documents.json")) if i["name"] == "Second page")
    from tests.test_damaged_imports import damaged
    first = _bring_in(client, damaged(raw, page), target)
    assert (first["unread"], first["documents"]) == ("1 document (Second page)", 1)
    assert "unread" not in _bring_in(client, raw, target) and _files(target) == _files(pid)
