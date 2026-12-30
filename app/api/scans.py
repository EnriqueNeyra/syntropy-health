"""Scans: the studies a person has brought in, what the viewer shows of each, and the original files back out.

Bringing them in is POST /api/imports/imaging (api/data.py). Everything here answers for one study and checks that
whoever asks may see, or change, the person it belongs to."""

from __future__ import annotations

import asyncio
import datetime
import io
import json
import math
import re
import time
import zipfile
import zlib
from typing import Any, Iterator, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import check_access, resolve_profile
from app.api.labs import _manual_connection
from app.core import auth
from app.core.db import audit, db
from app.core.streamed import Streamed
from app.services import exports
from app.services import imaging as scans
from app.services import imaging_dicom as dicom
from app.store import imaging, imaging_objects, records
from app.store.biometrics import _tz as local_tz

router = APIRouter(prefix="/api/scans", tags=["scans"], dependencies=[Depends(auth.require_user)])

AREAS = dict(dicom.BODY_AREAS)
_PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
# The kinds a person can choose for a scan whose files don't say (a NIfTI file, a photo, a video), by DICOM's own codes.
KINDS = [("CT", "CT"), ("MR", "MRI"), ("DX", "X-ray"), ("US", "Ultrasound"), ("PT", "PET"), ("NM", "Nuclear medicine"), ("MG", "Mammogram"),
         ("XA", "Angiogram"), ("IO", "Dental X-ray"), ("BMD", "Bone density"), ("OP", "Eye photograph"), ("OCT", "OCT"), ("ES", "Endoscopy"),
         ("XC", "Photograph")]
POSTER_BYTES = 4 * 1024 * 1024


def _choices() -> dict[str, Any]:
    return {"areas": [{"id": key, "name": name, "sided": key in dicom.SIDED_AREAS} for key, name in dicom.BODY_AREAS],
            "kinds": [{"code": code, "name": name} for code, name in KINDS]}


def _study(study_id: str, level: Optional[str] = None) -> dict[str, Any]:
    study = imaging.get_study(study_id)
    if not study:
        raise HTTPException(404, "Not found")
    check_access(study["profile_id"], level)
    return study


def _series_shown(series: dict[str, Any], objects: list[dict[str, Any]]) -> dict[str, Any]:
    mine = [o for o in objects if o["series_id"] == series["id"]]
    roles = {o["role"] for o in mine}
    first = {role: next((o for o in mine if o["role"] == role), None) for role in (imaging.DOCUMENT, imaging.MODEL, imaging.VIDEO)}
    items = sorted((o for o in mine if o["role"] in (imaging.PICTURE, imaging.CLIP)), key=lambda o: o["position"])
    return {
        "id": series["id"], "number": series["number"], "name": series["name"], "scanner_name": series["scanner_name"], "kind": series["kind"],
        "modality": series["modality"], "plane": series["plane"], "images": series["images"], "shown": series["kind"] in dicom.SHOWN,
        "volume": imaging.VOLUME in roles, "volume_small": imaging.VOLUME_SMALL in roles, "poster": imaging.POSTER in roles,
        "volume_bytes": next(((o.get("details") or {}).get("full_size") or o["size"] for o in mine if o["role"] == imaging.VOLUME), None),
        # Pictures and clips, in order: an ultrasound series has both.
        "pictures": [{"position": o["position"], **({"clip": True} if o["role"] == imaging.CLIP else {}), **(o.get("details") or {})} for o in items],
        "texts": [o["position"] for o in mine if o["role"] == imaging.TEXT],
        "document": {"pages": (first[imaging.DOCUMENT].get("details") or {}).get("pages")} if first[imaging.DOCUMENT] else None,
        "model": {"format": (first[imaging.MODEL].get("details") or {}).get("format")} if first[imaging.MODEL] else None,
        "video": {"media_type": first[imaging.VIDEO]["media_type"]} if first[imaging.VIDEO] else None,
        "loop": next(((o.get("details") or {}) for o in mine if o["role"] == imaging.LOOP), None),
        "turntable": next((d for o in mine if o["role"] == imaging.TURNTABLE for d in [o.get("details") or {}] if d.get("way") == TURNTABLE_WAY and scans.turns(series)), None),
        # What each kind of device draws it from in 3D (empty when it isn't drawn in 3D), and whether its slices are far
        # enough apart that bone and skin are better drawn as surfaces.
        "three_d": scans.three_d_plan(series, imaging.VOLUME_SMALL in roles),
        "surfaces": series["kind"] == dicom.VOLUME and series["modality"] == "CT", "thick": scans.slices_far_apart(series),
        "meshes": [{"tissue": d.get("tissue"), "level": d.get("level"), "triangles": d.get("triangles")}
                   for o in mine if o["role"] == imaging.MESH for d in [o.get("details") or {}]],
        **{k: v for k, v in (series.get("details") or {}).items() if k in ("rows", "columns", "pixel_mm", "slice_mm", "thickness_mm", "notes",
                                                                           "window", "range", "shape", "format")},
    }


