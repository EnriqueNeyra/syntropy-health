"""Garmin, through its Personal API: the person's key for a day's token, Garmin's answers as samples and workouts, and the
connection kept by key rather than by sign-in."""

import asyncio
import base64
import json
import time
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from app.connectors import garmin
from app.connectors.smart import SmartError
from app.services import sync
from app.store import connections

RealClient = httpx.AsyncClient


def _jwt(exp: float) -> str:
    def part(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    return f"{part({'alg': 'RS256'})}.{part({'exp': exp, 'sub': 'someone'})}.c2ln"


class Garmin:
    """Stands in for personal.connectapi.garmin.com: the token endpoint, and data by path."""

    def __init__(self, token_status=200, token_body=None, data=None, status=None):
        self.token_status, self.token_body = token_status, token_body
        self.data, self.status = data or {}, status or {}
        self.requests: list[httpx.Request] = []
        self.exp = time.time() + 86400

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == garmin.TOKEN_PATH:
            if self.token_body is not None:
                return httpx.Response(self.token_status, json=self.token_body)
            return httpx.Response(self.token_status, text=_jwt(self.exp) if self.token_status == 200 else "no")
        for prefix, status in self.status.items():
            if path.startswith(prefix):
                return httpx.Response(status, json={})
        for prefix, body in self.data.items():
            if path.startswith(prefix):
                return httpx.Response(200, json=body(request) if callable(body) else body)
        return httpx.Response(200, json=[])

    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]


@pytest.fixture
def garmin_api(monkeypatch):
    def install(api: Garmin) -> Garmin:
        monkeypatch.setattr(garmin.httpx, "AsyncClient", lambda **kw: RealClient(transport=httpx.MockTransport(api), **kw))
        return api
    return install


# ---------------------------------------------------------------------------
# The key and its token
# ---------------------------------------------------------------------------

def test_a_key_buys_a_token_kept_until_an_hour_before_it_ends(garmin_api):
    api = garmin_api(Garmin())
    creds = asyncio.run(garmin.exchange_key("  my-key  "))
    request = api.requests[0]
    assert request.method == "POST" and request.headers["authorization"] == "ApiKey my-key"
    assert creds["api_key"] == "my-key" and creds["token_expires"] == pytest.approx(api.exp)
    assert creds["expires_at"] == pytest.approx(api.exp - 3600)
    assert creds["access_token"].count(".") == 2


def test_a_token_near_its_end_is_still_used_for_a_while(garmin_api):
    api = Garmin()
    api.exp = time.time() + 1200        # Garmin gave less than the hour usually kept spare
    garmin_api(api)
    creds = asyncio.run(garmin.exchange_key("k"))
    assert time.time() + 500 < creds["expires_at"] < api.exp


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_a_refused_key_asks_for_a_new_one(garmin_api, status):
    garmin_api(Garmin(token_status=status))
    with pytest.raises(SmartError) as caught:
        asyncio.run(garmin.exchange_key("old-key"))
    assert caught.value.kind == "auth" and "Personal API key" in str(caught.value)


def test_garmins_limit_on_tokens_says_when_to_try_again(garmin_api):
    garmin_api(Garmin(token_status=429, token_body={"count": 6, "limit": 5, "retryInSeconds": 7300}))
    with pytest.raises(SmartError) as caught:
        asyncio.run(garmin.exchange_key("k"))
    assert caught.value.kind == "network" and caught.value.retry_after == 7300


def test_an_answer_that_isnt_a_token_is_temporary(garmin_api):
    garmin_api(Garmin(token_body={"message": "maintenance"}))
    with pytest.raises(SmartError) as caught:
        asyncio.run(garmin.exchange_key("k"))
    assert caught.value.kind == "network"


