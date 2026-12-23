"""An archive brought back in: every figure as it was kept, whichever version made the archive, and the newer of two versions stands."""

from __future__ import annotations

import base64
import io
import json
import time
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


def _made(raw: bytes, hours_ago: float) -> bytes:
    """As if the archive had been made then."""
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours_ago * 3600))
    return _rewrite(raw, "manifest.json", lambda data: json.dumps({**json.loads(data), "created_at": at}).encode())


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


def test_a_value_an_earlier_version_brought_in_wrong_is_corrected_by_a_new_archive(client):
    pid = _other(client, "First")
    biometrics.insert_samples(pid, _source(pid), [_reading("a", "blood_alcohol_content", 0.0004, "%")])
    raw, target = _raw(client, pid), _other(client, "Second")
    _bring_in(client, raw, target)
    with db.db() as conn:
        conn.execute("UPDATE biometric_samples SET value = 4, created_at = ? WHERE profile_id = ?", (time.time() - 3600, target))
    assert _bring_in(client, _made(raw, 2), target)["newer_here"] == 1 and _stored(target) == {"a": (4, "%")}
    assert _bring_in(client, _made(raw, 0), target)["updated"] == 1 and _stored(target) == {"a": (0.04, "%")}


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
# The newer of two versions stands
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
    raw = _made(_raw(client, pid), 1)
    biometrics.insert_samples(pid, source, [{**steps, "value": 9000}])
    activity.insert_workouts(pid, source, [{**WORKOUT, "distance_m": 5000}])
    activity.insert_events(pid, source, [{**EVENT, "value_label": "Severe"}])
    before = _everything(pid)
    result = _bring_in(client, raw, pid)
    assert _everything(pid) == before
    assert (result["samples"], result["workouts"], result["journal"], result["updated"], result["newer_here"]) == (0, 0, 0, 0, 3)
    # What was deleted here since comes back, and only that.
    with db.db() as conn:
        conn.execute("DELETE FROM workouts WHERE profile_id = ?", (pid,))
    assert _bring_in(client, raw, pid)["workouts"] == 1


def test_an_older_archive_leaves_health_records_and_who_they_are_about(client):
    def file(name: str, value: float) -> dict:
        return _bundle({"resourceType": "Patient", "id": "p", "name": [{"text": "Alex Rivera"}], "birthDate": "1980-01-01", "address": [{"city": name}]},
                       {"resourceType": "Medication", "id": "m", "code": {"text": name}},
                       {"resourceType": "Observation", "id": "o", "status": "final", "code": {"text": "Glucose"}, "effectiveDateTime": "2026-01-01",
                        "subject": {"reference": "Patient/p"}, "valueQuantity": {"value": value, "unit": "mg/dL"}})

    first, target = _other(client, "First"), _other(client, "Second")
    _import(client, file("Older", 90), first)
    older = _made(_raw(client, first), 2)
    source = connections.list_for_profile(first, "import")[0]["id"]
    with db.db() as conn:       # the same source, as a later archive has it
        for table in ("clinical_records", "patient_identities", "fhir_references"):
            conn.execute(f"UPDATE {table} SET raw_json = replace(raw_json, 'Older', 'Newer') WHERE connection_id = ?", (source,))
        conn.execute("UPDATE patient_identities SET address_json = replace(address_json, 'Older', 'Newer') WHERE connection_id = ?", (source,))
    _bring_in(client, _made(_raw(client, first), 1), target)
    made = connections.list_for_profile(target, "import")[0]["id"]

    def held() -> list:
        with db.read() as conn:
            return [[tuple(r) for r in conn.execute(f"SELECT * FROM {table} WHERE connection_id = ?", (made,))]
                    for table in ("clinical_records", "patient_identities", "fhir_references")]
    before = held()
    assert "Newer" in str(before) and "Older" not in str(before)
    result = _bring_in(client, older, target)
    assert (result["clinical"]["inserted"], result["newer_here"]) == (0, 2)      # the patient and the medication
    assert held() == before and len(records.list_records(target)["items"]) == 1
    third = _other(client, "Third")
    for raw in (older, _made(_raw(client, first), 1)):
        _bring_in(client, raw, third)
    with db.read() as conn:
        assert conn.execute("SELECT address_json FROM patient_identities WHERE profile_id = ?", (third,)).fetchone()[0] == '["Newer"]'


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
# What counts as the same thing
# ---------------------------------------------------------------------------