@router.get("")
def list_scans(profile: Optional[str] = None) -> dict:
    prof = resolve_profile(profile)
    studies = imaging.studies_for_profile(prof["id"])
    ids = [s["id"] for s in studies]
    series, sizes, marks = imaging.series_of_studies(ids), imaging.study_sizes(ids), imaging.mark_counts(ids)
    return {"studies": [{**scans.summary(s, series[s["id"]]), **sizes.get(s["id"], {"files": 0, "bytes": 0}), "marks": marks.get(s["id"], 0)}
                        for s in studies],
            "figure": scans.figure_for(prof["id"], studies), "ai": scans.ai_allowed(prof["id"]), **_choices()}


# ---------------------------------------------------------------- letting AI see a person's scans

class AIChoice(BaseModel):
    profile_id: Optional[str] = None
    on: bool


@router.get("/ai")
def get_ai_choice(profile: Optional[str] = None) -> dict:
    """Whether AI may see this person's scans, and how many scans they have, for the switch in Settings."""
    prof = resolve_profile(profile)
    return {"on": scans.ai_allowed(prof["id"]), "scans": len(imaging.studies_for_profile(prof["id"]))}


@router.put("/ai")
def set_ai_choice(choice: AIChoice) -> dict:
    """Whether AI may be shown this person's scans: the pictures on screen with a question in Ask, and key images for an AI
    app that reads their records. Off until they turn it on."""
    prof = resolve_profile(choice.profile_id, "manage")
    scans.set_ai_allowed(prof["id"], choice.on)
    with db() as c:
        audit(c, "user", "scan.ai", {"on": choice.on}, prof["id"])
    return {"on": choice.on}


# ---------------------------------------------------------------- marks, for the Journal

@router.get("/marks")
def list_marks(profile: Optional[str] = None, start: Optional[str] = None, end: Optional[str] = None) -> dict:
    """The slices a person marked, newest first, between two days of theirs (included) by when they were marked."""
    prof = resolve_profile(profile)
    here = local_tz(prof["id"])
    try:
        since = datetime.datetime.fromisoformat(start).replace(tzinfo=here).timestamp() if start else None
        until = (datetime.datetime.fromisoformat(end).replace(tzinfo=here) + datetime.timedelta(days=1)).timestamp() if end else None
    except ValueError as exc:
        raise HTTPException(400, "Dates must look like 2026-01-31.") from exc
    rows = imaging.marks_of_profile(prof["id"], since, until)
    return {"marks": [{"id": m["id"], "study_id": m["study_id"], "note": m["note"], "position": m["position"], "plane": m["plane"],
                       "created_at": m["created_at"], "title": scans.mark_title(m)} for m in rows[:2000]]}


