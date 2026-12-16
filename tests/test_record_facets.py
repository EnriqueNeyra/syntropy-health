"""Narrowing Records and the Timeline: choices made of what's on record, counted as the lists show them, from any provider."""
from __future__ import annotations

from typing import Any

import pytest

from app.connectors import fhir_normalize as fn
from app.core.db import db
from app.store import connections, profiles, record_facets, records


@pytest.fixture()
def pid(client) -> str:
    return profiles.default_profile()["id"]


def _source(pid: str, name: str) -> str:
    return connections.create(profile_id=pid, kind="ehr", provider="file", display_name=name, mode="file", status="active")["id"]


def _rec(pid: str, conn: str, name: str, rid: str, category: str, title: str, *, when: str = "2024-05-01T10:00:00Z", **extra: Any) -> None:
    res = {"resourceType": "Basic", "id": rid}
    records.upsert_records(pid, conn, name, [{**fn._base(res, category, title, effective_at=when, status=extra.pop("status", "final")), "details": {}, **extra}])


@pytest.fixture()
def chart(pid) -> str:
    a, b = _source(pid, "North Clinic"), _source(pid, "South Hospital")
    _rec(pid, a, "North Clinic", "v1", "encounters", "Office visit", details={"clinicians": ["SMITH, JO A, MD"], "locations": ["Main Street"]}, status="finished")
    _rec(pid, b, "South Hospital", "v2", "encounters", "Telephone", when="2023-02-01", details={"clinicians": ["Jo Smith MD"], "locations": ["Hill Road"]}, status="finished")
    _rec(pid, a, "North Clinic", "l1", "labs", "Glucose", value_num=140.0, value_text="140 mg/dL", interpretation="high", dedup_key="obs|g")
    _rec(pid, b, "South Hospital", "l1b", "labs", "Glucose", value_num=140.0, value_text="140 mg/dL", interpretation="high", dedup_key="obs|g")
    _rec(pid, a, "North Clinic", "l2", "labs", "Sodium", value_num=140.0, value_text="140 mmol/L", interpretation="normal", when="2023-03-01")
    _rec(pid, a, "North Clinic", "n1", "notes", "Progress note", details={"type": "Progress Notes", "authors": ["Smith, Jo, MD, PhD"]})
    _rec(pid, a, "North Clinic", "c1", "conditions", "Asthma", status="active", when="")
    return pid


def _filters(client, pid: str, **params: Any) -> dict[str, dict[str, int]]:
    got = client.get("/api/record-filters", params={"profile": pid, **params}).json()
    return {k: v if k == "total" else {o["value"]: o["count"] for o in v} for k, v in got.items()}


def _titles(client, pid: str, path: str = "records", **params: Any) -> list[str]:
    return [i["title"] for i in client.get(f"/api/{path}", params={"profile": pid, **params}).json()["items"]]


def test_choices_are_counted_as_facts_so_one_result_from_two_portals_is_one(client, chart):
    got = _filters(client, chart)
    assert got["type"] == {"conditions": 1, "labs": 2, "encounters": 2, "notes": 1} and got["total"] == 6
    assert got["source"] == {"North Clinic": 5, "South Hospital": 2}
    assert got["result"] == {"out": 1, "in": 1}
    assert got["year"] == {"2024": 3, "2023": 2}


def test_one_clinician_however_each_source_writes_the_name(client, chart):
    options = client.get("/api/record-filters", params={"profile": chart}).json()["clinician"]
    assert [(o["value"], o["count"]) for o in options] == [("jo smith", 3)] and options[0]["label"] != "SMITH, JO A, MD"
    assert sorted(_titles(client, chart, clinician="jo smith")) == ["Office visit", "Progress note", "Telephone"]


@pytest.mark.parametrize("written,key", [
    ("Dr. Jo A. Smith", "jo smith"), ("SMITH, JO, MD, FACP", "jo smith"), ("Linh Do", "do linh"), ("Do, Linh, MD", "do linh"),
    ("Núñez, María", "maria nunez"), ("Quest", "quest"), ("O'Brien, Pat RN", "obrien pat"), ("李小龍", "李小龍")])
def test_names(written, key):
    assert record_facets.person_key(written) == key


def test_several_of_one_kind_widen_and_different_kinds_narrow(client, chart):
    assert sorted(_titles(client, chart, type=["labs", "notes"])) == ["Glucose", "Progress note", "Sodium"]
    assert _titles(client, chart, type=["labs", "notes"], result="out") == ["Glucose"]
    assert sorted(_titles(client, chart, place=["main street", "hill road"])) == ["Office visit", "Telephone"]
    assert _titles(client, chart, type="labs", since="2023-01-01", until="2023-12-31") == ["Sodium"]
    assert _titles(client, chart, source="South Hospital", type="labs") == ["Glucose"]


def test_a_choice_leaves_the_others_of_its_kind_to_add(client, chart):
    got = _filters(client, chart, type="labs")
    assert got["type"] == {"conditions": 1, "labs": 2, "encounters": 2, "notes": 1} and got["total"] == 2
    assert got["source"] == {"North Clinic": 2, "South Hospital": 1} and got["clinician"] == {}
    got = _filters(client, chart, type="labs", source="South Hospital", since="2024-01-01")
    assert got["year"] == {"2024": 1} and got["source"] == {"North Clinic": 1, "South Hospital": 1}