NIGHT, SERIES = "hc-0f6b1b5e-1111-4222-8333-444455556666-", "hc-1f6b1b5e-1111-4222-8333-444455556666-"


def _stage(n: int, kind: str, start: int, end: int, night: str = NIGHT) -> dict[str, Any]:
    """From ``start`` to ``end``, in hours after 22:00."""
    at = [f"2026-02-0{2 + (22 + h) // 24}T{(22 + h) % 24:02d}:00:00Z" for h in (start, end)]
    return {"id": f"{night}{n}", "metric_type": f"sleep_analysis_{kind}", "value": (end - start) * 3600, "unit": "s", "start_date": at[0], "end_date": at[1],
            "source_name": "Watch"}


def _summary(name: str, day: int = 9, start: str = "00", end: str = "08", **hours: float) -> list[dict[str, Any]]:
    """A sleep as a ring sums it up. A nap is one row, under a name of its own."""
    return [{"id": name if m == "sleep_nap" else f"{name}-{m}", "metric_type": m, "value": h * 3600, "unit": "s", "start_date": f"2026-02-{day:02d}T{start}:00:00Z",
             "end_date": f"2026-02-{day:02d}T{end}:00:00Z", "source_name": "Watch", "metadata": {"day": f"2026-02-{day:02d}"}} for m, h in hours.items()]


def _total(rid: str, value: int, at: str = "2026-02-12T08:00:00Z", **more: Any) -> dict[str, Any]:
    return _reading(rid, "step_count", value, "count", at, metadata={"daily_total": True, "day": at[:10]}, **more)


def _archive(client, pid: str, hours_ago: float, *rows: dict[str, Any]) -> bytes:
    """Of someone who has these and nothing else."""
    with db.db() as conn:
        conn.execute("DELETE FROM biometric_samples WHERE profile_id = ?", (pid,))
    source = next((c["id"] for c in connections.list_for_profile(pid)), None) or _source(pid)
    biometrics.insert_samples(pid, source, list(rows))
    biometrics.rebuild_daily(pid)
    return _made(_raw(client, pid), hours_ago)


def _nap(name: str, start: str, end: str) -> list[dict[str, Any]]:
    return _summary(name, start=start, end=end, sleep_nap=int(end) - int(start))


def _beats(n: int) -> list[dict[str, Any]]:
    return [_reading(f"{SERIES}{i}", "heart_rate", 60 + i, "count/min", f"2026-02-03T10:0{i}:00Z") for i in range(n)]


# What a source had at noon, and what it had of the same in the evening.
CHANGES = {
    "a reading": ([_reading("a", "step_count", 3000, "count")], [_reading("a", "step_count", 9000, "count")]),
    "a record with more parts": (_beats(2), _beats(5)),
}


@pytest.mark.parametrize("noon, evening", CHANGES.values(), ids=CHANGES)
def test_the_newer_of_two_archives_stands_whichever_comes_first(client, noon, evening):
    source = _other(client, "First")
    older, newer = _archive(client, source, 5, *noon), _archive(client, source, 1, *evening)
    for order in ((older, newer), (newer, older)):
        pid = _other(client, "Second")
        first, second, again = (_bring_in(client, raw, pid) for raw in (*order, order[1]))
        assert set(_stored(pid)) == {r["id"] for r in evening} and _daily(pid) == _daily(source)
        assert first["newer_here"] == 0 and (again["samples"], again["updated"]) == (0, 0)
        assert sum(c["sample_count"] for c in connections.list_for_profile(pid)) == len(evening)
        if order[1] is newer:
            assert (second["updated"] or second["samples"]) and not second["newer_here"]
        else:
            assert (second["samples"], second["updated"], second["newer_here"]) == (0, 0, len([r for r in noon if r not in evening]))