@router.get("/{study_id}")
def get_scan(study_id: str) -> dict:
    study = _study(study_id)
    report = scans.report_of(study["report_record_id"], study["profile_id"]) if study["report_record_id"] else None
    # A report a portal has sent since the scan came in, or in place of one that's gone with its source.
    if not report and (found := scans.link_report(study_id)):
        study = imaging.get_study(study_id) or study
        report = scans.report_of(found, study["profile_id"])
    series = scans.called(imaging.series_of(study_id))
    objects = imaging.objects_of(study_id, but=imaging.ORIGINAL)
    size = imaging.study_sizes([study_id]).get(study_id, {"files": 0, "bytes": 0})
    return {**scans.summary(study, series), **size, "series_list": [_series_shown(s, objects) for s in series], "report": report,
            "marks": [_mark(m, series) for m in imaging.marks_of(study_id)], "figure": scans.figure_for(study["profile_id"]),
            "ai": scans.ai_allowed(study["profile_id"]), **_choices()}


def _mark(mark: dict[str, Any], series: list[dict[str, Any]]) -> dict[str, Any]:
    found = next((s for s in series if s["series_uid"] == mark["series_uid"]), None)
    return {"id": mark["id"], "series_id": found["id"] if found else None, "plane": mark["plane"], "position": mark["position"],
            "range": (mark.get("view") or {}).get("range"), "note": mark["note"], "created_at": mark["created_at"]}


class MarkIn(BaseModel):
    series_id: str = Field(..., max_length=80)
    plane: Optional[str] = Field(None, pattern="^(axial|coronal|sagittal)$")
    position: int = Field(..., ge=0, le=1_000_000)
    range: Optional[list[float]] = Field(None, min_length=2, max_length=2)
    note: Optional[str] = Field(None, max_length=2000)


class MarkChange(BaseModel):
    note: Optional[str] = Field(None, max_length=2000)


@router.post("/{study_id}/marks")
def add_mark(study_id: str, mark: MarkIn) -> dict:
    """Marks a slice (or a picture) to come back to, with a note if there is one."""
    study = _study(study_id, "manage")
    series = imaging.get_series(study_id, mark.series_id)
    if not series:
        raise HTTPException(404, "Not found")
    view = {"range": [float(v) for v in mark.range]} if mark.range and all(math.isfinite(v) for v in mark.range) else None
    made = imaging.add_mark(study_id, series["series_uid"], mark.plane, mark.position, view, (mark.note or "").strip() or None)
    with db() as c:
        audit(c, "user", "scan.marked", {}, study["profile_id"])
    return _mark(made, [series])


@router.patch("/{study_id}/marks/{mark_id}")
def change_mark(study_id: str, mark_id: str, change: MarkChange) -> dict:
    _study(study_id, "manage")
    changed = imaging.change_mark(study_id, mark_id, (change.note or "").strip() or None)
    if not changed:
        raise HTTPException(404, "Not found")
    return _mark(changed, imaging.series_of(study_id))


@router.delete("/{study_id}/marks/{mark_id}")
def delete_mark(study_id: str, mark_id: str) -> dict:
    _study(study_id, "manage")
    if not imaging.delete_mark(study_id, mark_id):
        raise HTTPException(404, "Not found")
    return {"ok": True}


class ScanChange(BaseModel):
    body_area: Optional[str] = None
    side: Optional[str] = None
    confirmed: Optional[bool] = None
    profile_id: Optional[str] = None        # whose it is: moves the study to another person
    kind: Optional[str] = None              # for a scan whose files don't say: one of KINDS' codes
    date: Optional[str] = None              # likewise, YYYY-MM-DD
    report: Optional[str] = None            # the report beside it, by its record's id, or "none"


