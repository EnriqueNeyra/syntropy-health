"""Sample data to look around with: a made-up person nobody can add anything real to, removed in one go."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from app.core import config, db, settings
from app.services import backup_schedule, sample_data, sync
from app.simulator import server as simulator
from app.store import accounts, connections, profiles
from tests.test_accounts import _ids, _join, _person, _signed_in_owner
from tests.test_mcp_access import _ok, _rpc, _token


@pytest.fixture
def owner(raw_client, monkeypatch):
    """A new server's owner, not in developer mode, on a computer with no network."""
    async def no_network(self, request):
        raise AssertionError(f"left this computer: {request.url}")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_network)
    return _signed_in_owner(raw_client)


def _sample(client) -> str:
    r = client.post("/api/profiles/sample")
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _rows() -> dict[tuple[str, str], int]:
    """How many rows each person has in each table that keeps anything about a person."""
    out = {}
    with db.read() as conn:
        for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            if "profile_id" in [c[1] for c in conn.execute(f"PRAGMA table_info({table})")] and table != "audit_log":
                out |= {(table, r[0]): r[1] for r in conn.execute(f"SELECT profile_id, COUNT(*) FROM {table} GROUP BY profile_id")}
    return out


def test_a_made_up_person_with_a_record_of_their_own(owner):
    before = _ids(owner)["Alex"]
    sample = _sample(owner)
    people = _ids(owner)
    assert people["Alex"] == before | {"color": people["Alex"]["color"]} and people["Alex"]["record_count"] == 0
    assert people[sample_data.NAME] | {"relationship": "sample", "access": "view", "is_default": False} == people[sample_data.NAME]
    found = owner.get("/api/connections", params={"profile": sample}).json()["connections"]
    assert {c["mode"] for c in found} == {"simulated"} and {c["last_sync_status"] for c in found} == {"success"}
    summary = owner.get("/api/summary", params={"profile": sample}).json()
    assert summary["active_conditions"] and summary["active_medications"] and summary["flagged_labs"] and not summary["identity_conflict"]
    assert owner.get("/api/biometrics/metrics", params={"profile": sample}).json()["metrics"]
    # Nothing of it is under anyone else, and developer mode wasn't needed or turned on.
    assert {who for (_, who), n in _rows().items() if n} <= {sample, before["id"]}
    assert not settings.developer_mode()
    assert not owner.get("/api/simulated-data").json()["simulated"]


def test_there_is_one_however_often_its_asked_for(owner):
    assert _sample(owner) == _sample(owner)
    assert len(owner.get("/api/profiles").json()["profiles"]) == 2


def test_nothing_real_can_be_put_in_it(owner):
    sample = _sample(owner)
    source = owner.get("/api/connections", params={"profile": sample}).json()["connections"][0]["id"]
    with db.read() as conn:
        record = conn.execute("SELECT id FROM clinical_records WHERE profile_id = ?", (sample,)).fetchone()[0]
    account = owner.get("/api/status").json()["account"]["id"]
    asked, sent = {"params": {"profile": sample}}, {"data": {"profile_id": sample}}
    lab = {"profile_id": sample, "collected": "2026-01-15", "results": [{"test": "Glucose", "value": 92, "unit": "mg/dL"}]}
    entry = {"event_type": "headache", "name": "Headache", "category": "symptoms", "start": "2026-01-15T10:00:00Z"}
    document = {"profile_id": sample, "title": "Letter", "kind": "Letter or referral", "date": "2026-01-15"}
    pdf = {"file": ("a.pdf", b"%PDF-1.4 a letter", "application/pdf")}
    before = _rows()
    tried = [
        ("POST", "/api/labs", {"json": lab}),
        ("POST", "/api/labs/report", {"data": {"entry": json.dumps(lab)}, "files": pdf}),
        ("POST", "/api/documents", {"data": {"entry": json.dumps(document)}, "files": pdf}),
        ("POST", "/api/journal", {**asked, "json": entry}),
        ("POST", "/api/records/self-reported", {"json": {"profile_id": sample, "kind": "medication", "name": "Ibuprofen"}}),
        ("PUT", f"/api/records/{record}/override", {"json": {"note": "not mine"}}),
        ("PUT", "/api/goals", {**asked, "json": {"metric": "step_count", "target": 9000}}),
        ("POST", "/api/ingest/wearables", {"json": {"profile_id": sample, "device_id": "x", "device_name": "x"}}),
        ("POST", "/api/imports/apple-health", {**sent, "files": {"file": ("export.xml", b"<HealthData></HealthData>")}}),
        ("POST", "/api/imports/fhir", {**sent, "files": {"file": ("a.json", b"{}")}}),
        ("POST", "/api/imports/file", {**sent, "files": {"file": ("a.json", b"{}")}}),
        ("POST", "/api/imports/archive", {**sent, "files": {"file": ("a.zip", b"PK")}}),
        ("POST", "/api/connections/ehr", {"json": {"profile_id": sample, "institution_id": "epic-stanford-health-care"}}),
        ("POST", "/api/connections/wearable", {"json": {"profile_id": sample, "provider": "whoop"}}),
        ("POST", "/api/connections/garmin", {"json": {"profile_id": sample, "api_key": "x"}}),
        ("POST", f"/api/connections/{source}/reconnect", {}),
        ("DELETE", f"/api/connections/{source}", {}),
        ("POST", "/api/devices/pairing-code", {"json": {"profile_id": sample}}),
        ("PATCH", f"/api/profiles/{sample}", {"json": {"name": "Alex", "relationship": "self"}}),
        ("POST", f"/api/profiles/{sample}/invite", {"json": {}}),
        ("PUT", f"/api/profiles/{sample}/access", {"json": {"account_id": account, "level": "manage"}}),
    ]
    answers = {f"{method} {path}": r.status_code for method, path, kwargs in tried if (r := owner.request(method, path, **kwargs)).status_code != 403}
    assert not answers
    assert _rows() == before