NIGHTS = _summary("oura-n", sleep_total_duration=8), _summary("oura-m", start="01", end="07", sleep_total_duration=6)
ALONGSIDE = {
    "a day's total beside single readings": ([_reading("a", "step_count", 500, "count", "2026-02-12T09:00:00Z")], [_total("t", 9000)], ("step_count", "2026-02-12", 9000)),
    "a night's summary beside its stages": ([_stage(0, "core", 0, 4)], _summary("oura-n", 3, "00", "06", sleep_total_duration=7.5), ("sleep_duration", "2026-02-03", 7.5)),
    "a second sleep that day": (_summary("oura-n", sleep_total_duration=6), _summary("oura-m", start="17", end="19", sleep_total_duration=2), ("sleep_duration", "2026-02-09", 8)),
    "another nap": (_nap("oura--nap-a", "11", "12"), _nap("oura--nap-b", "13", "15"), ("sleep_nap", "2026-02-09", 3)),
    "a nap up to the night": (_nap("oura--nap-a", "00", "02"), _summary("oura-n", start="02", sleep_total_duration=6), ("sleep_duration", "2026-02-09", 6)),
    "a nap that reaches into the night": (_nap("oura--nap-a", "00", "03"), _summary("oura-n", start="02", sleep_total_duration=6), ("sleep_nap", "2026-02-09", 3)),
    "a nap that ends when the night does": (_nap("oura--nap-a", "06", "08"), _summary("oura-n", sleep_total_duration=8), ("sleep_nap", "2026-02-09", 2)),
    "a night its maker worked out again": (_summary("oura-n", sleep_total_duration=8), _summary("oura-m", end="07", sleep_total_duration=7), ("sleep_duration", "2026-02-09", 15)),
    "two rings under one name": (*NIGHTS, ("sleep_duration", "2026-02-09", 14)),
    "the day by two rings under one name": ([_total("oura-p-steps", 4000)], [_total("oura-q-steps", 5000)], ("step_count", "2026-02-12", 9000)),
    "entries an app labels with their day": ([_total("p", 4000)], [_total("q", 5000)], ("step_count", "2026-02-12", 9000)),
}


def _an_hour_ago(pid: str, rows: list[dict[str, Any]]) -> str:
    phone = _source(pid, "ios", "device")
    biometrics.insert_samples(pid, phone, rows)
    with db.db() as conn:
        conn.execute("UPDATE biometric_samples SET created_at = created_at - 3600 WHERE profile_id = ?", (pid,))
    return phone


@pytest.mark.parametrize("here, comes, day", ALONGSIDE.values(), ids=ALONGSIDE)
def test_what_has_another_id_comes_in_and_nothing_goes(client, here, comes, day):
    for hours_ago in (5, 0):
        pid = _other(client, "Has some")
        _an_hour_ago(pid, here)
        before = _rows(pid)
        result = _bring_in(client, _archive(client, _other(client, "Other"), hours_ago, *comes), pid)
        assert (result["samples"], result["updated"], result["newer_here"]) == (len(comes), 0, 0)
        assert day in _daily(pid) and set(before) < set(_rows(pid))


def test_the_parts_a_record_had_before_stay(client):
    was = [_stage(0, "core", 0, 1), _stage(1, "deep", 1, 3), _stage(2, "rem", 3, 5), _stage(3, "core", 5, 8)]
    pid = _other(client, "Has some")
    _an_hour_ago(pid, was)
    before = _stored(pid)
    result = _bring_in(client, _archive(client, _other(client, "Other"), 0, _stage(0, "core", 0, 4), _stage(1, "deep", 4, 8)), pid)
    assert (result["samples"], result["updated"], result["newer_here"]) == (0, 2, 0)
    assert _stored(pid) == {**before, f"{NIGHT}0": (4 * 3600, "s"), f"{NIGHT}1": (4 * 3600, "s")}