@router.patch("/{study_id}")
def change_scan(study_id: str, change: ScanChange) -> dict:
    study = _study(study_id, "manage")
    sent = change.model_fields_set
    fields: dict[str, Any] = {}
    if "body_area" in sent:
        if change.body_area is not None and change.body_area not in AREAS:
            raise HTTPException(400, "Choose a part of the body from the list.")
        fields["body_area"] = change.body_area
    area = fields.get("body_area", study["body_area"])
    if "side" in sent or "body_area" in sent:
        side = change.side if "side" in sent else study["side"]
        if side not in (None, "left", "right"):
            raise HTTPException(400, "The side is left or right.")
        fields["side"] = side if area in dicom.SIDED_AREAS else None
    if change.confirmed is not None:
        fields["confirmed_at"] = time.time() if change.confirmed else None
    # A scan made from files, or one its hospital gave no name, is named after its kind and part of the body, so its record
    # follows both.
    told = (study["study_uid"].startswith(scans.FROM_FILES) or not study.get("description")) and bool({"body_area", "side"} & sent)
    if {"kind", "date"} & sent:
        if not study["study_uid"].startswith(scans.FROM_FILES):
            raise HTTPException(400, "This scan's own files say what kind it is and when it was taken.")
        if "kind" in sent:
            if change.kind is not None and change.kind not in dict(KINDS):
                raise HTTPException(400, "Choose a kind of scan from the list.")
            if change.kind != (study.get("modalities") or [None])[0]:
                scans.forget_3d(study_id)                   # a CT's 3D copies and surfaces are made from its numbers as a CT's
            imaging.set_modality(study_id, change.kind)
            told = True
        if "date" in sent:
            if change.date is not None:
                try:
                    day = datetime.date.fromisoformat(change.date)
                except ValueError as exc:
                    raise HTTPException(400, "The date is a day, like 2026-03-14.") from exc
                if not datetime.date(1900, 1, 1) <= day <= datetime.date.today() + datetime.timedelta(days=1):
                    raise HTTPException(400, "That date can't be right for a scan.")
            fields["study_date"] = change.date
            told = True
    if change.profile_id and change.profile_id != study["profile_id"]:
        check_access(change.profile_id, "manage")
        if theirs := imaging.find_study(change.profile_id, study["study_uid"]):
            scans.join(study, theirs)
            with db() as c:
                audit(c, "user", "scan.moved", {"to": change.profile_id}, study["profile_id"])
            return get_scan(theirs["id"])
        conn = _manual_connection(change.profile_id)
        scans.move(imaging.get_study(study_id) or study, change.profile_id, conn["id"])
        if (study.get("details") or {}).get("report"):       # it was one of the first person's
            imaging.choose_report(study_id, None)
        scans.link_report(study_id)
        with db() as c:
            audit(c, "user", "scan.moved", {"to": change.profile_id}, study["profile_id"])
    elif change.report:
        if change.report != scans.NO_REPORT and change.report not in {r["id"] for r in scans.reports_to_choose(study)}:
            raise HTTPException(400, "Choose a report from the list.")
        imaging.choose_report(study_id, change.report, None if change.report == scans.NO_REPORT else change.report)
    imaging.update_study(study_id, **fields)
    if told:
        scans.file_record(study_id)
        moved = imaging.get_study(study_id) or study
        if not moved.get("report_record_id"):
            scans.link_report(study_id)
    return get_scan(study_id)


@router.get("/{study_id}/reports")
def get_reports(study_id: str) -> dict:
    """The reports that can be put beside a scan: the person's own from around its date."""
    study = _study(study_id, "manage")
    return {"reports": scans.reports_to_choose(study), "chosen": study["report_record_id"]}


@router.delete("/{study_id}")
def delete_scan(study_id: str) -> dict:
    study = _study(study_id, "manage")
    if study.get("record_id"):
        records.delete_record(study["record_id"])
    imaging.delete_study(study_id)
    with db() as c:
        audit(c, "user", "scan.deleted", {"kind": scans.modality_name(study.get("modalities") or []), "date": study["study_date"]}, study["profile_id"])
    return {"ok": True}


def _object(study_id: str, series_id: str, role: str, position: Optional[int] = None) -> dict[str, Any]:
    _study(study_id)
    found = imaging.objects_of(study_id, series_id=series_id, role=role, position=position)
    if not found:
        raise HTTPException(404, "Not found")
    return found[0]