@pytest.mark.parametrize("key", ["", "   ", "two words", "x" * 5000, None])
def test_what_isnt_a_key_is_refused_before_asking_garmin(garmin_api, key):
    api = garmin_api(Garmin())
    with pytest.raises(SmartError):
        asyncio.run(garmin.exchange_key(key))
    assert not api.requests


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def test_each_kind_is_fetched_in_ranges_garmin_allows(garmin_api):
    api = garmin_api(Garmin())
    data = asyncio.run(garmin.fetch_live({"access_token": "AT"}, date(2026, 9, 1), date(2026, 11, 29)))
    assert data["_warnings"] == []
    assert all(r.headers["authorization"] == "Bearer AT" for r in api.requests)
    daily = [r for r in api.requests if r.url.path == garmin.RANGES["daily"][0]]
    assert [(r.url.params["startDate"], r.url.params["endDate"]) for r in daily] == [
        ("2026-09-01", "2026-10-01"), ("2026-10-02", "2026-11-01"), ("2026-11-02", "2026-11-29")]
    hrv = [p for p in api.paths() if p.startswith("/hrv-service/")]
    assert hrv[0] == "/hrv-service/hrv/daily/2026-09-01/2026-10-01" and len(hrv) == 3
    assert [p for p in api.paths() if p.startswith("/weight-service/")] == ["/weight-service/weight/range/2026-09-01/2026-11-29"]


def test_activities_come_a_page_at_a_time(garmin_api):
    def page(request):
        start = int(request.url.params["start"])
        return [{"activityId": start + i} for i in range(garmin.PAGE if start < 2 * garmin.PAGE else 3)]
    api = garmin_api(Garmin(data={garmin.ACTIVITIES: page}))
    data = asyncio.run(garmin.fetch_live({"access_token": "AT"}, date(2026, 11, 1), date(2026, 11, 30)))
    assert len(data["activity"]) == 2 * garmin.PAGE + 3
    assert [r.url.params["start"] for r in api.requests if r.url.path == garmin.ACTIVITIES] == ["0", "50", "100"]


def test_one_kind_refused_is_a_warning_all_refused_is_an_error(garmin_api):
    garmin_api(Garmin(status={"/hrv-service/": 403}))
    data = asyncio.run(garmin.fetch_live({"access_token": "AT"}, date(2026, 11, 1), date(2026, 11, 3)))
    assert data["_warnings"] == ["Garmin refused access to hrv. It will be fetched again until Garmin allows it."]
    garmin_api(Garmin(status={"/": 403}))
    with pytest.raises(SmartError):
        asyncio.run(garmin.fetch_live({"access_token": "AT"}, date(2026, 11, 1), date(2026, 11, 3)))


@pytest.mark.parametrize("status,kind", [(401, "auth"), (429, "network"), (500, "network"), (400, "error")])
def test_failures_are_said_in_words(garmin_api, status, kind):
    garmin_api(Garmin(status={"/sleep-service/": status}))
    with pytest.raises(SmartError) as caught:
        asyncio.run(garmin.fetch_live({"access_token": "AT"}, date(2026, 11, 1), date(2026, 11, 3)))
    assert caught.value.kind == kind


# ---------------------------------------------------------------------------
# Garmin's answers as samples
# ---------------------------------------------------------------------------

def _ms(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp() * 1000)


