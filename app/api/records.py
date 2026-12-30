"""Clinical records: summary, lists, timeline, observation trends."""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.api.deps import check_access, resolve_profile
from app.api.labs import _check_date, _manual_connection
from app.connectors import fhir_normalize
from app.core import auth, context, settings
from app.core.db import audit, db, new_id
from app.services import insights, lab_report
from app.store import imaging, activity, connections, record_facets, record_files, record_overrides, records, search

log = logging.getLogger("syntropy.records")
router = APIRouter(prefix="/api", tags=["records"], dependencies=[Depends(auth.require_user)])


@router.get("/summary/alerts")
def summary_for_alerts(profile: Optional[str] = None) -> dict:
    """The parts of the summary the alerts are made from. Every page asks for these when it opens, and the rest is a lot of work."""
    return records.alert_facts(resolve_profile(profile)["id"])


@router.get("/summary")
def summary(profile: Optional[str] = None) -> dict:
    prof = resolve_profile(profile)
    return {"profile": prof, **records.summary(prof["id"])}


@router.get("/categories")
def categories(profile: Optional[str] = None) -> dict:
    prof = resolve_profile(profile)
    counts = records.category_counts(prof["id"])
    return {"categories": [{"key": k, "label": records.CATEGORY_LABELS[k], "count": counts.get(k, 0)}
                           for k in records.CATEGORIES]}


def _several(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(v for v in values if v))


def _many() -> Any:
    """A choice that can be given several times. (Each needs a Query of its own, which takes on its name.)"""
    return Query([], max_length=200)


def _narrowing(q: Optional[str] = Query(None, max_length=200), type: list[str] = _many(), source: list[str] = _many(), clinician: list[str] = _many(),
               place: list[str] = _many(), kind: list[str] = _many(), status: list[str] = _many(), result: list[str] = _many(), has: list[str] = _many(),
               since: Optional[str] = None, until: Optional[str] = None) -> record_facets.Narrowing:
    """What a list is narrowed to, the same for Records and the Timeline. Each but the dates can be given several times."""
    return record_facets.Narrowing(**{k: _several(v) for k, v in {
        "type": type, "source": source, "clinician": [record_facets.person_key(c) for c in clinician if c], "place": [record_facets.plain_key(p) for p in place],
        "kind": [record_facets.plain_key(k) for k in kind], "status": [record_facets.plain_key(s) for s in status], "result": result, "has": has}.items()}, since=since or None, until=until or None, q=q)


LISTED_TEXT = 600       # what a list has any use for: opening a record gets all of it


def _for_a_list(items: list[dict], q: Optional[str]) -> list[dict]:
    """Without the pages of text some records hold, and with where a search was found in them."""
    found = search.snippets(q, [i["id"] for i in items]) if q and items else {}
    records.name_after_reports([i for i in items if i.get("resource_type")])
    for item in items:
        if len(item.get("narrative") or "") > LISTED_TEXT:
            item["narrative"] = item["narrative"][:LISTED_TEXT]
        (item.get("details") or {}).pop("full_text", None)
        text = " ".join(w for w in (found.get(item["id"]) or "").split() if w != "##").replace("…## ", "…")
        if text and text.lower() != (item.get("title") or "").strip().lower():
            item["match"] = text
    return items


@router.get("/records")
def list_records(
    profile: Optional[str] = None,
    category: Optional[str] = None,
    connection: Optional[str] = None,
    code: Optional[str] = None,
    dedupe: bool = True,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    sort: str = Query("newest", pattern="^(newest|oldest|name)$"),
    narrow: record_facets.Narrowing = Depends(_narrowing),
) -> dict:
    prof = resolve_profile(profile)
    out = records.list_records(prof["id"], ",".join(narrow.type) or category, q=narrow.q, connection_id=connection, code=code, since=narrow.since,
                               until=narrow.until, dedupe=dedupe, limit=limit, offset=offset, sort=sort,
                               ids=record_facets.matching_ids(prof["id"], narrow))
    return {**out, "items": _for_a_list(out["items"], narrow.q)}


