"""Lab results entered by hand or read from a report (PDF or photo), on this machine or with the person's AI provider."""

from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta
from typing import Any, NamedTuple, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError

from app.api.deps import check_access, resolve_profile
from app.connectors import fhir_normalize, units
from app.core import auth
from app.core.db import audit, db, new_id
from app.services import ai, lab_report
from app.store import connections, lab_catalog, record_files, records

router = APIRouter(prefix="/api/labs", tags=["labs"], dependencies=[Depends(auth.require_user)])

MANUAL_PROVIDER = "manual"
MANUAL_NAME = "Entered by you"
OBS_CATEGORY = "http://terminology.hl7.org/CodeSystem/observation-category"
REPORT_CATEGORY = "http://terminology.hl7.org/CodeSystem/v2-0074"
INTERPRETATION = "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation"
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
COMPARED = re.compile(r"^\s*(<=|>=|≤|≥|<|>)\s*(\d+(?:\.\d+)?|\.\d+)\s*$")


LOINC_CODE = re.compile(r"\d{1,7}-\d")


def _written(unit: Optional[str]) -> Optional[str]:
    """A unit for someone to read and save: as people write it ("mIU/L", not "m[IU]/L"), if that's still known to be the same one."""
    pretty = units.pretty_unit(unit)
    return pretty if units.unit_key(pretty) == units.unit_key(unit) else unit


def _on_record(profile_id: str) -> list[dict[str, Any]]:
    """The person's own tests that have a standard code, so a new result can continue one's history."""
    return [{"name": i["title"], "loinc": i["code"], "unit": (i["latest"] or {}).get("unit"), "key": i["key"]}
            for i in records.observation_catalog(profile_id, "labs")
            if i.get("code") and i.get("code_system") == lab_catalog.LOINC and LOINC_CODE.fullmatch(i["code"])]


@router.get("/catalog")
def catalog(profile: Optional[str] = None) -> dict:
    """The tests to choose from: the common ones, each under one name with the other names it goes by, then the tests on this
    person's record that aren't among them. ``short`` is how a typed word is read ("lymphs" finds Lymphocytes)."""
    prof = resolve_profile(profile)
    yours = _on_record(prof["id"])
    on_record = {t["key"] for t in yours}
    common = lab_catalog.common_labs()
    series = {lab_catalog.series_key(t["loinc"], lab_catalog.LOINC, None) for t in common}
    tests = [{"name": t["name"], "loinc": t["loinc"], "unit": _written(t.get("unit")),
              "names": [*t.get("aliases", []), *t.get("by_unit", [])],
              "on_record": lab_catalog.series_key(t["loinc"], lab_catalog.LOINC, None) in on_record} for t in common]
    tests += [{"name": t["name"], "loinc": t["loinc"], "unit": _written(t["unit"]), "names": [], "on_record": True} for t in yours if t["key"] not in series]
    return {"tests": tests, "short": lab_catalog.SHORT, "common": common, "yours": [{k: t[k] for k in ("name", "loinc", "unit")} for t in yours]}


def _matcher(profile_id: Optional[str]) -> Any:
    """Finds the test a name read from a report, or typed, belongs with: a common one, or one already on this person's record
    under that name. Its history is what the result joins."""
    mine = _on_record(profile_id) if profile_id else []

    def find(name: str, unit: Optional[str], worded: bool) -> Optional[dict[str, Any]]:
        test = lab_catalog.test_for_result(name, unit, worded)
        if test:
            return {"loinc": test["loinc"], "name": test["name"], "unit": _written(test.get("unit"))}
        if lab_catalog.known(name):      # a common test's name that isn't that test here: a urinalysis' "Glucose", "Neutrophils" with no unit
            return None
        same = [t for t in mine if lab_catalog.same_name(t["name"], name)]
        return {"loinc": same[0]["loinc"], "name": same[0]["name"], "unit": _written(same[0]["unit"])} if len({t["loinc"] for t in same}) == 1 else None

    find.codes = {t["loinc"]: t["name"] for t in mine}     # type: ignore[attr-defined]
    return find


def _worded(value: Any, value_text: Any) -> bool:
    """Whether a result is words ("Negative") and not a number or a bound ("<0.5")."""
    return value is None and isinstance(value_text, str) and bool(value_text.strip()) and not COMPARED.match(value_text) \
        and not re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", value_text)