GARMIN_DAY = {
    "daily": [{"calendarDate": "2026-11-20", "includesWellnessData": True,
               "movement": {"steps": {"value": 9120, "distanceInMeters": 7010.5}, "floorsAscended": {"value": 12}},
               "calories": {"burnedResting": 1710, "burnedActive": 540, "burnedTotal": 2250},
               "heartRate": {"restingValue": 52, "minValue": 48, "maxValue": 151},
               "stress": {"avgLevel": -1}, "bodyBattery": {"maxValue": 83, "minValue": 21}},
              {"calendarDate": "2026-11-21", "includesWellnessData": False, "movement": {"steps": {"value": 0}}}],
    "sleep": [{"calendarDate": "2026-11-21", "sleepTimeSeconds": 26400, "deepSleepSeconds": 4800, "remSleepSeconds": 6000,
               "lightSleepSeconds": 15600, "awakeSleepSeconds": 900,
               "sleepStartTimestampGMT": _ms("2026-11-21T07:10:00+00:00"), "sleepEndTimestampGMT": _ms("2026-11-21T14:35:00+00:00"),
               "sleepEndTimestampLocal": _ms("2026-11-21T06:35:00+00:00"),
               "averageSpO2Value": 95.0, "averageRespirationValue": 14.5,
               "sleepScores": {"overall": {"value": 84, "qualifierKey": "GOOD"}, "remPercentage": {"value": 23}}}],
    "hrv": [{"calendarDate": "2026-11-21", "lastNightAvg": 47, "weeklyAvg": 50, "status": "BALANCED"}],
    "weight": [{"timestampGMT": _ms("2026-11-21T15:02:00+00:00"), "weight": 78150.0, "bodyFat": 18.2, "bmi": 24.6}],
    "vo2max": [{"generic": {"calendarDate": "2026-11-21", "vo2MaxPreciseValue": 48.3, "vo2MaxValue": 48.0}},
               {"cycling": {"calendarDate": "2026-11-22", "vo2MaxValue": 51.0}}],
    "activity": [{"activityId": 123, "activityName": "Morning Run", "activityType": {"typeKey": "running"},
                  "startTimeGMT": "2026-11-21 16:00:00", "startTimeLocal": "2026-11-21 08:00:00",
                  "duration": 1800.4, "elapsedDuration": 1900.0, "distance": 5012.3, "calories": 410.0,
                  "averageHR": 148.0, "maxHR": 171.0, "elevationGain": 35.0}],
}


def test_a_garmin_day_becomes_samples():
    samples = {s["metric_type"]: s for s in garmin.normalize(GARMIN_DAY)}
    assert samples["step_count"]["value"] == 9120 and samples["step_count"]["start_date"] == "2026-11-20T12:00:00Z"
    assert samples["distance_walking_running"]["value"] == 7010.5 and samples["flights_climbed"]["value"] == 12
    assert (samples["active_energy"]["value"], samples["basal_energy"]["value"]) == (540, 1710)
    assert samples["resting_heart_rate"]["start_date"] == "2026-11-20T06:00:00Z"
    assert samples["body_battery"]["value"] == 83
    assert "stress_level" not in samples                 # -1 is Garmin's "not enough data"
    assert all(s["source_name"] == "Garmin" and s["device_kind"] == "watch" for s in samples.values())
    # A day without wellness data says nothing, even with zeros in it.
    assert not any(s["metadata"] and s["metadata"].get("day") == "2026-11-21" and s["metric_type"] == "step_count" for s in samples.values())


def test_a_night_keeps_its_times_and_stages():
    samples = {s["metric_type"]: s for s in garmin.normalize(GARMIN_DAY)}
    sleep = samples["sleep_total_duration"]
    assert (sleep["start_date"], sleep["end_date"]) == ("2026-11-21T07:10:00.000Z", "2026-11-21T14:35:00.000Z")
    assert sleep["value"] == 26400 and sleep["tz_offset_min"] == -480
    assert {m: samples[m]["value"] for m in ("sleep_deep", "sleep_rem", "sleep_light", "sleep_awake")} == {
        "sleep_deep": 4800, "sleep_rem": 6000, "sleep_light": 15600, "sleep_awake": 900}
    assert samples["sleep_score"]["value"] == 84
    assert samples["oxygen_saturation"]["value"] == 95 and samples["respiratory_rate"]["value"] == 14.5


def test_hrv_weight_and_vo2_max():
    samples = garmin.normalize(GARMIN_DAY)
    by = {s["metric_type"]: s for s in samples}
    assert by["hrv_rmssd"]["value"] == 47 and by["hrv_rmssd"]["metadata"]["status"] == "BALANCED"
    assert by["body_mass"]["value"] == pytest.approx(78.15) and by["body_mass"]["unit"] == "kg"   # grams, whatever the docs say
    assert by["body_fat_percentage"]["value"] == 18.2 and by["body_mass_index"]["value"] == 24.6
    assert [(s["value"], s["metadata"]["day"]) for s in samples if s["metric_type"] == "vo2_max"] == [(48.3, "2026-11-21"), (51.0, "2026-11-22")]