@router.get("/record-filters")
def record_filters(profile: Optional[str] = None, view: str = Query("records", pattern="^(records|timeline)$"),
                   narrow: record_facets.Narrowing = Depends(_narrowing)) -> dict:
    """What a list can be narrowed by next, from what's on record, and how much each choice would show."""
    prof = resolve_profile(profile)
    if view == "records":
        return record_facets.facets(prof["id"], narrow)
    extra, total = _life_counts(prof["id"], narrow)
    out = record_facets.facets(prof["id"], narrow, timeline=True, default_types=set(records.TIMELINE_CATEGORIES), extra=extra)
    return {**out, "total": out["total"] + total}


@router.get("/records/{record_id}")
def get_record(record_id: str) -> dict:
    rec = records.get_record(record_id)
    if not rec:
        raise HTTPException(404, "Record not found")
    check_access(rec["profile_id"])
    conn = connections.get(rec["connection_id"])
    rec["editable"] = bool(conn and conn["provider"] == "manual")   # what the person typed in can be deleted
    # A study's own record, or the radiologist's report matched to one: the page links to the images. The record is the
    # scan's and goes when the scan is deleted, from Scans.
    scan = imaging.study_for_record(record_id)
    rec["scan_id"] = scan["id"] if scan else None
    if scan and scan.get("record_id") == record_id:
        rec["editable"] = False
    rec["files"] = record_files.for_record(rec["connection_id"], rec["resource_type"], rec["resource_id"])
    report = _report_read_from(rec)
    if report:
        rec["files"] += record_files.for_record(rec["connection_id"], "DiagnosticReport", report["resource_id"])
        rec["from_report"] = {k: report[k] for k in ("id", "title", "effective_at")}
    if rec["category"] == "medications":
        rec["history"] = insights.medication_history(rec["profile_id"], rec)
    if rec["category"] in ("labs", "vitals") and not (rec.get("details") or {}).get("document"):
        # How it has gone, with the result itself, so its page is drawn once: as /observations/series would answer for it.
        try:
            rec["series"] = records.observation_series(rec["profile_id"], rec.get("code"), rec["category"], title=None if rec.get("code") else rec["title"])
        except Exception as exc:  # noqa: BLE001 - the record itself is still worth showing
            log.error("Couldn't read how a result has gone: %s", type(exc).__name__)      # its message can carry a person's numbers
    return {**rec, **records.visit_links(rec)}


def _seen_key(profile_id: str) -> str:
    principal = context.principal()
    return records.seen_key(profile_id, principal.account_id if principal else None)


@router.get("/new-records")
def new_records(profile: Optional[str] = None) -> dict:
    """What arrived since this account last marked this person's records as looked at. The first time, that starts now."""
    prof = resolve_profile(profile, "view")
    mark = settings.get(_seen_key(prof["id"]))
    if mark is None:
        mark = time.time()
        settings.set(_seen_key(prof["id"]), mark)
    return records.new_since(prof["id"], float(mark))


@router.post("/new-records/seen")
def mark_new_records_seen(profile: Optional[str] = None) -> dict:
    prof = resolve_profile(profile, "view")
    settings.set(_seen_key(prof["id"]), time.time())
    return {"ok": True}


class OverrideBody(BaseModel):
    state: Optional[str] = Field(None, max_length=40)
    note: Optional[str] = Field(None, max_length=record_overrides.MAX_NOTE)


def _record_to_change(record_id: str) -> dict:
    rec = records.get_record(record_id)
    if not rec:
        raise HTTPException(404, "Record not found")
    check_access(rec["profile_id"], "manage")
    return rec


@router.put("/records/{record_id}/override")
def set_override(record_id: str, body: OverrideBody) -> dict:
    rec = _record_to_change(record_id)
    try:
        said = record_overrides.set_override(rec["profile_id"], rec, body.state, body.note, context.actor())
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    with db() as conn:
        audit(conn, "user", "record.corrected", None, rec["profile_id"])
    return said


@router.delete("/records/{record_id}/override")
def clear_override(record_id: str) -> dict:
    rec = _record_to_change(record_id)
    record_overrides.clear(rec["profile_id"], rec)
    with db() as conn:
        audit(conn, "user", "record.correction_removed", None, rec["profile_id"])
    return {"ok": True}


