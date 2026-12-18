"""
Garmin Connect, through Garmin's Personal API.

There's no app to register and no sign-in page. The person makes a Personal API key in Garmin Connect (Settings, Personal
API Key, valid from 30 days to a year) and pastes it here. The key buys a bearer token that lasts a day: a bare JWT, with its
end in the ``exp`` claim. Garmin limits how often a key may be exchanged, so a token is kept with the connection and used
until an hour before it ends, never bought per sync.

Data comes from Garmin Connect's own services (https://developer.garmin.com/gc-developer-program/personal/swagger-docs/),
by calendar date, each with its own longest range per request. That's what Garmin keeps out of Apple Health and Health
Connect: HRV, Body Battery, stress, sleep score and VO2 max, beside steps, sleep, weight and activities.
"""

from __future__ import annotations

import base64
import json
import math
import random
import time
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, Optional

import httpx

from app.connectors import wearable_common as wc
from app.connectors.smart import SmartError, USER_AGENT, retry_after_seconds

BASE_URL = "https://personal.connectapi.garmin.com"
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
SOURCE = "Garmin"
# A token is renewed this long before Garmin's end for it (Garmin's own client does the same).
RENEW_BEFORE_S = 3600
MAX_KEY_LENGTH = 4096
# Garmin doesn't publish its limits, and people have been cut off after a few dozen requests in a day. A sync makes about six.
MIN_SYNC_HOURS = 8
PAGE = 50
MAX_PAGES = 40

# What's fetched: name -> (path, longest range per request in days). {start} and {end} go in the path; otherwise they're
# the startDate and endDate parameters.
RANGES: dict[str, tuple[str, int]] = {
    "daily": ("/usersummary-service/v2/dailysummaries", 31),
    "sleep": ("/sleep-service/sleep/dailySleepSummariesByDate", 31),
    "hrv": ("/hrv-service/hrv/daily/{start}/{end}", 31),
    "weight": ("/weight-service/weight/range/{start}/{end}", 90),
    "vo2max": ("/metrics-service/metrics/maxmet/daily/{start}/{end}", 31),
}
ACTIVITIES = "/activitylist-service/activities/search/activities"
FETCHED = (*RANGES, "activity")


# ---------------------------------------------------------------------------
# The key and its token
# ---------------------------------------------------------------------------

def clean_key(key: Any) -> str:
    key = (key or "").strip() if isinstance(key, str) else ""
    if not key or len(key) > MAX_KEY_LENGTH or any(c.isspace() for c in key):
        raise SmartError("That doesn't look like a Garmin Personal API key. Copy the whole key from Garmin Connect.", "auth")
    return key


def _expiry(token: str) -> Optional[float]:
    """The ``exp`` claim of a JWT. Nothing here relies on what else it says, so its signature isn't checked."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        exp = float(claims["exp"])
    except (IndexError, KeyError, TypeError, ValueError):
        return None
    return exp if math.isfinite(exp) else None


async def exchange_key(key: str, client: Optional[httpx.AsyncClient] = None) -> dict[str, Any]:
    """The key for a day's token, as the credentials a connection keeps."""
    key = clean_key(key)
    own = client is None
    client = client or httpx.AsyncClient(timeout=30.0, headers={"User-Agent": USER_AGENT})
    try:
        resp = await client.post(f"{BASE_URL}{TOKEN_PATH}", headers={"Authorization": f"ApiKey {key}", "Accept": "*/*"})
    except httpx.HTTPError as exc:
        raise SmartError("Couldn't reach Garmin. Syntropy will try again.", "network") from exc
    finally:
        if own:
            await client.aclose()
    if resp.status_code == 429 or resp.status_code >= 500:
        raise SmartError(f"Garmin couldn't give access just now ({resp.status_code}). Syntropy will try again.", "network",
                         retry_after=_retry_after(resp))
    if resp.status_code != 200:
        raise SmartError("Garmin didn't accept the Personal API key. It may have expired or been deleted: make a new one in "
                         "Garmin Connect, under Settings, Personal API Key, and connect again with it.", "auth")
    token = resp.text.strip()
    exp = _expiry(token)
    if not token or exp is None:
        raise SmartError("Garmin sent an answer without a usable token. Syntropy will try again.", "network")
    # An hour early, but never so early that a token near the key's own end is renewed at every sync.
    renew_at = exp - min(RENEW_BEFORE_S, max(0.0, exp - time.time()) / 2)
    return {"api_key": key, "access_token": token, "token_expires": exp, "expires_at": renew_at}