_RANGE = re.compile(r"bytes=(\d*)-(\d*)$")


def _send(request: Request, found: dict[str, Any], media_type: str) -> Response:
    """The file, or the part of it a Range header asks for: only that part is read from disk and decrypted."""
    size, start, end, status = found["size"], 0, found["size"], 200
    asked = _RANGE.match(request.headers.get("range") or "")
    if asked and (asked[1] or asked[2]):
        if asked[1]:
            start, end = int(asked[1]), min(int(asked[2]) + 1, size) if asked[2] else size
        else:
            start = max(size - int(asked[2]), 0)
        if start >= end:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}", **_PRIVATE})
        status = 206
    headers = {"Content-Length": str(end - start), "Accept-Ranges": "bytes", **_PRIVATE}
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
    try:
        imaging_objects.size(found["object"])
    except imaging_objects.Damaged as exc:
        raise HTTPException(404, str(exc)) from exc
    return Streamed(imaging_objects.read(found["object"], start, end), status_code=status, media_type=media_type, headers=headers)


@router.get("/{study_id}/series/{series_id}/volume")
def get_volume(request: Request, study_id: str, series_id: str, level: str = "full") -> Response:
    """The series as one NIfTI volume. `level=phone` gives the half-size copy when there is one; `3d` and `3d-phone`
    what a desktop or a phone draws it from in 3D (made the first time, which takes a few seconds)."""
    _study(study_id)
    if level in ("3d", "3d-phone"):
        try:
            found = scans.volume_3d_of(study_id, series_id, "phone" if level == "3d-phone" else "desktop")
        except imaging_objects.Damaged as exc:
            raise HTTPException(404, str(exc)) from exc
        except scans.NoMemory as exc:
            raise HTTPException(503, str(exc)) from exc
    else:
        kept = {o["role"]: o for o in imaging.objects_of(study_id, series_id=series_id) if o["role"] in (imaging.VOLUME, imaging.VOLUME_SMALL)}
        found = (kept.get(imaging.VOLUME_SMALL) if level == "phone" else None) or kept.get(imaging.VOLUME)
    if not found:
        raise HTTPException(404, "Not found")
    return _send_packed(request, found)


@router.get("/{study_id}/series/{series_id}/mesh")
def get_mesh(request: Request, study_id: str, series_id: str, tissue: str, level: str = "desktop") -> Response:
    """A CT's surface of skin or bone, in NiiVue's MZ3 format, for a desktop or a phone (made the first time, which
    takes a few seconds)."""
    _study(study_id)
    try:
        found = scans.mesh_of(study_id, series_id, tissue, level)
    except imaging_objects.Damaged as exc:
        raise HTTPException(404, str(exc)) from exc
    except scans.NoMemory as exc:
        raise HTTPException(503, str(exc)) from exc
    if not found:
        raise HTTPException(404, "Not found")
    return _send_packed(request, found)


@router.post("/{study_id}/series/{series_id}/prepare")
def prepare_3d(study_id: str, series_id: str, level: str = "desktop") -> dict:
    """Begins making what this kind of device draws the series from in 3D, so it's there by the time it's asked for.
    `ready` when there's nothing left to make. For anyone who can look: it's what looking makes anyway."""
    _study(study_id, "view")
    if not imaging.get_series(study_id, series_id):
        raise HTTPException(404, "Not found")
    return {"ready": scans.make_3d_ahead(study_id, series_id, level)}


