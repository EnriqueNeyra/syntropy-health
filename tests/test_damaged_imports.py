"""One part of a file that can't be read is left out, counted and named, and everything else is saved."""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from app.core import db
from app.services import imports
from tests.test_archive_import import _raw, _rewrite
from tests.test_data import CLINICAL, EXPORT_XML, _wait
from tests.test_exports import _other, _rich_person
from tests.test_lab_report import save_report
from tests.test_limits import _uploads_when_gone
from tests.test_record_files import pdf_with

EXPORT, FOLDER, ROUTES = "apple_health_export/export.xml", "apple_health_export/clinical-records/", "apple_health_export/workout-routes/"
RUN = """ <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="30" durationUnit="min" sourceName="W"
  startDate="2026-09-20 08:00:00 -0700" endDate="2026-09-20 08:30:00 -0700"><WorkoutRoute><FileReference path="/workout-routes/run.gpx"/></WorkoutRoute></Workout>
</HealthData>"""
WITH_ROUTE = EXPORT_XML.replace("</HealthData>", RUN)
BODY_MASS = ' <Record type="HKQuantityTypeIdentifierBodyMass" sourceName="Scale" unit="kg" startDate="2026-09-02 08:00:00 -0700" value="67.6"/>\n'
GPX = "<gpx><trk><trkseg>" + "".join(f'<trkpt lat="37.{i}" lon="-122.{i}"><ele>1</ele></trkpt>' for i in range(10, 40)) + "</trkseg></trk></gpx>"