class SelfReported(BaseModel):
    profile_id: Optional[str] = None
    kind: str = Field(..., pattern="^(medication|supplement|allergy)$")
    name: str = Field(..., min_length=1, max_length=200)
    how: Optional[str] = Field(None, max_length=500)       # how it's taken, or the reaction
    started: Optional[str] = Field(None, max_length=10)
    note: Optional[str] = Field(None, max_length=record_overrides.MAX_NOTE)


PATIENT_REPORTED = "Patient-reported"


def _self_reported_resource(body: SelfReported) -> dict:
    name, how, note = body.name.strip(), (body.how or "").strip(), (body.note or "").strip()
    notes = {"note": [{"text": note}]} if note else {}
    if body.kind == "allergy":
        return {"resourceType": "AllergyIntolerance", "id": f"man-{new_id()}", "clinicalStatus": {"coding": [{"code": "active"}]},
                "code": {"text": name}, **notes, **({"onsetDateTime": body.started} if body.started else {}),
                **({"reaction": [{"manifestation": [{"text": how}]}]} if how else {})}
    return {"resourceType": "MedicationStatement", "id": f"man-{new_id()}", "status": "active", "reportedBoolean": True,
            "category": {"coding": [{"code": "patientspecified"}], "text": "Supplement" if body.kind == "supplement" else "Medication"},
            "medicationCodeableConcept": {"text": name}, **notes, **({"effectivePeriod": {"start": body.started}} if body.started else {}),
            **({"dosage": [{"text": how}]} if how else {})}


@router.post("/records/self-reported")
def add_self_reported(body: SelfReported) -> dict:
    """A medication, supplement or allergy the person says they have, which no source lists. Goes through the manual source and
    the normalizers, so it reaches the report, Ask and exports like the rest, with its source saying whose word it is."""
    prof = resolve_profile(body.profile_id, "manage")
    if not body.name.strip():
        raise HTTPException(400, "Enter a name.")
    if body.started:
        _check_date(body.started, "The date")
    _, recs = fhir_normalize.normalize_resources([_self_reported_resource(body)])
    conn = _manual_connection(prof["id"])
    records.upsert_records(prof["id"], conn["id"], PATIENT_REPORTED, recs)
    with db() as c:
        audit(c, "user", "record.self_reported", None, prof["id"])
    return {"connection_id": conn["id"], "record_id": records.record_id(conn["id"], recs[0]["resource_type"], recs[0]["resource_id"])}


def _report_read_from(rec: dict) -> Optional[dict]:
    """The report a result was read from, which holds the original file. One file, however many results came from it."""
    for link in (rec.get("raw") or {}).get("derivedFrom") or []:
        ref = link.get("reference") if isinstance(link, dict) else None
        if isinstance(ref, str) and ref.startswith("DiagnosticReport/"):
            found = records.get_record(records.record_id(rec["connection_id"], "DiagnosticReport", ref.split("/", 1)[1]))
            if found:
                return found
    return None


def _file_of(record_id: str, file_id: str) -> tuple[dict, dict]:
    """A file, if it belongs to this record or to the report this result was read from, and the person may see it."""
    rec = records.get_record(record_id)
    found = record_files.get(file_id)
    if not rec or not found or not found.get("data"):
        raise HTTPException(404, "Document not found")
    owner = (found["connection_id"], found["resource_type"], found["resource_id"])
    report = _report_read_from(rec) if owner != (rec["connection_id"], rec["resource_type"], rec["resource_id"]) else rec
    if not report or owner != (report["connection_id"], report["resource_type"], report["resource_id"]):
        raise HTTPException(404, "Document not found")
    check_access(rec["profile_id"], "view")
    return rec, found


@router.get("/records/{record_id}/files/{file_id}/pages")
def get_record_file_pages(record_id: str, file_id: str) -> dict:
    """A file's pages as images: the phone apps and the Mac and Windows windows can't open a PDF or a HEIC, and every one can show these."""
    _, found = _file_of(record_id, file_id)
    try:
        return {"pages": lab_report.page_previews(found["data"], found["content_type"], found.get("name") or "")}
    except lab_report.ReportError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/records/{record_id}/files/{file_id}")