def test_a_night_an_app_wrote_twice_is_as_long_as_before(client):
    """First cut short, then whole under a new id. Each server keeps the stages both have under the one that came first."""
    short, whole = ([_stage(i, "deep" if i % 2 else "core", i, i + 1, record) for i in range(n)] for record, n in ((SERIES, 5), (NIGHT, 8)))
    pid = _other(client, "Has some")
    _an_hour_ago(pid, [*whole, *short])
    before, days = _rows(pid), _daily(pid)
    assert ("sleep_duration", "2026-02-03", 8) in days
    for hours_ago in (5, 0):
        raw = _archive(client, _other(client, "Other"), hours_ago, *short, *whole)
        assert _bring_in(client, raw, pid)["samples"] == 0 and _rows(pid) == before and _daily(pid) == days


@pytest.mark.parametrize("says", ["2126-02-01T08:00:00Z", "9999-12-31T23:59:59-14:00", "", "yesterday", None, 5, ["2026-02-01"]])
def test_an_archive_is_never_from_later_than_now_and_from_now_if_it_doesnt_say(client, says):
    pid = _other(client, "First")
    phone = _source(pid, "ios", "device")
    steps = _reading("s1", "step_count", 3000, "count")
    biometrics.insert_samples(pid, phone, [steps])
    raw = _rewrite(_raw(client, pid), "manifest.json", lambda data: json.dumps({**json.loads(data), "created_at": says}).encode())
    _an_hour_ago(pid, [{**steps, "value": 2000}])
    start = time.time()
    assert _bring_in(client, raw, pid)["updated"] == 1
    assert start <= _stored(pid, "updated_at")["s1"][0] <= time.time()
    biometrics.insert_samples(pid, phone, [{**steps, "value": 9000}])
    assert _stored(pid)["s1"][0] == 9000 and _bring_in(client, _made(raw, 1), pid)["newer_here"] == 1


def test_a_day_sent_again_from_another_time_zone_counts_as_its_newer_total(client):
    for hours_ago, day in ((5, 4000), (0, 9000)):
        pid = _other(client, "Has some")
        _an_hour_ago(pid, [_total("hx_a_1", 4000)])
        _bring_in(client, _archive(client, _other(client, "Other"), hours_ago, _total("hx_a_2", 9000, "2026-02-12T03:00:00Z")), pid)
        assert _daily(pid) == [("step_count", "2026-02-12", day)] and len(_stored(pid)) == 2


def test_a_record_isnt_taken_for_another_phones_that_has_some_of_the_same(client):
    """Health Connect on each phone gives what a watch sent it an id of its own."""
    pid = _other(client, "Has some")
    _an_hour_ago(pid, _beats(5))
    theirs = [{**b, "id": b["id"].replace(SERIES, NIGHT)} for b in _beats(3)]
    result = _bring_in(client, _archive(client, _other(client, "Other"), 0, *theirs), pid)
    assert (result["samples"], result["updated"]) == (0, 0) and len(_stored(pid)) == 5


def test_a_record_the_archive_has_partly_under_another_phones_stays_whole(client):
    """Its server kept what the first phone sent, and of the second's only what that didn't have."""
    stages = [_stage(0, "core", 0, 1), _stage(1, "deep", 1, 3), _stage(2, "rem", 3, 5), _stage(3, "core", 5, 8), _stage(4, "deep", 8, 9)]
    theirs = [{**s, "id": s["id"].replace(NIGHT, SERIES)} for s in stages[:3]]
    pid, other = _other(client, "Has it whole"), _other(client, "Other")
    _an_hour_ago(pid, stages)
    before, days = _rows(pid), _daily(pid)
    raw = _archive(client, other, 0, *theirs, *stages)
    assert set(_stored(other)) == {s["id"] for s in (*theirs, *stages[3:])}
    for _ in range(2):
        result = _bring_in(client, raw, pid)
        assert (result["samples"], result["updated"]) == (0, 0) and _daily(pid) == days
        assert [r[:2] for r in _rows(pid)] == [r[:2] for r in before]