class Named(BaseModel):
    test: str = Field(..., max_length=200)
    unit: Optional[str] = Field(None, max_length=40)
    value: Optional[str] = Field(None, max_length=200)


class Names(BaseModel):
    profile_id: Optional[str] = None
    tests: list[Named] = Field(..., max_length=300)


@router.post("/match")
def match(body: Names) -> dict:
    """Which test each typed name belongs with, by its name and unit: "Lymphs" in % is Lymphocytes %."""
    prof = resolve_profile(body.profile_id, "view")
    find = _matcher(prof["id"])
    return {"tests": [find(t.test.strip(), (t.unit or "").strip() or None, _worded(None, t.value)) if t.test.strip() else None for t in body.tests]}


class LabResult(BaseModel):
    test: str = Field(..., min_length=1, max_length=200)
    loinc: Optional[str] = Field(None, max_length=20)
    value: Optional[float] = None
    value_text: Optional[str] = Field(None, max_length=200)
    unit: Optional[str] = Field(None, max_length=40)
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None
    ref_text: Optional[str] = Field(None, max_length=120)
    flag: Optional[str] = Field(None, max_length=4)
    date: Optional[str] = None
    note: Optional[str] = Field(None, max_length=1000)


class LabEntry(BaseModel):
    profile_id: Optional[str] = None
    collected: str                                  # YYYY-MM-DD; a result's own date wins
    lab: Optional[str] = Field(None, max_length=120)
    results: list[LabResult] = Field(..., min_length=1, max_length=300)


def _check_date(value: str, label: str) -> None:
    """A typo in the year would make a result the newest forever. Tomorrow is allowed: it may already be tomorrow where the lab is."""
    if not DATE.match(value):
        raise HTTPException(400, f"{label} must be YYYY-MM-DD.")
    try:
        when = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, f"{label} isn't a real date.")
    if when > date.today() + timedelta(days=1):
        raise HTTPException(400, f"{label} is in the future. Check the date.")


def to_observation(r: LabResult, collected: str, lab: Optional[str]) -> dict:
    """A FHIR R4 Observation, so manual results flow through the same normalization, trends and exports as
    results downloaded from a patient portal."""
    when = r.date if r.date and DATE.match(r.date) else collected
    code: dict = {"text": r.test.strip()}
    if r.loinc and re.fullmatch(r"\d{1,7}-\d", r.loinc.strip()):
        code["coding"] = [{"system": fhir_normalize.LOINC, "code": r.loinc.strip(), "display": r.test.strip()}]
    res: dict = {
        "resourceType": "Observation", "id": f"man-{new_id()}", "status": "final",
        "category": [{"coding": [{"system": OBS_CATEGORY, "code": "laboratory", "display": "Laboratory"}]}],
        "code": code, "effectiveDateTime": when,
    }
    bound = COMPARED.match(r.value_text or "") if r.value is None else None
    if r.value is not None:
        res["valueQuantity"] = {"value": r.value, **({"unit": r.unit.strip()} if r.unit else {})}
    elif bound:
        # "<0.5" is a limit with a unit, not words.
        comparator = {"≤": "<=", "≥": ">="}.get(bound.group(1), bound.group(1))
        res["valueQuantity"] = {"value": float(bound.group(2)), "comparator": comparator, **({"unit": r.unit.strip()} if r.unit else {})}
    elif r.value_text:
        res["valueString"] = r.value_text.strip()
    else:
        raise HTTPException(400, f"{r.test}: enter a value.")
    rng: dict = {}
    if r.ref_low is not None:
        rng["low"] = {"value": r.ref_low, **({"unit": r.unit} if r.unit else {})}
    if r.ref_high is not None:
        rng["high"] = {"value": r.ref_high, **({"unit": r.unit} if r.unit else {})}
    if r.ref_text:
        rng["text"] = r.ref_text.strip()
    if rng:
        res["referenceRange"] = [rng]
    flag = (r.flag or "").strip().upper()[:1]
    if flag in ("H", "L"):
        res["interpretation"] = [{"coding": [{"system": INTERPRETATION, "code": flag}]}]
    if lab:
        res["performer"] = [{"display": lab.strip()}]
    if r.note:
        res["note"] = [{"text": r.note.strip()}]
    return res


