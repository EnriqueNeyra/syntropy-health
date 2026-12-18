"""The same portal's records twice: through Apple Health, and through a live connection to the portal."""

import io
import json
import time
import zipfile

import pytest

from app.connectors import fhir_normalize as fn
from app.core import data_fixes
from app.core.db import db, read
from app.services import imports, sync
from app.store import connections, record_overrides, records

KP = "https://fhir.kp.example/service/api/FHIR"
STANFORD = "https://fhir.stanford.example/fhir"

MED_DSTU2 = {"resourceType": "MedicationOrder", "id": "m1", "status": "active", "dateWritten": "2024-01-10",
             "medicationCodeableConcept": {"coding": [{"system": fn.RXNORM, "code": "314076"}], "text": "lisinopril 10 MG tablet"}}
MED_R4 = {"resourceType": "MedicationRequest", "id": "m1", "status": "stopped", "intent": "order", "authoredOn": "2024-01-10",
          "meta": {"lastUpdated": "2026-11-02T10:00:00Z"},
          "medicationCodeableConcept": {"coding": [{"system": fn.RXNORM, "code": "314076"}], "text": "lisinopril 10 MG tablet"}}
CONDITION = {"resourceType": "Condition", "id": "c1", "clinicalStatus": "active", "verificationStatus": "confirmed", "dateRecorded": "2020-05-01",
             "code": {"coding": [{"system": fn.SNOMED, "code": "38341003"}], "text": "Essential hypertension"}}
LAB = {"resourceType": "Observation", "id": "o1", "status": "final", "category": {"coding": [{"code": "laboratory"}]},
       "code": {"coding": [{"system": fn.LOINC, "code": "2345-7"}], "text": "Glucose"}, "effectiveDateTime": "2024-03-01T16:20:00Z",
       "valueQuantity": {"value": 92, "unit": "mg/dL"}}
BP_DSTU2 = {"resourceType": "Observation", "id": "bp1", "status": "final", "category": {"coding": [{"code": "vital-signs"}]},
            "code": {"coding": [{"system": fn.LOINC, "code": "55284-4"}], "text": "Blood pressure"}, "effectiveDateTime": "2024-03-01T16:05:00Z",
            "component": [{"code": {"coding": [{"system": fn.LOINC, "code": "8480-6"}]}, "valueQuantity": {"value": 122, "unit": "mm[Hg]"}},
                          {"code": {"coding": [{"system": fn.LOINC, "code": "8462-4"}]}, "valueQuantity": {"value": 78, "unit": "mm[Hg]"}}]}
BP_R4 = {**BP_DSTU2, "id": "bp9", "category": [{"coding": [{"code": "vital-signs"}]}],
         "code": {"coding": [{"system": fn.LOINC, "code": "85354-9"}], "text": "Blood Pressure"}}
VISIT_DSTU2 = {"resourceType": "Encounter", "id": "v1", "status": "finished", "class": "outpatient", "type": [{"text": "Office Visit"}],
               "period": {"start": "2024-04-01T15:45:00Z"}}
VISIT_R4 = {**VISIT_DSTU2, "id": "v9", "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "AMB"}}


def key(res):
    return fn.normalize_one(res)["dedup_key"]


# ---------------------------------------------------------------------------
# One fact, whichever FHIR version it came over
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url, server", [
    (f"{KP}/DSTU2/Observation/abc", "fhir.kp.example/service/api/fhir"),
    (f"{KP}/R4/", "fhir.kp.example/service/api/fhir"),
    ("https://fhir-myrecord.cerner.example/dstu2/tenant-1/Observation/1/_history/2", "fhir-myrecord.cerner.example/tenant-1"),
    ("https://fhir-myrecord.cerner.example/r4/tenant-1", "fhir-myrecord.cerner.example/tenant-1"),
    ("HTTPS://Fhir.Example:8443/R4/Patient/1", "fhir.example:8443"),
    ("ftp://fhir.example/r4", None), ("not a url", None), ("", None), (None, None),
])
def test_a_server_is_the_same_whatever_version_or_resource_the_url_names(url, server):
    assert fn.server_key(url) == server