@pytest.mark.parametrize("since", ["sent more", "deleted it"])
def test_what_the_other_phone_did_since_takes_nothing_from_a_record(client, since):
    stages = [_stage(0, "core", 0, 1), _stage(1, "deep", 1, 3), _stage(2, "rem", 3, 5), _stage(3, "core", 5, 8), _stage(4, "deep", 8, 9)]
    theirs = [{**s, "id": s["id"].replace(NIGHT, SERIES)} for s in [*stages, _stage(5, "rem", 9, 10)]]
    pid = _other(client, "Has it whole")
    phone = _an_hour_ago(pid, stages)
    raw = _archive(client, _other(client, "Other"), 0.5, *theirs[:3], *stages)
    if since == "sent more":
        biometrics.insert_samples(pid, phone, theirs)
    else:
        biometrics.delete_from_phone(pid, [{"id": SERIES[3:-1]}])
    before, days = _stored(pid), _daily(pid)
    assert len(before) == (6 if since == "sent more" else 5)
    for _ in range(2):
        _bring_in(client, raw, pid)
        assert _stored(pid) == before and _daily(pid) == days


@pytest.mark.parametrize("hours_ago", [2, 0], ids=["older", "newer"])
@pytest.mark.parametrize("elsewhere", [True, False], ids=["another server", "the same server"])
def test_what_an_earlier_version_brought_in_under_the_archives_ids_is_found(client, elsewhere, hours_ago):
    """Up to 1.9.4 an id that kept two people apart where the archive was made (x@person) was stored here as it was."""
    first, source, pid = (_other(client, name) for name in ("First", "Second", "Third"))
    steps, workout = _reading("s1", "step_count", 3000, "count"), {"id": "w1", "activity_type": "running", "start": AT, "end": "2026-02-01T09:00:00Z",
                                                                    "source_name": "Watch", "distance_m": 1000.0}
    event = {"id": "e1", "event_type": "symptom", "name": "Headache", "start": AT, "source_name": "Watch", "value": 1}
    alcohol, night = _reading("b1", "blood_alcohol_content", 0.0004, "%"), _nap("oura--nap-n", "13", "14")

    def has(who: str, ids: Callable[[str], str], n: int, percent: float) -> None:
        connection = next((c["id"] for c in connections.list_for_profile(who)), None) or _source(who)
        rows = [{**steps, "value": 3000 * n}, {**alcohol, "value": percent / 100}, *night]
        biometrics.insert_samples(who, connection, [{**r, "id": ids(r["id"])} for r in rows])
        activity.store_workouts(who, connection, [{**workout, "id": ids("w1"), "distance_m": 1000.0 * n}])
        activity.store_events(who, connection, [{**event, "id": ids("e1"), "value": n}])

    def kept(who: str) -> tuple:
        with db.read() as conn:
            return (sorted(_stored(who).items()), *([tuple(r) for r in conn.execute(f"SELECT {column} FROM {table} WHERE profile_id = ?", (who,))]
                                                    for table, column in (("workouts", "distance_m"), ("health_events", "value"))))

    has(first, str, 1, 0.04)
    has(source, str, 3, 0.04)
    raw, theirs = _made(_raw(client, source), hours_ago), kept(source)
    with db.db() as conn:
        for table in ("biometric_samples", "workouts", "health_events") if elsewhere else ():
            conn.execute(f"DELETE FROM {table}")
    has(pid, lambda i: f"{i}@{source}", 1, 4)        # 100 times too large, as those versions did
    with db.db() as conn:
        for table in ("biometric_samples", "workouts", "health_events"):
            conn.execute(f"UPDATE {table} SET created_at = created_at - 3600 WHERE profile_id = ?", (pid,))
    before = kept(pid)
    result = _bring_in(client, raw, pid)
    changed = "newer_here" if hours_ago else "updated"
    assert (result["samples"], result["workouts"], result["journal"], result[changed]) == (0, 0, 0, 4)
    assert kept(pid) == (before if hours_ago else theirs) and len(_rows(pid)) == 3
    again = _bring_in(client, raw, pid)
    assert (again["samples"], again["workouts"], again["journal"], again["updated"]) == (0, 0, 0, 0)


