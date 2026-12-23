"""Text and names as some systems send them, which mustn't cost the records beside them."""

from __future__ import annotations

import base64
import json

import pytest

from app.connectors import fhir_normalize, note_text, smart
from app.store import connections, records
from tests.conftest import connect_institution
from tests.test_damaged_imports import EXPORT, FOLDER, bring, zipped
from tests.test_data import CLINICAL, EXPORT_XML

HALF = "Glucose \ud83d"       # an emoji cut in two by a length limit
WITHHELD = {"resourceType": "Patient", "id": "p", "birthDate": "1980-01-01", "identifier": [None, {"type": {"coding": [None]}, "value": "1"}],
            "name": [None, {"use": "official", "family": "Rivera", "given": [None], "_given": [{"extension": [{"valueCode": "masked"}]}]}],
            "address": [{"line": [None, "1 Main St"], "city": "Springfield"}], "telecom": [None, {"system": "phone", "value": "555-0100"}]}


def _lab(rid: str, text: str = "Glucose", day: str = "2025-01-02") -> dict:
    return {"resourceType": "Observation", "id": rid, "status": "final", "code": {"text": text}, "effectiveDateTime": day,
            "valueQuantity": {"value": 90, "unit": "mg/dL"}, "note": [{"text": text}]}


def _file(client, *resources: dict):
    raw = json.dumps({"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in resources]})
    return client.post("/api/imports/fhir", files={"file": ("x.json", raw, "application/json")})


def _titles(client) -> list[str]:
    """Each record opened too, as a page would."""
    items = client.get("/api/records", params={"category": "labs"}).json()["items"]
    assert all(client.get(f"/api/records/{r['id']}").status_code == 200 for r in items)
    return sorted(r["title"] for r in items)


def test_a_name_with_a_part_withheld_is_the_rest_of_it():
    who = fhir_normalize.normalize_patient(WITHHELD)
    assert (who["name"], who["given"], who["address"], who["telecom"]) == ("Rivera", "", ["1 Main St, Springfield"], [{"system": "phone", "value": "555-0100"}])
    usual = fhir_normalize.normalize_patient({"name": [{"given": ["Alex", "J"], "family": "Rivera"}]})
    assert usual["name"] == "Alex J Rivera"


def test_a_file_with_a_withheld_name_and_half_a_character_imports(client):
    r = _file(client, WITHHELD, _lab("a"), _lab("b", HALF, "2025-02-03"))
    assert r.status_code == 200, r.text
    assert (r.json()["records"], r.json()["not_read"]) == (2, 0)
    assert _titles(client) == ["Glucose", "Glucose �"]
    assert client.get("/api/export/archive").status_code == 200


def test_an_apple_health_export_with_them_imports(client):
    job = bring(client, "apple-health", zipped({
        EXPORT: EXPORT_XML, FOLDER + "Patient-1.json": json.dumps(WITHHELD), FOLDER + "Observation-1.json": json.dumps(CLINICAL),
        FOLDER + "Observation-2.json": json.dumps({**CLINICAL, "id": "x2", "code": {"text": HALF}})}))
    assert job["status"] == "completed", job
    assert "Glucose �" in _titles(client) and len(_titles(client)) == 2


def test_a_portal_sync_with_them_saves_everything(client, monkeypatch):
    cid = connect_institution(client, "banner-health")["connection_id"]
    before = len(_titles(client))
    real = smart.FhirClient.fetch_all

    async def odd(self, *args, **kwargs):
        fetched = await real(self, *args, **kwargs)
        fetched.patient = {**fetched.patient, "name": WITHHELD["name"]}
        fetched.resources.append(_lab("odd", HALF))
        return fetched
    monkeypatch.setattr(smart.FhirClient, "fetch_all", odd)
    r = client.post(f"/api/connections/{cid}/sync").json()
    assert r["status"] in ("success", "partial") and not r.get("error"), r
    assert len(_titles(client)) == before + 1 and "Glucose �" in _titles(client)
    assert records.identity_of(cid)["full_name"] == "Rivera"
    assert connections.get(cid)["last_sync_status"] != "error"


def test_an_emoji_in_an_rtf_note_is_kept(client):
    rtf = r"{\rtf1\ansi Feeling well \u-10179?\u-8704? and half \u-10179?}"
    assert fhir_normalize.rtf_to_text(rtf) == "Feeling well \U0001F600 and half �"
    note = {"resourceType": "DocumentReference", "id": "d", "status": "current", "type": {"text": "Note"}, "date": "2025-01-02T00:00:00Z",
            "content": [{"attachment": {"contentType": "text/rtf", "data": base64.b64encode(rtf.encode()).decode()}}]}
    assert _file(client, note).json()["records"] == 1


@pytest.mark.parametrize("value", ["plain", "\U0001F600", {"a": ["é", 1, None, 1.5, True]}, [], None])
def test_ordinary_text_is_left_as_it_is(value):
    assert note_text.whole(value) is value


def test_two_halves_sent_apart_are_one_character():
    assert note_text.whole({"k": ["\ud83d\ude00"]}) == {"k": ["\U0001F600"]}
