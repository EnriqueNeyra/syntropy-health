"""A document kept as it is (a dentist's records, a letter, an X-ray): filed as a note with the original beside it, and read
on this machine so search finds what it says."""

from __future__ import annotations

import io
import json

from fastapi.testclient import TestClient
from PIL import Image

from app.api import documents
from app.core import uploads
from app.core.db import db
from app.services import lab_report
from app.store import record_files
from tests.conftest import BASE, CSRF, LOCAL_CLIENT
from tests.test_lab_report import needs_ocr, quest_pdf, report_image, scanned_pdf, two_columns


def add(client, data=None, name="haynie-dental.pdf", content_type="application/pdf", **entry):
    body = {"title": "Cleaning and exam", "date": "2026-03-04", "kind": "Dental record", "source": "Haynie Dental", **entry}
    return client.post("/api/documents", files={"file": (name, two_columns() if data is None else data, content_type)}, data={"entry": json.dumps(body)})


def jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def blank_photo() -> bytes:
    return jpeg(Image.new("RGB", (800, 600), (30, 30, 30)))


def test_a_document_is_filed_as_a_note_with_its_original(client):
    saved = add(client)
    assert saved.status_code == 200, saved.text
    rec = client.get(f"/api/records/{saved.json()['record_id']}").json()
    assert rec["category"] == "notes" and rec["title"] == "Cleaning and exam" and rec["effective_at"].startswith("2026-03-04")
    assert rec["details"]["type"] == "Dental record" and rec["details"]["authors"] == ["Haynie Dental"] and rec["source_name"] == "Entered by you"
    assert rec["editable"] is True
    [kept] = rec["files"]
    assert kept["name"] == "haynie-dental.pdf" and kept["content_type"] == "application/pdf" and kept["state"] == "text"
    opened = client.get(f"/api/records/{rec['id']}/files/{kept['id']}")
    assert opened.status_code == 200 and opened.content == two_columns()


def test_what_a_pdf_says_is_found_by_search(client):
    saved = add(client).json()
    assert saved["text_read"] is True and saved["install"] is None
    assert "Hemoglobin" in client.get(f"/api/records/{saved['record_id']}").json()["narrative"]
    found = client.get("/api/records", params={"q": "Hemoglobin"}).json()["items"]
    assert [r["id"] for r in found] == [saved["record_id"]]


def test_no_results_are_taken_out_of_it(client):
    add(client, data=quest_pdf())
    assert client.get("/api/records", params={"category": "labs"}).json()["total"] == 0
    assert client.get("/api/records", params={"category": "notes"}).json()["total"] == 1


def test_a_date_in_its_name_doesnt_replace_the_one_chosen(client):
    saved = add(client, title="Records sent 01/15/2020").json()
    assert client.get(f"/api/records/{saved['record_id']}").json()["effective_at"].startswith("2026-03-04")


def test_records_can_be_narrowed_to_one_kind_of_document(client):
    add(client)
    add(client, data=quest_pdf(), name="letter.pdf", title="Referral", kind="Letter or referral", source=None)
    dental = client.get("/api/records", params={"type": "notes", "kind": "Dental record"}).json()["items"]
    assert [r["title"] for r in dental] == ["Cleaning and exam"]
    kinds = client.get("/api/record-filters", params={"type": "notes"}).json()["kind"]
    assert [(k["label"], k["count"]) for k in kinds] == [("Dental record", 1), ("Letter or referral", 1)]


def test_the_same_file_again_updates_it_and_keeps_one_copy(client):
    first = add(client).json()
    again = add(client, title="Cleaning, exam and X-rays").json()
    assert again["record_id"] == first["record_id"]
    assert client.get(f"/api/records/{first['record_id']}").json()["title"] == "Cleaning, exam and X-rays"
    with db() as conn:
        assert conn.execute("SELECT count(*) FROM record_files").fetchone()[0] == 1
    assert client.get("/api/records", params={"category": "notes"}).json()["total"] == 1


def test_a_picture_with_nothing_printed_on_it_is_kept_without_text(client):
    saved = add(client, data=blank_photo(), name="xray.jpg", content_type="image/jpeg", title="Bitewing X-rays", kind="Imaging")
    assert saved.status_code == 200, saved.text
    rec = client.get(f"/api/records/{saved.json()['record_id']}").json()
    assert saved.json()["text_read"] is False and not rec["narrative"]
    assert rec["files"][0]["content_type"] == "image/jpeg" and rec["files"][0]["state"] == "image"
    pages = client.get(f"/api/records/{rec['id']}/files/{rec['files'][0]['id']}/pages").json()["pages"]
    assert len(pages) == 1 and pages[0]["image"].startswith("data:image/jpeg;base64,")


def test_without_a_reader_a_photo_is_kept_and_says_whats_missing(client, monkeypatch):
    monkeypatch.setattr(lab_report.ocr, "engine", lambda: None)
    monkeypatch.setattr(lab_report, "ocr_available", lambda: False)
    saved = add(client, data=jpeg(report_image()), name="page.jpg", content_type="image/jpeg").json()
    assert saved["text_read"] is False and saved["install"] == lab_report.install_advice()
    assert client.get(f"/api/records/{saved['record_id']}").json()["files"][0]["state"] == "image"
    scan = add(client, data=scanned_pdf(), name="scan.pdf").json()
    assert scan["text_read"] is False and scan["install"] and client.get(f"/api/records/{scan['record_id']}").json()["files"][0]["state"] == "scanned"