def test_what_was_removed_here_under_an_archives_id_stays_removed(client):
    first, source, pid = (_other(client, name) for name in ("First", "Second", "Third"))
    for who in (first, source):
        biometrics.insert_samples(who, _source(who), [_reading("s1", "step_count", 3000, "count")])
    theirs = f"s1@{source}"
    biometrics.insert_samples(pid, _source(pid), [_reading(theirs, "step_count", 3000, "count")])
    assert biometrics.delete_sample(pid, _rows(pid)[0][0])
    biometrics.insert_samples(source, _source(source), [_reading("s1", "step_count", 9000, "count")])
    assert _bring_in(client, _raw(client, source), pid)["samples"] == 0 and not _rows(pid)


def test_a_figure_the_archives_server_didnt_keep_yet_stays(client):
    night = _summary("oura-n", sleep_total_duration=8, sleep_rem=2)
    pid = _other(client, "Has some")
    _an_hour_ago(pid, night)
    result = _bring_in(client, _archive(client, _other(client, "Other"), 0, *_summary("oura-n", sleep_total_duration=7)), pid)
    assert result["updated"] == 1 and _stored(pid, "value / 3600") == {"oura-n-sleep_total_duration": (7,), "oura-n-sleep_rem": (2,)}


def _rows(pid: str) -> list[tuple]:
    with db.read() as conn:
        return sorted(tuple(r) for r in conn.execute("SELECT * FROM biometric_samples WHERE profile_id = ?", (pid,)))


def test_someone_with_the_same_ids_changes_nothing(client):
    """A phone that was first paired to someone else: each has their own rows of the same records."""
    first, pid = _other(client, "First"), _other(client, "Second")
    stages = [_stage(0, "core", 0, 1), _stage(1, "deep", 1, 3), _stage(2, "rem", 3, 5), _stage(3, "core", 5, 8)]
    night, steps = _summary("oura-n", sleep_total_duration=8), _reading("s1", "step_count", 3000, "count")
    _an_hour_ago(first, [*stages, *night, steps])
    theirs, phone = _rows(first), _an_hour_ago(pid, [*stages, *night, steps])
    assert all(r[0].endswith(f"@{pid}") for r in _rows(pid))
    older = _made(_raw(client, pid), 0.5)
    edited = [*[_stage(0, "core", 0, 4), _stage(1, "deep", 4, 8)], *_summary("oura-n", end="07", sleep_total_duration=7), {**steps, "value": 9000}]
    biometrics.insert_samples(pid, phone, edited)
    before, newer = _rows(pid), _raw(client, pid)
    assert len(before) == 4
    result = _bring_in(client, older, pid)      # the four stages, the night and the steps
    assert (result["samples"], result["updated"], result["newer_here"]) == (0, 0, 6) and _rows(pid) == before
    # The other way round: what the archive has is newer.
    third = _other(client, "Third")
    _an_hour_ago(third, [*stages, *night, steps])
    _bring_in(client, newer, third)
    assert _stored(third) == {**_stored(pid), f"{NIGHT}2": (2 * 3600, "s"), f"{NIGHT}3": (3 * 3600, "s")}
    assert _rows(first) == theirs