def test_no_one_real_can_be_made_a_sample(owner):
    alex = _ids(owner)["Alex"]["id"]
    assert owner.patch(f"/api/profiles/{alex}", json={"relationship": "sample"}).status_code == 422
    assert owner.post("/api/profiles", json={"name": "Leo", "relationship": "sample"}).json()["relationship"] == "other"
    owner.delete("/api/profiles/sample")
    assert set(_ids(owner)) == {"Alex", "Leo"}


def test_removing_it_takes_all_of_it_and_nothing_else(owner):
    r = owner.post("/api/labs", json={"collected": "2026-01-15", "results": [{"test": "Glucose", "value": 92, "unit": "mg/dL"}]})
    assert r.status_code == 200, r.text
    # The copies kept from before an upgrade have real records in them.
    copy = config.data_dir() / db.PRE_UPGRADE_DIR / "kept.db"
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes(b"real records, before an upgrade")
    before = _rows()
    sample = _sample(owner)
    owner.post(f"/api/profiles/{sample}/alerts", json={"dismissed": ["lab:1"]}).raise_for_status()
    owner.put(f"/api/profiles/{sample}/overview", json={"widgets": [{"id": "sleep"}]}).raise_for_status()
    owner.post("/api/insights/hidden", params={"profile": sample}, json={"ids": ["trend:glucose"]}).raise_for_status()
    assert any(who == sample for _, who in _rows())
    assert owner.delete("/api/profiles/sample").status_code == 200
    assert _rows() == before
    with db.read() as conn:
        assert not conn.execute("SELECT 1 FROM app_settings WHERE key LIKE ?", (f"%{sample}%",)).fetchone()
    assert set(_ids(owner)) == {"Alex"} and copy.exists()
    assert owner.delete("/api/profiles/sample").status_code == 200      # already gone


def test_what_couldnt_be_filled_isnt_left_half_made(owner):
    before = _rows()
    simulator.faults.expire_access_after = 0
    try:
        r = owner.post("/api/profiles/sample")
    finally:
        simulator.reset_faults()
    assert r.status_code == 500 and "Nothing was added" in r.json()["detail"]
    assert set(_ids(owner)) == {"Alex"} and _rows() == before


def test_only_the_owner_has_it(owner):
    maria, _ = _join(owner, _person(owner, "Maria"))
    assert maria.post("/api/profiles/sample").status_code == 403
    sample = _sample(owner)
    assert set(_ids(maria)) == {"Maria"}
    assert maria.get("/api/summary", params={"profile": sample}).status_code == 404
    assert maria.delete("/api/profiles/sample").status_code == 403
    account = accounts.first_owner()
    assert accounts.access_for(account)[sample] == "view"


def test_another_ai_isnt_given_it_among_the_people_here(owner):
    sample = _sample(owner)
    everyone = _token(owner)["token"]
    assert [p["name"] for p in _ok(_rpc(owner, everyone, "list_profiles"))["people"]] == ["Alex"]
    assert _rpc(owner, everyone, "get_health_summary", {"profile": sample})["isError"]
    with db.read() as conn:
        record = conn.execute("SELECT id FROM clinical_records WHERE profile_id = ?", (sample,)).fetchone()[0]
    assert _rpc(owner, everyone, "get_record", {"record_id": record})["isError"]
    # Limited to it on purpose, it can be read, and says what it is.
    only = _token(owner, "Trying it", sample)["token"]
    assert _ok(_rpc(owner, only, "get_health_summary"))["simulated"] is True
    assert _ok(_rpc(owner, only, "get_record", {"record_id": record}))["person"] == sample_data.NAME


def test_it_never_becomes_the_default_person(owner):
    first = _ids(owner)["Alex"]["id"]
    sample, leo = _sample(owner), _person(owner, "Leo")
    profiles.delete_profile(first)
    assert profiles.default_profile()["id"] == leo != sample


def test_it_goes_on_having_recent_days(owner):
    """Its sources sync like any others: a sample left for a while isn't a page of old dates and sources to sign in to again."""
    sample = _sample(owner)
    for source in connections.list_for_profile(sample, "ehr"):
        held = connections.get(source["id"], include_credentials=True)["credentials"]
        connections.update(source["id"], credentials={**held, "expires_at": time.time() - 60})
        assert asyncio.run(sync.sync_connection(source["id"], "scheduled"))["status"] == "success"


def test_it_isnt_a_reason_to_back_up(owner):
    _sample(owner)
    with db.db() as conn:
        conn.execute("UPDATE connections SET created_at = created_at - ?", (backup_schedule.REMIND_AFTER * 2,))
    assert not backup_schedule.never_made()


def test_the_assistant_is_told_whose_record_it_isnt(owner):
    from app.services import ai
    prompt = ai.system_prompt(profiles.get_profile(_sample(owner)))
    assert "made-up person" in prompt and "account owner: sample" not in prompt