def _manual_connection(profile_id: str) -> dict:
    existing = next((c for c in connections.list_for_profile(profile_id, "import")
                     if c["provider"] == MANUAL_PROVIDER), None)
    return existing or connections.create(profile_id, "import", MANUAL_PROVIDER, MANUAL_NAME, mode="live")


@router.post("")
def add_results(entry: LabEntry) -> dict:
    _check_date(entry.collected, "Collection date")
    for r in entry.results:
        if r.date and DATE.match(r.date):
            _check_date(r.date, f"The date for {r.test}")
    prof = resolve_profile(entry.profile_id)
    resources = [to_observation(r, entry.collected, entry.lab) for r in entry.results]
    _, recs = fhir_normalize.normalize_resources(resources)
    conn = _manual_connection(prof["id"])
    write = records.upsert_records(prof["id"], conn["id"], entry.lab or MANUAL_NAME, recs)
    with db() as c:
        audit(c, "user", "labs.entered", {"results": len(recs), "lab": entry.lab}, prof["id"])
    return {"connection_id": conn["id"], "records": len(recs), **write}


def _report_resources(entry: LabEntry, name: str, digest: str, known_refs: list[str]) -> tuple[str, list[dict]]:
    """The results, and a report that lists them and that the original files belong to. Ids come from the files, so saving the same
    report again updates it instead of adding everything a second time."""
    report_id = f"lab-{digest[:16]}"
    seen: dict[str, int] = {}
    results = []
    for r in entry.results:
        when = r.date if r.date and DATE.match(r.date) else entry.collected
        key = f"{re.sub(r'[^a-z0-9]', '', r.test.lower())[:40]}-{when}"
        seen[key] = seen.get(key, 0) + 1
        res = to_observation(r, entry.collected, entry.lab)
        res["id"] = f"{report_id}-{key}" + (f"-{seen[key]}" if seen[key] > 1 else "")
        res["derivedFrom"] = [{"reference": f"DiagnosticReport/{report_id}", "display": name}]
        results.append(res)
    refs = list(dict.fromkeys([*known_refs, *(f"Observation/{res['id']}" for res in results)]))
    report: dict = {
        "resourceType": "DiagnosticReport", "id": report_id, "status": "final",
        "category": [{"coding": [{"system": REPORT_CATEGORY, "code": "LAB", "display": "Laboratory"}]}],
        "code": {"text": f"Lab report: {name}"}, "effectiveDateTime": entry.collected,
        "result": [{"reference": ref} for ref in refs],
    }
    if entry.lab:
        report["performer"] = [{"display": entry.lab.strip()}]
    return report_id, [report, *results]


class _File(NamedTuple):
    data: bytes
    kind: str
    name: str


def _save_report(entry: LabEntry, files: list[_File]) -> dict:
    prof = resolve_profile(entry.profile_id)
    conn = _manual_connection(prof["id"])
    digests = [hashlib.sha256(f.data).hexdigest() for f in files]
    # One file is known by what's in it. A report photographed a page at a time is known by its pages, in any order.
    digest = digests[0] if len(files) == 1 else hashlib.sha256("\n".join(sorted(digests)).encode()).hexdigest()
    name = files[0].name if len(files) == 1 else f"{files[0].name[:170]} and {len(files) - 1} more"
    existing = records.get_record(records.record_id(conn["id"], "DiagnosticReport", f"lab-{digest[:16]}"))
    known_refs = (existing.get("details") or {}).get("result_refs") or [] if existing else []
    report_id, resources = _report_resources(entry, name, digest, known_refs)
    _, recs = fhir_normalize.normalize_resources(resources)
    text = "\n\n".join(t for t in (record_files.save(prof["id"], conn["id"], "DiagnosticReport", report_id, f.name, f.kind, f.data)[0] for f in files) if t)
    for rec in recs:
        if rec["resource_type"] == "DiagnosticReport":
            record_files.put_text(rec, text)        # so search and the visit summary find what the report says, as with any other PDF
        else:
            rec["details"].pop("panel", None)       # a file's name isn't a panel: Trends would group them under it
    write = records.upsert_records(prof["id"], conn["id"], entry.lab or MANUAL_NAME, recs)
    with db() as c:
        audit(c, "user", "labs.entered", {"results": len(recs) - 1, "lab": entry.lab, "original_kept": True}, prof["id"])
    return {"connection_id": conn["id"], "records": len(recs) - 1, "report_id": records.record_id(conn["id"], "DiagnosticReport", report_id), **write}