async def refresh(credentials: dict[str, Any]) -> dict[str, Any]:
    if not credentials.get("api_key"):
        raise SmartError("This Garmin connection has no key. Connect again with a Personal API key.", "auth")
    return await exchange_key(credentials["api_key"])


def _retry_after(resp: httpx.Response) -> Optional[float]:
    """Garmin's 429 says when in its body: {"count": 6, "limit": 5, "retryInSeconds": 73000}."""
    try:
        seconds = float(resp.json().get("retryInSeconds"))
    except (ValueError, TypeError, AttributeError):
        seconds = 0
    return seconds if math.isfinite(seconds) and seconds > 0 else retry_after_seconds(resp)


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def _stretches(since: date, until: date, days: int) -> list[tuple[date, date]]:
    out, start = [], since
    while start <= until:
        end = min(start + timedelta(days=days - 1), until)
        out.append((start, end))
        start = end + timedelta(days=1)
    return out


async def _get(client: httpx.AsyncClient, token: str, path: str, what: str, params: Optional[dict[str, Any]] = None) -> Any:
    try:
        resp = await client.get(f"{BASE_URL}{path}", params=params, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise SmartError("Couldn't reach Garmin. Syntropy will try again.", "network") from exc
    if resp.status_code == 401:
        raise SmartError("Garmin rejected the access token.", "auth")
    if resp.status_code == 403:
        raise wc.Refused(what)
    if resp.status_code in (204, 404):
        return None
    if resp.status_code == 429 or resp.status_code >= 500:
        raise SmartError(f"Garmin couldn't send {what.replace('_', ' ')} just now ({resp.status_code}). Syntropy will try again.",
                         "network", retry_after=_retry_after(resp))
    if resp.status_code != 200:
        raise SmartError(f"Garmin wouldn't send {what.replace('_', ' ')} ({resp.status_code}). Syntropy will try again.", "error")
    try:
        return resp.json()
    except ValueError:
        raise SmartError(f"Garmin sent {what.replace('_', ' ')} that couldn't be read. Syntropy will try again.", "network") from None


def _rows(name: str, body: Any) -> list[dict[str, Any]]:
    if name == "daily":
        body = (body or {}).get("data") if isinstance(body, dict) else None
    elif name == "hrv":
        body = (body or {}).get("hrvSummaries") if isinstance(body, dict) else None
    elif name == "weight":
        days = (body or {}).get("dailyWeightSummaries") if isinstance(body, dict) else None
        body = [m for d in days or [] if isinstance(d, dict) for m in d.get("allWeightMetrics") or []]
    return [r for r in body or [] if isinstance(r, dict)] if isinstance(body, list) else []


async def _activities(client: httpx.AsyncClient, token: str, since: date, until: date) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for page in range(MAX_PAGES):
        rows = _rows("activity", await _get(client, token, ACTIVITIES, "activities", {
            "startDate": since.isoformat(), "endDate": until.isoformat(), "start": page * PAGE, "limit": PAGE}))
        out.extend(rows)
        if len(rows) < PAGE:
            return out
    raise wc.too_many_pages("Garmin", "activities")


async def fetch_live(credentials: dict[str, Any], since: date, until: date) -> dict[str, list[dict[str, Any]]]:
    data: dict[str, Any] = {name: [] for name in FETCHED}
    refused: list[wc.Refused] = []
    token = credentials["access_token"]
    async with httpx.AsyncClient(timeout=30.0, headers={"User-Agent": USER_AGENT}) as client:
        for name, (path, days) in RANGES.items():
            try:
                for start, end in _stretches(since, until, days):
                    if "{start}" in path:
                        body = await _get(client, token, path.format(start=start.isoformat(), end=end.isoformat()), name,
                                          {"includeAll": "true"} if name == "weight" else None)
                    else:
                        body = await _get(client, token, path, name, {"startDate": start.isoformat(), "endDate": end.isoformat()})
                    data[name].extend(_rows(name, body))
            except wc.Refused as exc:
                refused.append(exc)
        try:
            data["activity"] = await _activities(client, token, since, until)
        except wc.Refused as exc:
            refused.append(exc)
    data["_warnings"] = wc.refusals("Garmin", refused, len(FETCHED), None, {})
    return data


# ---------------------------------------------------------------------------
# Garmin's answers as samples and workouts
# ---------------------------------------------------------------------------

def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _day(value: Any) -> Optional[str]:
    try:
        return date.fromisoformat(str(value)[:10]).isoformat() if value else None
    except ValueError:
        return None


def _moment(value: Any) -> Optional[datetime]:
    """Garmin's times: epoch milliseconds, as a number or as text, or an ISO time with no zone (taken as what it says)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)) or str(value).strip().lstrip("-").isdigit():
            return datetime.fromtimestamp(float(value) / 1000, timezone.utc)
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00").replace(" ", "T"))
    except (ValueError, OverflowError, OSError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _offset(gmt: Optional[datetime], local: Optional[datetime]) -> Optional[int]:
    """Where it happened, from Garmin's two clocks for one moment. Zero is left to the person's home zone."""
    if not gmt or not local:
        return None
    minutes = round((local.replace(tzinfo=None) - gmt.replace(tzinfo=None)).total_seconds() / 60)
    return minutes if minutes and abs(minutes) <= 18 * 60 else None


def _sample(sid: str, metric: str, value: float, unit: str, start: str, end: Optional[str] = None, day: Optional[str] = None,
            meta: Optional[dict[str, Any]] = None, offset: Optional[int] = None) -> dict[str, Any]:
    metadata = dict(meta or {})
    if day:
        metadata["day"] = day
    sample = {"id": sid, "metric_type": metric, "hk_identifier": f"Garmin.{metric}", "value": float(value), "unit": unit,
              "start_date": start, "end_date": end or start, "source_name": SOURCE, "device_name": "Garmin",
              "device_kind": "watch", "metadata": metadata or None}
    if offset is not None:
        sample["tz_offset_min"] = offset
    return sample


# Daily summary: (group, field, metric, unit, whether it's the day's total). A total counts at midday; a reading such as the
# morning's resting heart rate or Body Battery's high, early in the day.
DAILY: tuple[tuple[str, str, str, str, bool], ...] = (
    ("steps", "value", "step_count", "count", True),
    ("steps", "distanceInMeters", "distance_walking_running", "m", True),
    ("floorsAscended", "value", "flights_climbed", "count", True),
    ("calories", "burnedActive", "active_energy", "kcal", True),
    ("calories", "burnedResting", "basal_energy", "kcal", True),
    ("calories", "burnedTotal", "total_energy", "kcal", True),
    ("heartRate", "restingValue", "resting_heart_rate", "count/min", False),
    ("stress", "avgLevel", "stress_level", "score", False),
    ("bodyBattery", "maxValue", "body_battery", "score", False),
)


def _group(row: dict[str, Any], name: str) -> dict[str, Any]:
    if name in ("steps", "floorsAscended"):
        return _obj(_obj(row.get("movement")).get(name))
    return _obj(row.get(name))


def normalize(data: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in _list(data.get("daily")):
        day = _day(row.get("calendarDate"))
        if not day or row.get("includesWellnessData") is False:
            continue
        for group, field, metric, unit, total in DAILY:
            value = _num(_group(row, group).get(field))
            # Garmin says "not measured" with zero or a negative (stress -1, -2), never a real day's value for these.
            if value is None or value <= 0:
                continue
            out.append(_sample(f"garmin-day-{day}-{metric}", metric, value, unit, f"{day}T{'12' if total else '06'}:00:00Z", day=day,
                               meta={"rollup": "daily"} if total else None))
    for s in _list(data.get("sleep")):
        start, end = _moment(s.get("sleepStartTimestampGMT")), _moment(s.get("sleepEndTimestampGMT"))
        asleep = _num(s.get("sleepTimeSeconds"))
        if not start or not end or end <= start or not asleep:
            continue
        day = _day(s.get("calendarDate"))
        offset = _offset(end, _moment(s.get("sleepEndTimestampLocal")))
        key = f"garmin-sleep-{day or _stamp(start)}"
        span = (_stamp(start), _stamp(end))
        out.append(_sample(f"{key}-total", "sleep_total_duration", asleep, "s", *span, day=day, offset=offset))
        for field, metric in (("deepSleepSeconds", "sleep_deep"), ("remSleepSeconds", "sleep_rem"),
                              ("lightSleepSeconds", "sleep_light"), ("awakeSleepSeconds", "sleep_awake")):
            if (value := _num(s.get(field))) is not None:
                out.append(_sample(f"{key}-{metric}", metric, value, "s", *span, day=day, offset=offset))
        score = _num(_obj(_obj(s.get("sleepScores")).get("overall")).get("value"))
        if score is not None:
            out.append(_sample(f"{key}-score", "sleep_score", score, "score", span[1], day=day, offset=offset))
        for field, metric, unit in (("averageSpO2Value", "oxygen_saturation", "%"), ("averageRespirationValue", "respiratory_rate", "count/min")):
            if (value := _num(s.get(field))) is not None and value > 0:
                out.append(_sample(f"{key}-{metric}", metric, value, unit, *span, day=day, offset=offset))
    for h in _list(data.get("hrv")):
        day, value = _day(h.get("calendarDate")), _num(h.get("lastNightAvg"))
        if day and value:
            # Garmin's overnight HRV is RMSSD, averaged over the night that ends this morning.
            out.append(_sample(f"garmin-hrv-{day}", "hrv_rmssd", value, "ms", f"{day}T06:00:00Z", day=day,
                               meta={k: v for k, v in (("status", h.get("status")), ("weekly_avg", h.get("weeklyAvg"))) if v is not None} or None))
    for w in _list(data.get("weight")):
        when = _moment(w.get("timestampGMT")) or _moment(w.get("date"))
        if not when:
            continue
        at, key = _stamp(when), f"garmin-weight-{int(when.timestamp())}"
        weight = _num(w.get("weight"))
        if weight:
            # Garmin's docs say kilograms; what it sends is grams.
            out.append(_sample(f"{key}-mass", "body_mass", weight / 1000 if weight >= 1000 else weight, "kg", at))
        for field, metric, unit in (("bodyFat", "body_fat_percentage", "%"), ("bmi", "body_mass_index", "kg/m²")):
            if (value := _num(w.get(field))) is not None and value > 0:
                out.append(_sample(f"{key}-{metric}", metric, value, unit, at))
    for v in _list(data.get("vo2max")):
        best = next((v.get(k) for k in ("generic", "cycling") if isinstance(v.get(k), dict)
                     and _num(v[k].get("vo2MaxPreciseValue") or v[k].get("vo2MaxValue"))), None)
        day = _day((best or {}).get("calendarDate"))
        if best and day:
            out.append(_sample(f"garmin-vo2-{day}", "vo2_max", _num(best.get("vo2MaxPreciseValue") or best.get("vo2MaxValue")),  # type: ignore[arg-type]
                               "mL/kg·min", f"{day}T12:00:00Z", day=day))
    return out


def normalize_workouts(data: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for a in _list(data.get("activity")):
        start = _moment(a.get("startTimeGMT"))
        duration = _num(a.get("duration")) or _num(a.get("elapsedDuration"))
        if not a.get("activityId") or not start or not duration:
            continue
        end = start + timedelta(seconds=_num(a.get("elapsedDuration")) or duration)
        kind = str(_obj(a.get("activityType")).get("typeKey") or "activity")
        meta = {k: v for k, v in (("training_effect", a.get("aerobicTrainingEffect")), ("vo2_max", a.get("vO2MaxValue")),
                                  ("moving_s", a.get("movingDuration"))) if v is not None}
        workout = {"id": f"garmin-act-{a['activityId']}", "activity_type": kind,
                   "name": str(a.get("activityName") or kind.replace("_", " ").title())[:200],
                   "start": _stamp(start), "end": _stamp(end), "duration_s": duration,
                   "total_energy_kcal": _num(a.get("calories")), "distance_m": _num(a.get("distance")),
                   "avg_hr": _num(a.get("averageHR")), "max_hr": _num(a.get("maxHR")),
                   "elevation_ascent_m": _num(a.get("elevationGain")), "source_name": SOURCE, "device_name": "Garmin",
                   "metadata": meta or None}
        if (offset := _offset(start, _moment(a.get("startTimeLocal")))) is not None:
            workout["tz_offset_min"] = offset
        out.append(workout)
    return out


# ---------------------------------------------------------------------------
# Simulated
# ---------------------------------------------------------------------------

def simulate(days: int = 90, until: Optional[date] = None, seed: str = "garmin",
             tz: tzinfo = timezone.utc) -> dict[str, list[dict[str, Any]]]:
    """``days`` ending ``until``, in Garmin's own shapes, on the clock in ``tz``."""
    rng = random.Random(seed)
    now = datetime.now(timezone.utc)
    until = until or now.astimezone(tz).date()
    data: dict[str, list[dict[str, Any]]] = {name: [] for name in FETCHED}

    def at(day: date, hour: float) -> datetime:
        return datetime(day.year, day.month, day.day, tzinfo=tz) + timedelta(hours=hour)

    def ms(moment: datetime) -> int:
        return int(moment.timestamp() * 1000)

    weight = 78.0 + rng.uniform(-6, 6)
    for i in range(days):
        day = until - timedelta(days=days - 1 - i)
        trend = math.sin(i / 9)
        steps = int(max(1500, rng.gauss(9000 + 1500 * trend, 2500)))
        data["daily"].append({"calendarDate": day.isoformat(), "includesWellnessData": True,
                              "movement": {"steps": {"value": steps, "distanceInMeters": round(steps * 0.78)},
                                           "floorsAscended": {"value": rng.randint(2, 18)}},
                              "calories": {"burnedActive": int(steps * 0.045 + rng.uniform(80, 250)), "burnedResting": 1700,
                                           "burnedTotal": int(1700 + steps * 0.045 + rng.uniform(80, 250))},
                              "heartRate": {"restingValue": int(round(54 - 2 * trend + rng.gauss(0, 1.5)))},
                              "stress": {"avgLevel": int(max(8, rng.gauss(30 - 6 * trend, 7)))},
                              "bodyBattery": {"maxValue": int(min(100, max(25, rng.gauss(78 + 8 * trend, 9))))}})
        sleep_start = at(day - timedelta(days=1), 23 + rng.uniform(-1, 1))
        asleep = int(rng.gauss(7.2, 0.6) * 3600)
        deep, rem = int(asleep * rng.uniform(0.13, 0.2)), int(asleep * rng.uniform(0.18, 0.25))
        awake = int(rng.uniform(600, 2400))
        sleep_end = sleep_start + timedelta(seconds=asleep + awake)
        local = sleep_end.utcoffset() or timedelta(0)
        if sleep_end <= now:        # Garmin has a night once it's over
            data["sleep"].append({"calendarDate": day.isoformat(), "sleepTimeSeconds": asleep, "deepSleepSeconds": deep,
                                  "remSleepSeconds": rem, "lightSleepSeconds": asleep - deep - rem, "awakeSleepSeconds": awake,
                                  "sleepStartTimestampGMT": ms(sleep_start), "sleepEndTimestampGMT": ms(sleep_end),
                                  "sleepEndTimestampLocal": ms(sleep_end + local),
                                  "averageSpO2Value": round(rng.uniform(94, 98), 1), "averageRespirationValue": round(rng.uniform(13, 16), 1),
                                  "sleepScores": {"overall": {"value": int(min(99, max(40, rng.gauss(78 + 6 * trend, 8))))}}})
            data["hrv"].append({"calendarDate": day.isoformat(), "lastNightAvg": int(round(48 + 6 * trend + rng.gauss(0, 4))), "status": "BALANCED"})
        if i % 3 == 0 and at(day, 7.1) <= now:
            weight += rng.gauss(-0.02, 0.25)
            data["weight"].append({"timestampGMT": ms(at(day, 7.1)), "weight": round(weight * 1000), "bodyFat": round(rng.uniform(17, 20), 1),
                                   "bmi": round(weight / 1.78 ** 2, 1)})
        if i % 7 == 0:
            data["vo2max"].append({"generic": {"calendarDate": day.isoformat(), "vo2MaxPreciseValue": round(47 + trend + rng.uniform(-0.5, 0.5), 1)}})
        start, minutes = at(day, 17.5 + rng.uniform(0, 2)), rng.uniform(25, 75)
        if rng.random() < 0.5 and start + timedelta(minutes=minutes) <= now:
            data["activity"].append({"activityId": int(start.timestamp()), "activityName": "Running", "activityType": {"typeKey": "running"},
                                     "startTimeGMT": start.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                                     "startTimeLocal": start.strftime("%Y-%m-%d %H:%M:%S"),
                                     "duration": minutes * 60, "distance": minutes * 60 * 2.9, "calories": minutes * 11,
                                     "averageHR": rng.randint(135, 158), "maxHR": rng.randint(165, 182), "elevationGain": rng.uniform(10, 120)})
    return data