def test_a_dstu2_blood_pressure_is_the_r4_one():
    assert key(BP_DSTU2) == key(BP_R4) == "obs|85354-9|2024-03-01T16:05|122/78 mmHg"
    assert fn.normalize_one(BP_R4)["title"] == "Blood pressure"


def test_equivalent_lab_codes_are_one_result():
    tsh = {"resourceType": "Observation", "id": "t", "status": "final", "category": [{"coding": [{"code": "laboratory"}]}],
           "effectiveDateTime": "2024-03-01T08:00:00Z", "valueQuantity": {"value": 2.1, "unit": "m[IU]/L"}}
    assert key({**tsh, "code": {"coding": [{"system": fn.LOINC, "code": "3016-3"}]}}) == \
        key({**tsh, "code": {"coding": [{"system": fn.LOINC, "code": "11580-8"}]}})


def test_a_dstu2_visit_named_in_words_is_the_r4_one():
    assert key(VISIT_DSTU2) == key(VISIT_R4) == "enc|AMB|office visit|2024-04-01T15:45"
    assert fn.normalize_one({**VISIT_DSTU2, "class": "emergency"})["details"]["class_code"] == "EMER"


# ---------------------------------------------------------------------------
# An Apple Health export: one source per institution
# ---------------------------------------------------------------------------

def _wait(client, job_id):
    for _ in range(200):
        job = client.get(f"/api/imports/{job_id}").json()
        if job["status"] in ("completed", "error"):
            return job
        time.sleep(0.05)
    raise AssertionError("import did not finish")


def _apple_zip(client, files, places=True):
    """files: {file name: (resource, institution name, base url)}"""
    xml = ['<?xml version="1.0" encoding="UTF-8"?>\n<HealthData locale="en_US">',
           ' <Record type="HKQuantityTypeIdentifierStepCount" sourceName="Watch" unit="count" startDate="2026-09-20 08:00:00 -0700" '
           'endDate="2026-09-20 08:10:00 -0700" value="900"/>']
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, (res, place, base) in files.items():
            zf.writestr(f"apple_health_export/clinical-records/{name}", json.dumps(res))
            if places:
                xml.append(f' <ClinicalRecord type="{res["resourceType"]}" identifier="{name}" sourceName="{place}" '
                           f'sourceURL="{base}/DSTU2/{res["resourceType"]}/{res["id"]}" fhirVersion="1.0.2" '
                           f'receivedDate="2026-10-01 09:00:00 -0700" resourceFilePath="/clinical-records/{name}"/>')
        xml.append("</HealthData>")
        zf.writestr("apple_health_export/export.xml", "\n".join(xml))
    r = client.post("/api/imports/apple-health", files={"file": ("export.zip", buf.getvalue(), "application/zip")})
    job = _wait(client, r.json()["job_id"])
    assert job["status"] == "completed", job
    return job["result"]


def _apple_sources(profile):
    return sorted((c for c in connections.list_for_profile(profile, "import") if c["provider"] == "apple_health_records"),
                  key=lambda c: c["display_name"])


@pytest.fixture
def profile(client):
    return client.get("/api/connections").json()["profile_id"]


