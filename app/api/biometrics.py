"""Wearable & sensor biometrics, companion-app ingest and pairing."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from typing import Annotated, Any, Iterable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, field_validator

from app.api.deps import check_access, phone_origin, request_origin, resolve_profile, visible_profile_ids
from app.core import auth, config, context, security, settings, tls
from app.core.uploads import UPLOAD_ENCODINGS
from app.services import healthkit_import, network
from app.services.qr import pairing_qr
from app.store import accounts, activity, biometrics, connections, devices, sleep, training

router = APIRouter(tags=["biometrics"])
user = Depends(auth.require_user)


@router.get("/api/biometrics/overview", dependencies=[user])
def overview(profile: Optional[str] = None, brief: bool = False, tiles: Optional[str] = None) -> dict:
    """``brief`` returns only the headline tiles and whether any samples exist (the Overview page), skipping the
    per-source totals that have to count every sample."""
    prof = resolve_profile(profile)
    if brief:
        chosen = [m for m in (tiles or "").split(",") if m] or None
        return {"headline": biometrics.headline(prof["id"], chosen), "has_samples": biometrics.has_samples(prof["id"])}
    return {**biometrics.overview(prof["id"]), "activity": activity.counts(prof["id"])}


@router.get("/api/biometrics/metrics", dependencies=[user])
def metrics(profile: Optional[str] = None, latest: bool = False) -> dict:
    """``latest`` adds each metric's most recent daily value (the Trends list)."""
    prof = resolve_profile(profile)
    found = biometrics.available_metrics(prof["id"])
    return {"metrics": biometrics.with_latest_values(prof["id"], found) if latest else found, "left_out": biometrics.left_out(prof["id"])}


@router.get("/api/biometrics/daily", dependencies=[user])
def daily(metric: str, profile: Optional[str] = None, days: int = Query(30, ge=1, le=3650),
                source: Optional[str] = None) -> dict:
    prof = resolve_profile(profile)
    return biometrics.daily_series(prof["id"], metric, days=days, source=source)


@router.get("/api/simulated-data", dependencies=[user])
def simulated_data(profile: Optional[str] = None) -> dict:
    """Whether this person's record holds demo data, so the app can say so wherever it's shown."""
    prof = resolve_profile(profile)
    return {"simulated": biometrics.has_simulated(prof["id"])}


@router.get("/api/biometrics/sleep", dependencies=[user])
def sleep_nights(profile: Optional[str] = None, days: int = Query(30, ge=1, le=3650), source: Optional[str] = None) -> dict:
    """Night by night: bedtime, wake time and stages, with averages and how regular the schedule was."""
    prof = resolve_profile(profile)
    return sleep.nights(prof["id"], days=days, source=source)


@router.get("/api/biometrics/samples", dependencies=[user])
def samples(profile: Optional[str] = None, metric: Optional[str] = None, limit: int = Query(100, ge=1, le=2000),
            left_out: bool = False, until: Optional[str] = Query(None, max_length=10)) -> dict:
    """Newest first, each with what to call it and its value as the person reads it. ``metric`` is what a daily figure is worked
    out from, ``until`` (a date) reaches older ones, and ``left_out`` keeps the readings stored but not counted in the daily
    numbers, each with why (``flag``)."""
    prof = resolve_profile(profile)
    try:
        found = biometrics.recent_samples(prof["id"], metric, limit, left_out, until)
    except (ValueError, OverflowError):
        raise HTTPException(400, "Dates must look like 2026-01-31.")
    return {"samples": [biometrics.with_reading_text(s) for s in found]}


@router.delete("/api/biometrics/samples/{sample_id:path}", dependencies=[user])
def delete_sample(sample_id: str, profile: Optional[str] = None) -> dict:
    """Removes one wrong reading (a child on the scale, say). A later sync of the same reading leaves it out."""
    prof = resolve_profile(profile, "manage")
    if not biometrics.delete_sample(prof["id"], sample_id):
        raise HTTPException(404, "That reading isn't stored.")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Companion app (iOS) — device-token authenticated
# ---------------------------------------------------------------------------

def _clip(limit: int) -> BeforeValidator:
    """Text longer than the server keeps is cut to fit rather than refused: a refused batch is sent again on every
    sync, so one odd item would stop everything after it from ever arriving."""
    return BeforeValidator(lambda v: v[:limit] if isinstance(v, str) else v)