@router.post("/report")
async def add_report(file: Optional[UploadFile] = File(None), files: Optional[list[UploadFile]] = File(None), entry: str = Form(...)) -> dict:
    """The reviewed rows and what they were read from, saved together: the results go in, and the original stays with them.
    ``files`` is a report in several files, such as a photo of each page."""
    try:
        parsed = LabEntry.model_validate_json(entry)
    except ValidationError as exc:
        raise HTTPException(400, "Those results couldn't be read. Please try again.") from exc
    sent = [*([file] if file else []), *(files or [])]
    if not sent:
        raise HTTPException(400, "Choose the report these results are from.")
    if len(sent) > lab_report.MAX_FILES:
        raise HTTPException(400, f"A report can be up to {lab_report.MAX_FILES} files.")
    kept: dict[str, _File] = {}
    for f in sent:
        data = await f.read(lab_report.MAX_BYTES + 1)
        name = (f.filename or "Lab report")[:200]
        if len(data) > lab_report.MAX_BYTES:
            raise HTTPException(400, "That file is larger than 15 MB." if len(sent) == 1 else f"{name} is larger than 15 MB.")
        kind = lab_report.file_type(data, f.content_type or "", f.filename or "")
        if not kind:
            raise HTTPException(400, "Upload a PDF or a photo (JPEG, PNG or HEIC).")
        kept.setdefault(hashlib.sha256(data).hexdigest(), _File(data, kind, name))        # the same page chosen twice is one page
        if sum(len(k.data) for k in kept.values()) > lab_report.MAX_TOTAL_BYTES:
            raise HTTPException(400, "Those files are larger than 60 MB together. Save the report in parts.")
    _check_date(parsed.collected, "Collection date")
    for r in parsed.results:
        if r.date and DATE.match(r.date):
            _check_date(r.date, f"The date for {r.test}")
    return await run_in_threadpool(_save_report, parsed, list(kept.values()))


class Check(BaseModel):
    test: str = Field(..., max_length=200)
    loinc: Optional[str] = Field(None, max_length=20)
    value: Optional[str] = Field(None, max_length=200)
    date: Optional[str] = None


class OnFile(BaseModel):
    profile_id: Optional[str] = None
    collected: str
    results: list[Check] = Field(..., max_length=300)


def _name_key(name: str) -> str:
    return "name:" + re.sub(r"[^a-z0-9]", "", name.lower())


def _same_value(row: Check, found: dict[str, Any]) -> bool:
    said = (row.value or "").strip().lower()
    if found["value_num"] is not None:
        try:
            return float(said) == float(found["value_num"])
        except ValueError:
            pass
    text = str(found.get("value_text") or "").strip().lower()
    return said == text or (said[:1] in ("<", ">", "≤", "≥") and text.startswith(said))     # "<0.5" is kept as "<0.5 ng/mL"


@router.post("/on-file")
def on_file(body: OnFile) -> dict:
    """Which of these rows the record already has a result for, on that test and day. By the test's meaning, not its spelling:
    "GLUCOSE" and "Glucose, serum" are one test."""
    prof = resolve_profile(body.profile_id, "view")
    days = {r.date if r.date and DATE.match(r.date) else body.collected for r in body.results}
    here = records.labs_on_days(prof["id"], [d for d in days if DATE.match(d)])
    by_test: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for found in here:
        day = str(found["effective_at"])[:10]
        # Under its meaning and its name: one typed in with no code has no meaning to compare, and "Glucose" alone can mean urine.
        for key in {lab_catalog.series_key(found["code"], found["code_system"], found["title"]), _name_key(found["title"])}:
            by_test.setdefault((day, key), []).append(found)
    answers: list[Optional[dict[str, Any]]] = []
    for r in body.results:
        loinc = r.loinc if r.loinc and re.fullmatch(r"\d{1,7}-\d", r.loinc.strip()) else None
        day = r.date if r.date and DATE.match(r.date) else body.collected
        keys = {lab_catalog.series_key(loinc, fhir_normalize.LOINC if loinc else None, r.test.strip()), _name_key(r.test)}
        matches = [m for key in keys for m in by_test.get((day, key), [])]
        same = next((m for m in matches if _same_value(r, m)), None)
        shown = same or (matches[0] if matches else None)
        answers.append({"same": same is not None, "value": shown["value_text"], "source": shown["source_name"], "id": shown["id"]} if shown else None)
    return {"results": answers}