def test_each_institution_in_an_export_is_its_own_source(client, profile):
    files = {"MedicationOrder-1.json": (MED_DSTU2, "Kaiser Permanente", KP), "Observation-2.json": (LAB, "Stanford Health Care", STANFORD)}
    _apple_zip(client, files)
    kp, stanford = _apple_sources(profile)
    assert (kp["display_name"], stanford["display_name"]) == ("Kaiser Permanente (Apple Health)", "Stanford Health Care (Apple Health)")
    assert kp["metadata"]["origin"] == records.COPY_ORIGIN + "fhir.kp.example/service/api/fhir"
    assert records.list_records(profile, "medications", connection_id=kp["id"])["total"] == 1

    # A newer export updates each institution's source in place, rather than keeping the old version beside the new.
    again = _apple_zip(client, {**files, "MedicationOrder-1.json": ({**MED_DSTU2, "status": "completed"}, "Kaiser Permanente", KP)})
    assert [c["id"] for c in _apple_sources(profile)] == [kp["id"], stanford["id"]]
    assert again["clinical"]["kept_both"] == 0
    meds = records.list_records(profile, "medications", dedupe=False)["items"]
    assert [m["status"] for m in meds] == ["completed"]


def test_an_export_that_names_no_institution_still_goes_in_one_source(client, profile):
    _apple_zip(client, {"MedicationOrder-1.json": (MED_DSTU2, "", ""), "Observation-2.json": (LAB, "", "")}, places=False)
    [only] = _apple_sources(profile)
    assert only["display_name"] == "Apple Health Records"


def test_the_one_source_older_exports_made_gives_way_to_each_institutions(client, profile):
    _apple_zip(client, {"MedicationOrder-1.json": (MED_DSTU2, "", ""), "Observation-2.json": (LAB, "", "")}, places=False)
    [lumped] = _apple_sources(profile)
    _apple_zip(client, {"MedicationOrder-1.json": (MED_DSTU2, "Kaiser Permanente", KP), "Observation-2.json": (LAB, "Stanford Health Care", STANFORD)})
    assert connections.get(lumped["id"]) is None
    assert [c["display_name"] for c in _apple_sources(profile)] == ["Kaiser Permanente (Apple Health)", "Stanford Health Care (Apple Health)"]
    assert records.list_records(profile, "medications", dedupe=False)["total"] == 1
    assert records.list_records(profile, "labs", dedupe=False)["total"] == 1


def test_what_only_an_older_export_had_stays_in_its_source(client, profile):
    _apple_zip(client, {"MedicationOrder-1.json": (MED_DSTU2, "", ""), "Condition-3.json": (CONDITION, "", "")}, places=False)
    [lumped] = _apple_sources(profile)
    _apple_zip(client, {"MedicationOrder-1.json": (MED_DSTU2, "Kaiser Permanente", KP)})
    assert connections.get(lumped["id"])
    assert records.list_records(profile, "medications", connection_id=lumped["id"])["total"] == 0
    assert records.list_records(profile, "conditions", connection_id=lumped["id"])["total"] == 1


# ---------------------------------------------------------------------------
# A live connection says what's current; its Apple Health copy doesn't outvote it
# ---------------------------------------------------------------------------

def _live(profile, base, resources, synced_at):
    conn = connections.create(profile, "ehr", "epic", "Kaiser Permanente", fhir_base_url=f"{base}/R4/")
    _, recs = fn.normalize_resources(resources)
    records.upsert_records(profile, conn["id"], conn["display_name"], recs)
    run = connections.start_run(conn["id"], "manual")
    connections.finish_run(run, conn["id"], "success", {})
    with db() as c:
        c.execute("UPDATE sync_runs SET started_at = ? WHERE id = ?", (synced_at, run))
    return conn


def _copy(profile, resources, imported_at):
    tagged = [{**r, "meta": {"tag": [{"system": sync.SOURCE_TAG, "code": records.COPY_ORIGIN + fn.server_key(KP),
                                      "display": "Kaiser Permanente (Apple Health)"}]}} for r in resources]
    out = sync.import_fhir_resources(profile, "Apple Health Records", tagged, provider="apple_health_records", updates=True)
    conn = connections.get(out["connection_id"])
    connections.update(conn["id"], metadata={**conn["metadata"], "imported_at": imported_at})
    return conn


def _shown(profile, category):
    [item] = records.list_records(profile, category)["items"]
    return item


