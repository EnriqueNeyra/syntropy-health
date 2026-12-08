"""Documents kept as they are: a PDF, photo or scan from anyone with no portal to connect (a dentist, an eye doctor, a letter).

Each goes in as a note among the person's own entries, with the original beside it, and its text is read on this machine so
search, Ask and the visit summary find what it says. Nothing is taken out of it as results: a lab report goes through
api/labs.py, where every value is checked beside the page."""

from __future__ import annotations

import base64
import hashlib
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError

from app.api.deps import resolve_profile
from app.api.labs import MANUAL_NAME, _check_date, _manual_connection
from app.connectors import fhir_normalize
from app.core import auth
from app.core.db import audit, db
from app.services import lab_report
from app.store import record_files, records

log = logging.getLogger("syntropy.documents")

router = APIRouter(prefix="/api/documents", tags=["documents"], dependencies=[Depends(auth.require_user)])

MAX_BYTES = record_files.MAX_FILE
# What a document can be filed as. A short list, so Records can be narrowed to one of them.
KINDS = ("Dental record", "Eye exam or prescription", "Imaging", "Visit summary", "Test result", "Letter or referral",
         "Insurance or billing", "Other document")
NOT_A_FILE = "Upload a PDF or a photo (JPEG, PNG or HEIC)."


@router.get("/kinds")
def kinds() -> dict:
    return {"kinds": list(KINDS), "max_bytes": MAX_BYTES}


class DocumentEntry(BaseModel):
    profile_id: Optional[str] = None
    title: str = Field(..., max_length=200)
    date: str                                               # YYYY-MM-DD: when the care happened, not when it was uploaded
    kind: str = Field(KINDS[-1], max_length=60)
    source: Optional[str] = Field(None, max_length=120)     # who it's from: the dentist, the clinic


def _resource(entry: DocumentEntry, doc_id: str, kind: str, name: str, size: int, text: str) -> dict:
    """A FHIR R4 DocumentReference, so it's normalized, searched and exported like a note from a portal. The day of the care is
    the visit's (``context.period``): a date in the document's name would otherwise be taken over the one the person chose.
    What was read from the file goes in as the document's second form, plain text, so the record's text comes from the
    resource itself: reading records again, an export and an archive brought into another copy all keep it."""
    res: dict = {
        "resourceType": "DocumentReference", "id": doc_id, "status": "current",
        "type": {"text": entry.kind}, "description": entry.title.strip(),
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "context": {"period": {"start": entry.date}},
        "content": [{"attachment": {"contentType": kind, "title": name, "size": size}}],
    }
    if (entry.source or "").strip():
        res["author"] = [{"display": entry.source.strip()}]
    if text:
        res["content"].append({"attachment": {"contentType": "text/plain; charset=utf-8", "title": f"Text read from {name}",
                                              "data": base64.b64encode(text.encode()).decode()}})
    return res


def _save(entry: DocumentEntry, data: bytes, kind: str, name: str) -> dict:
    prof = resolve_profile(entry.profile_id)
    is_pdf = kind == "application/pdf"
    text = ""
    if not is_pdf:
        try:
            text = lab_report.page_text(data, kind, name)       # before it's kept: this is also where a file that isn't a picture is found out
        except lab_report.ReportError as exc:
            raise HTTPException(400, str(exc)) from exc
    conn = _manual_connection(prof["id"])
    # The id comes from the file, so saving the same one again updates it instead of adding it twice.
    doc_id = f"doc-{hashlib.sha256(data).hexdigest()[:16]}"
    in_file, state = record_files.save(prof["id"], conn["id"], "DocumentReference", doc_id, name, kind, data)
    if is_pdf:
        text = in_file
        if state == record_files.SCANNED:
            try:
                text = lab_report.page_text(data, kind, name)
            except lab_report.ReportError as exc:       # it opened well enough to be kept: it stays, without its text
                log.info("Couldn't read a kept PDF's pages: %s", exc)
    text = text[:record_files.MAX_TEXT]
    if text and state != record_files.HAS_TEXT:
        record_files.set_text(conn["id"], "DocumentReference", doc_id, data, text)
    _, recs = fhir_normalize.normalize_resources([_resource(entry, doc_id, kind, name, len(data), text)])
    # Its source is the person, who put it here. Who wrote it is its author, shown beside that.
    write = records.upsert_records(prof["id"], conn["id"], MANUAL_NAME, recs)
    with db() as c:
        audit(c, "user", "document.added", {"kind": entry.kind, "type": kind, "text_read": bool(text)}, prof["id"])
    # Said when the file is all picture and this computer can't read pictures: search will only find it by its name.
    needs_reader = not text and state in (record_files.SCANNED, record_files.IMAGE) and not lab_report.ocr_available()
    return {"connection_id": conn["id"], "record_id": records.record_id(conn["id"], "DocumentReference", doc_id), "text_read": bool(text),
            "install": lab_report.install_advice() if needs_reader else None, **write}


@router.post("")
async def add_document(file: UploadFile = File(...), entry: str = Form(...)) -> dict:
    try:
        parsed = DocumentEntry.model_validate_json(entry)
    except ValidationError as exc:
        raise HTTPException(400, "Those details couldn't be read. Please try again.") from exc
    if not parsed.title.strip():
        raise HTTPException(400, "Give the document a name.")
    if parsed.kind not in KINDS:
        raise HTTPException(400, "Choose what kind of document this is.")
    _check_date(parsed.date, "The date")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(400, f"That file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    kind = lab_report.file_type(data, file.content_type or "", file.filename or "")
    # A PDF is known by how it starts, whatever its name says: anything else would be kept as a document nothing can open.
    if not kind or (kind == "application/pdf" and not data[:1024].lstrip().startswith(b"%PDF-")):
        raise HTTPException(400, NOT_A_FILE)
    return await run_in_threadpool(_save, parsed, data, kind, (file.filename or "Document")[:200])
