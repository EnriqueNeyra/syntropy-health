"""One place takes any file with health data in it, and what's inside says which import reads it, never its name."""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from app.services import backup_file
from tests import dicom_phantom as phantom
from tests.test_ccda_import import CCD
from tests.test_damaged_imports import damaged
from tests.test_data import CLINICAL, EXPORT_XML, _wait
from tests.test_limits import _uploads_when_gone


def _zip(**members: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in members.items():
            z.writestr(name, body)
    return out.getvalue()


def _bring(client, raw: bytes, name: str = "download"):
    r = client.post("/api/imports/file", files={"file": (name, raw, "application/octet-stream")})
    if r.status_code == 200 and "job_id" in r.json():
        job = _wait(client, r.json()["job_id"])
        assert job["status"] == "completed", job
    assert _uploads_when_gone() == []      # nothing of it is left behind, however it went
    return r


@pytest.mark.parametrize("raw", [
    _zip(**{"apple_health_export/export.xml": EXPORT_XML}),
    _zip(**{"apple_health_export/导出.xml": EXPORT_XML}),      # an iPhone in Chinese
    EXPORT_XML.encode(),
], ids=["zip", "another language", "export.xml alone"])
def test_an_apple_health_export_goes_to_its_own_import(client, raw):
    r = _bring(client, raw, "from my phone.bin")
    assert r.status_code == 200 and r.json()["kind"] == "apple_health"
    assert [c["provider"] for c in client.get("/api/connections").json()["connections"]] == ["apple_health_export"]


@pytest.mark.parametrize("raw", [
    CCD,
    _zip(**{"IHE_XDM/SUBSET01/DOC0001.XML": CCD.decode()}),
    json.dumps({"resourceType": "Bundle", "type": "collection", "entry": [{"resource": CLINICAL}]}).encode(),
    json.dumps(CLINICAL).encode() + b"\n" + json.dumps({**CLINICAL, "id": "two"}).encode(),
], ids=["health summary", "xdm zip", "fhir bundle", "one resource a line"])
def test_what_a_portal_gives_out_is_read_as_records(client, raw):
    r = _bring(client, raw)
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "records" and r.json()["inserted"] > 0


@pytest.mark.parametrize(("raw", "says"), [
    (backup_file.MAGIC + b"\x00" * 40, "Settings → Your data"),
    (_zip(**{"manifest.json": json.dumps({"format": "syntropy-person-archive", "version": 1})}), "Settings → Your data"),
    (_zip(**{"apple_health_export/export.xml": EXPORT_XML})[:-60], "incomplete"),
    (_zip(**{"holiday.txt": "sand"}), "No health summary was found"),
    (b"just some words", "couldn't be read"),
    (b"", "couldn't be read"),
], ids=["a backup", "a person's archive", "cut short", "another zip", "not health data", "empty"])
def test_a_file_that_isnt_for_here_says_so_and_is_deleted(client, raw, says):
    r = _bring(client, raw)
    assert r.status_code == 400 and says in r.json()["detail"], r.text
    assert client.get("/api/connections").json()["connections"] == []


@pytest.mark.parametrize("packed", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA], ids=["deflate", "bzip2", "lzma"])
@pytest.mark.parametrize("name", ["manifest.json", "DOC0001.XML"], ids=["looked at first", "read as a summary"])
def test_a_damaged_zip_says_so_however_it_was_packed(client, packed, name):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", packed) as z:
        z.writestr(name, CCD)
    r = _bring(client, damaged(out.getvalue(), name, at=0.2), "summary.zip")
    assert r.status_code == 400 and "again" in r.json()["detail"], r.text


def test_scans_go_to_scans(client):
    """A disc or a portal's zip of images, or one image on its own."""
    disc = phantom.everything()
    with zipfile.ZipFile(io.BytesIO(disc)) as z:
        one = next(z.read(n) for n in z.namelist() if z.read(n)[128:132] == b"DICM" and "DICOMDIR" not in n)
    r = _bring(client, disc, "from the portal.bin")
    assert r.status_code == 200 and r.json()["kind"] == "imaging"
    assert len(client.get("/api/scans").json()["studies"]) == 3
    r = _bring(client, one, "IM000001")
    assert r.json()["kind"] == "imaging"
    assert client.get(f"/api/imports/{r.json()['job_id']}").json()["result"]["already_here"] == 1
    assert [c["provider"] for c in client.get("/api/connections").json()["connections"]] == ["manual"]     # no source of their own