@router.delete("/{record_id}")
def delete_result(record_id: str) -> dict:
    rec = records.get_record(record_id)
    conn = connections.get(rec["connection_id"]) if rec else None
    if not rec or not conn or conn["provider"] != MANUAL_PROVIDER or rec["resource_type"] == "ImagingStudy":       # a scan is deleted from Scans
        raise HTTPException(404, "Only results you entered yourself can be deleted here.")
    check_access(rec["profile_id"], "manage")
    records.delete_record(record_id)
    # A report goes with the file it was read from. The results read from it stay: they were checked, and each is deleted on its own.
    record_files.delete_for_record(rec["connection_id"], rec["resource_type"], rec["resource_id"])
    return {"ok": True}


@router.get("/reader")
def reader() -> dict:
    """Whether photos and scans can be read on this machine (PDFs with a text layer always can), and whether its reader is
    still getting ready: the first photo then waits for it."""
    found = lab_report.ocr_available()
    return {"ocr": found, "engine": lab_report.ocr.engine(), "install": None if found else lab_report.install_advice(),
            "warming": lab_report.ocr.warming()}


@router.post("/extract")
async def extract(file: UploadFile = File(...), method: str = Form("local"), profile_id: Optional[str] = Form(None)) -> dict:
    """Reads results from a lab report, on this machine ("local") or with the person's AI provider ("ai"). Nothing is
    saved: the person reviews and corrects the rows beside the page, then saves them with POST /api/labs/report."""
    if method not in ("local", "ai"):
        raise HTTPException(400, "Unknown reading method.")
    data = await file.read(lab_report.MAX_BYTES + 1)
    content_type, filename = file.content_type or "", file.filename or ""
    try:
        if method == "ai":
            # An outside AI needs the agreement of the person the report is about, so whose it is has to be said: the
            # uploader's own agreement doesn't cover someone else's report.
            if not profile_id:
                raise HTTPException(400, "Say whose report this is before it's read with an AI.")
            subject = (await run_in_threadpool(resolve_profile, profile_id))["id"]
            reader = (await ai.ready_to_read_reports(subject))["label"]       # before any work: an AI is chosen and agreed to
            # The AI gets pages made here (their text, and pictures of scanned ones), never the file. What this computer
            # read from them itself gives each of the AI's rows its place on the page and a second opinion.
            given = await run_in_threadpool(lab_report.for_ai, data, content_type, filename)
            out = await ai.extract_lab_results(given.pages, subject)
            out = await run_in_threadpool(lab_report.beside_this_computers_reading, out, given, reader)
        else:
            out = await run_in_threadpool(lab_report.read, data, content_type, filename)
    except (ai.AIError, lab_report.ReportError) as exc:
        raise HTTPException(400, str(exc))

    def match_and_record() -> None:
        """Beside the server, which keeps answering: a model can send back hundreds of rows to match."""
        find = _matcher(resolve_profile(profile_id, "view")["id"] if profile_id else None)
        for r in out["results"]:
            name = r["test"] if isinstance(r.get("test"), str) else ""
            found = find(name, r["unit"] if isinstance(r.get("unit"), str) else None, _worded(r.get("value"), r.get("value_text")))
            given = r["loinc"].strip() if isinstance(r.get("loinc"), str) else ""
            r["loinc"] = None
            if found:
                # Shown on the row for review: which test its history joins is the person's to check.
                r["loinc"], r["matched_test"] = found["loinc"], found["name"]
            elif given in lab_catalog.codes() or given in find.codes:
                # A code a model gave is kept only when it's one this server knows: a code made up, or one digit off, would file
                # the result under another test for good.
                known = lab_catalog.test_of_code(given)
                r["loinc"], r["matched_test"] = (known["loinc"], known["name"]) if known else (given, find.codes[given])
        with db() as c:
            audit(c, "user", "labs.report_read", {"method": method, "read_as": out.get("read_as"), "engine": out.get("engine"), "results": len(out["results"])})
    await run_in_threadpool(match_and_record)
    return out