def get_record_file(record_id: str, file_id: str, download: bool = False) -> Response:
    _, found = _file_of(record_id, file_id)
    shown = found["content_type"] in record_files.SHOWN_INLINE and not download
    name = "".join(c for c in (found.get("name") or "document") if c.isalnum() or c in " ._-")[:120].strip() or "document"
    # Headers are latin-1, so a name in another script goes in the form made for that, beside a plain one for anything older.
    stem, suffix = os.path.splitext(name)
    plain = (stem.encode("ascii", "ignore").decode().strip() or "document") + suffix.encode("ascii", "ignore").decode()
    return Response(found["data"], media_type=found["content_type"] if shown else "application/octet-stream", headers={
        "Content-Disposition": f"""{"inline" if shown else "attachment"}; filename="{plain}"; filename*=UTF-8''{quote(name)}""",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


# Besides record categories, the timeline can show what was logged and measured day to day. "Everything" includes the
# journal (symptoms, doses, notes; not daily check-ins) and device alerts (ECGs, notifications); workouts, being
# near daily, have their own filter.
LIFE = {"journal": "Journal", "checkins": "Daily check-ins", "signals": "Device alerts", "workouts": "Workouts"}
LIFE_EVENTS = {"journal": [c for c in activity.JOURNAL_CATEGORIES if c != "stateOfMind"], "checkins": ["stateOfMind"],
               "signals": list(activity.SIGNAL_CATEGORIES)}
MOMENT_MAX = 1000        # the most items one moment can add to a page
EVERYTHING_LIFE = {"journal", "signals"}


def _life_items(profile_id: str, kinds: set[str], before: Optional[str], narrow: record_facets.Narrowing, limit: int,
                inclusive: bool = False) -> list[dict]:
    out: list[dict] = []
    end = activity.earlier_end(profile_id, before, narrow.until)
    chosen = {"start": narrow.since, "end": end, "limit": limit, "search": (narrow.q or "").strip() or None, "sources": list(narrow.source)}
    if "workouts" in kinds:
        for w in activity.list_workouts(profile_id, None, **chosen):
            out.append({"id": w["id"], "kind": "workout", "category": "workouts", "title": w["name"], "effective_at": w["start_date"],
                        "source_name": w["source_name"], "duration_s": w["duration_s"], "distance_m": w["distance_m"]})
    for kind, cats in LIFE_EVENTS.items():
        for cat in cats if kind in kinds else []:
            for e in activity.list_events(profile_id, None, category=cat, view=None, **chosen):
                if e["event_type"] in activity.NOT_JOURNAL_TYPES:
                    continue
                out.append({"id": e["id"], "kind": "signal" if kind == "signals" else "journal", "category": e["category"], "event_type": e["event_type"],
                            "title": e["name"], "effective_at": e["start_date"], "value": e["value"],
                            "value_label": e["value_label"], "note": e["note"], "manual": e["manual"],
                            "source_name": e["source_name"]})
    return [i for i in out if not before or i["effective_at"] < before or (inclusive and i["effective_at"] == before)]


def _life_counts(profile_id: str, narrow: record_facets.Narrowing) -> tuple[dict[str, list[dict]], int]:
    """What was logged and measured, counted the way record_facets counts records: each kind of choice without itself."""
    if narrow.records_only:
        return {}, 0
    words = (narrow.q or "").strip() or None
    counted = [{"type": kind, **c} for kind, cats in LIFE_EVENTS.items() for c in activity.event_counts(profile_id, cats, words)]
    dated = [{"type": kind, **c} for kind, cats in LIFE_EVENTS.items()
             for c in activity.event_counts(profile_id, cats, words, narrow.since, narrow.until)] if narrow.since or narrow.until else counted
    for start, end, into in ((None, None, counted), (narrow.since, narrow.until, dated)):
        if into is dated and dated is counted:
            break
        into.extend({"type": "workouts", "source": w["source_name"], "year": w["start_date"][:4], "count": 1}
                    for w in activity.list_workouts(profile_id, None, 100_000, start=start, end=end, search=words))
    types = set(narrow.type) if narrow.type else EVERYTHING_LIFE

    def summed(rows: list[dict], key: str, *, by_type: bool = True, by_source: bool = True) -> list[dict]:
        totals: dict[str, int] = {}
        for row in rows:
            if row[key] and (not by_type or row["type"] in types) and (not by_source or not narrow.source or row["source"] in narrow.source):
                totals[row[key]] = totals.get(row[key], 0) + row["count"]
        return [{"value": v, "label": LIFE.get(v, v) if key == "type" else v, "count": n} for v, n in totals.items()]

    kinds = summed(dated, "type", by_type=False)
    kinds += [{"value": t, "label": LIFE[t], "count": 0} for t in narrow.type if t in LIFE and all(t != k["value"] for k in kinds)]
    extra = {"type": kinds, "source": summed(dated, "source", by_source=False), "year": summed(counted, "year")}
    return extra, sum(i["count"] for i in summed(dated, "type"))


@router.get("/timeline")
def timeline(profile: Optional[str] = None, before: Optional[str] = None, categories: Optional[str] = None,
             limit: int = Query(120, ge=1, le=500), narrow: record_facets.Narrowing = Depends(_narrowing)) -> dict:
    """Health history newest first: records from every institution, and (``type`` workouts, journal, checkins,
    signals, or by default journal and signals) what was logged and measured along the way."""
    prof = resolve_profile(profile)
    cats = list(narrow.type) or (categories.split(",") if categories else [])
    life = set() if narrow.records_only else {c for c in cats if c in LIFE} if cats else EVERYTHING_LIFE
    clinical = [c for c in cats if c not in LIFE]
    ids = record_facets.matching_ids(prof["id"], narrow, timeline=True) if clinical or not cats else None

    def collect(until: Optional[str], n: int, inclusive: bool = False) -> list[dict]:
        items = (records.timeline(prof["id"], categories=clinical or None, limit=n, before=until, q=narrow.q, inclusive=inclusive, ids=ids,
                                  since=narrow.since, until=narrow.until) if clinical or not cats else [])
        if life:
            items += _life_items(prof["id"], life, until, narrow, n, inclusive)
        items.sort(key=lambda i: i.get("effective_at") or "", reverse=True)
        return items

    items = collect(before, limit)
    if len(items) < limit:
        undated = [] if narrow.since or narrow.until or cats and not clinical else records.timeline_undated(
            prof["id"], categories=clinical or None, q=narrow.q, ids=ids)
        return {"items": _for_a_list(items + undated, narrow.q), "next_before": None}
    # The next page starts strictly before this one's last moment, so everything at that moment comes on this page
    # (a lab panel's results share one): cut at the count alone, the rest of them were never shown.
    boundary = items[limit - 1].get("effective_at") or ""
    page = [i for i in items if (i.get("effective_at") or "") > boundary]
    page += [i for i in collect(boundary, MOMENT_MAX, inclusive=True) if i.get("effective_at") == boundary]
    return {"items": _for_a_list(page, narrow.q), "next_before": boundary or None}


@router.get("/observations")
def observation_catalog(profile: Optional[str] = None, category: str = "labs", spark: bool = False) -> dict:
    """``spark`` adds each test's newest values, for the small lines in the Trends list."""
    prof = resolve_profile(profile)
    return {"items": records.observation_catalog(prof["id"], category, spark=spark)}


@router.get("/observations/before-after")
def before_after(start: str, code: Optional[str] = None, title: Optional[str] = None, profile: Optional[str] = None,
                 category: Optional[str] = None, window: Optional[int] = Query(None, ge=1, le=3650)) -> dict:
    """A test's values on each side of a date, such as a medication's first order on record."""
    if not code and not title:
        raise HTTPException(422, "Say which test: its code or its name.")
    prof = resolve_profile(profile)
    try:
        return records.before_and_after(prof["id"], start, code=code, title=title, category=category, window_days=window)
    except ValueError:
        raise HTTPException(422, "Say which date, as a date.") from None


@router.get("/observations/series")
def observation_series(code: Optional[str] = None, title: Optional[str] = None, profile: Optional[str] = None,
                       category: Optional[str] = None) -> dict:
    """One test's history, by its code, or by its name for a test the source sent with no code."""
    if not code and not title:
        raise HTTPException(422, "Say which test: its code or its name.")
    prof = resolve_profile(profile)
    return records.observation_series(prof["id"], code, category, title=title)