def zipped(members: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in members.items():
            z.writestr(name, body)
    return buf.getvalue()


def damaged(raw: bytes, name: str, at: float = 0) -> bytes:
    """The zip as a bad copy leaves it: some bytes of one file wrong, ``at`` how far into it."""
    info = zipfile.ZipFile(io.BytesIO(raw)).getinfo(name)
    start = info.header_offset + 30 + len(name.encode()) + int(info.compress_size * at)
    out = bytearray(raw)
    for i in range(start, start + 12):
        out[i] ^= 0xFF
    return bytes(out)


def one_bit(raw: bytes, name: str, was: bytes, now: bytes) -> bytes:
    """The zip with one bit of a file wrong, where that makes ``was`` read as ``now``: kept unpacked, so it's plain to see."""
    assert sum(bin(a ^ b).count("1") for a, b in zip(was, now)) == 1 and len(was) == len(now)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as plain:
        for info in z.infolist():
            plain.writestr(info.filename, z.read(info))
        assert z.read(name).count(was) >= 1
    raw = out.getvalue()
    at = raw.index(was, zipfile.ZipFile(out).getinfo(name).header_offset)
    return raw[:at] + now + raw[at + len(was):]


def bring(client, kind: str, raw: bytes, pid: str = "") -> dict:
    r = client.post(f"/api/imports/{kind}", files={"file": ("export.zip", raw, "application/zip")}, data={"profile_id": pid} if pid else {})
    assert r.status_code == 200, r.text
    job = _wait(client, r.json()["job_id"])
    assert _uploads_when_gone() == []
    return job


def _count(table: str) -> int:
    with db.read() as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# ---------------------------------------------------------------------------
# An Apple Health export
# ---------------------------------------------------------------------------

def _export(**more: str) -> dict[str, str]:
    return {EXPORT: WITH_ROUTE, FOLDER + "Observation-1.json": json.dumps(CLINICAL),
            FOLDER + "Observation-2.json": json.dumps({**CLINICAL, "id": "ah-obs-2", "note": [{"text": "a longer note " * 5}]}), ROUTES + "run.gpx": GPX, **more}


@pytest.mark.parametrize("name, saved", [(FOLDER + "Observation-2.json", (4, 1, 1, 30)), (ROUTES + "run.gpx", (4, 1, 2, 0))], ids=["health record", "route"])
def test_a_damaged_file_beside_an_export_is_only_that_file_lost(client, name, saved):
    job = bring(client, "apple-health", damaged(zipped(_export()), name))
    assert job["status"] == "completed", job
    assert job["result"]["unread"] == f"1 file ({name.rsplit('/', 1)[-1]})" and "skipped_files" not in job["result"]
    with db.read() as conn:
        route = conn.execute("SELECT route_json FROM workouts").fetchone()[0]
    assert (_count("biometric_samples"), _count("workouts"), _count("clinical_records"), len(json.loads(route or "[]"))) == saved


def test_health_record_files_that_arent_are_named(client):
    cut = {FOLDER + f"Cut-{i}.json": '{"resourceType": "Observ' for i in range(4)}
    job = bring(client, "apple-health", zipped(_export(**cut, **{FOLDER + "Empty.json": "{}"})))
    assert job["result"]["unread"] == "5 files (Cut-0.json, Cut-1.json, Cut-2.json and 2 more)"
    assert _count("clinical_records") == 2 and _count("biometric_samples") == 4


def test_a_whole_export_names_nothing(client):
    assert "unread" not in bring(client, "apple-health", zipped(_export()))["result"]


DAMAGED = "This zip file is damaged. Copy it again, or export from the Health app again."


@pytest.mark.parametrize("damage", [lambda raw: damaged(raw, EXPORT), lambda raw: damaged(raw, EXPORT, at=0.5),
                                    lambda raw: one_bit(raw, EXPORT, b'value="67.6"', b'value="27.6"')], ids=["unreadable", "part way", "one bit"])
def test_no_reading_comes_from_a_damaged_export_and_a_good_copy_brings_them_all(client, damage):
    """One wrong bit can make a 6 a 2 with everything still readable, and its reading would then stay beside the right one."""
    rows = "".join(f' <Record type="HKQuantityTypeIdentifierHeartRate" sourceName="W" unit="count/min" startDate="2026-09-01 08:{m:02d}:00 -0700" value="{60 + m}"/>\n'
                   for m in range(60))
    good = zipped(_export(**{EXPORT: WITH_ROUTE.replace("</HealthData>", rows + BODY_MASS + "</HealthData>")}))
    job = bring(client, "apple-health", damage(good))
    assert job["status"] == "completed" and job["result"]["warning"] == DAMAGED and job["result"]["unread"] == "1 file (export.xml)", job
    assert (_count("biometric_samples"), _count("workouts"), _count("clinical_records")) == (0, 0, 2)
    again = bring(client, "apple-health", good)["result"]
    assert "warning" not in again and "unread" not in again
    assert (_count("biometric_samples"), _count("workouts"), _count("clinical_records")) == (65, 1, 2)
    with db.read() as conn:
        assert [r[0] for r in conn.execute("SELECT value FROM biometric_samples WHERE metric_type = 'body_mass' AND start_date LIKE '2026-09-02%'")] == [67.6]


def test_a_damaged_export_with_nothing_else_in_it_is_refused_in_words(client):
    job = bring(client, "apple-health", damaged(zipped({EXPORT: EXPORT_XML}), EXPORT))
    assert (job["status"], job["error"]) == ("error", DAMAGED)


def test_a_route_or_record_that_is_damaged_says_to_copy_the_file_again(client):
    """And one that only isn't a health record doesn't: another copy would be the same."""
    raw = zipped(_export(**{FOLDER + "Empty.json": "{}"}))
    assert "warning" not in bring(client, "apple-health", raw)["result"]
    assert bring(client, "apple-health", damaged(raw, ROUTES + "run.gpx"))["result"]["warning"] == DAMAGED


def test_what_couldnt_be_read_is_said_in_a_few_words():
    assert imports.counted(1, "file", ["a"]) == "1 file (a)"
    assert imports.counted(1200, "sample") == "1,200 samples"
    assert imports.counted(5, "journal entry", many="journal entries") == "5 journal entries"
    assert imports.counted(5, "line", map(str, (3, 6, 9, 12, 15))) == "5 lines (3, 6, 9 and 2 more)"


# ---------------------------------------------------------------------------
# A FHIR file with a resource on each line
# ---------------------------------------------------------------------------

def _line(rid: str, day: int, text: str = "Glucose") -> str:
    return json.dumps({"resourceType": "Observation", "id": rid, "status": "final", "code": {"text": text}, "effectiveDateTime": f"2025-01-0{day}",
                       "valueQuantity": {"value": 80 + day, "unit": "mg/dL"}}, ensure_ascii=False)


def _fhir(client, body: str) -> dict:
    r = client.post("/api/imports/fhir", files={"file": ("bulk.ndjson", body.encode(), "application/json")})
    return {"status": r.status_code, **r.json()}


def test_lines_that_cant_be_read_are_counted_and_the_rest_saved(client):
    lines = ["", *(_line(f"o{i}", i) for i in range(1, 6))]
    lines[2], lines[4] = lines[2][:-10], "[" * 200_000
    res = _fhir(client, "\n".join(lines))
    assert (res["status"], res["inserted"], res["warnings"]) == (200, 3, ["Couldn't be read: 2 lines (3, 5)."])


def test_a_line_separator_inside_a_note_doesnt_end_its_line(client):
    res = _fhir(client, "\r\n".join([_line("a", 1, "Glucose\u2028fasting"), _line("b", 2, "Glucose\x85random")]))
    assert (res["inserted"], res["warnings"]) == (2, [])


def test_a_file_nested_far_too_deep_is_refused_in_words(client):
    res = _fhir(client, "[" * 200_000)
    assert res["status"] == 400 and "couldn't be read" in res["detail"]


# ---------------------------------------------------------------------------
# An archive
# ---------------------------------------------------------------------------

def _archive(client) -> bytes:
    pid = _rich_person(client)
    entry = {"title": "Letter", "date": "2024-03-04", "kind": "Letter or referral", "profile_id": pid}
    made = client.post("/api/documents", files={"file": ("letter.pdf", pdf_with("Dear reader"), "application/pdf")}, data={"entry": json.dumps(entry)})
    assert made.status_code == 200, made.text
    return _raw(client, pid)


def _rows(pid: str, table: str) -> list:
    with db.read() as conn:
        return [tuple(r) for r in conn.execute(f"SELECT * FROM {table} WHERE profile_id = ?", (pid,))]


def _figures(pid: str) -> list:
    """What a person ends up with, without the ids and times that differ from one import to the next."""
    columns = {"biometric_samples": "metric_type, value, unit, start_date, source_name, flag", "biometric_daily": "day, metric_type, source_name, value",
               "workouts": "start_date, step_count, route_json", "health_events": "name, start_date, note", "chats": "title, messages_json",
               "clinical_records": "resource_type, resource_id, title", "record_files": "resource_id, name, sha256"}
    with db.read() as conn:
        return [sorted(map(repr, map(tuple, conn.execute(f"SELECT {c} FROM {t} WHERE profile_id = ?", (pid,))))) for t, c in columns.items()]


def _only(raw: bytes, kind: str) -> str:
    """The part of an archive that holds one kind of thing."""
    names = zipfile.ZipFile(io.BytesIO(raw)).namelist()
    return {"records": "fhir.json", "documents": next(n for n in names if n.startswith("documents/"))}.get(kind) \
        or next(n for n in names if n in (f"{kind}.ndjson", f"{kind}.json"))


HELD = {"samples": 5, "workouts": 1, "journal": 1, "goals": 1, "chats": 1, "documents": 1}


@pytest.mark.parametrize("kind, said", [("samples", "5 samples"), ("workouts", "1 workout"), ("journal", "1 journal entry"), ("goals", "1 goal"),
                                        ("chats", "1 conversation"), ("documents", "1 document (letter.pdf)"),
                                        ("records", "2 health records, 1 document (letter.pdf)")])
def test_a_damaged_part_of_an_archive_is_only_that_part_lost(client, kind, said):
    raw, target = _archive(client), _other(client, "Second")
    job = bring(client, "archive", damaged(_rewrite(raw, "", bytes), _only(raw, kind)), target)
    assert job["status"] == "completed", job
    assert job["result"]["unread"] == said
    lost = {kind, "documents"} if kind == "records" else {kind}
    assert {k: job["result"][k] for k in HELD} == {k: 0 if k in lost else n for k, n in HELD.items()}
    assert job["result"].get("clinical", {}).get("inserted", 0) == (0 if kind == "records" else 2)


# One bit of each part, as it would read with that bit wrong.
BITS = {"samples": (b'"value":12.0', b'"value":32.0', "5 samples"), "workouts": (b'"step_count":500', b'"step_count":700', "1 workout"),
        "journal": (b"NOTEZEBRA", b"NOTEZEBRC", "1 journal entry"), "goals": (b"9123", b"1123", "1 goal"), "chats": (b"CHATZEBRA", b"CHATZEBRC", "1 conversation"),
        "records": (b"Lisinopril", b"Lisinoprim", "2 health records, 1 document (letter.pdf)"), "documents": (b"Dear reader", b"Dear seader", "1 document (letter.pdf)")}


@pytest.mark.parametrize("kind", BITS)
def test_one_wrong_bit_leaves_out_the_whole_part_and_a_good_copy_brings_it(client, kind):
    raw, target = _archive(client), _other(client, "Second")
    was, now, said = BITS[kind]
    first = bring(client, "archive", one_bit(raw, _only(raw, kind), was, now), target)["result"]
    assert (first["unread"], first["warning"]) == (said, "This archive is damaged. Copy the file again, or download it again.")
    lost = {kind, "documents"} if kind == "records" else {kind}
    assert {k: first[k] for k in HELD} == {k: 0 if k in lost else n for k, n in HELD.items()}
    second = bring(client, "archive", raw, target)["result"]
    assert "unread" not in second and "warning" not in second
    assert {k: first[k] + second[k] for k in HELD if k != "documents"} == {k: n for k, n in HELD.items() if k != "documents"}
    everything = json.dumps([[tuple(map(str, r)) for r in _rows(target, t)] for t in ("biometric_samples", "workouts", "health_events", "chats", "clinical_records", "record_files")])
    assert now.decode() not in everything
    fresh = _other(client, "Third")
    bring(client, "archive", raw, fresh)
    assert _figures(target) == _figures(fresh)


def test_one_wrong_bit_in_the_list_of_documents_or_the_corrections(client):
    raw, target = _archive(client), _other(client, "Second")
    raw = _rewrite(raw, "corrections.json", lambda _: json.dumps([{"dedup_key": "med|x", "state": "not_taking", "note": "stopped"}]).encode())
    raw = _rewrite(raw, "manifest.json", lambda m: m.replace(b'"corrections": 0', b'"corrections": 1'))
    out = bring(client, "archive", one_bit(raw, "documents.json", b"letter.pdf", b"letter.pdg"), target)["result"]
    assert (out["unread"], out["documents"], out["corrections"]) == ("1 document", 0, 1)
    out = bring(client, "archive", one_bit(raw, "corrections.json", b"stopped", b"stoqped"), _other(client, "Third"))["result"]
    assert (out["unread"], out["documents"], "corrections" in out) == ("1 correction", 1, False)


def test_a_part_gone_from_an_archive_is_missed(client):
    """Its name damaged, in the list of files a zip ends with."""
    raw, target = _archive(client), _other(client, "Second")
    out = bring(client, "archive", raw[:(at := raw.rindex(b"samples.ndjson"))] + b"sbmples" + raw[at + 7:], target)["result"]
    assert out["unread"] == "5 samples" and "damaged" in out["warning"] and out["workouts"] == 1


def test_lines_missing_from_an_archive_are_counted_against_its_manifest(client):
    raw, target = _archive(client), _other(client, "Second")
    cut = _rewrite(raw, "samples.ndjson", lambda data: b"\n".join(line[:20] if i % 2 else line for i, line in enumerate(data.splitlines())))
    result = bring(client, "archive", cut, target)["result"]
    assert (result["samples"], result["unread"], result["workouts"]) == (3, "2 samples", 1)


def test_a_whole_archive_says_nothing_was_unread_the_second_time_either(client):
    raw, target = _archive(client), _other(client, "Second")
    assert save_report(client).status_code == 200       # a lab report's own file finds its record too
    mine = bring(client, "archive", _raw(client, client.get("/api/profiles").json()["profiles"][0]["id"]), _other(client, "Third"))["result"]
    assert mine["documents"] == 1 and "unread" not in mine
    first, again = bring(client, "archive", raw, target)["result"], bring(client, "archive", raw, target)["result"]
    assert "unread" not in first and "unread" not in again
    assert {k: first[k] for k in HELD} == HELD and again["samples"] == 0


def test_an_archive_with_its_first_page_damaged_says_so(client):
    raw, target = _archive(client), _other(client, "Second")
    job = bring(client, "archive", damaged(raw, "manifest.json"), target)
    assert job["status"] == "error" and "damaged" in job["error"]


# ---------------------------------------------------------------------------
# Figures and dates that can't be
# ---------------------------------------------------------------------------

def test_a_record_dated_year_1_doesnt_stop_an_export(client):
    none = ' <Record type="HKQuantityTypeIdentifierHeartRate" sourceName="W" unit="count/min" startDate="0001-01-01 00:00:00 +0900" value="60"/>\n</HealthData>'
    job = bring(client, "apple-health", zipped({EXPORT: WITH_ROUTE.replace("</HealthData>", none)}))
    assert job["status"] == "completed", job
    assert (_count("biometric_samples"), _count("workouts")) == (4, 1)


def test_a_route_point_nowhere_is_left_out(client):
    odd = GPX.replace("<trkseg>", '<trkseg><trkpt lat="nan" lon="-122.1"/><trkpt lat="37.1" lon="inf"/><trkpt lat="37.1" lon="-122.1"><ele>nan</ele></trkpt>')
    bring(client, "apple-health", zipped(_export(**{ROUTES + "run.gpx": odd})))
    with db.read() as conn:
        run = conn.execute("SELECT id FROM workouts").fetchone()[0]
    page = client.get(f"/api/biometrics/workouts/{run}")
    assert page.status_code == 200 and len(page.json()["route"]) == 31 and page.json()["route"][0]["alt"] is None


def test_a_figure_without_end_is_left_out_of_a_workout(client):
    raw, target = _archive(client), _other(client, "Second")
    endless = _rewrite(raw, "workouts.ndjson", lambda data: data.replace(b'"distance_m":', b'"distance_m":1e999,"was":').replace(b'"distance_m": ', b'"distance_m": 1e999, "was": '))
    assert b"1e999" in zipfile.ZipFile(io.BytesIO(endless)).read("workouts.ndjson")
    assert bring(client, "archive", endless, target)["result"]["workouts"] == 1
    with db.read() as conn:
        assert conn.execute("SELECT distance_m FROM workouts WHERE profile_id = ?", (target,)).fetchone()[0] is None
    assert client.get("/api/biometrics/training", params={"profile": target}).status_code == 200


@pytest.mark.parametrize("name", ["export." + "x" * 300, "export.xml", "export"])
def test_an_export_can_have_any_name(client, name):
    raw = EXPORT_XML.encode() if name.endswith(".xml") else zipped(_export())
    r = client.post("/api/imports/apple-health", files={"file": (name, raw, "application/zip")})
    assert r.status_code == 200 and _wait(client, r.json()["job_id"])["status"] == "completed"
    assert _count("biometric_samples") == 4