Text40, Text80, Text100, Text120, Text200 = (Annotated[str, _clip(n)] for n in (40, 80, 100, 120, 200))
class IngestSample(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    id: str = Field(..., max_length=200)
    metric_type: Text100
    hk_identifier: Optional[Text200] = None
    value: float
    unit: Optional[Text40] = ""
    start_date: str
    end_date: Optional[str] = None
    device_id: Optional[str] = None
    device_name: Optional[str] = None
    source_name: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None
    tz_offset_min: Optional[int] = None     # minutes from UTC where this was measured; an app may send it, none has to


class WorkoutHeartRate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    t: str = Field(..., max_length=40)
    min: float
    avg: float
    max: float


class WorkoutRoutePoint(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    t: Optional[str] = Field(None, max_length=40)
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    alt: Optional[float] = None
    speed: Optional[float] = None


def _points(model: type[BaseModel], points: Any) -> list[dict[str, Any]]:
    """A point that doesn't make sense (a latitude of 91) goes alone: the workout it's on is worth keeping."""
    out = []
    for p in points if isinstance(points, list) else []:
        try:
            out.append(model.model_validate(p).model_dump())
        except ValidationError:
            continue
    return out


class IngestWorkout(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    id: str = Field(..., max_length=200)
    activity_type: Annotated[Optional[int], BeforeValidator(lambda v: v if isinstance(v, int) else None)] = None
    name: Optional[Text120] = "Workout"
    start: str
    end: Optional[str] = None
    tz_offset_min: Optional[int] = None
    duration_s: Optional[float] = None
    active_energy_kcal: Optional[float] = None
    total_energy_kcal: Optional[float] = None
    distance_m: Optional[float] = None
    step_count: Optional[float] = None
    avg_hr: Optional[float] = None
    max_hr: Optional[float] = None
    min_hr: Optional[float] = None
    elevation_ascent_m: Optional[float] = None
    elevation_descent_m: Optional[float] = None
    indoor: Optional[bool] = None
    temperature_c: Optional[float] = None
    humidity_pct: Optional[float] = None
    source_name: Optional[Text200] = None
    device_name: Optional[Text200] = None
    metadata: Optional[dict[str, Any]] = None
    heart_rate: list[dict[str, Any]] = Field(default_factory=list, max_length=500_000)     # thinned when stored
    route: list[dict[str, Any]] = Field(default_factory=list, max_length=500_000)

    @field_validator("heart_rate", mode="before")
    @classmethod
    def _readable_heart_rate(cls, v: Any) -> list[dict[str, Any]]:
        return _points(WorkoutHeartRate, v)

    @field_validator("route", mode="before")
    @classmethod
    def _readable_route(cls, v: Any) -> list[dict[str, Any]]:
        return _points(WorkoutRoutePoint, v)


class IngestEvent(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    id: str = Field(..., max_length=200)
    event_type: Text80
    category: Optional[Text40] = "other"
    name: Optional[Text120] = ""
    start: str
    tz_offset_min: Optional[int] = None
    end: Optional[str] = None
    value: Optional[float] = None
    value_label: Optional[Text200] = None
    source_name: Optional[Text200] = None
    metadata: Optional[dict[str, Any]] = None


class IngestDeleted(BaseModel):
    id: str = Field(..., max_length=200)
    kind: str = Field("sample", pattern="^(sample|workout|event)$")


class IngestBatch(BaseModel):
    device_id: str = Field(..., max_length=200)
    device_name: Text200
    os_version: Optional[str] = None
    app_version: Optional[str] = None
    sync_trigger: str = "manual"
    synced_at: Optional[float] = None
    # Read one at a time below: a batch that's refused is sent again on every sync, so one odd item would stop everything after it
    # from arriving.
    samples: list[Any] = Field(default_factory=list, max_length=20000)
    workouts: list[Any] = Field(default_factory=list, max_length=2000)
    events: list[Any] = Field(default_factory=list, max_length=20000)
    deleted: list[Any] = Field(default_factory=list, max_length=20000)     # what was deleted on the phone
    profile_id: Optional[str] = None


def _readable(model: type[BaseModel], items: list[Any]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """The items that make sense, and for the rest how many had which field wrong (never what it held)."""
    good: list[dict[str, Any]] = []
    wrong: dict[str, int] = {}
    for item in items:
        try:
            good.append(model.model_validate(item).model_dump())
        except ValidationError as exc:
            field = str(exc.errors()[0]["loc"][0]) if exc.errors()[0]["loc"] else "item"
            wrong[field] = wrong.get(field, 0) + 1
    return good, wrong


def _ingest_target(principal: auth.Principal, profile_id: Optional[str]) -> tuple[str, Optional[str]]:
    if principal.kind == "device":
        dev = devices.get_device(principal.device_id or "")
        return dev["profile_id"], dev.get("connection_id")  # type: ignore[index]
    return resolve_profile(profile_id)["id"], None


def _store(profile_id: str, connection_id: Optional[str], samples: list[dict], workouts: list[dict], events: list[dict],
           batch_meta: dict[str, Any], deleted_ids: Iterable[str] = (), deleted: Iterable[dict[str, Any]] = ()) -> dict:
    try:
        result = biometrics.insert_samples(profile_id, connection_id, samples, batch_meta=batch_meta, deleted_ids=deleted_ids)
        result["workouts_received"] = len(workouts)
        stored = activity.store_workouts(profile_id, connection_id, workouts)
        result.update(workouts_inserted=stored["inserted"], workouts_updated=stored["updated"], workouts_rejected=stored["rejected"])
        result["events_received"] = len(events)
        stored = activity.store_events(profile_id, connection_id, events)
        result.update(events_inserted=stored["inserted"], events_updated=stored["updated"], events_rejected=stored["rejected"])
        result["deleted"] = biometrics.delete_from_phone(profile_id, deleted)
    except biometrics.SourceGone as exc:
        raise HTTPException(410, str(exc)) from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, f"Invalid item: {exc}")
    if connection_id:
        connections.update(connection_id, last_sync_at=time.time(), last_sync_status="success", status="active", last_error=None)
    return result


@router.post("/api/ingest/wearables")
async def ingest(batch: IngestBatch, principal: auth.Principal = Depends(auth.require_device_or_user)) -> dict:
    """Companion-app ingest: raw HealthKit samples, workouts and category events."""
    profile_id, connection_id = _ingest_target(principal, batch.profile_id)
    # Large backfills take a second or more; keep the event loop (and the dashboard) responsive.
    def store() -> dict:
        samples, samples_wrong = _readable(IngestSample, batch.samples)
        workouts, workouts_wrong = _readable(IngestWorkout, batch.workouts)
        events, events_wrong = _readable(IngestEvent, batch.events)
        deleted, deleted_wrong = _readable(IngestDeleted, batch.deleted)
        result = _store(profile_id, connection_id, samples, workouts, events,
                        {"device_id": batch.device_id, "device_name": batch.device_name, "os_version": batch.os_version,
                         "app_version": batch.app_version, "sync_trigger": batch.sync_trigger},
                        deleted=deleted)
        n = sum(samples_wrong.values())
        result["received"] += n
        result["rejected"] += n
        result["workouts_received"] += sum(workouts_wrong.values())
        result["workouts_rejected"] += sum(workouts_wrong.values())
        result["events_received"] += sum(events_wrong.values())
        result["events_rejected"] += sum(events_wrong.values())
        if deleted_wrong:
            result["deleted_rejected"] = sum(deleted_wrong.values())
        if samples_wrong or workouts_wrong or events_wrong or deleted_wrong:
            result["rejected_fields"] = {"samples": samples_wrong, "workouts": workouts_wrong, "events": events_wrong,
                                         "deleted": deleted_wrong}
        return result
    return await run_in_threadpool(store)


@router.post("/api/ingest/healthkit-export")
async def ingest_healthkit_export(request: Request, profile: Optional[str] = None,
                                 principal: auth.Principal = Depends(auth.require_device_or_user)) -> dict:
    """Accepts HealthKit export JSON (the Syntropy iPhone app's JSON export, or another HealthKit export
    app's REST automation). Authenticate with a device token in
    ``X-Syntropy-Device-Token`` or ``Authorization: Bearer``."""
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "Body must be JSON.")
    if not isinstance(payload, dict):
        raise HTTPException(400, "Expected a JSON object with a 'data' key.")
    try:
        converted = await run_in_threadpool(healthkit_import.convert, payload, request.headers.get("automation-aggregation"))
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise HTTPException(422, f"Could not read the export: {exc}")
    profile_id, connection_id = _ingest_target(principal, profile)
    name = request.headers.get("automation-name") or "HealthKit export"
    return await run_in_threadpool(
        _store, profile_id, connection_id, converted["samples"], converted["workouts"], converted["events"],
        {"device_id": principal.device_id or "healthkit-export", "device_name": name[:200],
         "sync_trigger": "healthkit-export"}, converted["deleted_ids"])


@router.get("/api/biometrics/workouts", dependencies=[user])
def workouts(profile: Optional[str] = None, days: int = Query(90, ge=0, le=36500),
             limit: int = Query(200, ge=1, le=2000), start: Optional[str] = Query(None, max_length=40),
             end: Optional[str] = Query(None, max_length=40), type: Optional[str] = Query(None, max_length=120)) -> dict:
    """Workouts newest first. ``start``/``end`` (dates or times) pick a window instead of the last ``days``; ``type``
    keeps one kind of workout. ``types`` lists every kind in the window, for filters."""
    prof = resolve_profile(profile)
    window = {"start": start, "end": end}
    try:
        everything = activity.workout_summary(prof["id"], days or None, **window)
        summary = activity.workout_summary(prof["id"], days or None, name=type, **window) if type else everything
        items = activity.list_workouts(prof["id"], days or None, limit, name=type, **window)
    except ValueError:
        raise HTTPException(400, "Dates must look like 2026-01-31.")
    return {"workouts": items, "summary": summary, "types": [{"name": t["name"], "count": t["count"]} for t in everything["by_type"]]}


@router.get("/api/biometrics/workouts/{workout_id}", dependencies=[user])
def workout_detail(workout_id: str, profile: Optional[str] = None, split: str = Query("km", pattern="^(km|mi)$")) -> dict:
    """One workout with its route, heart rate, zones, load, pace and splits (per kilometre or mile)."""
    prof = resolve_profile(profile)
    w = activity.get_workout(prof["id"], workout_id)
    if not w:
        raise HTTPException(404, "Workout not found")
    return training.detail(prof["id"], w, 1609.344 if split == "mi" else 1000.0)


class MaxHeartRateIn(BaseModel):
    bpm: Optional[float] = None       # None goes back to working it out from workouts and age


@router.put("/api/biometrics/training/max-heart-rate", dependencies=[user])
def set_max_heart_rate(req: MaxHeartRateIn, profile: Optional[str] = None) -> dict:
    prof = resolve_profile(profile, "manage")
    try:
        return training.set_max_heart_rate(prof["id"], req.bpm)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/api/biometrics/training", dependencies=[user])
def training_summary(profile: Optional[str] = None, weeks: int = Query(12, ge=1, le=260),
                     type: Optional[str] = Query(None, max_length=120)) -> dict:
    """Weekly volume and load, this week's load against the four before, heart-rate zones, and for one kind of workout
    its progress and best efforts."""
    prof = resolve_profile(profile)
    return training.summary(prof["id"], weeks, type)


@router.get("/api/biometrics/events", dependencies=[user])
def events(profile: Optional[str] = None, days: int = Query(90, ge=0, le=36500), type: Optional[str] = None,
           category: Optional[str] = None, limit: int = Query(500, ge=1, le=5000), start: Optional[str] = Query(None, max_length=40),
           end: Optional[str] = Query(None, max_length=40), q: Optional[str] = Query(None, max_length=100),
           source: Optional[str] = Query(None, pattern="^(journal|devices)$"),
           view: Optional[str] = Query(None, pattern="^(journal|signals)$")) -> dict:
    """Health events: symptoms, cycle tracking, mood, ECGs and notifications from devices, and entries logged here
    (``source=journal``) or only what devices sent (``source=devices``). ``view=journal`` keeps how the person feels
    (the Journal page); ``view=signals`` keeps ECGs and device notifications (Trends)."""
    prof = resolve_profile(profile)
    manual = None if source is None else source == "journal"
    try:
        # The unfiltered journal hides hourly stand events; exports and category filters still include them.
        items = activity.list_events(prof["id"], days or None, type, category, limit, hide_routine=True, start=start, end=end,
                                     search=(q or "").strip() or None, manual=manual, view=view)
        summary = activity.event_summary(prof["id"], days or None, start=start, end=end, view=view)
    except ValueError:
        raise HTTPException(400, "Dates must look like 2026-01-31.")
    return {"events": items, "summary": summary, "categories": activity.EVENT_CATEGORIES}


class CheckInDetails(BaseModel):
    energy: Optional[int] = Field(None, ge=1, le=5)
    stress: Optional[int] = Field(None, ge=1, le=5)


class JournalEntryIn(BaseModel):
    """An entry logged in the Journal. The web app picks the type, name and wording (symptom names match Apple
    Health's, so they sit alongside what the iPhone sends)."""
    model_config = ConfigDict(allow_inf_nan=False)

    event_type: str = Field(..., min_length=1, max_length=80, pattern=r"^[a-z0-9_]+$")
    category: str = Field(..., max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    start: str = Field(..., max_length=40)
    end: Optional[str] = Field(None, max_length=40)
    value: Optional[float] = None
    value_label: Optional[str] = Field(None, max_length=200)
    note: Optional[str] = Field(None, max_length=4000)
    details: Optional[CheckInDetails] = None


def _entry(req: JournalEntryIn) -> dict:
    if req.category not in activity.EVENT_CATEGORIES:
        raise HTTPException(400, "Unknown journal category.")
    entry = req.model_dump()
    entry["name"] = entry["name"].strip()
    entry["note"] = (entry.get("note") or "").strip() or None
    entry["details"] = {k: v for k, v in (entry.get("details") or {}).items() if v is not None} or None
    try:
        if entry.get("end") and activity.to_utc_iso(entry["end"]) < activity.to_utc_iso(entry["start"]):
            raise HTTPException(400, "The end is before the start.")
        # A typo in the year would sit at the top of everything for good. A day's room, for time zones.
        latest = activity.to_utc_iso((datetime.now(timezone.utc) + timedelta(days=1)).isoformat())
        if activity.to_utc_iso(entry["start"]) > latest:
            raise HTTPException(400, "That date is in the future. Check when it happened.")
    except ValueError:
        raise HTTPException(400, "Times must be ISO 8601, e.g. 2026-01-31T08:30:00Z.")
    return entry


@router.post("/api/journal", dependencies=[user])
def create_journal_entry(req: JournalEntryIn, profile: Optional[str] = None) -> dict:
    prof = resolve_profile(profile)
    return activity.create_entry(prof["id"], _entry(req))


@router.put("/api/journal/{entry_id}", dependencies=[user])
def update_journal_entry(entry_id: str, req: JournalEntryIn, profile: Optional[str] = None) -> dict:
    prof = resolve_profile(profile)
    updated = activity.update_entry(prof["id"], entry_id, _entry(req))
    if not updated:
        raise HTTPException(404, "Only entries logged in the Journal can be changed.")
    return updated


@router.delete("/api/journal/{entry_id}", dependencies=[user])
def delete_journal_entry(entry_id: str, profile: Optional[str] = None) -> dict:
    prof = resolve_profile(profile)
    if not activity.delete_entry(prof["id"], entry_id):
        raise HTTPException(404, "Only entries logged in the Journal can be deleted.")
    return {"ok": True}


@router.get("/api/wearables/summary")
def wearables_summary(principal: auth.Principal = Depends(auth.require_device_or_user)) -> dict:
    """Used by the companion app to show the server-side total, after every sync. The phones read ``data.total_samples``."""
    profile_id = principal.profile_id or resolve_profile(None)["id"]
    found = biometrics.summary(profile_id)
    return {"success": True, "data": {"total_samples": found["total_samples"], "history_span": found["history_span"],
                                      "last_sync": found["last_batch"]}}


class HistoryStatus(BaseModel):
    complete: bool
    sent: int = Field(0, ge=0)
    types_done: Optional[int] = Field(None, ge=0)
    types_total: Optional[int] = Field(None, ge=0)
    current: Optional[str] = Field(None, max_length=120)


@router.post("/api/wearables/history")
def history_status(body: HistoryStatus, principal: auth.Principal = Depends(auth.require_device_or_user)) -> dict:
    """The iPhone app says how far it is with sending Health's history, so Sources can say it isn't finished yet
    rather than looking done at the first few hundred thousand samples."""
    if principal.kind != "device":
        raise HTTPException(400, "Only a paired device reports its history.")
    dev = devices.get_device(principal.device_id or "")
    connection = connections.get(dev["connection_id"]) if dev and dev.get("connection_id") else None
    if not connection:
        raise HTTPException(404, "This device has no source.")
    metadata = {**(connection.get("metadata") or {}), "history": {**body.model_dump(), "updated_at": time.time()}}
    connections.update(connection["id"], metadata=metadata)
    return {"ok": True}


@router.get("/api/wearables/pair")
def pairing_info(request: Request) -> dict:
    """Public reachability probe for the companion app (no secrets)."""
    origin = request_origin(request)
    return {"service": "syntropy-health", "version": config.APP_VERSION, "server_url": origin,
            "pair_endpoint": f"{origin}/api/devices/pair", "ingest_endpoint": f"{origin}/api/ingest/wearables",
            # Uploads may be compressed (health samples shrink about tenfold); older servers leave this out.
            "upload_encodings": list(UPLOAD_ENCODINGS),
            # The web app can run inside the iPhone app's native navigation (tab bar, title bars): companion mode.
            "app_shell": 1,
            # Which server this is, and that a paired phone can ask it to prove it (POST /api/devices/prove) before
            # sending its token: another server at the same address can't.
            "server_id": settings.server_id(), "device_proof": 1,
            # A device that typed its code (rather than scanning one that carries this server's key) can have the server
            # prove its key with the code: POST /api/devices/pair/hello.
            "pair_hello": 1}


class PairingCodeRequest(BaseModel):
    profile_id: Optional[str] = None


@router.post("/api/devices/pairing-code", dependencies=[user])
def pairing_code(req: PairingCodeRequest, request: Request) -> dict:
    """A code for a phone to send one person's Health data (someone the account manages: itself, or a child)."""
    prof = resolve_profile(req.profile_id, "manage")
    principal = context.principal()
    code = devices.create_pairing_code(prof["id"], principal.account_id if principal else None)
    server_url, key = phone_origin(request), tls.pin()
    # Scanned (or opened on the phone), the link carries the server's key, so the phone knows the server from the start.
    link = "syntropyhealth://pair?" + urlencode({"server": server_url, "code": code["code"], "key": key})
    return {**code, "server_url": server_url, "key": key, "link": link, "qr": pairing_qr(link), "profile": prof}


class PairRequest(BaseModel):
    code: str = Field(..., max_length=24)
    device_name: str = Field("iPhone", max_length=80)
    platform: Optional[str] = Field("ios", max_length=20)


_pair_failures: dict[str, list[float]] = {}
_all_pair_failures: list[float] = []
# Per address, and across all addresses: a code can only be guessed, and one that's refused only has to be tried again.
PAIR_WINDOW, PAIR_MAX_FAILURES, PAIR_MAX_FAILURES_ALL = 900, 10, 200


@router.post("/api/devices/pair")
def pair(req: PairRequest, request: Request) -> dict:
    ip = network.client_address(request) or "forwarded"     # see auth._tries_from
    now = time.time()
    recent = [t for t in _pair_failures.get(ip, []) if now - t < PAIR_WINDOW]
    _all_pair_failures[:] = [t for t in _all_pair_failures if now - t < PAIR_WINDOW]
    if len(recent) >= PAIR_MAX_FAILURES or len(_all_pair_failures) >= PAIR_MAX_FAILURES_ALL:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    result = devices.claim(req.code, req.device_name, req.platform)
    if not result:
        if len(_pair_failures) > 10000:
            _pair_failures.clear()
        _pair_failures[ip] = recent + [now]
        _all_pair_failures.append(now)
        raise HTTPException(400, "That pairing code is invalid or has expired.")
    _pair_failures.pop(ip, None)
    return {**result, "server_url": request_origin(request), "server_id": settings.server_id(), "key": tls.pin()}


class HelloRequest(BaseModel):
    code_id: str = Field(..., min_length=32, max_length=32, pattern=r"^[0-9a-f]+$")
    nonce: str = Field(..., min_length=16, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


_hello_failures: dict[str, list[float]] = {}
_all_hello_failures: list[float] = []


@router.post("/api/devices/pair/hello")
def pair_hello(req: HelloRequest, request: Request) -> dict:
    """Before a device sends a code it typed, the server proves it's the one that made the code: over the connection the
    device has just made, whose key the device has seen but can't yet trust.

    The device names its code by ``code_id`` (security.code_id of hash_token(code), the code as normalize_pairing_code
    leaves it) and sends a fresh nonce. The answer is security.pairing_proof(that hash, nonce, this server's key pin).
    The device makes the same with the key it saw: equal means this server made the code and holds that key; a server in
    between has another key, and without the code can't make the answer for it. Only then does the device send the code
    (POST /api/devices/pair, or an invitation's) and pin the key. Asks for nothing secret, and an address asking about
    codes that don't exist is made to wait, as for pairing itself."""
    ip = network.client_address(request) or "forwarded"
    now = time.time()
    recent = [t for t in _hello_failures.get(ip, []) if now - t < PAIR_WINDOW]
    _all_hello_failures[:] = [t for t in _all_hello_failures if now - t < PAIR_WINDOW]
    if len(recent) >= PAIR_MAX_FAILURES or len(_all_hello_failures) >= PAIR_MAX_FAILURES_ALL:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    code_hash = devices.code_hash_for(req.code_id)
    if code_hash is None:
        if len(_hello_failures) > 10000:
            _hello_failures.clear()
        _hello_failures[ip] = recent + [now]
        _all_hello_failures.append(now)
        raise HTTPException(404, "That code isn't waiting on this server. Codes last ten minutes: make a new one.")
    key = tls.pin()
    return {"key": key, "proof": security.pairing_proof(code_hash, req.nonce, key), "server_id": settings.server_id()}


class ProveRequest(BaseModel):
    device_id: str = Field(..., max_length=200)
    nonce: str = Field(..., min_length=16, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


_prove_failures: dict[str, list[float]] = {}
PROVE_WINDOW, PROVE_MAX_FAILURES = 900, 10


@router.post("/api/devices/prove")
def prove(req: ProveRequest, request: Request) -> dict:
    """A paired phone checks it's talking to the server it paired with, before it sends its token: the answer is its
    nonce signed with the hash of that token, which only this server keeps. Asks for no token itself. Phones this
    server doesn't know get a 404, and an address asking about many of them is made to wait, as for pairing codes."""
    ip = network.client_address(request) or "forwarded"
    now = time.time()
    recent = [t for t in _prove_failures.get(ip, []) if now - t < PROVE_WINDOW]
    if len(recent) >= PROVE_MAX_FAILURES:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    signed = devices.proof(req.device_id, req.nonce)
    if signed is None:
        if len(_prove_failures) > 10000:
            _prove_failures.clear()
        _prove_failures[ip] = recent + [now]
        raise HTTPException(404, "This phone isn't paired with this server.")
    return {"server_id": settings.server_id(), "proof": signed}


@router.post("/api/devices/web-session")
def web_session(request: Request, principal: auth.Principal = Depends(auth.require_device_or_user)) -> dict:
    """Signs the paired iPhone app's Syntropy tab in to the web app, so it never asks for the password. The app
    sets the returned cookie in its web view. Each device has at most one such session, and revoking the device
    ends it."""
    if principal.kind != "device":
        raise HTTPException(403, "Only a paired device can open an app session.")
    from app.services import door
    if not auth.auth_required() and not door.came_through(request):
        return {"cookie": None}     # this computer, with no password: everyone here is signed in already
    # Signed in as whoever paired it: the person's own phone opens everything they can see; a phone someone paired
    # for a person they look after opens only that person (see auth._account_principal). Never as the person it sends
    # for, unless they paired it themselves: whoever holds it would hold their account. Through the network door the
    # session is also what lets the web view in, so it's made even while no password is required (developing).
    account = accounts.get(principal.account_id) or (None if auth.auth_required() else accounts.first_owner())
    if not account:
        raise HTTPException(403, "Pair this phone again to open Syntropy Health in the app.")
    token = auth.create_session(request, account["id"], device_id=principal.device_id)
    return {"cookie": {"name": auth.SESSION_COOKIE, "value": token, "max_age": auth.SESSION_TTL}}


@router.post("/api/devices/self/revoke")
def revoke_self(principal: auth.Principal = Depends(auth.require_device_or_user)) -> dict:
    """The app disconnecting: revokes its own token (and web session) so it doesn't linger as a source."""
    if principal.kind != "device":
        raise HTTPException(403, "Only a paired device can revoke itself.")
    devices.revoke(principal.device_id)
    return {"ok": True}


@router.get("/api/devices", dependencies=[user])
def list_devices(profile: Optional[str] = None) -> dict:
    prof = resolve_profile(profile) if profile else None
    visible = visible_profile_ids()
    return {"devices": [d for d in devices.list_devices(prof["id"] if prof else None)
                        if visible is None or d["profile_id"] in visible]}


@router.delete("/api/devices/{device_id}", dependencies=[user])
def revoke_device(device_id: str) -> dict:
    device = devices.get_device(device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    check_access(device["profile_id"], "manage")
    devices.revoke(device_id)
    return {"ok": True}