def test_kind_and_status_are_for_one_type_at_a_time(client, chart):
    assert _filters(client, chart)["status"] == {} == _filters(client, chart)["kind"]
    got = _filters(client, chart, type="encounters")
    assert got["kind"] == {"office visit": 1, "telephone": 1} and got["status"] == {"finished": 2}
    assert _titles(client, chart, type="encounters", kind="telephone") == ["Telephone"]


def test_what_was_chosen_stays_to_take_away_when_nothing_is_left(client, chart):
    assert _filters(client, chart, type="notes", source="South Hospital")["source"] == {"North Clinic": 1, "South Hospital": 0}


def test_the_count_and_the_list_agree(client, chart):
    for params in ({}, {"type": "labs"}, {"source": "South Hospital"}, {"clinician": "jo smith", "since": "2024-01-01"}, {"q": "glucose"},
                   {"type": ["labs", "encounters"], "result": "in"}, {"status": "active", "type": "conditions"}):
        assert _filters(client, chart, **params)["total"] == len(_titles(client, chart, **params)), params
        assert _filters(client, chart, view="timeline", **params)["total"] == len(_titles(client, chart, "timeline", **params)), params


def test_records_sort(client, chart):
    assert _titles(client, chart, sort="oldest")[0] == "Telephone" and _titles(client, chart, sort="oldest")[-1] == "Asthma"
    assert _titles(client, chart, sort="name") == sorted(_titles(client, chart), key=str.lower)
    assert client.get("/api/records", params={"profile": chart, "sort": "sideways"}).status_code == 422


def test_the_timeline_narrows_what_was_logged_by_type_source_date_and_words(client, chart):
    with db() as conn:
        conn.execute("INSERT INTO health_events (id, profile_id, event_type, category, name, start_date, end_date, source_name, manual, created_at) "
                     "VALUES ('e1', ?, 'headache', 'symptoms', 'Headache', '2024-05-02T10:00:00Z', '2024-05-02T10:00:00Z', 'Watch', 0, 0)", (chart,))
    everything = _filters(client, chart, view="timeline")
    assert everything["type"]["journal"] == 1 and everything["total"] == len(_titles(client, chart, "timeline"))
    assert _titles(client, chart, "timeline", type="journal") == ["Headache"]
    assert _titles(client, chart, "timeline", type="journal", until="2024-05-01") == []
    assert _titles(client, chart, "timeline", q="headache") == ["Headache"]
    assert _titles(client, chart, "timeline", source="Watch") == ["Headache"]
    assert "Headache" not in _titles(client, chart, "timeline", clinician="jo smith")


def test_a_list_leaves_out_pages_of_text_and_says_where_words_were_found(client, pid):
    conn = _source(pid, "North Clinic")
    _rec(pid, conn, "North Clinic", "r1", "reports", "Sleep study", narrative="Start. " + "word " * 500 + "oximetry nadir", details={"full_text": "all of it " * 500})
    item = client.get("/api/records", params={"profile": pid, "q": "oximetry"}).json()["items"][0]
    assert len(item["narrative"]) <= 600 and "full_text" not in item["details"]
    if "match" in item:     # only an index can say
        assert "oximetry" in item["match"]


def test_a_report_sent_twice_is_on_the_timeline_once_and_reads_in_full(client, pid):
    conn = _source(pid, "North Clinic")
    text = "SLEEP STUDY REPORT\n\n" + "\n".join(f"Finding {i}" for i in range(20))
    result = fn.normalize_one({"resourceType": "Observation", "id": "o1", "status": "final", "code": {"text": "REPORT"}, "valueString": text,
                               "category": [{"coding": [{"code": "laboratory"}]}], "effectiveDateTime": "2024-05-01T10:00:00Z"}, lambda ref: None, None)
    report = fn.normalize_one({"resourceType": "DiagnosticReport", "id": "d1", "status": "final", "code": {"text": "Home sleep test"},
                               "effectiveDateTime": "2024-05-01T10:00:00Z", "result": [{"reference": "Observation/o1"}]}, lambda ref: None, None)
    assert result["value_text"] is None and result["narrative"] == text and result["details"]["document"]
    records.upsert_records(pid, conn, "North Clinic", [result, report])
    assert _titles(client, pid, "timeline") == ["Home sleep test"]
    assert _titles(client, pid, "timeline", type="labs") == ["REPORT"]
    assert _titles(client, pid) == ["Home sleep test"]
    # On its own it goes by its report's name, and it isn't among the latest results: it has no value.
    assert client.get("/api/records", params={"profile": pid, "type": "labs"}).json()["items"][0]["details"]["panel"] == "Home sleep test"
    assert client.get("/api/summary", params={"profile": pid}).json()["recent_labs"] == []
    rid = client.get("/api/timeline", params={"profile": pid}).json()["items"][0]["id"]
    assert client.get(f"/api/records/{rid}").json()["results"][0]["text"] == text