def test_the_live_portal_outranks_its_own_older_copy(client, profile):
    now = time.time()
    copy = _copy(profile, [dict(MED_DSTU2), dict(CONDITION)], now - 86400 * 30)
    _live(profile, KP, [MED_R4, {**CONDITION, "clinicalStatus": "resolved", "meta": {"lastUpdated": "2026-11-02T10:00:00Z"}}], now)
    assert records.live_copies() == {copy["id"]: {c["id"] for c in connections.list_for_profile(profile, "ehr")}}
    med, cond = _shown(profile, "medications"), _shown(profile, "conditions")
    assert med["status"] == "stopped" and not med.get("status_conflict")
    assert cond["status"] == "resolved" and not cond.get("status_conflict")
    assert {s["source_name"] for s in med["sources"]} == {"Kaiser Permanente", "Kaiser Permanente (Apple Health)"}


def test_a_copy_newer_than_the_last_sync_still_counts(client, profile):
    now = time.time()
    _live(profile, KP, [MED_R4], now - 86400 * 30)
    _copy(profile, [dict(MED_DSTU2)], now)
    assert records.live_copies() == {}
    med = _shown(profile, "medications")
    assert med["status"] == "active" and med["status_conflict"]       # as with any two sources: still current somewhere stays current


def test_a_copy_of_another_portal_keeps_its_say(client, profile):
    now = time.time()
    _copy(profile, [dict(MED_DSTU2)], now - 86400 * 30)
    _live(profile, STANFORD, [MED_R4], now)
    assert records.live_copies() == {}
    assert _shown(profile, "medications")["status_conflict"]


def test_a_fact_only_the_copy_has_stays(client, profile):
    now = time.time()
    _copy(profile, [dict(MED_DSTU2), dict(CONDITION)], now - 86400)
    _live(profile, KP, [MED_R4], now)
    assert _shown(profile, "conditions")["status"] == "active"


def test_the_records_page_filter_goes_by_the_live_portal(client, profile):
    now = time.time()
    _copy(profile, [dict(MED_DSTU2)], now - 86400)
    _live(profile, KP, [MED_R4], now)
    def listed(status):
        return client.get("/api/records", params={"category": "medications", "status": status}).json()["total"]
    assert (listed("active"), listed("stopped")) == (0, 1)


# ---------------------------------------------------------------------------
# Rows stored before
# ---------------------------------------------------------------------------

def _run_fix(step):
    cursor = None
    for _ in range(100):
        with db() as conn:
            cursor = step(conn, cursor, 2)
        if cursor is None:
            return
    pytest.fail("never finished")


def test_stored_rows_get_the_shared_key_and_what_was_said_about_them_follows(client, profile):
    out = sync.import_fhir_resources(profile, "Old file", [BP_DSTU2, VISIT_DSTU2, LAB])
    old = "obs|55284-4|2024-03-01T16:05|122/78 mmHg"
    with db() as c:
        c.execute("UPDATE clinical_records SET dedup_key = ? WHERE resource_id = 'bp1'", (old,))
        c.execute("UPDATE clinical_records SET dedup_key = 'enc|outpatient|office visit|2024-04-01T15:45' WHERE resource_id = 'v1'")
    rec = records.list_records(profile, "vitals", dedupe=False)["items"][0]
    record_overrides.set_override(profile, rec, record_overrides.WRONG, None, "user")
    _run_fix(imports._rekey_equivalent_codes)
    with read() as c:
        keys = {r[0]: r[1] for r in c.execute("SELECT resource_id, dedup_key FROM clinical_records WHERE connection_id = ?", (out["connection_id"],))}
        said = [r[0] for r in c.execute("SELECT dedup_key FROM record_overrides WHERE profile_id = ?", (profile,))]
    assert keys["bp1"] == key(BP_R4) and keys["v1"] == key(VISIT_R4) and keys["o1"] == key(LAB)
    assert said == [key(BP_R4)]
    assert imports._rekey_equivalent_codes in data_fixes._fixes.values()
