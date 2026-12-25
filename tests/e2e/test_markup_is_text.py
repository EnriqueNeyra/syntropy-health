"""Records, devices and people can put any characters in a name or a note. Each page shows them as they were written."""
from __future__ import annotations

import base64
import json
import time
from collections.abc import Iterator
from datetime import date, timedelta

import pytest

from tests.e2e.conftest import Server, Session, seed
from tests.e2e.test_record_views import lab

# Closes an attribute, opens a tag, and has a character that would read differently if it were unescaped twice.
MARKUP = '" made-up="1"><i made-up>R</i> &amp; \'S\''
# Anything on the page that came out of it as part of the page.
DRAWN = "() => [...document.querySelectorAll('[made-up]')].map((e) => e.parentElement.outerHTML.slice(0, 300))"
PAGES = ["#/overview", "#/records", "#/records/labs", "#/timeline", "#/trends", "#/trends/labs", "#/trends?metric=step_count", "#/workouts", "#/journal",
         "#/sources", "#/report", "#/prepare", "#/people", "#/settings/people", "#/settings/data"]


def _day(ago: int) -> str:
    return (date.today() - timedelta(days=ago)).isoformat()


def _resources() -> list[dict]:
    def named(kind: str, id_: str, **more) -> dict:
        return {"resourceType": kind, "id": id_, "code": {"text": f"{kind} {MARKUP}"}, **more}
    active = {"clinicalStatus": {"coding": [{"code": "active"}]}}
    note = base64.b64encode(f"The visit went well. {MARKUP}".encode()).decode()
    labs = [lab(f"o{i}", f"Made-up test {MARKUP}", "2951-2", f"{_day(ago)}T10:00:00Z", 140 + i, f"mmol {MARKUP}") for i, ago in enumerate((90, 40, 5))]
    for one in labs:
        one["referenceRange"] = [{"text": f"135 to 141 {MARKUP}"}]
        one["interpretation"] = [{"coding": [{"code": "H"}], "text": MARKUP}]
        one["note"] = [{"text": MARKUP}]
        one["performer"] = [{"display": f"Lab {MARKUP}"}]
    return [
        {"resourceType": "Patient", "id": "p1", "name": [{"family": MARKUP, "given": ["Alex"]}]},
        *labs,
        named("DiagnosticReport", "d1", status="final", effectiveDateTime=f"{_day(5)}T10:00:00Z", conclusion=MARKUP,
              category=[{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0074", "code": "LAB"}]}], result=[{"reference": "Observation/o2"}]),
        named("Condition", "c1", onsetDateTime="2019", note=[{"text": MARKUP}], **active),
        named("AllergyIntolerance", "a1", reaction=[{"manifestation": [{"text": MARKUP}]}], **active),
        {"resourceType": "MedicationRequest", "id": "m1", "status": "active", "intent": "order", "authoredOn": _day(20), "requester": {"display": MARKUP},
         "medicationCodeableConcept": {"text": f"Made-up tablet {MARKUP}"}, "dosageInstruction": [{"text": MARKUP}]},
        {"resourceType": "Encounter", "id": "e1", "status": "finished", "class": {"code": "AMB"}, "type": [{"text": f"Visit {MARKUP}"}],
         "period": {"start": f"{_day(5)}T09:00:00Z"}, "reasonCode": [{"text": MARKUP}], "location": [{"location": {"display": MARKUP}}]},
        {"resourceType": "DocumentReference", "id": "n1", "status": "current", "type": {"text": f"Letter {MARKUP}"}, "date": f"{_day(5)}T10:00:00Z",
         "author": [{"display": MARKUP}], "content": [{"attachment": {"contentType": "text/plain", "data": note, "title": MARKUP}}]},
    ]


def _apple_export() -> str:
    watch = MARKUP.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    steps = "".join(f'<Record type="HKQuantityTypeIdentifierStepCount" sourceName="Watch {watch}" unit="count" value="{5000 + ago}" '
                    f'startDate="{_day(ago)} 08:00:00 +0000" endDate="{_day(ago)} 08:10:00 +0000"/>' for ago in range(1, 25))
    return (f'<?xml version="1.0"?><HealthData>{steps}<Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="30" durationUnit="min" '
            f'sourceName="Watch {watch}" startDate="{_day(3)} 10:00:00 +0000" endDate="{_day(3)} 10:30:00 +0000"/></HealthData>')


@pytest.fixture(scope="module")
def server(tmp_path_factory) -> Iterator[Server]:
    s = Server(tmp_path_factory.mktemp("markup"))
    c = seed(s, simulated=False)
    bundle = json.dumps({"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in _resources()]})
    for kind, name, content in (("fhir", f"{MARKUP}.json", bundle), ("apple-health", "export.xml", _apple_export())):
        r = c.post(f"/api/imports/{kind}", files={"file": (name, content, "application/octet-stream")})
        assert r.status_code == 200, r.text
        job = r.json().get("job_id")
        for _ in range(100):
            if not job or c.get(f"/api/imports/{job}").json()["status"] in ("completed", "error"):
                break
            time.sleep(0.1)
    for entry in ({"event_type": "note", "category": "notes", "name": f"Note {MARKUP}"},
                  {"event_type": "headache", "category": "symptoms", "name": f"Headache {MARKUP}", "value_label": MARKUP}):
        assert c.post("/api/journal", json={**entry, "start": f"{_day(2)}T10:00:00Z", "note": MARKUP}).status_code == 200
    assert c.post("/api/profiles", json={"name": f"Sam {MARKUP}"[:60], "relationship": "child"}).status_code == 200
    condition = c.get("/api/records", params={"category": "conditions"}).json()["items"][0]
    assert c.put(f"/api/records/{condition['id']}/override", json={"state": "wrong", "note": MARKUP}).status_code == 200
    c.close()
    yield s
    s.stop()


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_every_page_shows_markup_as_it_was_written(browser, server, width):
    s = Session(browser, server, width=width)
    shown = {}
    for hash_ in PAGES:
        page = s.open(hash_)
        assert page.evaluate(DRAWN) == [], hash_
        shown[hash_] = MARKUP in page.locator("#view").inner_text()
    # What the pages are made of was there to be shown.
    assert all(shown[p] for p in ("#/overview", "#/records", "#/timeline", "#/trends/labs", "#/journal")), shown
    assert s.errors == []
    s.close()


def test_a_record_opened_shows_markup_as_it_was_written(session, server):
    c = server.client()
    c.post("/api/auth/login", json={"password": "correct horse battery"})
    items = c.get("/api/records", params={"limit": 100}).json()["items"]
    c.close()
    assert len({r["category"] for r in items}) >= 6
    for record in items:
        page = session.open(f"#/_record/{record['id']}")
        page.wait_for_selector(".record-lead")
        assert page.evaluate(DRAWN) == [], record["title"]
        assert MARKUP in page.locator("body").inner_text() or record["title"] == "Glucose", record["title"]
    assert session.errors == []


def test_a_number_on_the_overview_opens_its_trend(session):
    page = session.open("#/overview")
    tile = page.locator('.tile[data-metric="step_count"][role="link"][tabindex="0"]')
    assert tile.count() == 1
    tile.focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => location.hash.startsWith('#/trends')")
    session.settle()
    assert session.errors == []


def test_a_charts_tooltip_and_table_show_markup_as_it_was_written(session):
    page = session.open("#/trends/labs")
    page.locator("[data-action=pick]", has_text="Made-up test").first.click()
    for hash_ in (None, "#/trends?metric=step_count"):
        if hash_:
            page = session.open(hash_)
        chart = page.locator("#tr-chart svg[role=img]")
        chart.wait_for()
        box = chart.bounding_box()
        said = set()
        for part in range(1, 20):
            page.mouse.move(box["x"] + box["width"] * part / 20, box["y"] + box["height"] / 2)
            # What a reading is from is said in the heading; the chart itself says its value and date.
            said.add(page.locator(".trend-head").inner_text())
            assert page.locator("#tr-chart .chart-tip").is_visible()
            assert page.evaluate(DRAWN) == []
        assert any(MARKUP in text for text in said), said
        page.locator("#tr-chart .chart-table summary").click()
        page.wait_for_selector("#tr-chart .chart-table table")
        assert page.evaluate(DRAWN) == []
    assert session.errors == []