def _send_packed(request: Request, found: dict[str, Any]) -> Response:
    """A file kept packed with gzip: as it is to a browser, which unpacks it as it arrives, unpacked to anything else."""
    if found["media_type"] != scans.PACKED:
        return _send(request, found, "application/octet-stream")
    try:
        imaging_objects.size(found["object"])
    except imaging_objects.Damaged as exc:
        raise HTTPException(404, str(exc)) from exc
    full = str((found.get("details") or {}).get("full_size") or "")
    if "gzip" in (request.headers.get("accept-encoding") or "").lower():
        # As it's kept: the browser unpacks it. Its own Content-Length is the packed size, so the full one is said beside it.
        return Streamed(imaging_objects.read(found["object"]), media_type="application/octet-stream",
                                 headers={"Content-Encoding": "gzip", "Content-Length": str(found["size"]), "X-Full-Length": full, **_PRIVATE})
    return Streamed(_unpacked(imaging_objects.read(found["object"])), media_type="application/octet-stream",
                             headers={"X-Full-Length": full, **_PRIVATE})


def _unpacked(pieces: Iterator[bytes]) -> Iterator[bytes]:
    unpacker = zlib.decompressobj(31)
    for piece in pieces:
        yield unpacker.decompress(piece)
    yield unpacker.flush()


@router.get("/{study_id}/series/{series_id}/poster")
def get_poster(request: Request, study_id: str, series_id: str) -> Response:
    return _send(request, _object(study_id, series_id, imaging.POSTER), "image/png")


@router.post("/{study_id}/series/{series_id}/poster")
async def set_poster(request: Request, study_id: str, series_id: str) -> dict:
    """A video's or a model's poster, drawn by the viewer the first time it showed one: nothing here can draw either."""
    body = await request.body()
    if len(body) > POSTER_BYTES:
        raise HTTPException(413, "That picture is too large.")
    return await asyncio.to_thread(_keep_poster, study_id, series_id, body)


def _keep_poster(study_id: str, series_id: str, body: bytes) -> dict:
    study = _study(study_id, "manage")
    series = imaging.get_series(study_id, series_id)
    if not series or series["kind"] not in (dicom.CINE, dicom.MODEL):
        raise HTTPException(404, "Not found")
    if imaging.objects_of(study["id"], series_id=series_id, role=imaging.POSTER):
        return {"ok": True}                                 # another window sent one first
    try:
        png, width, height = _poster_png(body)
    except Exception as exc:  # noqa: BLE001 - anything that isn't a picture
        raise HTTPException(400, "That isn't a picture.") from exc
    with imaging.store_lock:
        if imaging.objects_of(study["id"], series_id=series_id, role=imaging.POSTER):
            return {"ok": True}
        name, size = imaging_objects.put(png)
        imaging.add_object(study["id"], series_id, imaging.POSTER, "image/png", size, name, {"width": width, "height": height})
    return {"ok": True}