@needs_ocr
def test_a_photo_of_a_page_is_read_here_and_found_by_search(client):
    saved = add(client, data=jpeg(report_image()), name="IMG_0412.jpg", content_type="image/jpeg").json()
    rec = client.get(f"/api/records/{saved['record_id']}").json()
    assert saved["text_read"] is True and "GLUCOSE" in rec["narrative"].upper()
    assert rec["files"][0]["state"] == "text"       # so it isn't called a scan with no text
    assert [r["id"] for r in client.get("/api/records", params={"q": "glucose"}).json()["items"]] == [rec["id"]]


@needs_ocr
def test_a_scanned_pdf_is_read_here_too(client):
    saved = add(client, data=scanned_pdf(), name="scan.pdf").json()
    rec = client.get(f"/api/records/{saved['record_id']}").json()
    assert saved["text_read"] is True and "GLUCOSE" in rec["narrative"].upper() and rec["files"][0]["state"] == "text"


def test_a_heic_from_a_phone_is_kept(client, monkeypatch):
    """A browser sends a phone's HEIC with no type of its own. It's known by how it starts, opened by the decoder lab reports
    use, and kept as the HEIC it is. The decoder is stood in for: the one the tests have (pi-heif) reads a HEIC but can't make
    one, and what it does with a real photo is test_lab_report's."""
    opened = []
    monkeypatch.setattr(lab_report, "_heic_to_jpeg", lambda data: opened.append(data) or blank_photo())
    heic = b"\0\0\0\x18ftypheic" + b"\0" * 200
    saved = add(client, data=heic, name="IMG_2001.HEIC", content_type="application/octet-stream")
    assert saved.status_code == 200, saved.text
    assert opened and set(opened) == {heic}
    assert client.get(f"/api/records/{saved.json()['record_id']}").json()["files"][0]["content_type"] == "image/heic"


def test_what_cant_be_kept_is_refused_and_nothing_is_left_behind(client):
    assert add(client, data=b"hello", name="a.txt", content_type="text/plain").status_code == 400
    assert add(client, data=b"not a pdf", name="a.pdf").status_code == 400                    # a PDF by its name only
    assert add(client, data=b"not a picture", name="a.jpg", content_type="image/jpeg").status_code == 400
    assert add(client, data=b"<svg xmlns='http://www.w3.org/2000/svg'/>", name="a.svg", content_type="image/svg+xml").status_code == 400
    assert add(client, title="  ").status_code == 400
    assert add(client, kind="Something else").status_code == 400
    future = add(client, date="2099-01-01")
    assert future.status_code == 400 and "future" in future.json()["detail"]
    assert add(client, date="yesterday").status_code == 400
    assert client.post("/api/documents", files={"file": ("a.pdf", two_columns(), "application/pdf")}, data={"entry": "{not json"}).status_code == 400
    too_big = b"%PDF-1.4" + b"0" * documents.MAX_BYTES
    assert add(client, data=too_big).status_code == 400
    with db() as conn:
        assert conn.execute("SELECT count(*) FROM record_files").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM clinical_records").fetchone()[0] == 0


def test_a_document_can_be_as_large_as_a_kept_file():
    assert uploads.body_limit("/api/documents") > documents.MAX_BYTES == record_files.MAX_FILE


def test_nobody_signed_in_has_a_document_read_at_all(client):
    anon = TestClient(client.app, base_url=BASE, client=LOCAL_CLIENT)
    anon.headers.update(CSRF)
    read = []

    def body():
        read.append(1)
        yield b"--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"x.pdf\"\r\n\r\n%PDF-\r\n--b--\r\n"

    r = anon.post("/api/documents", content=body(), headers={"Content-Type": "multipart/form-data; boundary=b"})
    assert r.status_code == 401 and not read


def test_deleting_it_takes_its_file_with_it(client):
    saved = add(client).json()
    assert client.delete(f"/api/labs/{saved['record_id']}").status_code == 200
    assert client.get(f"/api/records/{saved['record_id']}").status_code == 404
    with db() as conn:
        assert conn.execute("SELECT count(*) FROM record_files").fetchone()[0] == 0


def test_its_text_stays_when_records_are_read_again(client):
    from app.services import renormalize

    saved = add(client).json()
    with db() as conn:
        row = dict(conn.execute("SELECT * FROM clinical_records WHERE id = ?", (saved["record_id"],)).fetchone())
    again = renormalize.reread(row, None)
    assert "Hemoglobin" in again["narrative"] and again["title"] == "Cleaning and exam" and again["effective_at"].startswith("2026-03-04")


def test_the_kinds_on_offer_are_the_ones_accepted(client):
    offered = client.get("/api/documents/kinds").json()
    assert offered["kinds"] == list(documents.KINDS) and offered["max_bytes"] == documents.MAX_BYTES
    for kind in offered["kinds"]:
        assert add(client, kind=kind).status_code == 200


def test_an_archive_carries_it_to_another_copy_with_its_file_and_its_text(client):
    import zipfile

    from app.core import private_files
    from app.services import exports
    from app.store import profiles, records

    add(client)
    me = client.get("/api/profiles").json()["profiles"][0]["id"]
    built = exports.build_archive(profiles.get_profile(me), None)
    path = built.folder / "archive.zip"
    path.write_bytes(b"".join(private_files.stream(built.file)))
    with zipfile.ZipFile(path) as z:
        index = json.loads(z.read("documents.json"))
        assert z.read(index[0]["path"]) == two_columns()
    other = profiles.create_profile("Other", "other")["id"]
    assert exports.import_archive(other, None, path)["documents"] == 1
    [copy] = records.list_records(other, "notes")["items"]
    assert copy["title"] == "Cleaning and exam" and copy["effective_at"].startswith("2026-03-04") and "Hemoglobin" in copy["narrative"]
