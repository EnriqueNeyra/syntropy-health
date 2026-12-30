"""Imports (Apple Health, FHIR files, archives) and exports (FHIR, CSV, archive)."""

from __future__ import annotations

import errno
import json
import re
import shutil
import time
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api import waiting
from app.api.deps import check_access, deleting_for_good, resolve_profile
from app.core import auth, context, private_files, settings
from app.core.db import audit, db, new_id
from app.core.streamed import Streamed
from app.services import exports, imports, visit_prep
from app.store import accounts, activity, biometrics, connections, profiles, records

router = APIRouter(prefix="/api", tags=["data"], dependencies=[Depends(auth.require_user)])

MAX_FHIR_UPLOAD = 200 * 1024 * 1024


async def _keep_upload(file: UploadFile, dest: Path) -> None:
    """Encrypted as it's written (app.core.private_files), since it can be a whole health record, and it waits on the disk while
    the import reads it."""
    out = None
    try:
        out = private_files.create(dest)
        while chunk := await file.read(1024 * 1024):
            await run_in_threadpool(out.write, chunk)
        private_files.keep(dest, out)
    except BaseException as exc:
        if out:
            out.close()
        dest.unlink(missing_ok=True)
        if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT):
            raise HTTPException(507, imports.NO_ROOM) from exc
        raise


@router.post("/imports/fhir")
async def import_fhir(file: UploadFile = File(...), profile_id: Optional[str] = Form(None)) -> dict:
    prof = resolve_profile(profile_id)
    raw = await file.read(MAX_FHIR_UPLOAD + 1)
    if len(raw) > MAX_FHIR_UPLOAD:
        raise HTTPException(413, "File is too large (max 200 MB).")
    try:
        # Parsing and storing a large file takes a while: in a thread, so the server keeps answering meanwhile.
        return await run_in_threadpool(imports.import_fhir_file, prof["id"], file.filename or "upload.json", raw)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/imports/apple-health")
async def import_apple_health(file: UploadFile = File(...), profile_id: Optional[str] = Form(None)) -> dict:
    prof = resolve_profile(profile_id)
    dest = imports.upload_dir() / f"{new_id('upload')}.zip"      # an export.xml alone too: it's told by what's in it
    imports.check_room(file.size)
    await _keep_upload(file, dest)
    job_id = await imports.start_apple_health_import(prof["id"], dest, file.filename or "export.zip")
    return {"job_id": job_id}


@router.post("/imports/imaging")
async def import_imaging(file: UploadFile = File(...), profile_id: Optional[str] = Form(None)) -> dict:
    """Scans: a zip from a patient portal or of an imaging disc's files, or one DICOM file. Filed under the person's own
    entries. Runs as a job like an Apple Health export: the page polls GET /imports/{job_id}."""
    prof = await run_in_threadpool(resolve_profile, profile_id)
    dest = imports.upload_dir() / f"{new_id('upload')}.scan"
    imports.check_room(file.size)
    await _keep_upload(file, dest)
    return {"job_id": await imports.start_imaging_import(prof["id"], dest, file.filename or "scans.zip")}


@router.post("/imports/file")
async def import_file(file: UploadFile = File(...), profile_id: Optional[str] = Form(None)) -> dict:
    """An Apple Health export, a scan, a health summary or a FHIR file, whichever it is: the person isn't asked to know."""
    prof = resolve_profile(profile_id)
    name = file.filename or "file"
    dest = imports.upload_dir() / f"{new_id('upload')}.zip"
    imports.check_room(file.size)
    await _keep_upload(file, dest)
    handed_on = False
    try:
        kind = await run_in_threadpool(imports.kind_of, dest)
        if start := {"apple_health": imports.start_apple_health_import, "imaging": imports.start_imaging_import}.get(kind):
            job_id = await start(prof["id"], dest, name)
            handed_on = True      # the import deletes it
            return {"kind": kind, "job_id": job_id}
        with private_files.open_read(dest) as fh:
            raw = await run_in_threadpool(fh.read, MAX_FHIR_UPLOAD + 1)
        if len(raw) > MAX_FHIR_UPLOAD:
            raise HTTPException(413, "File is too large (max 200 MB).")
        return {"kind": kind, **await run_in_threadpool(imports.import_fhir_file, prof["id"], name, raw)}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        if not handed_on:
            dest.unlink(missing_ok=True)
            private_files.forget(dest)


@router.get("/imports")
def list_imports(profile: Optional[str] = None) -> dict:
    """This person's recent imports that ran as jobs, so a page can find one again after being left or after a restart."""
    prof = resolve_profile(profile)
    return {"imports": imports.recent_jobs(prof["id"])}


