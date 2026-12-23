"""An archive brought back in: every figure as it was kept, whichever version made the archive, and nothing here changed."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any, Callable

import pytest

from app.core import db
from app.store import biometrics, connections
from tests.test_exports import _bring_in, _other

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
