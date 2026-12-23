"""An archive brought back in: every figure as it was kept, whichever version made the archive, and nothing here changed."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any, Callable

import pytest

from app.core import db
from app.store import activity, biometrics, connections, records
from tests.test_exports import _bring_in, _bundle, _import, _other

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