@router.post("/imports/archive")
async def import_archive(file: UploadFile = File(...), profile_id: Optional[str] = Form(None)) -> dict:
    prof = resolve_profile(profile_id, "manage")
    principal = context.principal()
    dest = imports.upload_dir() / f"{new_id('upload')}.zip"
    imports.check_room(file.size)
    await _keep_upload(file, dest)
    return {"job_id": await imports.start_archive_import(prof["id"], principal.account_id if principal else None, dest, file.filename or "archive.zip")}


@router.get("/imports/{job_id}")
def import_status(job_id: str) -> dict:
    job = imports.get_job(job_id)
    if not job:
        raise HTTPException(404, "Import job not found")
    check_access(job["profile_id"])
    return job


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------

def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def _person(prof: dict[str, Any]) -> str:
    """The person's name for a file name. Only safe characters go in the header: a name in another script failed to
    encode (a 500), and a quote broke it."""
    ascii_name = unicodedata.normalize("NFKD", prof["name"]).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-") or "record"


@router.get("/export/fhir")
def export_fhir(profile: Optional[str] = None) -> Streamed:
    auth.refuse_if_limited(context.principal())      # as for anything that passes someone's data on (auth.require_whole_account)
    prof = resolve_profile(profile)
    with db() as conn:
        audit(conn, "user", "export.fhir", None, prof["id"])
    filename = f"syntropy-{_person(prof)}-fhir-{_stamp()}.json"
    return Streamed(exports.bundle_stream(prof["id"]), media_type="application/fhir+json",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/export/ips")
def export_patient_summary(profile: Optional[str] = None) -> Response:
    """An International Patient Summary, for a clinician anywhere."""
    auth.refuse_if_limited(context.principal())
    prof = resolve_profile(profile)
    document = exports.patient_summary(prof)
    with db() as conn:
        audit(conn, "user", "export.ips", None, prof["id"])
    return Response(json.dumps(document, ensure_ascii=False), media_type="application/fhir+json",
                    headers={"Content-Disposition": f'attachment; filename="syntropy-{_person(prof)}-summary-{_stamp()}.json"'})


@router.get("/export/csv")
def export_csv(kind: str = "records", profile: Optional[str] = None) -> Streamed:
    auth.refuse_if_limited(context.principal())
    prof = resolve_profile(profile)
    if kind not in exports.CSV_KINDS:
        raise HTTPException(400, "kind must be 'records', 'daily', 'workouts' or 'events'")
    data = exports.csv_bytes(kind, prof["id"])
    with db() as conn:
        audit(conn, "user", f"export.csv.{kind}", None, prof["id"])
    return Streamed(iter([data]), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="syntropy-{_person(prof)}-{kind}-{_stamp()}.csv"'})


@router.get("/export/left-out/{ask}")
def left_out(ask: str) -> dict:
    """For a page that started a download (`ask` in its address): whether it's made, and what couldn't go in."""
    return exports.what_was_left_out(ask)


@router.get("/export/archive")
def export_archive(background: BackgroundTasks, profile: Optional[str] = None, ask: Optional[str] = Query(None, max_length=64)) -> Streamed:
    """Everything kept about one person, for whoever manages them. Their chats are per account: this account's come along."""
    prof = resolve_profile(profile, "manage")
    principal = context.principal()
    auth.refuse_if_limited(principal)        # it holds this account's conversations
    built, whose = exports.begin_archive(), principal.account_id if principal else None

    def make() -> None:
        try:
            with exports.being_made(prof["id"]):
                exports.build_archive(prof, whose, built)
        except private_files.Unwanted:      # nobody is there to be told
            raise
        except BaseException:
            exports.note_failed(ask)
            raise
        exports.note_made(ask, built.left_out)

    done = waiting.in_background(make, "archive")
    headers = {"Content-Disposition": f'attachment; filename="syntropy-{_person(prof)}-archive-{_stamp()}.zip"'}
    ready = waiting.finished(done, 2)
    if ready:
        done.result()
    with db() as conn:
        audit(conn, "user", "export.archive", None, prof["id"])
    if not ready:       # years of records take minutes: the download starts now, and grows as it's made
        return Streamed(exports.as_its_made(built, done), media_type="application/zip", headers=headers)
    background.add_task(shutil.rmtree, built.folder, ignore_errors=True)
    return Streamed(private_files.stream(built.file), media_type="application/zip", headers={**headers, "Content-Length": str(built.file.size)})


class ConfirmRequest(BaseModel):
    password: Optional[str] = Field(None, max_length=256)


@router.delete("/profiles/{profile_id}/data")
def wipe_profile_data(profile_id: str, request: Request, req: Optional[ConfirmRequest] = None) -> dict:
    """Deletes everything kept about a person but keeps the person. Takes a while with millions of samples, a little at
    a time, while other requests carry on. From a phone, with the password too (``{"password": ...}``)."""
    prof = resolve_profile(profile_id)
    principal = context.principal()
    auth.refuse_if_limited(principal)
    account = accounts.for_profile(prof["id"])
    if principal and account and account["id"] != principal.account_id:
        raise HTTPException(403, f"Only {prof['name']} can delete all of their own data.")
    with deleting_for_good(prof["id"]):
        auth.confirm_from_phone(request, principal, req.password if req else None,
                                "This deletes all of their data for good. Enter your password to do it from this phone.")
        profiles.delete_all_data(prof["id"])
    return {"ok": True}


REPORT_LABS = 40
# Measurements a clinician can read. A device's own scores (strain, readiness) mean nothing outside its app.
REPORT_METRICS = ["body_mass", "resting_heart_rate", "oxygen_saturation", "respiratory_rate", "sleep_duration", "step_count", "hrv_rmssd", "vo2_max"]
REPORT_SECTIONS = re.compile(r"^[a-z_]{1,30}$")


class ReportPreferences(BaseModel):
    profile_id: Optional[str] = None
    sections: Optional[dict[str, bool]] = Field(None, max_length=40)
    questions: Optional[list[str]] = Field(None, max_length=50)


def _report_preferences(profile_id: str) -> dict:
    return settings.get(f"report.preferences.{profile_id}") or {"sections": {}, "questions": []}


@router.get("/report/preferences")
def get_report_preferences(profile: Optional[str] = None) -> dict:
    return _report_preferences(resolve_profile(profile)["id"])


@router.put("/report/preferences")
def set_report_preferences(req: ReportPreferences) -> dict:
    """What a person's summary includes, and the questions they want to ask. Kept per person, so anyone looking after them sees the same."""
    pid = resolve_profile(req.profile_id, "manage")["id"]
    current = _report_preferences(pid)
    if req.sections is not None:
        current["sections"] = {k: v for k, v in req.sections.items() if REPORT_SECTIONS.match(k)}
    if req.questions is not None:
        current["questions"] = [q.strip()[:500] for q in req.questions if q.strip()]
    settings.set(f"report.preferences.{pid}", current)
    return current


@router.get("/visit-prep")
def visit_prep_digest(since: str, profile: Optional[str] = None) -> dict:
    """What's on record since a visit or a date: the same list every time, with nothing chosen or suggested."""
    prof = resolve_profile(profile)
    try:
        date.fromisoformat(since[:10])
    except ValueError:
        raise HTTPException(422, "Say since when, as a date.") from None
    return visit_prep.changes_since(prof["id"], since)


def _named_by_custodian(value: Any, names: dict[str, str]) -> Any:
    """Every source name in a report, as the organization the file says keeps the record."""
    if isinstance(value, list):
        return [_named_by_custodian(v, names) for v in value]
    if isinstance(value, dict):
        return {k: names.get(v, v) if k == "source_name" and isinstance(v, str) else _named_by_custodian(v, names) for k, v in value.items()}
    return value


@router.get("/report")
def visit_report(profile: Optional[str] = None) -> dict:
    """Everything the printable visit summary needs, in one call. An imported file reads as who keeps the record, not as a
    file name, where the file says who that is."""
    prof = resolve_profile(profile)
    summary = records.summary(prof["id"], lab_rows=REPORT_LABS)
    names = {c["display_name"]: c["metadata"]["custodian"] for c in connections.list_for_profile(prof["id"], "import")
             if (c.get("metadata") or {}).get("custodian")}
    status = [{**s, "name": names.get(s["name"], s["name"])} for s in connections.source_status(prof["id"])]
    return _named_by_custodian({"profile": prof, "generated_at": time.time(), **summary, **records.report_history(prof["id"]),
            # A summary for clinicians never shows demo data as if it were measured.
            "biometrics": [h for h in biometrics.headline(prof["id"], REPORT_METRICS)
                           if "(simulated)" not in ((h.get("latest") or {}).get("source") or "")],
            "home_readings": biometrics.home_readings(prof["id"]),
            "journal": activity.logged_summary(prof["id"]),
            "source_status": status,
            "care_team": records.list_records(prof["id"], "care_team", limit=20)["items"],
            "coverage": records.list_records(prof["id"], "coverage", limit=10)["items"]}, names)