def _poster_png(data: bytes) -> tuple[bytes, int, int]:
    from PIL import Image

    image = Image.open(io.BytesIO(data))
    if image.format not in ("PNG", "JPEG", "WEBP") or image.width * image.height > 40_000_000:
        raise ValueError("not a poster")
    image = image.convert("RGB")
    image.thumbnail((dicom.POSTER_SIDE, dicom.POSTER_SIDE), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue(), image.width, image.height


@router.get("/{study_id}/series/{series_id}/loop")
def get_loop(request: Request, study_id: str, series_id: str) -> Response:
    """A stack's moving preview: its frames one under another in one picture, as many as X-Frames says."""
    _study(study_id)
    found = scans.loop_of(study_id, series_id)
    if not found:
        raise HTTPException(404, "Not found")
    response = _send(request, found, "image/webp")
    frames = found.get("details") or {}
    response.headers.update({"X-Frames": str(frames.get("frames") or 1), "X-Frame-Width": str(frames.get("width") or 0),
                             "X-Frame-Height": str(frames.get("height") or 0)})
    return response


TURNTABLE_BYTES = 12 * 1024 * 1024
# How the viewer draws a turning picture, so one drawn an older way is drawn again. 2: from the volume, in the cinematic light.
TURNTABLE_WAY = 2
TURNTABLE_LOOKS = ("bone", "skin", "soft", "brain", "lungs", "grey", "mesh")


@router.get("/{study_id}/series/{series_id}/turntable")
def get_turntable(request: Request, study_id: str, series_id: str) -> Response:
    if not _turntable_kept(study_id, series_id):
        raise HTTPException(404, "Not found")
    return _send(request, _object(study_id, series_id, imaging.TURNTABLE), "image/webp")


@router.post("/{study_id}/series/{series_id}/turntable")
async def set_turntable(request: Request, study_id: str, series_id: str, frames: int, look: str = "bone") -> dict:
    """A volume turning once round, drawn by the first device that showed it in 3D (nothing here can draw one): its
    frames one under another in one picture."""
    body = await request.body()
    if len(body) > TURNTABLE_BYTES:
        raise HTTPException(413, "That picture is too large.")
    if not 8 <= frames <= 90 or look not in TURNTABLE_LOOKS:
        raise HTTPException(400, "That isn't a turning picture.")
    return await asyncio.to_thread(_keep_turntable, study_id, series_id, body, frames, look)


def _turntable_kept(study_id: str, series_id: str) -> bool:
    return any((o.get("details") or {}).get("way") == TURNTABLE_WAY for o in imaging.objects_of(study_id, series_id=series_id, role=imaging.TURNTABLE))


def _keep_turntable(study_id: str, series_id: str, body: bytes, frames: int, look: str) -> dict:
    from PIL import Image

    study = _study(study_id, "manage")
    series = imaging.get_series(study_id, series_id)
    if not series or series["kind"] != dicom.VOLUME:
        raise HTTPException(404, "Not found")
    if _turntable_kept(study["id"], series_id):
        return {"ok": True}                                 # another window sent one first
    try:
        image = Image.open(io.BytesIO(body))
        if image.format not in ("WEBP", "JPEG", "PNG") or image.height % frames or image.width > 640 or image.height // frames > 640:
            raise ValueError("not a turning picture")
        image = image.convert("RGB")
        out = io.BytesIO()
        image.save(out, "WEBP", quality=78, method=4)
    except Exception as exc:  # noqa: BLE001 - anything that isn't one
        raise HTTPException(400, "That isn't a turning picture.") from exc
    with imaging.store_lock:
        if _turntable_kept(study["id"], series_id):
            return {"ok": True}
        for old in imaging.objects_of(study["id"], series_id=series_id, role=imaging.TURNTABLE):
            imaging.remove_object(study["id"], series_id, imaging.TURNTABLE, old["object"])
        name, size = imaging_objects.put(out.getvalue())
        imaging.add_object(study["id"], series_id, imaging.TURNTABLE, "image/webp", size, name,
                           {"frames": frames, "width": image.width, "height": image.height // frames, "look": look,
                            "way": TURNTABLE_WAY})
    return {"ok": True}


@router.get("/{study_id}/series/{series_id}/pictures/{position}")
def get_picture(request: Request, study_id: str, series_id: str, position: int) -> Response:
    found = _object(study_id, series_id, imaging.PICTURE, position)
    return _send(request, found, found["media_type"] if found["media_type"] in ("image/png", "image/jpeg") else "image/png")


@router.get("/{study_id}/series/{series_id}/clips/{position}")
def get_clip(request: Request, study_id: str, series_id: str, position: int) -> Response:
    """A clip's frames, JPEG pictures one after another: the series' details give each one's length."""
    return _send(request, _object(study_id, series_id, imaging.CLIP, position), "application/octet-stream")


@router.get("/{study_id}/series/{series_id}/texts/{position}")
def get_text(study_id: str, series_id: str, position: int) -> dict:
    """A report's text as it was written in the files, as an outline of headings and lines."""
    found = _object(study_id, series_id, imaging.TEXT, position)
    try:
        return json.loads(imaging_objects.read_all(found["object"]))
    except (OSError, ValueError) as exc:
        raise HTTPException(404, "This report isn't on this computer any more.") from exc


@router.get("/{study_id}/series/{series_id}/document")
def get_document(request: Request, study_id: str, series_id: str, download: bool = False) -> Response:
    """A PDF a disc carried inside a DICOM file, as a PDF any computer opens."""
    response = _send(request, _object(study_id, series_id, imaging.DOCUMENT), "application/pdf")
    series, study = imaging.get_series(study_id, series_id) or {}, imaging.get_study(study_id) or {}
    # Named as the disc named it, with the scan's day: "Radiology Report 2025-03-01.pdf", not "document.pdf".
    name = " ".join(filter(None, (series.get("name") or "Document", study.get("study_date")))).replace("\n", " ")[:120]
    plain = re.sub(r"[^\w .-]", "", name, flags=re.ASCII).strip() or "Document"      # headers are latin-1; filename* has the rest
    response.headers["Content-Disposition"] = (f"""{"attachment" if download else "inline"}; filename="{plain}.pdf"; """
                                               f"""filename*=UTF-8''{quote(name)}.pdf""")
    return response


@router.get("/{study_id}/series/{series_id}/model")
def get_model(request: Request, study_id: str, series_id: str) -> Response:
    return _send(request, _object(study_id, series_id, imaging.MODEL), "application/octet-stream")


@router.get("/{study_id}/series/{series_id}/video")
def get_video(request: Request, study_id: str, series_id: str) -> Response:
    """A video as it came, a part at a time: players ask for the part they're at."""
    found = _object(study_id, series_id, imaging.VIDEO)
    return _send(request, found, found["media_type"] if found["media_type"] in ("video/mp4", "video/quicktime", "video/webm") else "video/mp4")


class _Pipe:
    """What zipfile writes into when the zip is sent as it's made: no seeking, and what's written is handed on."""

    def __init__(self) -> None:
        self.parts: list[bytes] = []

    def write(self, data: bytes) -> int:
        self.parts.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        data, self.parts = b"".join(self.parts), []
        return data


def _zip_of(study: dict[str, Any], originals: list[dict[str, Any]], ask: Optional[str]) -> Iterator[bytes]:
    try:
        yield from _zipped(study, originals, ask)
    except Exception:
        exports.note_failed(ask)
        raise


def _zipped(study: dict[str, Any], originals: list[dict[str, Any]], ask: Optional[str]) -> Iterator[bytes]:
    pipe, used, left_out = _Pipe(), set(), None
    with zipfile.ZipFile(pipe, "w", zipfile.ZIP_STORED, allowZip64=True) as archive:       # type: ignore[arg-type]
        for count, original in enumerate(originals, 1):
            name = scans.name_in_zip(original.get("name") or "", count, used)
            try:
                pieces = imaging_objects.whole(original["object"])
            except imaging_objects.Damaged:       # or lost from the disk: the rest still makes a whole zip
                left_out = scans.left_out_text(scans.name_and_day(study))
                continue
            with archive.open(zipfile.ZipInfo(name, date_time=time.localtime()[:6]), "w", force_zip64=True) as member:
                for piece in pieces:
                    member.write(piece)
                    yield pipe.take()
        if left_out:
            archive.writestr("NOT ALL HERE.txt", left_out + "\n")
    exports.note_made(ask, left_out)
    yield pipe.take()


@router.get("/{study_id}/export")
def export_scan(study_id: str, ask: Optional[str] = Query(None, max_length=64)) -> Response:
    """The files exactly as they were brought in, in a zip: what any other viewer, or a doctor's office, can open."""
    study = _study(study_id, "view")
    originals = imaging.objects_of(study_id, role=imaging.ORIGINAL)
    if not originals:
        raise HTTPException(404, "Not found")
    name = re.sub(r"[^\w -]", "", f"{scans.modality_name(study.get('modalities') or [])} {study['study_date'] or ''}".strip()) or "scan"
    with db() as c:
        audit(c, "user", "scan.exported", {"files": len(originals)}, study["profile_id"])
    return Streamed(_zip_of(study, originals, ask), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}.zip"', **_PRIVATE})