def test_a_row_is_found_again_when_nobody_else_has_its_id_any_more(client):
    first, pid = _other(client, "First"), _other(client, "Second")
    steps = _reading("s1", "step_count", 3000, "count")
    for person in (first, pid):
        _an_hour_ago(person, [steps])
    raw = _made(_raw(client, pid), 0.5)
    with db.db() as conn:
        conn.execute("DELETE FROM biometric_samples")
    biometrics.insert_samples(pid, _source(pid, "ios", "device"), [{**steps, "value": 9000}])
    assert _bring_in(client, raw, pid)["newer_here"] == 1 and [r[0] for r in _rows(pid)] == ["s1"]


@pytest.mark.parametrize("someone", [False, True], ids=["alone", "someone else has the same ids"])
def test_a_record_deleted_on_the_phone_doesnt_come_back_from_an_archive_made_before(client, someone):
    pid = _other(client, "Second")
    if someone:
        _an_hour_ago(_other(client, "First"), _beats(3))
    phone = _an_hour_ago(pid, _beats(3))
    raw = _raw(client, pid)
    biometrics.delete_from_phone(pid, [{"id": SERIES[:-1]}])
    assert _bring_in(client, _made(raw, 0.5), pid)["samples"] == 0 and _stored(pid) == {}
    biometrics.insert_samples(pid, phone, _beats(2))            # an edited record is deleted first, then sent again
    before = _rows(pid)
    assert _bring_in(client, _made(raw, 0.5), pid)["newer_here"] == 1 and _rows(pid) == before
    target_later = _made(raw, -1)       # an archive from after that has the record as it was sent again
    with db.db() as conn:
        conn.execute("DELETE FROM biometric_samples WHERE profile_id = ?", (pid,))
        conn.execute("UPDATE sample_tombstones SET deleted_at = deleted_at - 60")
    assert _bring_in(client, target_later, pid)["samples"] == 3


def test_an_older_archive_doesnt_bring_back_a_figure_its_record_has_lost(client):
    """Each source's own way of naming the rows one record makes. A heartbeat is a reading by itself."""
    rings = ["oura-0f6b1b5e-1111-4222-8333-444455556666-", "whoop-slp-77-", "gh-sleep-88-", "garmin-sleep-2026-02-09-"]
    resp, hrv = ([_reading(f"{r}{name}", metric, 50 + i, unit, f"2026-02-{3 + 2 * i:02d}T06:00:00Z", source_name=f"Source {i}") for i, r in enumerate(rings)]
                 for name, metric, unit in (("resp", "respiratory_rate", "count/min"), ("hrv", "hrv_rmssd", "ms")))
    beats = [_reading(f"oura-hr-2026-02-20T08:0{i}:00+00:00", "heart_rate", 60 + i, "count/min", f"2026-02-20T08:0{i}:00Z") for i in range(4)]
    raw, pid = _archive(client, _other(client, "First"), 1, *resp, *hrv, *beats), _other(client, "Second")
    biometrics.insert_samples(pid, _source(pid, "oura", "wearable"), [*resp, *beats[1:]])
    result = _bring_in(client, raw, pid)
    assert (result["samples"], result["newer_here"]) == (1, len(rings))
    assert sorted(_stored(pid)) == sorted(r["id"] for r in (*resp, *beats))


def test_a_night_thats_the_same_under_another_id_is_kept_once(client):
    pid = _other(client, "Second")
    here, there = (_summary(name, sleep_total_duration=8, sleep_rem=2) for name in ("oura-n", "oura-m"))
    _bring_in(client, _archive(client, _other(client, "First"), 5, *here), pid)
    result = _bring_in(client, _archive(client, _other(client, "Third"), 1, *there), pid)
    assert (result["samples"], result["updated"], result["newer_here"]) == (0, 0, 0) and set(_stored(pid)) == {r["id"] for r in here}