def test_weight_already_in_kilograms_stays():
    samples = garmin.normalize({"weight": [{"date": _ms("2026-11-21T15:02:00+00:00"), "weight": 78.15}]})
    assert samples[0]["value"] == 78.15


def test_an_activity_becomes_a_workout_where_it_happened():
    [w] = garmin.normalize_workouts(GARMIN_DAY)
    assert w["id"] == "garmin-act-123" and w["activity_type"] == "running" and w["name"] == "Morning Run"
    assert (w["start"], w["end"]) == ("2026-11-21T16:00:00.000Z", "2026-11-21T16:31:40.000Z")
    assert w["duration_s"] == 1800.4 and w["distance_m"] == 5012.3 and w["avg_hr"] == 148 and w["tz_offset_min"] == -480


def test_ids_stay_the_same_so_a_second_sync_brings_nothing_twice():
    assert [s["id"] for s in garmin.normalize(GARMIN_DAY)] == [s["id"] for s in garmin.normalize(json.loads(json.dumps(GARMIN_DAY)))]
    assert len({s["id"] for s in garmin.normalize(GARMIN_DAY)}) == len(garmin.normalize(GARMIN_DAY))


def test_odd_answers_are_skipped_not_fatal():
    odd = {"daily": [{"calendarDate": "not a day"}, {"calendarDate": "2026-11-20", "movement": None, "calories": "x"}],
           "sleep": [{"sleepTimeSeconds": 100}, {"sleepStartTimestampGMT": "x", "sleepEndTimestampGMT": 5, "sleepTimeSeconds": 9}],
           "hrv": [{"calendarDate": "2026-11-21"}], "weight": [{"weight": 70}], "vo2max": [{"generic": None}],
           "activity": [{"activityId": 1}, {"startTimeGMT": "2026-11-21 16:00:00", "duration": 10}]}
    assert garmin.normalize(odd) == [] and garmin.normalize_workouts(odd) == []


# ---------------------------------------------------------------------------
# The connection
# ---------------------------------------------------------------------------

def _days_back(days: int) -> dict:
    """Garmin's answers for the last few days, whatever the range asked for."""
    today = datetime.now(timezone.utc).date()
    return {garmin.RANGES["daily"][0]: {"data": [
        {"calendarDate": (today - timedelta(days=i)).isoformat(), "movement": {"steps": {"value": 8000 + i}},
         "bodyBattery": {"maxValue": 70 + i}, "stress": {"avgLevel": 25}} for i in range(1, days + 1)]}}


def test_connecting_with_a_key_brings_in_garmin(client, garmin_api):
    api = garmin_api(Garmin(data=_days_back(5)))
    r = client.post("/api/connections/garmin", json={"api_key": "my-key"})
    assert r.status_code == 200, r.text
    cid = r.json()["connection_id"]
    conn = connections.get(cid, include_credentials=True)
    assert (conn["kind"], conn["provider"], conn["mode"], conn["display_name"]) == ("wearable", "garmin", "live", "Garmin")
    assert conn["credentials"]["api_key"] == "my-key" and conn["status"] == "active"
    listed = next(c for c in client.get("/api/connections").json()["connections"] if c["id"] == cid)
    assert listed["sample_count"] >= 15 and "api_key" not in json.dumps(listed)
    assert listed["has_refresh_token"]          # the key renews access, so it isn't a one-time import
    metrics = {m["metric"] for m in client.get("/api/biometrics/metrics").json()["metrics"]}
    assert {"step_count", "body_battery", "stress_level"} <= metrics
    assert api.paths().count(garmin.TOKEN_PATH) == 1     # bought once, when connecting

    # A new key, when the last ran out, goes into the same source.
    again = client.post("/api/connections/garmin", json={"api_key": "new-key"}).json()
    assert again == {"connection_id": cid, "created": False}
    assert connections.get(cid, include_credentials=True)["credentials"]["api_key"] == "new-key"