def test_what_a_phone_sent_since_the_archive_stays(client):
    pid = _other(client, "First")
    phone = _source(pid, "health_connect", "device")
    biometrics.insert_samples(pid, phone, [*_beats(2), _total("p", 4000)])
    raw = _made(_raw(client, pid), 1)
    biometrics.insert_samples(pid, phone, [*_beats(5), _total("p", 9000)])
    before = _everything(pid)
    assert _bring_in(client, raw, pid)["newer_here"] == 1       # the total: two of the five beats are the same
    assert _everything(pid) == before


def test_an_older_archive_doesnt_say_what_a_source_is(client):
    pid = _other(client, "First")
    phone = _source(pid, "health_connect", "device")
    biometrics.insert_samples(pid, phone, [_reading("a", "step_count", 1000, "count", device_name="iPhone 15")])
    raw = _made(_raw(client, pid), 1)
    biometrics.insert_samples(pid, phone, [_reading("b", "step_count", 2000, "count", "2026-02-02T08:00:00Z", device_name="Apple Watch Series 9")])
    assert biometrics.source_kinds(pid) == {"Watch": "watch"}
    _bring_in(client, _rewrite(raw, "samples.ndjson", _each_line(lambda r: {**r, "id": "c", "start_date": "2026-02-03T08:00:00Z", "end_date": "2026-02-03T08:00:00Z"})), pid)
    assert biometrics.source_kinds(pid) == {"Watch": "watch"} and len(_stored(pid)) == 3
    fresh = _other(client, "Second")
    _bring_in(client, raw, fresh)
    assert biometrics.source_kinds(fresh) == {"Watch": "phone"}


@pytest.mark.parametrize("then", [5, 1], ids=["the same archive", "a newer one"])
def test_an_import_that_was_cut_off_is_finished_by_the_next(client, monkeypatch, then):
    pid = _other(client, "First")
    phone = _source(pid, "health_connect", "device")
    biometrics.insert_samples(pid, phone, [_stage(i, "deep" if i % 2 else "core", i, i + 1) for i in range(8)])
    raw, target = _raw(client, pid), _other(client, "Second")
    by_source, insert, calls = exports._by_source, biometrics.insert_samples, []
    monkeypatch.setattr(exports, "_by_source", lambda rows, size: by_source(rows, 3))

    def stops(*args: Any, **kw: Any) -> dict[str, Any]:
        calls.append(1)
        if len(calls) == 2:
            raise OSError("the computer went to sleep")
        return insert(*args, **kw)
    monkeypatch.setattr(biometrics, "insert_samples", stops)
    r = client.post("/api/imports/archive", files={"file": ("archive.zip", _made(raw, 5), "application/zip")}, data={"profile_id": target})
    assert _wait(client, r.json()["job_id"])["status"] == "error" and len(_stored(target)) == 3
    assert _bring_in(client, _made(raw, then), target)["newer_here"] == 0
    assert _daily(target) == _daily(pid) and len(_stored(target)) == 8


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
    # An archive that doesn't say whose: neither is put with a record it may not belong to, and neither is lost.
    raw, target = _before_the_index_said_whose(raw, {i: i for i in ("1", "a", "b")}), _other(client, "Third")
    for _ in range(2):
        assert "unread" not in _bring_in(client, raw, target)
        found = _files(target)
        assert sorted(found) == ["Letter", "North a", "South b"]
        assert sorted(found["Letter"]) == sorted(pdf_with(f"{name} 1 ") for name in ("North", "South"))


def test_a_record_two_sources_have_keeps_its_file(client):
    """A portal and Apple Health's copy of it, in an archive that doesn't say which of the two the file is from."""
    pid = _other(client, "First")
    _with_files(pid, "Clinic", ["1"])
    sync.import_fhir_resources(pid, "Copy", [{**_letter("1"), "description": "Clinic 1"}])
    raw, target = _before_the_index_said_whose(_raw(client, pid), {"1": "1"}), _other(client, "Second")
    for _ in range(2):
        assert "unread" not in _bring_in(client, raw, target)
        assert _files(target) == {"Clinic 1": [pdf_with("Clinic 1 ")]} and len(records.list_records(target)["items"]) == 2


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