def test_a_wrong_key_is_said_straight_away(client, garmin_api):
    garmin_api(Garmin(token_status=401))
    r = client.post("/api/connections/garmin", json={"api_key": "wrong"})
    assert r.status_code == 400 and "Personal API key" in r.json()["detail"]
    assert not [c for c in client.get("/api/connections").json()["connections"] if c["provider"] == "garmin"]


def test_garmin_has_no_sign_in_page(client):
    r = client.post("/api/connections/wearable", json={"provider": "garmin", "mode": "live"})
    assert r.status_code == 400 and "key" in r.json()["detail"]


def test_a_token_is_reused_and_renewed_from_the_key_when_it_ends(client, garmin_api):
    api = garmin_api(Garmin(data=_days_back(2)))
    cid = client.post("/api/connections/garmin", json={"api_key": "k"}).json()["connection_id"]
    client.post(f"/api/connections/{cid}/sync")
    assert api.paths().count(garmin.TOKEN_PATH) == 1
    creds = connections.get(cid, include_credentials=True)["credentials"]
    connections.update(cid, credentials={**creds, "expires_at": time.time() - 1})
    client.post(f"/api/connections/{cid}/sync")
    assert api.paths().count(garmin.TOKEN_PATH) == 2
    assert connections.get(cid, include_credentials=True)["credentials"]["expires_at"] > time.time()


def test_a_rejected_token_is_renewed_once_and_a_dead_key_asks_for_a_new_one(client, garmin_api):
    api = garmin_api(Garmin(data=_days_back(2)))
    cid = client.post("/api/connections/garmin", json={"api_key": "k"}).json()["connection_id"]
    api.status = {"/sleep-service/": 401}
    api.token_status = 401          # the key has run out too
    client.post(f"/api/connections/{cid}/sync")
    conn = connections.get(cid)
    assert conn["status"] == "needs_reauth" and "Personal API key" in conn["last_error"]
    assert cid not in {c["id"] for c in sync.due_connections(0, 0)}


def test_garmin_is_asked_less_often_than_the_setting(client, garmin_api):
    garmin_api(Garmin(data=_days_back(2)))
    cid = client.post("/api/connections/garmin", json={"api_key": "k"}).json()["connection_id"]
    asyncio.run(sync.sync_connection(cid, "manual"))
    from app.core.db import db
    with db() as c:
        c.execute("UPDATE connections SET last_sync_at = ? WHERE id = ?", (time.time() - 5 * 3600, cid))
    assert cid not in {c["id"] for c in sync.due_connections(24, 4)}
    with db() as c:
        c.execute("UPDATE connections SET last_sync_at = ? WHERE id = ?", (time.time() - 9 * 3600, cid))
    assert cid in {c["id"] for c in sync.due_connections(24, 4)}


def test_simulated_garmin_fills_its_own_metrics(client):
    r = client.post("/api/connections/wearable", json={"provider": "garmin", "mode": "simulated"})
    assert r.status_code == 200, r.text
    metrics = {m["metric"] for m in client.get("/api/biometrics/metrics").json()["metrics"]}
    assert {"body_battery", "stress_level", "hrv_rmssd", "vo2_max", "sleep_duration", "body_mass"} <= metrics
    workouts = client.get("/api/biometrics/workouts", params={"days": 90})
    assert workouts.status_code == 200 and workouts.json()["workouts"]
    sleep = client.get("/api/biometrics/daily", params={"metric": "sleep_duration", "days": 30}).json()["points"]
    assert len(sleep) >= 28 and all(4 < p["value"] < 11 for p in sleep)       # 7.2 hours give or take: about one run in 250 has a night under 5
