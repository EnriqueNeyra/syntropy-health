"""Scans: bringing a disc's files in, what's kept and shown, who may see it, and that nothing outlives its person."""

import io
import json
import os
import shutil
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest

from tests import dicom_phantom as phantom
from tests.test_data import _wait


def _bring_in(client, data: bytes, name: str = "scans.zip", profile_id=None):
    r = client.post("/api/imports/imaging", files={"file": (name, data, "application/zip")}, data={"profile_id": profile_id} if profile_id else None)
    assert r.status_code == 200, r.text
    return _wait(client, r.json()["job_id"])


@pytest.fixture(scope="module")
def disc() -> bytes:
    return phantom.everything()


def test_a_disc_becomes_its_studies_and_the_rest_is_left_out(client, disc):
    job = _bring_in(client, disc)
    assert job["status"] == "completed", job
    result = job["result"]
    assert len(result["studies"]) == 3 and all(s["new"] for s in result["studies"])
    assert result["not_images"] == len(phantom.JUNK) and result["unreadable"] == 0 and result["already_here"] == 0
    listed = client.get("/api/scans").json()
    assert [s["kind"] for s in listed["studies"]] and {s["kind"] for s in listed["studies"]} == {"CT", "MRI", "X-ray"}
    by_kind = {s["kind"]: s for s in listed["studies"]}
    assert by_kind["CT"]["body_area"] == "head" and by_kind["MRI"]["body_area"] == "lower_back" and by_kind["X-ray"]["body_area"] == "chest"
    assert all(s["files"] and s["bytes"] for s in listed["studies"])
    # The files' own name, birth date and sex stay at the server: the pages only learn of a name that looks like someone else's.
    assert "person" not in by_kind["CT"] and "other_name" in by_kind["CT"]


def test_only_a_scan_that_leaves_something_open_is_asked_about(client):
    """What part of the body it is and whose: not asked where the files are clear and there's one person it could be."""
    from tests.test_accounts import _person
    clear = phantom.study("CT HEAD WO CONTRAST", "20240311", "A-1")
    unsaid = phantom.study("OUTSIDE STUDY", "20240312", "A-2")                 # named after nothing, though its series says head
    knee = phantom.study("XR KNEE 2 VIEWS", "20240313", "A-3")                 # which one?
    left = phantom.study("XR KNEE LEFT", "20240314", "A-4")
    two = phantom.study("CT HEAD WO CONTRAST", "20240315", "A-5")
    _bring_in(client, phantom.disc(phantom.ct_series(clear, 2, "AXIAL"), phantom.ct_series(unsaid, 2, "AXIAL"), phantom.xray(knee, 1, "AP", body="KNEE"),
                                   phantom.xray(left, 1, "AP", body="KNEE", laterality="L"), junk=False))
    assert {s["date"]: s["confirmed"] for s in client.get("/api/scans").json()["studies"]} == {
        "2024-03-11": True, "2024-03-12": False, "2024-03-13": False, "2024-03-14": True}
    _person(client, "Sam")
    _bring_in(client, phantom.disc(phantom.ct_series(two, 2, "AXIAL"), junk=False))
    assert next(s for s in client.get("/api/scans").json()["studies"] if s["date"] == "2024-03-15")["confirmed"] is False


def test_a_name_in_the_files_is_only_raised_when_it_looks_like_someone_else(client, disc):
    from tests.test_accounts import _person
    _bring_in(client, disc)
    study = client.get("/api/scans").json()["studies"][0]
    # Going by one of the names in the files is the same person; a different birth date is not, whatever the name.
    sam = _person(client, "Sam")
    assert client.patch(f"/api/scans/{study['id']}", json={"profile_id": sam}).json()["other_name"] == "Alex Rivera"
    rivera = _person(client, "Rivera")
    assert client.patch(f"/api/scans/{study['id']}", json={"profile_id": rivera}).json()["other_name"] is None
    assert client.patch(f"/api/profiles/{rivera}", json={"birth_date": "1990-01-01"}).status_code == 200
    assert client.get(f"/api/scans/{study['id']}").json()["other_name"] == "Alex Rivera"
    assert client.patch(f"/api/profiles/{rivera}", json={"name": "Someone Else", "birth_date": "1981-03-04"}).status_code == 200
    assert client.get(f"/api/scans/{study['id']}").json()["other_name"] is None


def test_the_same_disc_again_adds_nothing(client, disc):
    from app.store import imaging_objects
    _bring_in(client, disc)
    kept = sorted(imaging_objects.names())
    again = _bring_in(client, disc)["result"]
    assert not any(s["new"] or s["series_added"] for s in again["studies"])
    assert again["already_here"] == again["files"]
    assert sorted(imaging_objects.names()) == kept
    assert len(client.get("/api/scans").json()["studies"]) == 3


def test_another_person_s_disc_finds_them(client):
    """By the name and the birth date in its files, among the people this account may add to: they're pointed out, and what
    they have already isn't kept a second time under someone else."""
    from tests.test_accounts import _person
    disc = phantom.disc(phantom.back_mri()[1], phantom.chest_xray()[1], junk=False)
    first = _bring_in(client, disc)["result"]["studies"]
    assert all(s["other_name"] is None and s["named"] is None for s in first)
    assert client.patch(f"/api/profiles/{first[0]['profile_id']}", json={"name": "Jordan", "birth_date": "1979-05-05"}).status_code == 200
    rivera = _person(client, "Alex Rivera")
    listed = lambda who: client.get("/api/scans", params={"profile": who}).json()["studies"]      # noqa: E731
    assert [s["named"] for s in listed(first[0]["profile_id"])] == [None, None]          # the name alone isn't enough
    assert client.patch(f"/api/profiles/{rivera}", json={"birth_date": "1981-03-04"}).status_code == 200
    assert [s["named"] for s in listed(first[0]["profile_id"])] == [{"id": rivera, "name": "Alex Rivera"}] * 2
    for study in first:
        moved = client.patch(f"/api/scans/{study['id']}", json={"profile_id": rivera, "confirmed": True}).json()
        assert moved["other_name"] is None and moved["named"] is None
    again = _bring_in(client, disc)["result"]
    assert {s["profile_id"] for s in again["studies"]} == {rivera} and not any(s["new"] or s["series_added"] for s in again["studies"])
    assert listed(first[0]["profile_id"]) == [] and len(listed(rivera)) == 2


def test_nobody_is_told_of_a_person_they_can_t_add_to(client):
    from tests.test_accounts import _join, _person
    rivera = _person(client, "Alex Rivera")
    client.patch(f"/api/profiles/{rivera}", json={"birth_date": "1981-03-04"})
    disc = phantom.disc(phantom.back_mri()[1], junk=False)
    assert _bring_in(client, disc, profile_id=rivera)["status"] == "completed"
    sam_id = _person(client, "Sam")
    sam, _ = _join(client, sam_id)
    result = _bring_in(sam, disc)["result"]                     # Sam's account has never heard of them: it's a scan of Sam's own
    assert [(s["profile_id"], s["new"], s["named"], s["other_name"]) for s in result["studies"]] == [(sam_id, True, None, "Alex Rivera")]


def test_a_scan_moved_to_someone_who_has_it_joins_theirs(client):
    """There's one of it afterwards, with whatever the other copy had more: images, and bookmarks."""
    from tests.test_accounts import _person
    whole, part = _ct_parts()
    sam = _person(client, "Sam")
    _bring_in(client, phantom.disc(part, junk=False), profile_id=sam)
    _bring_in(client, phantom.disc(whole, junk=False))
    mine = client.get("/api/scans").json()["studies"][0]
    stack = next(s for s in client.get(f"/api/scans/{mine['id']}").json()["series_list"] if s["volume"])
    client.post(f"/api/scans/{mine['id']}/marks", json={"series_id": stack["id"], "position": 3, "note": "from mine"})
    moved = client.patch(f"/api/scans/{mine['id']}", json={"profile_id": sam})
    assert moved.status_code == 200 and moved.json()["profile_id"] == sam and moved.json()["id"] != mine["id"]
    theirs = client.get("/api/scans", params={"profile": sam}).json()["studies"]
    assert client.get("/api/scans").json()["studies"] == [] and [s["id"] for s in theirs] == [moved.json()["id"]]
    assert theirs[0]["files"] == len(whole) and theirs[0]["images"] == mine["images"]
    assert [m["note"] for m in moved.json()["marks"]] == ["from mine"]
    assert client.get(f"/api/records/{mine['record_id']}").status_code == 404


def test_bookmarks_stay_on_their_images_when_a_scan_joins_a_fuller_copy(client):
    """The other copy has more slices before the marked ones, and its larger angle is this one's smaller."""
    from tests.test_accounts import _person
    sam = _person(client, "Sam")
    st = phantom.study("MRI LUMBAR SPINE WO CONTRAST", "20250618", "ACC-MR-2")
    files = phantom.angled_series(st, 7, "AX T2 TSE", stacks=((12, 0.0), (9, 18.0)))
    _bring_in(client, phantom.disc(files[6:12] + files[13:], junk=False))              # six of the first angle, eight of the second
    _bring_in(client, phantom.disc(files, junk=False), profile_id=sam)
    mine = client.get("/api/scans").json()["studies"][0]
    series = client.get(f"/api/scans/{mine['id']}").json()["series_list"]
    assert [s["images"] for s in series] == [8, 6]
    for s, note in zip(series, ("second angle", "first angle")):
        client.post(f"/api/scans/{mine['id']}/marks", json={"series_id": s["id"], "position": 2, "note": note})
    joined = client.patch(f"/api/scans/{mine['id']}", json={"profile_id": sam}).json()
    theirs = {s["id"]: s["images"] for s in joined["series_list"]}
    assert sorted(theirs.values()) == [9, 12] and joined["profile_id"] == sam
    assert {m["note"]: (theirs[m["series_id"]], m["position"]) for m in joined["marks"]} == {"second angle": (9, 3), "first angle": (12, 8)}


def test_a_bookmark_on_a_picture_or_a_slice_cut_another_way_joins_too(client):
    from tests.test_accounts import _person
    sam = _person(client, "Sam")
    whole, _ = _ct_parts()
    _bring_in(client, phantom.disc(whole[4:], phantom.chest_xray()[1], junk=False))
    _bring_in(client, phantom.disc(whole, phantom.chest_xray()[1], junk=False), profile_id=sam)
    marks = {}
    for study in client.get("/api/scans").json()["studies"]:
        s = client.get(f"/api/scans/{study['id']}").json()["series_list"][0]
        for plane in ("coronal", None) if s["volume"] else (None,):
            r = client.post(f"/api/scans/{study['id']}/marks", json={"series_id": s["id"], "position": 0 if not s["volume"] else 5, "plane": plane})
            assert r.status_code == 200, r.text
        marks[study["id"]] = s["images"]
    for study in marks:
        joined = client.patch(f"/api/scans/{study}", json={"profile_id": sam}).json()
        there = {s["id"]: s for s in joined["series_list"]}
        assert joined["marks"] and all(m["series_id"] in there for m in joined["marks"])
        for m in joined["marks"]:
            volume = there[m["series_id"]]["volume"]
            assert m["position"] == (0 if not volume else 5 if m["plane"] == "coronal" else 5 + there[m["series_id"]]["images"] - marks[study])


def test_what_a_scanner_calls_a_clip_keeps_its_short_words():
    from app.services.imaging_dicom import _titled
    assert [_titled(s) for s in ("us renal complete", "CT ABDOMEN W IV", "status post")] == ["US Renal Complete", "CT Abdomen W IV", "Status Post"]


def test_a_damaged_zip_among_the_files_doesn_t_stop_the_rest(client):
    good = phantom.disc(phantom.back_mri()[1], junk=False)
    result = _bring_in(client, phantom.folder_zip({"disc/first.zip": good[:len(good) // 2], "disc/second.zip": good, "disc/letter.txt": b"Dear patient"}))["result"]
    assert [s["series_added"] for s in result["studies"]] == [3] and result["unreadable"] == 1 and result["not_images"] == 1


def test_what_couldn_t_be_drawn_is_drawn_when_it_can_be(client, monkeypatch):
    """Its files are kept and it says so. Added again once this computer can draw them, it's put right, not "already here"."""
    from app.services import imaging_dicom
    st = phantom.study("MRI LUMBAR SPINE", "20250618", "A-9")
    files = phantom.mr_series(st, 3, "SAG T2 TSE")
    disc = phantom.disc(files, junk=False)
    build = imaging_dicom.build_volume
    monkeypatch.setattr(imaging_dicom, "build_volume", lambda *_: (_ for _ in ()).throw(NotImplementedError("no decoder for this")))
    _bring_in(client, disc)
    study = client.get("/api/scans").json()["studies"][0]
    series = lambda: client.get(f"/api/scans/{study['id']}").json()["series_list"]      # noqa: E731
    assert [(s["volume"], s["notes"]) for s in series()] == [(False, [{"kind": "not_drawn"}])] and study["cover_series_id"] is None
    again = _bring_in(client, disc)["result"]                   # nor can it now
    assert again["already_here"] == len(files) and again["studies"][0]["series_added"] == 0 and len(series()) == 1
    monkeypatch.setattr(imaging_dicom, "build_volume", build)
    repaired = _bring_in(client, disc)["result"]
    assert repaired["studies"][0]["series_added"] == 1 and repaired["studies"][0]["cover_series_id"]
    assert [(s["volume"], s.get("notes") or []) for s in series()] == [(True, [])] and client.get("/api/scans").json()["studies"][0]["files"] == len(files)


def test_images_nothing_here_can_open_are_kept_and_say_so(client):
    st = phantom.study("MRI LUMBAR SPINE", "20250618", "A-9")
    files = phantom.undrawable(phantom.mr_series(st, 3, "SAG T2 TSE"))
    _bring_in(client, phantom.disc(files, junk=False))
    study = client.get("/api/scans").json()["studies"][0]
    assert {"kind": "not_drawn"} in client.get(f"/api/scans/{study['id']}").json()["series_list"][0]["notes"]
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/scans/{study['id']}/export").content)) as z:
        assert sorted(z.read(n) for n in z.namelist()) == sorted(files)


def _two_angles():
    """A back's cross-sections in two stacks, twelve slices and eight, in one series, with a single stray image; and its side view."""
    st = phantom.study("MRI LUMBAR SPINE WO CONTRAST", "20250618", "ACC-MR-2")
    return phantom.mr_series(st, 3, "SAG T2 TSE") + phantom.angled_series(st, 7, "AX T2 TSE", stacks=((12, 0.0), (8, 18.0), (1, 60.0)))


def test_slices_at_another_angle_are_a_series_beside_the_first(client):
    files = _two_angles()
    disc = phantom.disc(files, junk=False)
    _bring_in(client, disc)
    study = client.get("/api/scans").json()["studies"][0]
    series = client.get(f"/api/scans/{study['id']}").json()["series_list"]
    assert [(s["name"], s["images"], s["volume"], s.get("notes") or []) for s in series] == [
        ("Side view · T2", 12, True, []), ("Cross-section · T2, part 1 of 2", 12, True, []), ("Cross-section · T2, part 2 of 2", 8, True, [])]
    assert study["images"] == 32 and study["files"] == len(files)
    for s in series[1:]:
        assert client.get(f"/api/scans/{study['id']}/series/{s['id']}/volume").status_code == 200
        assert client.post(f"/api/scans/{study['id']}/marks", json={"series_id": s["id"], "position": 2, "note": s["name"]}).status_code == 200
    assert [m["series_id"] for m in client.get(f"/api/scans/{study['id']}").json()["marks"]] == [s["id"] for s in series[1:]]
    # Each file once, whatever it's shown in; and the disc again is the same scan.
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/scans/{study['id']}/export").content)) as z:
        assert sorted(z.read(n) for n in z.namelist()) == sorted(files)
    again = _bring_in(client, disc)["result"]
    assert again["already_here"] == len(files) and again["studies"][0]["series_added"] == 0
    assert len(client.get(f"/api/scans/{study['id']}").json()["series_list"]) == 3


def test_more_of_a_series_with_two_angles_goes_where_it_belongs(client):
    files = _two_angles()
    _bring_in(client, phantom.disc(files[:-5], junk=False))            # five short: the stray one, and four of the second angle's
    _bring_in(client, phantom.disc(files, junk=False))
    study = client.get("/api/scans").json()["studies"][0]
    assert [s["images"] for s in client.get(f"/api/scans/{study['id']}").json()["series_list"]] == [12, 12, 8] and study["files"] == len(files)


def test_a_mark_in_either_angle_stays_on_its_slice_when_more_comes_in(client):
    st = phantom.study("MRI LUMBAR SPINE WO CONTRAST", "20250618", "ACC-MR-2")
    files = phantom.angled_series(st, 7, "AX T2 TSE", stacks=((12, 0.0), (8, 18.0)))
    _bring_in(client, phantom.disc(files[2:12] + files[15:], junk=False))          # the first two of one, the first three of the other to come
    study = client.get("/api/scans").json()["studies"][0]
    series = client.get(f"/api/scans/{study['id']}").json()["series_list"]
    assert [s["images"] for s in series] == [10, 5]
    for s in series:
        client.post(f"/api/scans/{study['id']}/marks", json={"series_id": s["id"], "position": 1, "note": s["name"]})
    _bring_in(client, phantom.disc(files, junk=False))
    after = client.get(f"/api/scans/{study['id']}").json()
    assert [s["images"] for s in after["series_list"]] == [12, 8]
    assert {m["series_id"]: m["position"] for m in after["marks"]} == {series[0]["id"]: 3, series[1]["id"]: 4}


def test_a_series_opens_as_bright_as_its_middle_slices_ask(client):
    st = phantom.study("MRI LUMBAR SPINE", "20250618", "A-1")
    _bring_in(client, phantom.disc(phantom.angled_series(st, 7, "AX T2 TSE", stacks=((20, 0.0),)), junk=False))
    study = client.get("/api/scans").json()["studies"][0]
    assert client.get(f"/api/scans/{study['id']}").json()["series_list"][0]["window"] == [100, 1900]


def _as_read_before(monkeypatch):
    """From here to the undo, scans come in as they did before this: one angle of a series, and the first slice's brightness."""
    from app.services import imaging_dicom
    stacks, facts = imaging_dicom.stacks_of, imaging_dicom.series_facts
    monkeypatch.setattr(imaging_dicom, "stacks_of", lambda frames: stacks(frames)[:1])
    monkeypatch.setattr(imaging_dicom, "window_of", lambda stack: imaging_dicom._window(stack.slices[0].header))
    monkeypatch.setattr(imaging_dicom, "series_facts", lambda *args: {k: v for k, v in facts(*args).items() if k not in ("read", "area", "side")})


def test_scans_added_before_are_read_again_once_and_keep_their_bookmarks(client, monkeypatch):
    from app.services import imaging_again
    from app.store import imaging_objects
    files = _two_angles() + phantom.chest_xray()[1]
    with monkeypatch.context() as before:
        _as_read_before(before)
        _bring_in(client, phantom.disc(files, junk=False))
    mri = lambda: next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "MRI")      # noqa: E731
    whole = lambda: client.get(f"/api/scans/{mri()['id']}").json()      # noqa: E731
    was = whole()
    assert [s["images"] for s in was["series_list"]] == [12, 12] and was["series_list"][1]["window"] == [40.5, 591.5]
    slices = was["series_list"][1]
    client.post(f"/api/scans/{was['id']}/marks", json={"series_id": slices["id"], "position": 5, "note": "here"})
    record = client.get(f"/api/records/{was['record_id']}").json()

    # Closed after the first series: it goes on from there the next time.
    asked = []
    imaging_again.read_again(lambda: len(asked) > 20 or bool(asked.append(1)))
    imaging_again.read_again(lambda: False)
    now = whole()
    assert [(s["name"], s["images"], s["window"]) for s in now["series_list"]] == [
        ("Side view · T2", 12, [-50, 1250]), ("Cross-section · T2, part 1 of 2", 12, [100, 1900]), ("Cross-section · T2, part 2 of 2", 8, [100, 1900])]
    assert [s["id"] for s in now["series_list"][:2]] == [s["id"] for s in was["series_list"]]        # a page that has it open goes on
    assert [(m["series_id"], m["position"], m["note"]) for m in now["marks"]] == [(slices["id"], 5, "here")]
    assert now["images"] == 32 and now["files"] == was["files"] and now["record_id"] == was["record_id"]
    again = client.get(f"/api/records/{was['record_id']}").json()
    assert again["effective_at"] == record["effective_at"] and "32" in json.dumps(again) and "24" in json.dumps(record)

    # Once: a second time finds nothing to do, and the disc is known.
    kept = sorted(imaging_objects.names())
    imaging_again.read_again(lambda: False)
    assert sorted(imaging_objects.names()) == kept and whole()["series_list"] == now["series_list"]
    assert _bring_in(client, phantom.disc(files, junk=False))["result"]["already_here"] == len(files)


def test_a_scan_added_before_that_couldn_t_be_drawn_is_tried_once_more(client, monkeypatch):
    from app.services import imaging_again, imaging_dicom
    st = phantom.study("MRI LUMBAR SPINE", "20250618", "A-9")
    with monkeypatch.context() as before:
        _as_read_before(before)
        before.setattr(imaging_dicom, "build_volume", lambda *_: (_ for _ in ()).throw(NotImplementedError("no decoder for this")))
        _bring_in(client, phantom.disc(phantom.mr_series(st, 3, "SAG T2 TSE"), junk=False))
    study = client.get("/api/scans").json()["studies"][0]
    assert study["cover_series_id"] is None
    imaging_again.read_again(lambda: False)
    now = client.get(f"/api/scans/{study['id']}").json()
    assert now["cover_series_id"] and [(s["volume"], s.get("notes") or []) for s in now["series_list"]] == [(True, [])]


def test_a_survey_s_pictures_say_what_each_is_of(client):
    """In plain words, whatever the scanner wrote; and two that would read the same are told apart."""
    st = phantom.study("XR SURVEY", "20240305", "A-1")
    said = [("W Chest A.P.", "CHEST", ""), ("W Skull Lat.", "SKULL", ""), ("W L-spine Lat.", "LSPINE", ""), ("X Tib Fib A.P. Left", "TIBFIB", "L"),
            ("X Tib Fib A.P. Left", "TIBFIB", "L"), ("T Pelvis a.p.", "PELVIS", "")]
    _bring_in(client, phantom.disc(*[phantom.xray(st, k, view, body=body, laterality=side) for k, (view, body, side) in enumerate(said, 1)], junk=False))
    study = client.get("/api/scans").json()["studies"][0]
    assert study["body_area"] == "whole_body"
    assert [s["name"] for s in client.get(f"/api/scans/{study['id']}").json()["series_list"]] == [
        "Chest · Front view", "Head · Side view", "Lower back · Side view", "Left lower leg · Front view 1", "Left lower leg · Front view 2", "Pelvis · Front view"]
    # One part of the body from two sides: its name is the study's, and isn't said again.
    _bring_in(client, phantom.disc(phantom.chest_xray()[1], junk=False))
    chest = next(s for s in client.get("/api/scans").json()["studies"] if s["body_area"] == "chest")
    assert [s["name"] for s in client.get(f"/api/scans/{chest['id']}").json()["series_list"]] == ["Side view", "Front view"]


@pytest.mark.parametrize("name, parts, area", [
    ("XR BONE SURVEY COMPLETE", ("CHEST",), "whole_body"), ("XR SURVEY", ("CHEST", "SKULL", "KNEE", "PELVIS"), "whole_body"),
    ("OUTSIDE FILMS", ("CHEST", "CHEST", "KNEE"), "chest"), ("OUTSIDE FILMS", ("CHEST", "KNEE"), None), ("XR HIP LEFT", ("PELVIS",), "hip")])
def test_the_part_of_the_body_is_what_the_study_says_or_most_of_its_pictures(name, parts, area):
    from pydicom import dcmread

    from app.services import imaging_dicom as dicom
    st = phantom.study(name, "20240305", "A-1")
    files = [f for k, part in enumerate(parts, 1) for f in phantom.xray(st, k, "VIEW", body=part)]
    headers = [dicom.read_header(io.BytesIO(f), f"IM{k}", len(f)) for k, f in enumerate(files)]
    assert all(dcmread(io.BytesIO(f)).StudyDescription == name for f in files) and dicom.suggest_area(headers) == area


def test_a_file_with_no_images_says_so(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "nothing here")
    job = _bring_in(client, buf.getvalue())
    assert job["status"] == "error" and "No scans were found" in job["error"]
    job = _bring_in(client, b"not a zip at all", "notes.txt")
    assert job["status"] == "error" and "No scans were found" in job["error"]
    assert client.get("/api/scans").json()["studies"] == []


def _ct_parts():
    """A head CT's files, and the same CT with the second half of its main series missing (a download cut short)."""
    from pydicom import dcmread
    _, files = phantom.head_ct()
    def late(data):
        ds = dcmread(io.BytesIO(data), stop_before_pixels=True)
        return int(ds.SeriesNumber) == 2 and int(ds.InstanceNumber) > 12
    return files, [f for f in files if not late(f)]


def test_the_rest_of_a_series_brought_in_later_is_added_to_it(client):
    whole, part = _ct_parts()
    first = _bring_in(client, phantom.disc(part, junk=False))["result"]
    images = first["studies"][0]["images"]
    second = _bring_in(client, phantom.disc(whole, junk=False))["result"]
    assert second["already_here"] == len(part) and second["studies"][0]["series_added"] == 1 and not second["studies"][0]["new"]
    study = client.get("/api/scans").json()["studies"]
    assert len(study) == 1 and study[0]["images"] == images + 12
    stacks = [s for s in client.get(f"/api/scans/{study[0]['id']}").json()["series_list"] if s["volume"]]
    assert [s["images"] for s in stacks] == [24, 24]
    assert client.get(f"/api/scans/{study[0]['id']}/series/{stacks[0]['id']}/volume").status_code == 200
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/scans/{study[0]['id']}/export").content)) as z:
        assert sorted(z.read(n) for n in z.namelist()) == sorted(whole)
    assert _bring_in(client, phantom.disc(whole, junk=False))["result"]["already_here"] == len(whole)


def test_one_wrongly_written_number_costs_nothing(client):
    """A value a scanner wrote wrong is dropped from that file's header; the file and the rest of the disc still come in."""
    from pydicom import dcmread
    _, files = phantom.head_ct()
    ds = dcmread(io.BytesIO(files[5]))
    ds.InstanceNumber = 7777
    out = io.BytesIO()
    ds.save_as(out, enforce_file_format=True)
    files[5] = out.getvalue().replace(b"7777", b"x7x7", 1)
    job = _bring_in(client, phantom.disc(files, phantom.chest_xray()[1], junk=False))
    assert job["status"] == "completed", job
    assert job["result"]["unreadable"] == 0 and len(job["result"]["studies"]) == 2


@pytest.mark.parametrize("room", [0, 40])
def test_a_full_disk_stops_the_import_and_leaves_nothing_half_kept(client, monkeypatch, room):
    """The disk fills in the first series (nothing is left) or a later one (the series before it stay, whole). Once
    there's room, the same files bring in the rest."""
    import errno

    from app.services import imports
    from app.store import imaging_objects
    put, calls = imaging_objects.put, []

    def failing(data):
        calls.append(1)
        if len(calls) > room:
            raise OSError(errno.ENOSPC, "No space left on device")
        return put(data)
    monkeypatch.setattr(imaging_objects, "put", failing)
    files = phantom.head_ct()[1]
    job = _bring_in(client, phantom.disc(files, junk=False))
    assert job["status"] == "error" and job["error"] == imports.NO_ROOM
    studies = client.get("/api/scans").json()["studies"]
    assert (studies == []) if room == 0 else (len(studies) == 1 and 0 < studies[0]["images"] and studies[0]["record_id"])
    monkeypatch.setattr(imaging_objects, "put", put)
    again = _bring_in(client, phantom.disc(files, junk=False))["result"]
    assert again["unreadable"] == 0 and again["studies"][0]["series_added"]
    assert sorted(_originals(client)) == sorted(files)


def test_a_header_lets_go_of_the_bytes_it_was_read_from():
    from app.services import imaging_dicom
    found = imaging_dicom.read_header(io.BytesIO(phantom.head_ct()[1][3]), "IM1", 1)
    assert found is not None and found.header.buffer is None


def test_a_study_shows_its_series_and_serves_what_the_viewer_needs(client, disc):
    _bring_in(client, disc)
    ct = next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "CT")
    study = client.get(f"/api/scans/{ct['id']}").json()
    shown = [s for s in study["series_list"] if s["shown"]]
    filed = [s for s in study["series_list"] if not s["shown"]]
    assert shown and all(s["volume"] and s["poster"] for s in shown)
    assert {s["kind"] for s in filed} >= {"document", "localizer"}
    series = shown[0]
    base = f"/api/scans/{ct['id']}/series/{series['id']}"
    volume = client.get(f"{base}/volume")
    assert volume.status_code == 200 and volume.headers["cache-control"] == "private, no-store"
    assert int.from_bytes(volume.content[:4], "little") == 348 and volume.content[344:348] == b"n+1\0"       # a NIfTI-1 file
    # It's kept and sent packed, with its full size said beside it; a program that can't unpack gets it whole.
    assert volume.headers["content-encoding"] == "gzip" and int(volume.headers["x-full-length"]) == len(volume.content) == series["volume_bytes"]
    assert int(volume.headers["content-length"]) < len(volume.content)
    plain = client.get(f"{base}/volume", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.content == volume.content
    poster = client.get(f"{base}/poster")
    part = client.get(f"{base}/poster", headers={"Range": "bytes=1-3"})
    assert part.status_code == 206 and part.content == b"PNG" and part.headers["content-range"] == f"bytes 1-3/{len(poster.content)}"
    tail = client.get(f"{base}/poster", headers={"Range": "bytes=-10"})
    assert tail.status_code == 206 and tail.content == poster.content[-10:]
    assert client.get(f"{base}/poster", headers={"Range": f"bytes={len(poster.content)}-"}).status_code == 416
    assert client.get(f"{base}/poster").content[:8] == b"\x89PNG\r\n\x1a\n"
    page = next(s for s in filed if s["kind"] == "document")
    assert page["pictures"] and client.get(f"/api/scans/{ct['id']}/series/{page['id']}/pictures/0").content[:4] == b"\x89PNG"
    assert client.get(f"/api/scans/{ct['id']}/series/{page['id']}/pictures/99").status_code == 404
    assert client.get(f"/api/scans/{ct['id']}/series/nope/volume").status_code == 404


def test_the_originals_come_back_out_byte_for_byte(client, disc):
    _bring_in(client, disc)
    with zipfile.ZipFile(io.BytesIO(disc)) as z:
        sent = {z.read(n) for n in z.namelist() if z.read(n)[128:132] == b"DICM" and not n.endswith("DICOMDIR")}
    back = set()
    for study in client.get("/api/scans").json()["studies"]:
        r = client.get(f"/api/scans/{study['id']}/export")
        assert r.status_code == 200 and r.headers["content-disposition"].startswith("attachment")
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            assert z.testzip() is None
            back |= {z.read(n) for n in z.namelist()}
    assert back == sent


def test_nothing_readable_is_left_on_disk(client, disc, isolated_data):
    _bring_in(client, disc)
    note = (isolated_data / "imaging" / "whose.json").read_text()       # which database they're of, by an id made up for it
    assert set(json.loads(note)) == {"id", "others", "never"} and len(note) < 100
    files = [f for f in (isolated_data / "imaging" / "objects").rglob("*") if f.is_file()]
    assert files
    for f in files:
        data = f.read_bytes()
        assert data[:8] == b"SYNIMG1\n" and b"DICM" not in data and b"RIVERA" not in data and b"n+1\0" not in data[:400]
    until = time.monotonic() + 20           # the zip goes just after the import says it's done
    while (left := list((isolated_data / "uploads").iterdir())) and time.monotonic() < until:
        time.sleep(0.05)
    assert not left


def test_a_scan_is_deleted_while_one_of_its_files_is_open(client, disc, monkeypatch):
    """Windows won't remove a file while its 3D view is being made from it. The scan goes at once, and the file after."""
    from app.core.db import db
    from app.store import imaging, imaging_objects
    study = _study_of(client, _bring_in(client, disc)["result"])
    names = {o["object"] for o in imaging.objects_of(study["id"])}
    held, real = [True], Path.unlink

    def unlink(self, missing_ok=False):
        if held and self.name in names:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(self, missing_ok=missing_ok)
    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(imaging, "_WAITS", (0.05,) * 400)
    assert client.delete(f"/api/scans/{study['id']}").status_code == 200
    assert client.get(f"/api/scans/{study['id']}").status_code == 404
    with db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'scan.deleted'").fetchone()[0] == 1
    time.sleep(0.2)
    assert names <= set(imaging_objects.names())
    held.clear()
    until = time.monotonic() + 15
    while names & set(imaging_objects.names()) and time.monotonic() < until:
        time.sleep(0.05)
    assert not names & set(imaging_objects.names())


# ---------------------------------------------------------------- who may see them

def test_another_person_cant_reach_a_scan(client, disc):
    from tests.test_accounts import _join, _person
    _bring_in(client, disc)
    study = client.get("/api/scans").json()["studies"][0]
    full = client.get(f"/api/scans/{study['id']}").json()
    series = next(s for s in full["series_list"] if s["poster"])
    maria, _ = _join(client, _person(client, "Maria"))
    assert maria.get("/api/scans").json()["studies"] == []
    paths = [f"/api/scans/{study['id']}", f"/api/scans/{study['id']}/export", f"/api/scans/{study['id']}/series/{series['id']}/poster",
             f"/api/scans/{study['id']}/series/{series['id']}/volume", f"/api/scans/{study['id']}/series/{series['id']}/pictures/0"]
    for path in paths:
        assert maria.get(path).status_code == 404, path
    assert maria.patch(f"/api/scans/{study['id']}", json={"body_area": "knee"}).status_code == 404
    assert maria.delete(f"/api/scans/{study['id']}").status_code == 404
    assert maria.get(f"/api/scans?profile={study['profile_id']}").status_code == 404
    assert client.get(f"/api/scans/{study['id']}").status_code == 200


def test_someone_who_can_only_look_cant_change_or_delete(client, disc):
    from tests.test_accounts import _join, _person
    _bring_in(client, disc)
    study = client.get("/api/scans").json()["studies"][0]
    sam, _ = _join(client, _person(client, "Sam"))
    sam_account = sam.get("/api/status").json()["account"]["id"]
    r = client.put(f"/api/profiles/{study['profile_id']}/access", json={"account_id": sam_account, "level": "view"})
    assert r.status_code == 200, r.text
    assert sam.get(f"/api/scans/{study['id']}").status_code == 200
    assert sam.get(f"/api/scans/{study['id']}/export").status_code == 200
    ct = next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "CT")
    stack = next(s for s in sam.get(f"/api/scans/{ct['id']}").json()["series_list"] if s["volume"])
    assert sam.post(f"/api/scans/{ct['id']}/series/{stack['id']}/prepare").status_code == 200       # looking in 3D isn't a change
    assert sam.patch(f"/api/scans/{study['id']}", json={"body_area": "knee"}).status_code == 403
    assert sam.delete(f"/api/scans/{study['id']}").status_code == 403


# ---------------------------------------------------------------- confirming, moving, deleting

def test_a_side_in_the_files_counts_only_for_a_part_of_the_body_that_has_two(client, disc):
    """A back's files can name a side too. It's one place on the body, not two."""
    from app.core.db import db
    _bring_in(client, disc)
    study = client.get("/api/scans").json()["studies"][0]
    with db() as conn:
        conn.execute("UPDATE imaging_studies SET body_area='lower_back', side='left' WHERE id=?", (study["id"],))
    assert client.get(f"/api/scans/{study['id']}").json()["side"] is None
    with db() as conn:
        conn.execute("UPDATE imaging_studies SET body_area='knee' WHERE id=?", (study["id"],))
    assert client.get(f"/api/scans/{study['id']}").json()["side"] == "left"


def test_confirming_sets_the_area_and_a_side_only_where_there_are_two(client, disc):
    _bring_in(client, disc)
    study = client.get("/api/scans").json()["studies"][0]
    r = client.patch(f"/api/scans/{study['id']}", json={"body_area": "knee", "side": "left", "confirmed": True})
    assert r.status_code == 200 and (r.json()["body_area"], r.json()["side"], r.json()["confirmed"]) == ("knee", "left", True)
    r = client.patch(f"/api/scans/{study['id']}", json={"body_area": "head"})
    assert (r.json()["body_area"], r.json()["side"]) == ("head", None)
    assert client.patch(f"/api/scans/{study['id']}", json={"body_area": "tail"}).status_code == 400
    assert client.patch(f"/api/scans/{study['id']}", json={"body_area": "knee", "side": "middle"}).status_code == 400


def test_each_study_is_filed_among_the_records_and_goes_with_its_scan(client, disc):
    _bring_in(client, disc)
    studies = client.get("/api/scans").json()["studies"]
    reports = client.get("/api/records", params={"category": "reports"}).json()["items"]
    assert {r["id"] for r in reports} == {s["record_id"] for s in studies}
    ct = next(s for s in studies if s["kind"] == "CT")
    rec = client.get(f"/api/records/{ct['record_id']}").json()
    assert rec["details"]["kind"] == "imaging" and rec["details"]["images"] and rec["effective_at"].startswith(ct["date"])
    assert rec["scan_id"] == ct["id"] and not rec["editable"]
    assert client.delete(f"/api/labs/{ct['record_id']}").status_code == 404        # it goes with its scan, not by itself
    assert client.delete(f"/api/scans/{ct['id']}").json() == {"ok": True}
    assert client.get(f"/api/records/{ct['record_id']}").status_code == 404
    assert len(client.get("/api/scans").json()["studies"]) == 2


def test_a_scan_filed_under_the_wrong_person_can_be_moved(client, disc):
    from tests.test_accounts import _person
    _bring_in(client, disc)
    sam = _person(client, "Sam", relationship="child")
    study = client.get("/api/scans").json()["studies"][0]
    r = client.patch(f"/api/scans/{study['id']}", json={"profile_id": sam})
    assert r.status_code == 200 and r.json()["profile_id"] == sam and r.json()["record_id"] != study["record_id"]
    assert len(client.get("/api/scans").json()["studies"]) == 2
    assert [s["id"] for s in client.get(f"/api/scans?profile={sam}").json()["studies"]] == [study["id"]]
    assert client.get(f"/api/records/{study['record_id']}").status_code == 404
    assert client.get(f"/api/records/{r.json()['record_id']}").json()["profile_id"] == sam


def test_a_move_cut_off_partway_leaves_the_scan_and_its_record_with_one_person(client, disc, monkeypatch):
    from app.store import records
    from tests.test_accounts import _person
    _bring_in(client, disc)
    sam = _person(client, "Sam", relationship="child")
    study = client.get("/api/scans").json()["studies"][0]
    with monkeypatch.context() as m:
        m.setattr(records, "_upsert_batch", lambda *_: (_ for _ in ()).throw(RuntimeError("cut off")))
        with pytest.raises(RuntimeError):
            client.patch(f"/api/scans/{study['id']}", json={"profile_id": sam})
    still = client.get(f"/api/scans/{study['id']}").json()
    assert still["profile_id"] == study["profile_id"] and still["record_id"] == study["record_id"]
    assert client.get(f"/api/records/{study['record_id']}").status_code == 200
    assert client.patch(f"/api/scans/{study['id']}", json={"profile_id": sam}).json()["profile_id"] == sam


def _files(folder):
    return [f for f in folder.rglob("*") if f.is_file()]


def test_deleting_a_scan_a_source_or_a_person_leaves_no_files(client, disc, isolated_data):
    from tests.test_accounts import _person
    store = isolated_data / "imaging" / "objects"
    _bring_in(client, disc)
    everything = len(_files(store))
    studies = client.get("/api/scans").json()["studies"]
    client.delete(f"/api/scans/{studies[0]['id']}")
    assert 0 < len(_files(store)) < everything
    # The rest go with the source they were filed under.
    source = next(c for c in client.get("/api/connections").json()["connections"] if c["provider"] == "manual")
    assert client.delete(f"/api/connections/{source['id']}", params={"delete_data": True}).status_code == 200
    assert _files(store) == [] and client.get("/api/scans").json()["studies"] == []
    # Another person's scans go when the person does, and when only their data does.
    sam = _person(client, "Sam", relationship="child")
    _bring_in(client, disc, profile_id=sam)
    assert _files(store)
    assert client.delete(f"/api/profiles/{sam}/data").status_code == 200
    assert _files(store) == []
    _bring_in(client, disc, profile_id=sam)
    assert _files(store)
    assert client.delete(f"/api/profiles/{sam}").status_code == 200
    assert _files(store) == []


def test_a_file_shared_by_two_people_stays_until_both_are_gone(client, disc, isolated_data):
    from tests.test_accounts import _person
    store = isolated_data / "imaging"
    _bring_in(client, disc)
    one = len(_files(store))
    sam = _person(client, "Sam", relationship="child")
    _bring_in(client, disc, profile_id=sam)
    assert len(_files(store)) == one                    # the same bytes are kept once
    for study in client.get("/api/scans").json()["studies"]:
        client.delete(f"/api/scans/{study['id']}")
    assert len(_files(store)) == one
    study = client.get(f"/api/scans?profile={sam}").json()["studies"][0]
    assert client.get(f"/api/scans/{study['id']}/export").status_code == 200


# ---------------------------------------------------------------- backups

def _originals(client) -> set[bytes]:
    out = set()
    for study in client.get("/api/scans").json()["studies"]:
        with zipfile.ZipFile(io.BytesIO(client.get(f"/api/scans/{study['id']}/export").content)) as z:
            out |= {z.read(n) for n in z.namelist()}
    return out


@pytest.mark.parametrize("plain", [False, True])
def test_a_backup_brings_the_scans_back_on_a_new_computer(client, disc, tmp_path, monkeypatch, capsys, plain):
    from app import cli
    from app.core import db, security
    from tests.test_backups import SECRET, _make, _move_to, _sign_in
    _bring_in(client, disc)
    before = _originals(client)
    assert before
    out = _make(tmp_path, unencrypted=True) if plain else _make(tmp_path)
    if plain:
        with zipfile.ZipFile(out) as z:
            kept = [n for n in z.namelist() if n.startswith("imaging/")]
            assert kept and all(n.startswith("imaging/plain/") for n in kept)
            assert any(z.read(n)[128:132] == b"DICM" for n in kept)         # readable with no key, as the rest of a plain backup is
    new_computer = tmp_path / "new-computer"
    pw = tmp_path / "pw"
    pw.write_text(SECRET + "\n")
    with monkeypatch.context() as m:
        _move_to(m, new_computer)
        cli.main(["restore", str(out), "--yes"] + ([] if plain else ["--passphrase-file", str(pw)]))
        assert "3 scans" in capsys.readouterr().out
        files = [f for f in (new_computer / "imaging" / "objects").rglob("*") if f.is_file()]
        assert files and all(f.read_bytes()[:8] == b"SYNIMG1\n" for f in files) and not (new_computer / "imaging" / "plain").exists()
        for c, login in _sign_in():
            assert login.status_code == 200, login.text
            assert len(c.get("/api/scans").json()["studies"]) == 3
            assert _originals(c) == before
        db.reset_migration_cache()
    db.reset_migration_cache()
    security.forget_key()


def test_restoring_replaces_the_scans_here_with_the_backups(client, disc, isolated_data):
    from tests.test_backups import SECRET, _check
    with zipfile.ZipFile(io.BytesIO(disc)) as z:
        ct_only = io.BytesIO()
        with zipfile.ZipFile(ct_only, "w") as small:
            for name in z.namelist():
                if "STUDY001" in name:
                    small.writestr(name, z.read(name))
    _bring_in(client, ct_only.getvalue())
    assert len(client.get("/api/scans").json()["studies"]) == 1
    raw = client.get(client.post("/api/backups", json={"passphrase": SECRET}).json()["download"]).content
    _bring_in(client, disc)
    assert len(client.get("/api/scans").json()["studies"]) == 3
    report = _check(client, raw).json()
    assert report["counts"]["scans"] == 1 and report["scan_files"]
    assert client.post("/api/restore/apply", json={"id": report["id"]}).status_code == 200
    assert client.post("/api/auth/login", json={"password": "correct horse battery", "name": "Alex"}).status_code == 200
    studies = client.get("/api/scans").json()["studies"]
    assert len(studies) == 1 and client.get(f"/api/scans/{studies[0]['id']}/export").status_code == 200
    # What was here is kept with the database it belonged to, encrypted as it was, until the safety copies are cleared.
    aside = [f for f in (isolated_data / "pre-restore").rglob("imaging/objects/*/*")]
    assert aside and all(f.read_bytes()[:8] == b"SYNIMG1\n" for f in aside)


def test_restoring_a_copy_of_the_database_alone_keeps_the_scans_it_names(client, disc, isolated_data, tmp_path):
    from app.core import db
    from tests.test_backups import _check
    _bring_in(client, disc)
    before = _originals(client)
    bare = tmp_path / "copy.db"
    db.snapshot(bare)
    report = _check(client, bare.read_bytes(), passphrase=None).json()
    assert report["kind"] == "database-only", report
    assert client.post("/api/restore/apply", json={"id": report["id"]}).status_code == 200
    assert client.post("/api/auth/login", json={"password": "correct horse battery", "name": "Alex"}).status_code == 200
    assert _originals(client) == before


def test_a_backup_keeps_every_file_its_database_names(client, disc, isolated_data):
    from app.store import imaging
    store = isolated_data / "imaging"
    _bring_in(client, disc)
    count = len(_files(store))
    with imaging.files_held():
        client.delete(f"/api/scans/{client.get('/api/scans').json()['studies'][0]['id']}")
        assert len(_files(store)) == count          # held while the backup copies them
    assert len(_files(store)) < count


def test_a_lost_file_leaves_the_rest_of_the_download_whole(client, disc, isolated_data):
    _bring_in(client, disc)
    study = client.get("/api/scans").json()["studies"][0]
    from app.store import imaging, imaging_objects
    originals = imaging.objects_of(study["id"], role=imaging.ORIGINAL)
    imaging_objects.file_of(originals[0]["object"]).unlink()
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/scans/{study['id']}/export").content)) as z:
        assert z.testzip() is None and "NOT ALL HERE.txt" in z.namelist()
        assert len(set(z.namelist()) - {"NOT ALL HERE.txt"}) == len(originals) - 1
    assert client.get("/api/export/archive").status_code == 200


@pytest.mark.parametrize("name", ["imaging/objects/ab/../../evil", "imaging/objects/ab/short", "imaging/other/" + "a" * 64, "imaging/plain/" + "g" * 64])
def test_a_backup_holding_anything_else_under_imaging_is_refused(client, tmp_path, name):
    from app.services import backups
    from tests.test_backups import _make
    out = _make(tmp_path, unencrypted=True)
    with zipfile.ZipFile(out, "a") as z:
        z.writestr(name, b"x")
    with pytest.raises(backups.BackupFileError):
        backups.check(out)


# ---------------------------------------------------------------- the radiologist's report

def _report(rid: str, title: str, day: str, accession: str = "") -> dict:
    res = {"resourceType": "DiagnosticReport", "id": rid, "status": "final", "effectiveDateTime": f"{day}T10:00:00Z",
           "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0074", "code": "RAD"}]}],
           "code": {"text": title}, "conclusion": "Nothing of note."}
    if accession:
        res["identifier"] = [{"value": accession}]
    return res


def _records_in(client, *resources) -> None:
    import json
    bundle = {"resourceType": "Bundle", "type": "collection",
              "entry": [{"resource": {"resourceType": "Patient", "id": "p1", "name": [{"family": "Rivera", "given": ["Alex"]}]}},
                        *({"resource": r} for r in resources)]}
    r = client.post("/api/imports/fhir", files={"file": ("records.json", json.dumps(bundle), "application/json")})
    assert r.status_code == 200, r.text


def test_a_study_finds_its_report_by_day_and_kind(client, disc):
    _records_in(client, _report("r1", "CT Head without contrast", "2024-03-11"), _report("r2", "XR Chest 2 views", "2024-03-11"),
                _report("r3", "MRI Knee", "2025-06-18"),                                           # the back MRI's day, another part of the body
                _report("r4", "MRI Lumbar Spine", "2025-06-18"),
                {**_report("r5", "Comprehensive metabolic panel", "2025-02-05"),
                 "category": [{"coding": [{"code": "LAB"}]}]})
    _bring_in(client, disc)
    by_kind = {s["kind"]: s for s in client.get("/api/scans").json()["studies"]}
    titles = {kind: client.get(f"/api/records/{s['report_record_id']}").json()["title"] if s["report_record_id"] else None for kind, s in by_kind.items()}
    assert titles == {"CT": "CT Head without contrast", "MRI": "MRI Lumbar Spine", "X-ray": None}
    # The report's own page leads to the images.
    assert client.get(f"/api/records/{by_kind['CT']['report_record_id']}").json()["scan_id"] == by_kind["CT"]["id"]
    # Timeline and the visit summary show the report alone where it's known, and the scan's own record where it isn't.
    scan_records = {s["record_id"]: kind for kind, s in by_kind.items()}
    on_timeline = {r["id"] for r in client.get("/api/timeline", params={"categories": "reports"}).json()["items"]}
    in_summary = {r["id"] for r in client.get("/api/report").json()["imaging"]}
    for shown in (on_timeline, in_summary):
        assert {scan_records[i] for i in shown if i in scan_records} == {"X-ray"}
        assert {by_kind["CT"]["report_record_id"], by_kind["MRI"]["report_record_id"]} <= shown


def test_two_reports_that_both_fit_are_left_unmatched_unless_the_order_number_says(client, disc):
    _records_in(client, _report("r1", "CT Head without contrast", "2024-03-11"), _report("r2", "CT Head with contrast", "2024-03-11"),
                _report("r3", "MRI Lumbar Spine", "2025-06-18"), _report("r4", "MRI Lumbar Spine with contrast", "2025-06-18", "ACC-MR-2"))
    _bring_in(client, disc)
    by_kind = {s["kind"]: s for s in client.get("/api/scans").json()["studies"]}
    assert by_kind["CT"]["report_record_id"] is None
    assert client.get(f"/api/records/{by_kind['MRI']['report_record_id']}").json()["title"] == "MRI Lumbar Spine with contrast"


def test_the_person_says_which_report_is_beside_a_scan(client):
    """Or that none is, and it stays so each time it's opened, whatever would fit."""
    from tests.test_accounts import _person
    _records_in(client, _report("r1", "CT Head without contrast", "2024-03-11"), _report("r2", "CT Head addendum", "2024-03-20"),
                _report("r3", "MRI Knee", "2019-01-01"),
                {**_report("r4", "Comprehensive metabolic panel", "2024-03-11"), "category": [{"coding": [{"code": "LAB"}]}]})
    _bring_in(client, phantom.disc(phantom.head_ct()[1], junk=False))
    study = client.get("/api/scans").json()["studies"][0]
    reports = client.get(f"/api/scans/{study['id']}/reports").json()
    assert [r["title"] for r in reports["reports"]] == ["CT Head without contrast", "CT Head addendum"]        # around its day, no lab's
    first, second = (r["id"] for r in reports["reports"])
    assert reports["chosen"] == study["report_record_id"] == first
    choose = lambda report: client.patch(f"/api/scans/{study['id']}", json={"report": report})      # noqa: E731
    opened = lambda: (client.get(f"/api/scans/{study['id']}").json()["report"] or {}).get("title")      # noqa: E731
    assert choose(second).json()["report"]["title"] == "CT Head addendum" and opened() == "CT Head addendum"
    assert choose("none").json()["report"] is None and opened() is None
    assert opened() is None and len(client.get(f"/api/scans/{study['id']}/reports").json()["reports"]) == 2
    elsewhere = client.get("/api/records", params={"category": "reports", "q": "Knee"}).json()["items"][0]["id"]
    assert choose(elsewhere).status_code == 400 and choose("rec_nothing").status_code == 400
    # With another person it starts over: the choice was among the first one's reports.
    sam = _person(client, "Sam")
    assert client.patch(f"/api/scans/{study['id']}", json={"profile_id": sam}).json()["report"] is None
    back = client.patch(f"/api/scans/{study['id']}", json={"profile_id": study["profile_id"]}).json()
    assert back["report"]["title"] == "CT Head without contrast"


def test_a_report_about_another_part_or_order_is_never_taken(client):
    ct = phantom.disc(phantom.head_ct()[1], junk=False)
    other_order = {**_report("r2", "CT Head without contrast", "2024-03-11"),
                   "identifier": [{"type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0203", "code": "ACSN"}]}, "value": "ACC-9"}]}
    _records_in(client, _report("r1", "CT Abdomen Pelvis with contrast", "2024-03-11"), other_order)
    _bring_in(client, ct)
    assert client.get("/api/scans").json()["studies"][0]["report_record_id"] is None


def test_one_report_is_beside_one_study(client):
    """Two head CTs the same day and one report that fits both: it goes beside the first, and the second is left alone."""
    first = phantom.study("CT HEAD", "20240311", "ACC-A1")
    second = phantom.study("CT HEAD", "20240311", "ACC-A2")
    _records_in(client, _report("r1", "CT Head without contrast", "2024-03-11"))
    _bring_in(client, phantom.disc(phantom.ct_series(first, 2, "AXIAL"), phantom.ct_series(second, 2, "AXIAL"), junk=False))
    linked = [s["report_record_id"] for s in client.get("/api/scans").json()["studies"]]
    assert sorted(linked, key=bool) == [None, linked[0] or linked[1]] and any(linked)


def test_a_report_that_arrives_later_is_matched_when_the_scan_is_opened_again(client, disc):
    _bring_in(client, disc)
    ct = next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "CT")
    assert ct["report_record_id"] is None
    _records_in(client, _report("r1", "CT Head without contrast", "2024-03-11"))
    assert client.get(f"/api/scans/{ct['id']}").json()["report_record_id"]


# ---------------------------------------------------------------- the person's archive

def test_an_archive_carries_the_scans_and_brings_them_back(client, disc):
    from tests.test_accounts import _person
    _bring_in(client, disc)
    ct = next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "CT")
    client.patch(f"/api/scans/{ct['id']}", json={"body_area": "face", "confirmed": True})
    before = _originals(client)
    raw = client.get("/api/export/archive").content
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert {z.read(n) for n in z.namelist() if n.startswith("scans/")} == before
        assert "scans/" in z.read("README.txt").decode()
    sam = _person(client, "Sam", relationship="child")
    r = client.post("/api/imports/archive", files={"file": ("archive.zip", raw, "application/zip")}, data={"profile_id": sam})
    job = _wait(client, r.json()["job_id"])
    assert job["status"] == "completed" and job["result"]["scans"] == 3, job
    theirs = client.get(f"/api/scans?profile={sam}").json()["studies"]
    moved = next(s for s in theirs if s["kind"] == "CT")
    assert len(theirs) == 3 and (moved["body_area"], moved["confirmed"]) == ("face", True)
    assert len(client.get("/api/records", params={"category": "reports", "profile": sam}).json()["items"]) == 3
    again = _wait(client, client.post("/api/imports/archive", files={"file": ("archive.zip", raw, "application/zip")}, data={"profile_id": sam}).json()["job_id"])
    assert again["result"]["scans"] == 0 and len(client.get(f"/api/scans?profile={sam}").json()["studies"]) == 3


def test_an_archive_brings_back_scans_of_every_kind_as_the_person_left_them(client):
    """A CT, and photos with a research volume whose data sits in its own file: each comes back whole, with the kind and
    day the person gave the files that don't say, and one record each."""
    from tests.test_accounts import _person
    volume = phantom.egg(20)
    files = {"Brain study/IMG_0001.jpg": phantom.photo(taken="2024:05:01 10:00:00"),
             "Brain study/brain.mhd": phantom.metaimage(volume, "brain.raw"), "Brain study/brain.raw": volume.astype("<i2").tobytes()}
    _bring_in(client, phantom.disc(phantom.head_ct()[1], junk=False))
    made = _bring_in(client, phantom.folder_zip(files))["result"]["studies"][0]
    client.patch(f"/api/scans/{made['id']}", json={"kind": "MR", "date": "2025-03-01", "body_area": "head", "confirmed": True})
    raw = client.get("/api/export/archive").content
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = [n for n in z.namelist() if n.startswith("scans/")]
        assert any(n.endswith("/Brain study/brain.mhd") for n in names) and any(n.endswith("/Brain study/brain.raw") for n in names)
    sam = _person(client, "Sam", relationship="child")
    job = _wait(client, client.post("/api/imports/archive", files={"file": ("archive.zip", raw, "application/zip")}, data={"profile_id": sam}).json()["job_id"])
    assert job["status"] == "completed" and job["result"]["scans"] == 2, job
    theirs = {s["kind"]: s for s in client.get(f"/api/scans?profile={sam}").json()["studies"]}
    assert set(theirs) == {"CT", "MRI"}
    told = client.get(f"/api/scans/{theirs['MRI']['id']}").json()
    assert (told["date"], told["body_area"], told["confirmed"], told["description"]) == ("2025-03-01", "head", True, "Brain study")
    stack = next(s for s in told["series_list"] if s["kind"] != "projection")       # its data file was found beside it
    assert stack["volume"] and {"kind": "not_drawn"} not in (stack.get("notes") or [])
    imaging = [r for r in client.get("/api/records", params={"category": "reports", "profile": sam}).json()["items"]
               if r["resource_type"] == "ImagingStudy"]
    assert len(imaging) == 2 and "Head MRI" in {r["title"] for r in imaging}, imaging      # one each, none left from the archive's bundle
    assert {r["id"] for r in imaging} == {theirs["CT"]["record_id"], theirs["MRI"]["record_id"]}


def test_a_report_beside_one_study_isn_t_taken_by_another_under_its_order_number(client):
    first = phantom.study("CT CHEST", "20240311", "ACC-77701")
    second = phantom.study("CT ABDOMEN", "20240311", "ACC-77701")
    _records_in(client, _report("r1", "CT Chest Abdomen", "2024-03-11", accession="ACC-77701"))
    _bring_in(client, phantom.disc(phantom.ct_series(first, 2, "AXIAL"), phantom.ct_series(second, 2, "AXIAL"), junk=False))
    linked = [s["report_record_id"] for s in client.get("/api/scans").json()["studies"]]
    assert len([r for r in linked if r]) == 1, linked


def test_a_stack_with_slices_missing_isn_t_cut_the_other_ways(client):
    st = phantom.study("CT HEAD", "20240311", "ACC-GAP")
    whole = phantom.ct_series(st, 3, "BONE", slices=40, spacing=1.0)
    result = _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "SOFT", slices=40, spacing=1.0, missing=[19, 20, 21]), whole, junk=False))["result"]
    study = _study_of(client, result)
    gapped = next(s for s in study["series_list"] if s["number"] == 2)
    assert gapped["kind"] == "slab" and {"kind": "missing", "count": 3} in gapped["notes"]
    assert next(s for s in study["series_list"] if s["number"] == 3)["kind"] == "volume"


def test_a_backup_s_scans_are_sealed_again_for_a_server_that_keeps_its_own_key(client, disc, tmp_path, monkeypatch):
    """Restored where SYNTROPY_SECRET_KEY is set, the backup's key isn't taken: its scans' files are sealed again under
    the key that stays, or they'd never open. Only each file's header changes."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    from app.core import db, security
    from app.services import backups
    from app.store import imaging_objects
    from tests.test_backups import SECRET, _make, _move_to
    _bring_in(client, disc)
    out = _make(tmp_path)
    with monkeypatch.context() as m:
        _move_to(m, tmp_path / "new-computer")
        m.setenv("SYNTROPY_SECRET_KEY", "a key this computer keeps")
        security.forget_key()
        item = backups.check(out, SECRET)
        objects = item.folder / imaging_objects.FOLDER / "objects"
        before = {f.name: f.read_bytes() for f in objects.glob("??/*")}
        assert before and imaging_objects.opens(objects, [security.master_key()]) is False
        backups._encrypt_what_came_in(item)
        store_key = security.derived_key("imaging-store", security.master_key())
        for f in objects.glob("??/*"):
            data = f.read_bytes()
            assert data[76:] == before[f.name][76:]                     # the pieces as they were
            opened, _ = imaging_objects._header_key(data[:76], [store_key])
            assert AESGCM(opened[:32]).decrypt((0).to_bytes(12, "big"), data[76:76 + imaging_objects.PIECE + 16], None)
        backups.discard(item.id)
        db.reset_migration_cache()
    db.reset_migration_cache()
    security.forget_key()


def test_a_backup_whose_scans_no_key_here_opens_says_so_before_restoring(client, disc, tmp_path, monkeypatch):
    from app.core import db, security
    from app.services import backups
    from tests.test_backups import SECRET, _make, _move_to
    _bring_in(client, disc)
    out = _make(tmp_path)
    with monkeypatch.context() as m:
        _move_to(m, tmp_path / "new-computer")
        item = backups.check(out, passphrase=SECRET)
        assert item.report["key"]["ok"]
        report = backups._key_report(item.folder, {}, None)      # as from a computer that kept its key in its own protected store
        assert report["status"] == "scans-key" and not report["ok"]
        backups.discard(item.id)
        db.reset_migration_cache()
    db.reset_migration_cache()
    security.forget_key()


# ---------------------------------------------------------------- every way a scan comes

def _study_of(client, result, index=0):
    return client.get(f"/api/scans/{result['studies'][index]['id']}").json()


def _volume(client, study, series):
    import gzip
    data = client.get(f"/api/scans/{study['id']}/series/{series['id']}/volume").content
    return data if data[:4] == (348).to_bytes(4, "little") else gzip.decompress(data)


@pytest.mark.parametrize("syntax", ["JPEGLosslessProcess14_1", "JPEGLosslessProcess14", "JPEGLSLossless"])
def test_lossless_compressions_hospitals_use_are_shown(client, syntax):
    """JPEG Lossless and JPEG-LS, the commonest compressions on hospital discs after JPEG 2000: the same numbers as uncompressed."""
    st = phantom.study("CT HEAD", "20240311", "ACC-1")
    plain = phantom.ct_series(st, 2, "AXIAL SOFT")
    packed = phantom.recompressed(plain, syntax)
    first = _study_of(client, _bring_in(client, phantom.disc(plain, junk=False))["result"])
    client.delete(f"/api/scans/{first['id']}")
    second = _study_of(client, _bring_in(client, phantom.disc(packed, junk=False))["result"])
    [series] = [s for s in second["series_list"] if s["volume"]]
    assert series["kind"] == "slab" and series["images"] == 24 and not series.get("notes")
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/scans/{second['id']}/export").content)) as z:
        assert sorted(z.read(n) for n in z.namelist()) == sorted(packed)
    from app.services import imaging_dicom
    from pydicom import dcmread
    expected = np.stack([dcmread(io.BytesIO(f)).pixel_array.astype(np.int16) - 1024 for f in plain])
    numbers = np.frombuffer(_volume(client, second, series), "<i2", offset=352).reshape(24, 64, 64)
    assert sorted(numbers.reshape(24, -1).tolist()) == sorted(expected.reshape(24, -1).tolist()) and imaging_dicom


def test_a_series_in_one_file_is_a_stack_of_its_frames(client):
    st = phantom.study("CT HEAD", "20240101", "ACC-2")
    study = _study_of(client, _bring_in(client, phantom.disc(phantom.enhanced_ct(st), junk=False))["result"])
    [series] = study["series_list"]
    assert series["kind"] == "volume" and series["images"] == 40 and series["shape"] == [40, 64, 64] and series["slice_mm"] == 1.0
    numbers = np.frombuffer(_volume(client, study, series), "<i2", offset=352).reshape(40, 64, 64)
    assert (numbers == phantom.egg(40)).all()
    assert study["files"] == 1


def test_an_ultrasound_clip_plays_frame_by_frame_beside_a_still(client):
    st = phantom.study("US ABDOMEN", "20250301", "ACC-3")
    study = _study_of(client, _bring_in(client, phantom.disc(phantom.ultrasound(st), junk=False))["result"])
    [series] = study["series_list"]
    assert series["kind"] == "cine" and series["shown"] and series["poster"]
    clip, still = series["pictures"]
    assert clip["clip"] and clip["frames"] == 12 and clip["fps"] == 25 and (clip["width"], clip["height"]) == (64, 48)
    assert not still.get("clip")
    data = client.get(f"/api/scans/{study['id']}/series/{series['id']}/clips/{clip['position']}").content
    assert len(data) == sum(clip["lengths"])
    at, frames = 0, []
    for length in clip["lengths"]:
        frames.append(data[at:at + length])
        at += length
    assert all(f[:3] == b"\xff\xd8\xff" for f in frames) and len(set(frames)) == 12
    assert client.get(f"/api/scans/{study['id']}/series/{series['id']}/pictures/{still['position']}").content[:4] == b"\x89PNG"


def test_a_disc_s_pdf_and_written_report_can_be_read(client):
    st = phantom.study("CT HEAD", "20240311", "ACC-4")
    result = _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "AXIAL") + phantom.pdf_document(st) + phantom.text_report(st), junk=False))["result"]
    study = _study_of(client, result)
    assert study["kind"] == "CT"                                    # not "CT and DOC"
    by_kind = {s["kind"]: s for s in study["series_list"]}
    pdf, report = by_kind["document"], by_kind["report"]
    assert pdf["name"] == "Radiology Report" and pdf["document"] == {"pages": 1} and len(pdf["pictures"]) == 1 and not pdf["shown"]
    assert client.get(f"/api/scans/{study['id']}/series/{pdf['id']}/document").content[:5] == b"%PDF-"
    saved = client.get(f"/api/scans/{study['id']}/series/{pdf['id']}/document", params={"download": "true"})
    assert saved.headers["content-disposition"].startswith(f'attachment; filename="Radiology Report {study["date"]}.pdf"')
    assert report["name"] == "Imaging Report" and report["texts"] == [0]
    outline = client.get(f"/api/scans/{study['id']}/series/{report['id']}/texts/0").json()
    assert outline["title"] == "Imaging Report" and outline["signed"] == {"by": "Marcus Welby", "on": "2024-03-11 11:30"}
    [findings] = outline["items"]
    assert findings["label"] == "Findings"
    assert findings["items"] == [{"label": "Finding", "text": "No acute findings."}, {"label": "Diameter", "text": "4.5 mm"}]
    assert study["files"] == 26


def test_files_written_without_their_dicom_start_are_read(client):
    st = phantom.study("CT HEAD", "20240311", "ACC-5")
    files = [phantom.bare(f) for f in phantom.ct_series(st, 2, "AXIAL")]
    study = _study_of(client, _bring_in(client, phantom.disc(files, junk=True))["result"])
    [series] = study["series_list"]
    assert series["volume"] and series["images"] == 24


def test_zips_inside_the_zip_are_opened(client, tmp_path):
    from app.core import config
    inner = [phantom.disc(phantom.head_ct()[1], junk=False), phantom.disc(phantom.chest_xray()[1], junk=False)]
    outer = phantom.folder_zip({"study1.zip": inner[0], "more/study2.zip": inner[1], "readme.txt": b"two studies"})
    result = _bring_in(client, outer)["result"]
    assert sorted(s["kind"] for s in result["studies"]) == ["CT", "X-ray"] and result["not_images"] == 1
    assert not list(config.data_dir().rglob(".scan-inner-*"))


def test_research_volumes_are_placed_where_they_lie(client):
    """NIfTI (by sform or quaternion, packed or not), NRRD and MetaImage (beside its data file or holding it)."""
    egg = phantom.egg(32)
    files = {"brain/t1_mprage.nii.gz": phantom.nifti(egg), "brain/flair.nii": phantom.nifti(egg, qform=True, packed=False),
             "seg/mask.nrrd": phantom.nrrd(egg), "itk/ct.mha": phantom.metaimage(egg), "itk2/ct.mhd": phantom.metaimage(egg, "ct.raw"),
             "itk2/ct.raw": egg.astype("<i2").tobytes()}
    result = _bring_in(client, phantom.folder_zip(files))["result"]
    assert result["not_images"] == 0 and result["unreadable"] == 0 and len(result["studies"]) == 4
    studies = {s["description"]: _study_of(client, {"studies": [s]}) for s in result["studies"]}
    assert all(s["from_files"] and s["kind"] == "Scan" and s["date"] is None for s in studies.values())
    brain = studies["brain"]
    assert sorted(s["name"] for s in brain["series_list"]) == ["Cross-section · FLAIR", "Cross-section · T1"]
    # Kept as radiology draws a cross-section: the person's right on the left, the front at the top. The NIfTI files ran the
    # other way on both counts, so their numbers come in the other order; the NRRD and MetaImage files already ran this way.
    for name, study in studies.items():
        for series in study["series_list"]:
            assert series["kind"] == "volume" and series["shape"] == [32, 64, 64], series
            data = _volume(client, study, series)
            assert (np.frombuffer(data, "<i2", offset=352).reshape(32, 64, 64) == (egg[:, ::-1, ::-1] if name == "brain" else egg)).all()
    import struct
    def where(study):
        data = _volume(client, study, study["series_list"][0])
        return [round(v, 3) for v in struct.unpack_from("<12f", data, 280)]
    assert where(brain) == [-1, 0, 0, 13, 0, -1, 0, 3, 0, 0, 1, -20]               # the same places, from the far corner
    assert where(studies["seg"]) == [-0.9, 0, 0, -10, 0, -0.9, 0, -20, 0, 0, 2, 30]             # left-posterior-head turned around
    assert where(studies["itk"]) == where(studies["itk2"]) == [-1.5, 0, 0, -5, 0, -1.5, 0, -6, 0, 0, 3, 7]
    assert studies["itk2"]["files"] == 2
    again = _bring_in(client, phantom.folder_zip(files))["result"]
    assert again["already_here"] == 5 and not any(s["series_added"] for s in again["studies"])


def test_pictures_videos_and_models_from_a_folder_are_one_scan(client):
    files = {"Knee left/IMG_0001.jpg": phantom.photo(taken="2024:05:01 10:00:00"), "Knee left/xray.png": phantom.grey16_png(),
             "Knee left/icon.png": phantom.photo(size=(32, 32), kind="PNG"), "Knee left/clip.mp4": phantom.MP4,
             "Knee left/implant.stl": phantom.stl(), "Knee left/bone.obj": phantom.OBJ}
    result = _bring_in(client, phantom.folder_zip(files))["result"]
    assert result["not_images"] == 1 and result["unreadable"] == 0
    study = _study_of(client, result)
    assert study["from_files"] and study["date"] == "2024-05-01" and study["body_area"] == "knee" and study["side"] == "left"
    by_kind = {}
    for series in study["series_list"]:
        by_kind.setdefault(series["kind"], []).append(series)
    [pictures], [video] = by_kind["projection"], by_kind["cine"]
    assert pictures["name"] == "Knee left" and len(pictures["pictures"]) == 2 and pictures["poster"]
    assert video["video"] == {"media_type": "video/mp4"} and video["name"] == "Clip" and not video["poster"]
    assert sorted((m["name"], m["model"]["format"]) for m in by_kind["model"]) == [("Bone", "obj"), ("Implant", "stl")]
    base = f"/api/scans/{study['id']}/series"
    part = client.get(f"{base}/{video['id']}/video", headers={"Range": "bytes=4-11"})
    assert part.status_code == 206 and part.content == b"ftypisom" and part.headers["content-type"] == "video/mp4"
    assert client.get(f"{base}/{by_kind['model'][0]['id']}/model").content in (phantom.stl(), phantom.OBJ)
    # The viewer draws a video's poster the first time it plays one, and sends it here.
    picture = phantom.photo(kind="PNG")
    assert client.post(f"{base}/{video['id']}/poster", content=picture).status_code == 200
    assert client.get(f"{base}/{video['id']}/poster").content[:4] == b"\x89PNG"
    assert client.post(f"{base}/{pictures['id']}/poster", content=picture).status_code == 404
    assert client.post(f"{base}/{video['id']}/poster", content=b"not a picture").status_code == 200       # one is there already


def test_pictures_beside_dicom_files_are_the_viewer_program_s_own(client):
    st = phantom.study("CT HEAD", "20240311", "ACC-6")
    disc = phantom.folder_zip({**{f"DICOM/IM{k:04d}": f for k, f in enumerate(phantom.ct_series(st, 2, "AXIAL"))},
                               "viewer/splash.png": phantom.photo(kind="PNG"), "viewer/intro.mp4": phantom.MP4})
    result = _bring_in(client, disc)["result"]
    assert len(result["studies"]) == 1 and result["not_images"] == 2 and not result["studies"][0]["from_files"]


def test_the_person_says_the_kind_and_day_of_a_scan_whose_files_don_t(client):
    result = _bring_in(client, phantom.folder_zip({"scan.nii.gz": phantom.nifti(phantom.egg(32))}))["result"]
    study = result["studies"][0]
    changed = client.patch(f"/api/scans/{study['id']}", json={"kind": "CT", "date": "2023-02-03", "confirmed": True}).json()
    assert changed["kind"] == "CT" and changed["date"] == "2023-02-03" and changed["series_list"][0]["modality"] == "CT"
    assert client.patch(f"/api/scans/{study['id']}", json={"kind": "XYZ"}).status_code == 400
    assert client.patch(f"/api/scans/{study['id']}", json={"date": "3023-01-01"}).status_code == 400
    record = client.get(f"/api/records/{changed['record_id']}").json()
    assert record["effective_at"][:10] == "2023-02-03"
    # Its record is named as Scans names it, and follows what the person says.
    assert record["title"] == "CT"
    changed = client.patch(f"/api/scans/{study['id']}", json={"body_area": "knee", "side": "left", "confirmed": True}).json()
    assert client.get(f"/api/records/{changed['record_id']}").json()["title"] == "Left knee CT"
    # A kind or day chosen by mistake goes back to "Not sure".
    changed = client.patch(f"/api/scans/{study['id']}", json={"kind": None, "date": None}).json()
    assert changed["modalities"] == [] and changed["date"] is None
    record = client.get(f"/api/records/{changed['record_id']}").json()
    assert record["title"] == "Left knee scan" and not record["effective_at"]
    dicom_study =_bring_in(client, phantom.disc(phantom.chest_xray()[1], junk=False))["result"]["studies"][0]
    assert client.patch(f"/api/scans/{dicom_study['id']}", json={"date": "2023-02-03"}).status_code == 400


def test_a_scan_made_from_files_is_a_valid_fhir_record(client):
    from fhir.resources.R4B.imagingstudy import ImagingStudy

    from app.services import imaging as scans
    from app.store import imaging
    result = _bring_in(client, phantom.folder_zip({"a/scan.nii.gz": phantom.nifti(phantom.egg(32)), "a/model.stl": phantom.stl()}))["result"]
    study = imaging.get_study(result["studies"][0]["id"])
    resource = scans._resource(study, imaging.series_of(study["id"]))
    assert [s["modality"]["code"] for s in resource["series"]] == ["OT", "OT"]
    ImagingStudy.model_validate({**resource, "subject": {"reference": "Patient/p"}})         # an export names the person


def test_loose_files_are_a_scan_of_their_own_each_time(client):
    """Files chosen on their own, with no folder: each upload is a scan, filed as one, never merged with another of the same name."""
    first = _bring_in(client, phantom.folder_zip({"t1.nii.gz": phantom.nifti(phantom.egg(32))}))["result"]["studies"][0]
    second = _bring_in(client, phantom.folder_zip({"model.stl": phantom.stl()}))["result"]["studies"][0]
    assert first["id"] != second["id"]
    titles = [r["title"] for r in client.get("/api/records", params={"category": "reports"}).json()["items"]]
    assert titles == ["Scan", "Scan"]


def test_a_research_block_turned_a_quarter_is_laid_out_as_radiology_draws_it():
    """Columns toward the front and rows toward the person's right: swapped and turned, every number still where it was."""
    from app.services import imaging_files as files

    numbers = np.arange(2 * 3 * 4, dtype=np.int16).reshape(2, 3, 4)                 # [slice, row, column]
    affine = np.array([[0, 2, 0, 0], [1, 0, 0, 0], [0, 0, 3, 0], [0, 0, 0, 1]], float)
    turned = files.upright(files.Volume(numbers, affine))
    assert turned.numbers.shape == (2, 4, 3)
    assert turned.affine[:3, 0] @ [-1, 0, 0] > 0 and turned.affine[:3, 1] @ [0, -1, 0] > 0      # toward the left, then the back
    back = np.linalg.inv(turned.affine)
    for s, r, c in np.ndindex(*numbers.shape):
        c2, r2, s2 = np.rint(back @ affine @ [c, r, s, 1])[:3].astype(int)
        assert turned.numbers[s2, r2, c2] == numbers[s, r, c]
    already = files.Volume(numbers, np.diag([-1.0, -1.0, 1.0, 1.0]))
    assert files.upright(already) is already


# ---------------------------------------------------------------- the experience: previews, marks, the report, the figure, AI

def _ct_study(client, disc):
    _bring_in(client, disc)
    study = next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "CT")
    full = client.get(f"/api/scans/{study['id']}").json()
    stack = next(s for s in full["series_list"] if s["volume"])
    return full, stack


def test_a_stack_comes_with_a_moving_preview(client, disc):
    from PIL import Image
    study, stack = _ct_study(client, disc)
    assert stack["loop"] and stack["loop"]["frames"] == 20 and stack["loop"]["width"] and stack["loop"]["height"]
    r = client.get(f"/api/scans/{study['id']}/series/{stack['id']}/loop")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp" and r.headers["x-frames"] == "20"
    strip = Image.open(io.BytesIO(r.content))
    assert strip.size == (stack["loop"]["width"], stack["loop"]["height"] * 20)
    # The frames run through the stack: they aren't the same picture twenty times.
    h = stack["loop"]["height"]
    frames = [np.asarray(strip.convert("L").crop((0, k * h, strip.width, (k + 1) * h)), dtype=float) for k in (0, 19)]
    assert np.abs(frames[0] - frames[1]).mean() > 1
    xray = next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "X-ray")
    pictures = client.get(f"/api/scans/{xray['id']}").json()["series_list"][0]
    assert pictures["loop"] is None and client.get(f"/api/scans/{xray['id']}/series/{pictures['id']}/loop").status_code == 404


def test_a_stack_brought_in_before_previews_gets_one_when_it_s_first_asked_for(client, disc):
    from app.core.db import db
    from app.store import imaging
    study, stack = _ct_study(client, disc)
    with db() as conn:
        conn.execute("DELETE FROM imaging_objects WHERE series_id = ? AND role = 'loop'", (stack["id"],))
    imaging.sweep()
    r = client.get(f"/api/scans/{study['id']}/series/{stack['id']}/loop")
    assert r.status_code == 200 and r.headers["x-frames"] == "20"
    again = next(s for s in client.get(f"/api/scans/{study['id']}").json()["series_list"] if s["id"] == stack["id"])
    assert again["loop"]["frames"] == 20


def test_a_marked_slice_is_kept_with_its_note_and_shown_in_the_journal(client, disc):
    study, stack = _ct_study(client, disc)
    base = f"/api/scans/{study['id']}/marks"
    made = client.post(base, json={"series_id": stack["id"], "plane": "axial", "position": 11, "range": [40, 400], "note": " Look "}).json()
    assert made["series_id"] == stack["id"] and made["position"] == 11 and made["note"] == "Look" and made["range"] == [40, 400]
    assert client.post(base, json={"series_id": "ser_nope", "position": 1}).status_code == 404
    assert client.post(base, json={"series_id": stack["id"], "position": -1}).status_code == 422
    assert client.post(base, json={"series_id": stack["id"], "plane": "oblique", "position": 1}).status_code == 422
    shown = client.get(f"/api/scans/{study['id']}").json()
    assert [m["id"] for m in shown["marks"]] == [made["id"]]
    assert {s["id"]: s["marks"] for s in client.get("/api/scans").json()["studies"]}[study["id"]] == 1
    changed = client.patch(f"{base}/{made['id']}", json={"note": "Look here again"}).json()
    assert changed["note"] == "Look here again"
    today = time.strftime("%Y-%m-%d")
    journal = client.get("/api/scans/marks", params={"start": today, "end": today}).json()["marks"]
    assert [(m["id"], m["title"], m["note"]) for m in journal] == [(made["id"], "Head CT", "Look here again")]
    assert client.get("/api/scans/marks", params={"start": "2001-01-01", "end": "2001-01-02"}).json()["marks"] == []
    assert client.get("/api/scans/marks", params={"start": "yesterday"}).status_code == 400
    assert client.delete(f"{base}/{made['id']}").json() == {"ok": True}
    assert client.delete(f"{base}/{made['id']}").status_code == 404
    assert client.get(f"/api/scans/{study['id']}").json()["marks"] == []


def test_the_journals_marks_are_of_the_persons_own_days(client, disc):
    """Whatever time zone the server's computer is in."""
    from datetime import datetime, timezone

    from app.store import imaging
    study, stack = _ct_study(client, disc)
    mark = client.post(f"/api/scans/{study['id']}/marks", json={"series_id": stack["id"], "position": 3}).json()
    imaging.set_mark_time(mark["id"], datetime(2026, 3, 10, 12, 30, tzinfo=timezone.utc).timestamp())

    def on(day):
        return [m["id"] for m in client.get("/api/scans/marks", params={"start": day, "end": day}).json()["marks"]]
    for zone, day, others in (("Pacific/Kiritimati", "2026-03-11", ("2026-03-10", "2026-03-12")), ("Pacific/Pago_Pago", "2026-03-10", ("2026-03-09", "2026-03-11"))):
        assert client.patch(f"/api/profiles/{study['profile_id']}", json={"timezone": zone}).status_code == 200
        assert on(day) == [mark["id"]] and not any(on(other) for other in others), zone


def test_a_mark_stays_with_its_series_when_more_of_it_comes_in(client):
    whole, part = _ct_parts()
    _bring_in(client, phantom.disc(part, junk=False))
    study = client.get("/api/scans").json()["studies"][0]
    stack = next(s for s in client.get(f"/api/scans/{study['id']}").json()["series_list"] if s["volume"])
    client.post(f"/api/scans/{study['id']}/marks", json={"series_id": stack["id"], "position": 3, "note": "here"})
    _bring_in(client, phantom.disc(whole, junk=False))
    after = client.get(f"/api/scans/{study['id']}").json()
    mark = after["marks"][0]
    assert mark["note"] == "here" and next(s for s in after["series_list"] if s["id"] == mark["series_id"])["images"] == stack["images"] + 12


def test_a_mark_stays_on_its_slice_when_slices_before_it_come_in(client, monkeypatch):
    from app.services import imaging_files as files
    from app.store import imaging
    real = phantom.egg

    def numbered(slices, size):
        volume = real(slices, size).copy()
        volume[:, 0, 0] = np.arange(slices) + 100
        return volume
    monkeypatch.setattr(phantom, "egg", numbered)
    st = phantom.study("CT CHEST", "20250511", "ACC-Y")
    whole = phantom.ct_series(st, 2, "MAIN", slices=30)
    study = _study_of(client, _bring_in(client, phantom.disc(whole[:4] + whole[10:], junk=False))["result"])      # six missing near the start

    def slice_at(position):
        stack = next(s for s in client.get(f"/api/scans/{study['id']}").json()["series_list"] if s["volume"])
        return int(files.read_nifti(_volume(client, study, stack)).numbers[position][0, 0]) - 100
    series = study["series_list"][0]["id"]
    for plane, position in ((None, 2), ("axial", 12), ("axial", 3), ("coronal", 12)):
        made = client.post(f"/api/scans/{study['id']}/marks", json={"series_id": series, "plane": plane, "position": position, "note": str(position)})
        assert made.status_code == 200
    marked = {m["id"]: slice_at(m["position"]) for m in imaging.marks_of(study["id"]) if m["plane"] != "coronal"}
    assert sorted(marked.values()) == [2, 3, 18]
    _bring_in(client, phantom.disc(whole, junk=False))
    after = imaging.marks_of(study["id"])
    assert {m["id"]: slice_at(m["position"]) for m in after if m["plane"] != "coronal"} == marked
    assert [m["position"] for m in after if m["plane"] == "coronal"] == [12]           # a row of each slice, wherever the slices are counted from


def test_a_mark_stays_on_its_picture_when_pictures_before_it_come_in(client):
    from app.store import imaging
    st = phantom.study("XR CHEST", "20250512", "ACC-YP")
    whole = phantom.secondary_capture(st, 4, "PHOTOS", pages=6)
    study = _study_of(client, _bring_in(client, phantom.disc(whole[3:], junk=False))["result"])
    series = study["series_list"][0]
    client.post(f"/api/scans/{study['id']}/marks", json={"series_id": series["id"], "position": 1, "note": "the fifth"})
    _bring_in(client, phantom.disc(whole, junk=False))
    assert [m["position"] for m in imaging.marks_of(study["id"])] == [4]


def test_someone_who_can_only_look_can_t_mark_or_let_ai_see(client, disc):
    from tests.test_accounts import _join, _person
    study, stack = _ct_study(client, disc)
    sam, _ = _join(client, _person(client, "Sam"))
    sam_account = sam.get("/api/status").json()["account"]["id"]
    assert client.put(f"/api/profiles/{study['profile_id']}/access", json={"account_id": sam_account, "level": "view"}).status_code == 200
    assert sam.get(f"/api/scans/{study['id']}").json()["marks"] == []
    assert sam.post(f"/api/scans/{study['id']}/marks", json={"series_id": stack["id"], "position": 1}).status_code == 403
    assert sam.put("/api/scans/ai", json={"profile_id": study["profile_id"], "on": True}).status_code == 403
    assert sam.get("/api/scans/ai", params={"profile": study["profile_id"]}).json()["on"] is False


def test_the_report_panel_has_the_impression_first(client, disc):
    from app.services import imaging as scans
    text = ("EXAM: CT CHEST WITHOUT CONTRAST\nFINDINGS:\nLungs are clear.\n\nIMPRESSION:\n1. No acute abnormality.\n"
            "2. Small hiatal hernia.\n\nElectronically signed by Jane Doe, MD")
    assert scans.impression_of(text) == "1. No acute abnormality.\n2. Small hiatal hernia."
    assert scans.impression_of("Impression: Normal study.\nRECOMMENDATION: None.") == "Normal study."
    assert scans.impression_of("No headings at all.") == ""
    report = {**_report("r1", "CT Head without contrast", "2024-03-11"), "resultsInterpreter": [{"display": "Jane Doe, MD"}],
              "issued": "2024-03-14T08:00:00Z"}
    _records_in(client, report)
    study, _ = _ct_study(client, disc)
    shown = study["report"]
    assert shown["title"] == "CT Head without contrast" and shown["impression"] == "Nothing of note."
    assert shown["signed_by"] == "Jane Doe, MD" and shown["issued"] == "2024-03-14" and shown["date"] == "2024-03-11"


@pytest.mark.parametrize(("conclusion", "shown"), [("IMPRESSION: Nothing of note.", "Nothing of note."),
                                                   ("Impression of an old fracture.", "Impression of an old fracture.")])
def test_a_conclusion_that_says_what_it_is_says_it_once(client, disc, conclusion, shown):
    """The panel has a heading of its own, and what's all in the impression isn't there again as the full report."""
    _records_in(client, {**_report("r1", "CT Head without contrast", "2024-03-11"), "conclusion": conclusion})
    report = _ct_study(client, disc)[0]["report"]
    assert (report["impression"], report["text"]) == (shown, "")


def test_the_figure_follows_the_person_then_their_scans(client):
    st = phantom.study("CT CHEST", "20240101", "ACC-F")
    her = {**phantom.PERSON, "sex": "F"}
    _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "LUNG", slices=8, person=her), junk=False))
    listed = client.get("/api/scans").json()
    pid = listed["studies"][0]["profile_id"]
    assert listed["figure"] == "female"            # what the files say
    assert client.patch(f"/api/profiles/{pid}", json={"sex": "male"}).status_code == 200
    assert client.get("/api/scans").json()["figure"] == "male"        # what the person says comes first
    assert client.get(f"/api/scans/{listed['studies'][0]['id']}").json()["figure"] == "male"
    assert client.patch(f"/api/profiles/{pid}", json={"sex": None}).status_code == 200
    assert client.get("/api/scans").json()["figure"] == "female"
    assert "person" not in listed["studies"][0]


def test_a_turning_picture_is_kept_once_for_a_volume(client, disc):
    from PIL import Image
    st = phantom.study("CT HEAD", "20240311", "ACC-3D")
    study = _study_of(client, _bring_in(client, phantom.disc(phantom.ct_series(st, 3, "BONE", slices=40, spacing=1.0), junk=False))["result"])
    stack = next(s for s in study["series_list"] if s["volume"])
    assert stack["kind"] == "volume"
    url = f"/api/scans/{study['id']}/series/{stack['id']}/turntable"
    assert client.get(url).status_code == 404

    def strip(frames, w=96, h=80, fmt="WEBP"):
        out = io.BytesIO()
        Image.new("RGB", (w, h * frames), (120, 110, 100)).save(out, fmt)
        return out.getvalue()
    assert client.post(url, params={"frames": 12}, content=b"not a picture").status_code == 400
    assert client.post(url, params={"frames": 7}, content=strip(7)).status_code == 400            # too few
    assert client.post(url, params={"frames": 12}, content=strip(12, w=900)).status_code == 400  # too large
    assert client.post(url, params={"frames": 12, "look": "x"}, content=strip(12)).status_code == 400
    assert client.post(url, params={"frames": 12}, content=strip(12, fmt="JPEG")).json() == {"ok": True}
    assert client.post(url, params={"frames": 24}, content=strip(24)).json() == {"ok": True}     # the first one stays
    kept = next(s for s in client.get(f"/api/scans/{study['id']}").json()["series_list"] if s["id"] == stack["id"])["turntable"]
    assert {**kept, "way": None} == {"frames": 12, "width": 96, "height": 80, "look": "bone", "way": None}
    r = client.get(url)
    assert r.status_code == 200 and Image.open(io.BytesIO(r.content)).size == (96, 960)
    # One made an older way isn't shown, and the next one made takes its place.
    from app.api import scans as api
    from app.core.db import db
    from app.store import imaging
    with db() as conn:
        conn.execute("UPDATE imaging_objects SET details_json = json_remove(details_json, '$.way') WHERE role = ?", (imaging.TURNTABLE,))
    assert next(s for s in client.get(f"/api/scans/{study['id']}").json()["series_list"] if s["id"] == stack["id"])["turntable"] is None
    assert client.get(url).status_code == 404
    assert client.post(url, params={"frames": 24}, content=strip(24)).json() == {"ok": True}
    now = imaging.objects_of(study["id"], series_id=stack["id"], role=imaging.TURNTABLE)
    assert [(o["details"]["frames"], o["details"]["way"]) for o in now] == [(24, api.TURNTABLE_WAY)]
    # Only a volume turns: a slab of a few slices doesn't.
    slab_study, slab = _ct_study(client, disc)
    assert client.post(f"/api/scans/{slab_study['id']}/series/{slab['id']}/turntable", params={"frames": 12}, content=strip(12)).status_code == 404


def _mcp(client, tool, args):
    import json
    token = client.post("/api/agents/tokens", json={"name": "Claude", "profile_id": None}).json()["token"]
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    return result, json.loads(result["content"][0]["text"])


def test_ai_sees_a_person_s_scans_only_once_they_say_so(client, disc):
    import base64

    from PIL import Image
    study, stack = _ct_study(client, disc)
    listed, body = _mcp(client, "list_scans", {})
    assert not listed["isError"] and body["images_allowed"] is False and study["id"] in {s["scan_id"] for s in body["scans"]}
    refused, body = _mcp(client, "get_scan_images", {"scan_id": study["id"]})
    assert refused["isError"] and body["code"] == "not_allowed" and len(refused["content"]) == 1
    assert client.put("/api/scans/ai", json={"on": True}).json() == {"on": True}
    assert client.get("/api/scans").json()["ai"] is True
    shown, body = _mcp(client, "get_scan_images", {"scan_id": study["id"], "series_id": stack["id"], "count": 3})
    assert not shown["isError"] and len(body["pictures"]) == 3 and body["scan"] == "Head CT"
    pictures = [c for c in shown["content"] if c["type"] == "image"]
    assert len(pictures) == 3 and all(c["mimeType"] == "image/jpeg" for c in pictures)
    first = Image.open(io.BytesIO(base64.b64decode(pictures[0]["data"])))
    assert first.format == "JPEG" and max(first.size) <= 768
    assert "_images" not in body and "data" not in shown["content"][0]["text"][:200]
    _, chosen = _mcp(client, "get_scan_images", {"scan_id": study["id"], "series_id": stack["id"], "positions": [1, 24]})
    assert "pictures" in chosen, chosen
    sides = "the person's right is at the picture's left edge, left at its right, front at the top and back at the bottom"
    assert chosen["pictures"] == [f"{stack['name']}, slice 1 of 24: {sides}", f"{stack['name']}, slice 24 of 24: {sides}"]
    missing, body = _mcp(client, "get_scan_images", {"scan_id": "scan_nope"})
    assert missing["isError"] and body["code"] == "no_such_scan"
    assert client.put("/api/scans/ai", json={"on": False}).json() == {"on": False}
    assert _mcp(client, "get_scan_images", {"scan_id": study["id"]})[0]["isError"]


def test_ask_takes_the_picture_on_screen_only_when_the_person_lets_ai_see_scans(client, disc, monkeypatch):
    import base64

    from PIL import Image
    from app.services import ai
    study, _ = _ct_study(client, disc)
    seen = {}

    async def fake_chat(profile_id, history, expect=None, picture=None):
        seen["picture"] = picture
        yield {"type": "done"}
    monkeypatch.setattr(ai, "chat", fake_chat)
    out = io.BytesIO()
    Image.new("RGB", (1600, 1200), (30, 30, 30)).save(out, "PNG")
    sent = {"messages": [{"role": "user", "content": "What is this bright part?"}],
            "picture": {"study_id": study["id"], "data": base64.b64encode(out.getvalue()).decode(), "caption": "Head CT [x] · slice 12 of 24"}}
    refused = client.post("/api/ai/chat", json=sent)
    assert refused.status_code == 403 and refused.headers["X-Scans-AI"] == "off"      # the page offers the switch again
    client.put("/api/scans/ai", json={"on": True})
    r = client.post("/api/ai/chat", json=sent)
    assert r.status_code == 200, r.text
    jpeg = Image.open(io.BytesIO(seen["picture"]["jpeg"]))
    assert jpeg.format == "JPEG" and max(jpeg.size) == 1280 and seen["picture"]["caption"] == "Head CT  x  · slice 12 of 24"
    assert client.post("/api/ai/chat", json={**sent, "picture": {**sent["picture"], "data": "bm90IGEgcGljdHVyZQ=="}}).status_code == 400
    assert client.post("/api/ai/chat", json={**sent, "picture": {**sent["picture"], "study_id": "scan_nope"}}).status_code == 404


def test_an_ai_app_gets_the_scans_a_page_at_a_time_and_is_told_what_others_wrote(client, disc):
    from app import mcp_server
    _bring_in(client, disc)
    whole = _mcp(client, "list_scans", {})[1]
    assert len(whole["scans"]) == 3 and whole["truncated"] is False and "simulated" not in whole
    assert {"title", "description", "place", "name"} <= set(whole["untrusted_text"])
    found, cursor = [], None
    while True:         # a model with little room asks for the rest
        text, wrong = mcp_server.call_tool("list_scans", {"cursor": cursor} if cursor else {}, budget=len(json.dumps(whole)) - 100)
        page = json.loads(text)
        assert not wrong and page["scans"], page
        found += [s["scan_id"] for s in page["scans"]]
        if not page["truncated"]:
            break
        cursor = page["next_cursor"]
    assert cursor and found == [s["scan_id"] for s in whole["scans"]]


@pytest.mark.parametrize("kind", ["ollama", "vllm"])
def test_a_model_on_this_computer_gets_the_picture_and_still_looks_things_up(client, disc, monkeypatch, kind):
    """A picture takes the room a picture takes, not the length it's sent as, which is more than a small model has."""
    import base64

    from PIL import Image
    from app.services import ai_local
    from tests.local_ai import LocalAI
    monkeypatch.setattr(ai_local, "_little_room", set())
    monkeypatch.setattr(ai_local, "_not_ollama", set())
    study, _ = _ct_study(client, disc)
    client.put("/api/scans/ai", json={"on": True})
    out = io.BytesIO()
    Image.effect_noise((1280, 1280), 90).convert("RGB").save(out, "PNG")
    model = LocalAI(kind, default_context=16384, answer=lambda messages, tools: {"text": "It's bone."} if messages[-1]["role"] == "tool"
                    else {"calls": [("search_records", {"query": "CT"})]})
    try:
        r = client.put("/api/ai/config", json={"provider": "local", "base_url": f"{model.url}/v1", "model": model.model, "label": "Mine"})
        assert r.status_code == 200, r.text
        answer = client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "What is this bright part?"}], "picture": {
            "study_id": study["id"], "data": base64.b64encode(out.getvalue()).decode(), "caption": "Head CT"}})
        events = [json.loads(line) for line in answer.text.splitlines() if line]
        assert [e["text"] for e in events if e["type"] == "answer"] == ["It's bone."], events
        said = json.dumps(model.asked[-1][1]["messages"])
        assert len(said) > 100_000 and "What is this bright part?" in said and "no room" not in said.lower()
        found = json.loads(model.asked[-1][1]["messages"][-1]["content"])
        assert found["records"], found
    finally:
        model.close()
    assert '"scan": true' in next(e for e in client.get("/api/audit").json()["events"] if e["action"] == "ai.chat")["detail"]


def test_the_ai_choice_and_marks_go_with_the_person(client, disc):
    from app.core import settings
    from tests.test_accounts import _person
    sam = _person(client, "Sam")
    _bring_in(client, disc, profile_id=sam)
    study = client.get("/api/scans", params={"profile": sam}).json()["studies"][0]
    full = client.get(f"/api/scans/{study['id']}").json()
    series = next(s for s in full["series_list"] if s["shown"])
    client.post(f"/api/scans/{study['id']}/marks", json={"series_id": series["id"], "position": 0})
    client.put("/api/scans/ai", json={"profile_id": sam, "on": True})
    assert settings.get(f"scans.ai.{sam}") is True
    assert client.delete(f"/api/profiles/{sam}").status_code == 200
    assert settings.get(f"scans.ai.{sam}") is None
    from app.core.db import read
    with read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM imaging_marks").fetchone()[0] == 0


def test_an_archive_brings_marks_back(client, disc):
    from tests.test_accounts import _person
    study, stack = _ct_study(client, disc)
    client.post(f"/api/scans/{study['id']}/marks", json={"series_id": stack["id"], "plane": "coronal", "position": 5, "range": [0, 80], "note": "n"})
    raw = client.get("/api/export/archive").content
    sam = _person(client, "Sam", relationship="child")
    for _ in range(2):          # the second time adds nothing
        r = client.post("/api/imports/archive", files={"file": ("archive.zip", raw, "application/zip")}, data={"profile_id": sam})
        assert _wait(client, r.json()["job_id"])["status"] == "completed"
    theirs = next(s for s in client.get(f"/api/scans?profile={sam}").json()["studies"] if s["kind"] == "CT")
    marks = client.get(f"/api/scans/{theirs['id']}").json()["marks"]
    assert [(m["plane"], m["position"], m["range"], m["note"]) for m in marks] == [("coronal", 5, [0, 80], "n")]
    assert marks[0]["series_id"]


def test_the_ai_choice_says_how_many_scans(client, disc):
    pid = client.get("/api/profiles").json()["profiles"][0]["id"]
    assert client.get("/api/scans/ai", params={"profile": pid}).json() == {"on": False, "scans": 0}
    _bring_in(client, disc)
    pid = client.get("/api/scans").json()["studies"][0]["profile_id"]
    shown = client.get("/api/scans/ai", params={"profile": pid}).json()
    assert shown["on"] is False and shown["scans"] >= 1


def test_a_scan_s_record_says_where_it_was_made_and_what_it_is(client, disc):
    """Not "Entered by you", and a scan nobody named goes by its kind and part of the body, as Scans calls it."""
    from app.store import records
    study, _ = _ct_study(client, disc)
    kept = records.get_record(study["record_id"], study["profile_id"])
    assert kept["source_name"] == "Example Medical Center" and kept["title"] == "CT HEAD WO CONTRAST"
    st = phantom.study("No study description", "20240102", "ACC-NONAME")
    bare = _study_of(client, _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "SOFT"), junk=False))["result"])
    assert bare["description"] is None
    client.patch(f"/api/scans/{bare['id']}", json={"body_area": "chest", "confirmed": True})
    named = records.get_record(client.get(f"/api/scans/{bare['id']}").json()["record_id"], bare["profile_id"])
    assert named["title"] == "Chest CT"


def test_a_number_in_place_of_a_name_isn_t_someone_else(client):
    st = phantom.study("CT CHEST", "20240103", "ACC-CODE")
    coded = phantom.ct_series(st, 2, "SOFT", person={**phantom.PERSON, "name": "13800"})
    assert _study_of(client, _bring_in(client, phantom.disc(coded, junk=False))["result"])["other_name"] is None


def test_a_ct_that_asks_for_too_wide_a_brightness_range_isn_t_black():
    """Some scanners' exports ask for a range several times the whole CT scale, which drew every slice nearly black."""
    from pydicom.dataset import Dataset
    from app.services import imaging_dicom as dicom
    ds = Dataset()
    ds.Modality, ds.WindowCenter, ds.WindowWidth = "CT", 2274.961, 11941.7
    assert dicom._window(ds) == (-160, 240)
    ds.WindowCenter, ds.WindowWidth = [-600, 50], [2000, 350]
    assert dicom._window(ds) == (-1600, 400)
    ds.Modality, ds.WindowCenter, ds.WindowWidth = "MR", 6000, 12000         # an MRI's numbers have no scale of their own
    assert dicom._window(ds) == (0, 12000)


@pytest.mark.parametrize("scans_too", [True, False], ids=["a backup with scans", "a copy of the database alone"])
def test_a_restore_killed_at_any_step_leaves_a_database_with_all_its_scans(client, tmp_path, monkeypatch, scans_too):
    """The one from before or the one from the backup: the next start opens every scan it names, and clears none of the other's.
    The next restore puts back what was here."""
    import gc
    import itertools
    import os
    import shutil

    from app import main
    from app.core import config, db, maintenance
    from app.services import backups
    from app.store import imaging, imaging_objects

    def scans_here():
        """What the database names, each file read to its end."""
        with db.read() as conn:
            named = {r[0] for r in conn.execute("SELECT object FROM imaging_objects")}
        return {name: len(imaging_objects.read_all(name)) for name in named}

    class Killed(BaseException):
        pass

    st = phantom.study("CT HEAD WO CONTRAST", "20240311", "ACC-CT")
    _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "AXIAL SOFT", slices=2)))
    gone = client.get("/api/scans").json()["studies"][0]["id"]
    st = phantom.study("CT CHEST WO CONTRAST", "20240512", "ACC-CT-2")
    _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "AXIAL LUNG", slices=2)))
    if scans_too:
        file = tmp_path / backups.create(tmp_path, unencrypted=True)["filename"]
    else:
        file = tmp_path / "copy.db"
        db.checkpoint(config.db_path())
        shutil.copy2(config.db_path(), file)
    in_the_backup = scans_here()
    if scans_too:       # one of its scans is only in the backup, one is only here, and one is in both
        assert client.delete(f"/api/scans/{gone}").status_code == 200
    _bring_in(client, phantom.disc(phantom.chest_xray()[1]))
    before, seen = scans_here(), []
    kept = lambda: {f.relative_to(config.data_dir()): f.read_bytes() for f in (config.data_dir() / imaging_objects.FOLDER / "objects").rglob("*") if f.is_file()}  # noqa: E731
    maintenance.stop()
    here, real, steps = kept(), os.replace, 0
    for stop_after in itertools.count(1):
        gc.collect()        # what the killed one had open
        item, steps = backups.check(file), 0
        db.close_readers()

        def replace(*args, **kwargs):
            nonlocal steps
            real(*args, **kwargs)
            steps += 1
            if steps == stop_after:
                raise Killed
        monkeypatch.setattr(os, "replace", replace)
        try:
            backups.apply(item)
        except Killed:
            pass
        finally:
            monkeypatch.setattr(os, "replace", real)
        if steps < stop_after:
            break
        db.close_readers()
        backups.forget_everything_kept()
        main._start_up()                # the next start
        seen.append(scans_here())
        assert seen[-1] in (before, in_the_backup), f"after {stop_after}"
        maintenance.stop()
        db.close_readers()
        backups._finish_putting_back()  # and the next restore
        imaging.sweep()
        assert kept() == here and scans_here() == before, f"after {stop_after}"
    imaging.sweep()
    assert before in seen and in_the_backup in seen and scans_here() == in_the_backup
    assert len(kept()) == len(in_the_backup)        # it went through: what the backup had, and no more


@pytest.mark.parametrize("waits", [False, True], ids=["at the next start", "once an unfinished restore is dealt with"])
@pytest.mark.parametrize("what", ["a person", "their data"])
def test_a_delete_cut_off_before_the_scans_files_went_is_finished(client, monkeypatch, what, waits):
    """Someone who only had a scan that was moved to them leaves no other rows to say that a delete was cut off."""
    from app import main
    from app.services import backups
    from app.store import imaging, imaging_objects, profiles

    class Cut(BaseException):
        pass

    def cut(*args):
        raise Cut

    _bring_in(client, phantom.disc(phantom.chest_xray()[1]))
    others = set(imaging_objects.names())
    sam = client.post("/api/profiles", json={"name": "Sam", "relationship": "child"}).json()["id"]
    st = phantom.study("CT HEAD WO CONTRAST", "20240311", "ACC-CT")
    moved = _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "AXIAL SOFT", slices=2)))["result"]["studies"][0]["id"]
    assert client.patch(f"/api/scans/{moved}", json={"profile_id": sam}).status_code == 200
    assert set(imaging_objects.names()) > others
    with monkeypatch.context() as m, pytest.raises(Cut):
        m.setattr(imaging, "sweep", cut)
        profiles.delete_profile(sam) if what == "a person" else profiles.delete_all_data(sam)
    assert set(imaging_objects.names()) > others
    with monkeypatch.context() as m:
        if waits:
            m.setattr(backups, "unfinished", lambda: True)
            m.setattr(backups, "problems", lambda: [{"id": "restore-unfinished"}])
        main._start_up()
        main._finish_deletes()
        assert (set(imaging_objects.names()) > others) is waits        # the copy from before may need them
    main.finish_deletes_held_back()
    assert set(imaging_objects.names()) == others


# ---------------------------------------------------------------- what AI is told of a large scan's slices

def test_ai_is_shown_the_slice_it_asks_for_in_a_large_scan(client, monkeypatch):
    """A scan large enough to have a half-size copy too, whose slices would be counted otherwise."""
    from PIL import Image

    from app.services import imaging as scans
    monkeypatch.setattr(scans, "SMALL_FROM", 1 << 20)
    real = phantom.egg

    def lit(slices, size):                      # each slice brighter than the last in one corner, so a picture says which it is
        volume = real(slices, size).copy()
        volume[:, :40, :40] = (np.arange(slices) * 1000 // slices)[:, None, None]
        return volume
    monkeypatch.setattr(phantom, "egg", lit)
    st = phantom.study("CT CHEST", "20240605", "ACC-AI-1")
    files = phantom.ct_series(st, 2, "THIN", slices=300, spacing=1.0, pixel=1.0, size=128)
    study = _study_of(client, _bring_in(client, phantom.disc(files, junk=False))["result"])
    stack = next(s for s in study["series_list"] if s["volume"])
    assert stack["volume_small"] and stack["images"] == 300
    shown = scans.key_images(study["id"], stack["id"], 4, [1, 150, 299, 300, 301])
    assert [p["caption"].split(":")[0] for p in shown] == [f"{stack['name']}, slice {n} of 300" for n in (1, 150, 299, 300)]
    low, high = stack["window"]
    corner = [np.asarray(Image.open(io.BytesIO(p["jpeg"])).convert("L"))[10:30, 10:30].mean() for p in shown]
    for n, seen in zip((1, 150, 299, 300), corner):
        value = (n - 1) * 1000 // 300
        assert abs(seen - min(max((value - low) / (high - low), 0), 1) * 255) < 6, n
    assert len(scans.key_images(study["id"], stack["id"], 4)) == 4


@pytest.mark.parametrize("plane, edges", [
    ("axial", ("right", "left", "front", "back")), ("coronal", ("right", "left", "head", "feet")), ("sagittal", ("front", "back", "head", "feet"))])
def test_ai_is_told_which_side_each_edge_of_a_slice_is(client, plane, edges):
    from app.services import imaging as scans
    st = phantom.study("MRI LUMBAR SPINE", "20240606", f"ACC-AI-{plane}")
    study = _study_of(client, _bring_in(client, phantom.disc(phantom.mr_series(st, 3, "T2", plane=plane), junk=False))["result"])
    stack = next(s for s in study["series_list"] if s["volume"])
    left, right, top, bottom = edges
    assert scans.key_images(study["id"], stack["id"], 1)[0]["caption"].endswith(
        f"the person's {left} is at the picture's left edge, {right} at its right, {top} at the top and {bottom} at the bottom")


# ---------------------------------------------------------------- imports cut off, and two at once

def test_a_study_is_never_there_without_its_images(client, disc, monkeypatch):
    """Cut off anywhere, an import leaves no scan of nothing in the list."""
    from app.services import imaging as scans
    from app.store import imaging
    seen = []
    real = imaging.add_series

    def add_series(*args, **kwargs):
        seen.append([s["files"] for s in client.get("/api/scans").json()["studies"]])
        return real(*args, **kwargs)
    monkeypatch.setattr(imaging, "add_series", add_series)
    assert _bring_in(client, disc)["status"] == "completed"
    assert len(seen) > 5 and all(all(files) for files in seen)
    monkeypatch.setattr(scans, "_add_series", lambda *_, **__: (_ for _ in ()).throw(ValueError("made up")))
    other = phantom.study("CT HEAD", "20240607", "ACC-CUT-1")
    assert _bring_in(client, phantom.disc(phantom.ct_series(other, 2, "MAIN"), junk=False))["status"] == "error"
    assert len(client.get("/api/scans").json()["studies"]) == 3


def test_what_a_cut_off_import_left_goes_at_the_next_start_and_the_person_is_told(client):
    """A study with no images, from a build that kept it before its first series was in."""
    from app import main
    from app.api.labs import _manual_connection
    from app.core.db import db
    from app.services import imports
    from app.store import imaging, imaging_objects
    whole, _ = _ct_parts()
    kept = _bring_in(client, phantom.disc(whole, junk=False))["result"]["studies"][0]
    profile = client.get("/api/profiles").json()["profiles"][0]["id"]
    job = imports._new_job("imaging", "disc.zip", profile)
    study = imaging.new_study(profile, _manual_connection(profile)["id"], {"study_uid": "1.2.3.4"}, body_area=None, side=None)
    with db() as conn:
        conn.execute(f"INSERT INTO imaging_studies({', '.join(study)}, created_at, updated_at) VALUES ({', '.join('?' * len(study))}, 1, 1)", tuple(study.values()))
    left, _ = imaging_objects.put(b"a slice of it")
    assert len(client.get("/api/scans").json()["studies"]) == 2
    imports._jobs.clear()
    main._start_up()
    assert [s["id"] for s in client.get("/api/scans").json()["studies"]] == [kept["id"]]
    assert left not in imaging_objects.names()
    told = client.get("/api/imports").json()["imports"][0]
    assert told["id"] == job and told["status"] == "interrupted" and "Add them again" in told["error"]


def test_two_imports_of_one_exam_at_once_keep_what_either_could_read(client, monkeypatch):
    """The one that could read none of it ends while the other is bringing in its slices."""
    import threading

    from app.services import imaging as scans
    from app.services import imports
    st = phantom.study("CT CHEST", "20250511", "ACC-Z")
    bad, good = phantom.ct_series(st, 1, "BAD", slices=5), phantom.ct_series(st, 2, "GOOD", slices=30)
    take, update = scans._take_series, imports._update
    begun, carry_on = threading.Event(), threading.Event()

    def take_series(study, instances, source, tick):
        if len(instances) == 5:
            begun.set()
            raise ValueError("made up")
        return take(study, instances, source, tick)

    def updated(job_id, **fields):
        if fields.get("processed") == 5:
            carry_on.wait(20)
        return update(job_id, **fields)
    monkeypatch.setattr(scans, "_take_series", take_series)
    monkeypatch.setattr(imports, "_update", updated)
    first = client.post("/api/imports/imaging", files={"file": ("a.zip", phantom.disc(bad, junk=False), "application/zip")}).json()["job_id"]
    assert begun.wait(20)
    second = _bring_in(client, phantom.disc(good, junk=False), "b.zip")
    carry_on.set()
    _wait(client, first)
    assert second["status"] == "completed" and second["result"]["studies"][0]["series_added"] == 1
    studies = client.get("/api/scans").json()["studies"]
    assert len(studies) == 1 and studies[0]["images"] == 30


def test_the_whole_folder_can_be_read_while_a_server_has_it(client):
    """Someone's own backup program copies the folder, and Windows would keep a locked file from it."""
    from app.core import alone, config
    assert alone.only_server()
    assert (config.data_dir() / "server.lock").read_bytes() == b""


def test_a_second_server_on_the_same_folder_leaves_the_first_ones_import_alone(client, isolated_data):
    """Its start clears away what an import that was cut off left, and this one is going on."""
    import os
    import subprocess
    import sys

    from app.services import imports
    from app.store import imaging_objects
    profile = client.get("/api/profiles").json()["profiles"][0]["id"]
    job = imports._new_job("imaging", "disc.zip", profile)
    imports._update(job, status="running")
    upload = imports.upload_dir() / "upload_going.zip"
    upload.write_bytes(b"x")
    stored, _ = imaging_objects.put(b"a slice of a series that isn't all in yet")
    half = imaging_objects.folder() / ".new-0123456789abcdef"
    half.write_bytes(b"x")
    second = "import app.main as m; from app.core import alone; m._start_up(); print('alone' if alone.only_server() else 'second')"

    def start():
        done = subprocess.run([sys.executable, "-c", second], capture_output=True, text=True, timeout=120, env={**os.environ, "PYTHONPATH": os.getcwd()})
        assert done.returncode == 0, done.stderr
        return done.stdout.split()[-1]
    assert start() == "second"
    assert upload.exists() and half.exists() and stored in imaging_objects.names()
    from app.core.db import read
    with read() as conn:
        assert conn.execute("SELECT status FROM import_jobs WHERE id = ?", (job,)).fetchone()[0] == "running"


# ---------------------------------------------------------------- a damaged file

def _damage(study_id, how="cut short"):
    """One of the study's own files, as a failing disk leaves it."""
    from app.store import imaging, imaging_objects
    file = imaging_objects.file_of(imaging.objects_of(study_id, role=imaging.ORIGINAL)[3]["object"])
    data = file.read_bytes()
    file.write_bytes(data[:len(data) // 2] if how == "cut short" else data[:-20] + b"\0" * 20)


@pytest.mark.parametrize("how", ["cut short", "changed"])
def test_one_damaged_file_doesn_t_keep_the_rest_out_of_an_archive(client, disc, how):
    from tests.test_accounts import _person
    _bring_in(client, disc)
    study = next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "CT")
    whole = client.get(f"/api/scans/{study['id']}/export", params={"ask": "before"})
    assert client.get("/api/export/left-out/before").json() == {"made": True, "left_out": None}
    _damage(study["id"], how)
    archive = client.get("/api/export/archive", params={"ask": "abc"})
    assert archive.status_code == 200
    said = client.get("/api/export/left-out/abc").json()
    assert said["made"] and "Head CT, Mar 11, 2024 are damaged" in said["left_out"]
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        assert z.testzip() is None and said["left_out"] in z.read("README.txt").decode()
        assert sorted(i["missing"] for i in json.loads(z.read("scans.json"))) == [0, 0, 1]
    sam = _person(client, "Sam", relationship="child")
    r = client.post("/api/imports/archive", files={"file": ("a.zip", archive.content, "application/zip")}, data={"profile_id": sam})
    job = _wait(client, r.json()["job_id"])
    assert job["status"] == "completed" and "scans" in job["result"]["unread"]
    assert len(client.get("/api/scans", params={"profile": sam}).json()["studies"]) == 3
    # The scan's own files, for a doctor's office.
    own = client.get(f"/api/scans/{study['id']}/export", params={"ask": "own"})
    with zipfile.ZipFile(io.BytesIO(whole.content)) as before, zipfile.ZipFile(io.BytesIO(own.content)) as z:
        assert z.testzip() is None and len(set(z.namelist()) - {"NOT ALL HERE.txt"}) == len(before.namelist()) - 1
        assert "Head CT, Mar 11, 2024" in z.read("NOT ALL HERE.txt").decode()
    assert client.get("/api/export/left-out/own").json()["left_out"]
    assert client.get("/api/export/left-out/another").json() == {"made": False, "left_out": None}


@pytest.mark.parametrize("plain", [True, False])
def test_a_backup_leaves_a_damaged_file_out_and_says_whose_scan_it_is(client, disc, tmp_path, plain):
    from app.services import backups
    from tests.test_accounts import _join, _person
    from tests.test_backups import SECRET
    _bring_in(client, disc)
    study = next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "CT")
    asked = {"unencrypted": True} if plain else {"passphrase": SECRET}
    assert client.post("/api/backups", json=asked).json()["left_out"] is None
    _damage(study["id"])
    made = client.post("/api/backups", json=asked).json()
    assert "Some files of Head CT, Mar 11, 2024 are damaged" in made["left_out"]
    out = tmp_path / made["filename"]
    out.write_bytes(client.get(made["download"]).content)
    item = backups.check(out, None if plain else SECRET)
    assert item.report["left_out"] == "Some files of Head CT, Mar 11, 2024 aren't in it."
    backups.discard(item.id)
    # With more than one person here it says whose, and no more than that of someone who keeps their scans to themselves.
    sam, _ = _join(client, _person(client, "Sam"))
    _bring_in(sam, disc)
    assert client.post("/api/backups", json=asked).json()["left_out"] is None        # the same files, so the good copy took the damaged one's place
    _damage(study["id"])
    theirs = client.post("/api/backups", json=asked).json()["left_out"]
    assert "Head CT, Mar 11, 2024 (Alex)" in theirs and "a scan of Sam's" in theirs and "(Sam)" not in theirs


def test_a_scan_with_a_damaged_file_is_whole_again_once_it_s_deleted_and_added(client, disc):
    from tests.test_accounts import _person
    _bring_in(client, disc)
    _bring_in(client, disc, profile_id=_person(client, "Sam", relationship="child"))        # who has the same files
    study = next(s for s in client.get("/api/scans").json()["studies"] if s["kind"] == "CT")
    _damage(study["id"])
    client.delete(f"/api/scans/{study['id']}")
    _bring_in(client, disc)
    assert client.post("/api/backups", json={"unencrypted": True}).json()["left_out"] is None


# ---------------------------------------------------------------- a new key, where the database isn't encrypted

def _new_key(monkeypatch):
    from app import cli
    from app.core import security
    monkeypatch.setattr("builtins.input", lambda prompt="": "NEW")
    cli.main(["key", "new"])
    security.forget_key()


def test_a_new_key_opens_the_scans_kept_with_the_one_it_replaces(plain_database, client, disc, monkeypatch, capsys):
    study, stack = _ct_study(client, disc)
    before = _volume(client, study, stack)
    _new_key(monkeypatch)
    assert "but passwords" in capsys.readouterr().out
    assert _volume(client, study, stack) == before
    assert client.post("/api/backups", json={"unencrypted": True}).json()["left_out"] is None


def test_a_new_key_says_what_becomes_of_scans_when_the_old_one_is_gone(plain_database, client, disc, isolated_data, monkeypatch, capsys):
    from app.core import security
    study, stack = _ct_study(client, disc)
    (isolated_data / "secret.key").unlink()
    security.forget_key()
    _new_key(monkeypatch)
    said = capsys.readouterr().out
    assert "scans, passwords" in said and "scans have to be deleted and added again" in said
    address = f"/api/scans/{study['id']}/series/{stack['id']}/volume"
    assert client.get(address).status_code == 404
    client.delete(f"/api/scans/{study['id']}")
    study, stack = _ct_study(client, disc)
    assert client.get(f"/api/scans/{study['id']}/series/{stack['id']}/volume").status_code == 200


# ---------------------------------------------------------------------------
# Another database in this one's place
# ---------------------------------------------------------------------------

def _start_again(sign_in: bool = True):
    """The server as it starts, with its own clearing up, on whatever's in the data folder now."""
    from fastapi.testclient import TestClient
    from app.main import create_app
    from tests.conftest import BASE, CSRF, LOCAL_CLIENT
    c = TestClient(create_app(), base_url=BASE, client=LOCAL_CLIENT, headers=CSRF)
    c.__enter__()
    if sign_in:
        assert c.post("/api/auth/login", json={"password": "correct horse battery", "name": "Alex"}).status_code == 200
    return c


@pytest.fixture
def recovery(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent.parent / "desktop"))
    import recovery as module
    return module


def _put_back(data: Path) -> None:
    (aside,) = [f for f in data.glob("set-aside-*") if (f / "syntropy.db").exists()]
    for name in ("syntropy.db", "syntropy.db-wal", "syntropy.db-shm"):
        (data / name).unlink(missing_ok=True)
        if (aside / name).exists():
            shutil.move(aside / name, data / name)


@pytest.mark.parametrize("by_hand", [False, True])
def test_a_database_set_aside_takes_its_scans_with_it(client, disc, isolated_data, recovery, by_hand):
    """From the page the desktop app shows when it can't start, or by hand. The next start clears the files its database doesn't name."""
    _bring_in(client, disc)
    before = _originals(client)
    client.__exit__(None, None, None)
    if by_hand:
        away = isolated_data / "set-aside-by-me"
        away.mkdir()
        for f in isolated_data.glob("syntropy.db*"):
            shutil.move(f, away / f.name)
    else:
        recovery.set_aside(isolated_data / "syntropy.db")
    fresh = _start_again(sign_in=False)
    assert fresh.post("/api/auth/login", json={"password": "correct horse battery", "name": "Alex"}).status_code != 200
    fresh.__exit__(None, None, None)
    kept = [f for f in isolated_data.glob("set-aside-*/imaging/objects/*/*")]
    assert kept and not list((isolated_data / "imaging").glob("objects/*/*"))
    _put_back(isolated_data)            # as someone does once it's been repaired
    again = _start_again()
    assert _originals(again) == before
    again.__exit__(None, None, None)


@pytest.mark.parametrize("form", ["database", "zip"])
def test_restoring_from_the_start_up_page_keeps_scans_added_since_and_brings_its_own(client, disc, isolated_data, recovery, tmp_path_factory, form):
    from app.core import db
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    _bring_in(client, disc)
    if form == "database":
        backup = elsewhere / "older.db"
        db.snapshot(backup)
    else:
        from tests.test_backups import _make
        backup = _make(elsewhere, unencrypted=True)
    before = _originals(client)
    named = {f.name for f in isolated_data.glob("imaging/objects/*/*")}
    _bring_in(client, phantom.disc(phantom.xray(phantom.study("Added since", "20260301", "ADDED"), 1, "PA")))
    added = {f.name for f in isolated_data.glob("imaging/objects/*/*")} - named
    assert added
    if form == "zip":           # the disk lost them, which is the very time a backup is wanted
        for name in named:
            (isolated_data / "imaging" / "objects" / name[:2] / name).unlink()
    client.__exit__(None, None, None)
    aside = recovery.restore(backup, isolated_data / "syntropy.db")
    again = _start_again()
    assert _originals(again) == before
    again.__exit__(None, None, None)
    assert added <= {f.name for f in aside.glob("imaging/objects/*/*")}
    assert not [f for f in isolated_data.iterdir() if f.name.startswith(".restore-")]


def test_a_zip_from_another_computer_restored_on_the_start_up_page_opens_at_once(client, disc, tmp_path, monkeypatch, recovery):
    """The server starts again in the same program, which has the key it made here in its memory."""
    from app.core import db, security
    from tests.test_backups import _make, _move_to
    _bring_in(client, disc)
    before = _originals(client)
    backup = _make(tmp_path, unencrypted=True)
    new_computer = tmp_path / "new-computer"
    with monkeypatch.context() as m:
        _move_to(m, new_computer)
        here = _start_again(sign_in=False)
        assert here.post("/api/setup", json={"passphrase": "another one here", "profile_name": "Sam"}).status_code == 200
        here.__exit__(None, None, None)
        recovery.restore(backup, new_computer / "syntropy.db")
        again = _start_again()
        assert _originals(again) == before
        again.__exit__(None, None, None)
        db.reset_migration_cache()
    db.reset_migration_cache()
    security.forget_key()


def _scan_files(folder: Path) -> set[str]:
    return {f.name for f in folder.glob("imaging/objects/*/*")}


@pytest.mark.parametrize("why", ["held open", "another server"])
def test_scans_of_a_database_that_s_gone_are_never_deleted_when_they_can_t_be_moved(client, disc, isolated_data, monkeypatch, why):
    """Nor later, once the new database has people and scans of its own."""
    from app.core import alone
    from app.store import imaging_objects
    _bring_in(client, disc)
    before = _scan_files(isolated_data)
    client.__exit__(None, None, None)
    away = isolated_data / "set-aside-by-me"
    away.mkdir()
    for f in isolated_data.glob("syntropy.db*"):
        shutil.move(f, away / f.name)
    with monkeypatch.context() as m:
        if why == "held open":
            m.setattr(imaging_objects.os, "replace", lambda a, b, real=os.replace: (_ for _ in ()).throw(PermissionError(13, "held open"))
                      if Path(a).name in before else real(a, b))
        else:
            m.setattr(alone, "only_server", lambda: False)
        fresh = _start_again(sign_in=False)
        assert fresh.post("/api/setup", json={"passphrase": "correct horse battery", "profile_name": "Alex"}).status_code == 200
        _bring_in(fresh, phantom.disc(phantom.xray(phantom.study("Their own", "20260301", "OWN"), 1, "PA")))
        study = fresh.get("/api/scans").json()["studies"][0]
        fresh.delete(f"/api/scans/{study['id']}")               # which clears what no row names
        assert _scan_files(isolated_data) == before
        fresh.__exit__(None, None, None)
    again = _start_again()
    again.__exit__(None, None, None)
    assert not _scan_files(isolated_data)
    assert set().union(*(_scan_files(f) for f in isolated_data.glob("set-aside-*"))) == before


def test_a_scan_deleted_once_its_database_is_back_is_gone_from_the_folder_it_was_kept_in(client, disc, isolated_data, recovery):
    _bring_in(client, disc)
    client.__exit__(None, None, None)
    folder = recovery.set_aside(isolated_data / "syntropy.db")
    _start_again(sign_in=False).__exit__(None, None, None)
    _put_back(isolated_data)
    again = _start_again()
    for study in again.get("/api/scans").json()["studies"]:
        again.delete(f"/api/scans/{study['id']}")
    again.__exit__(None, None, None)
    assert not _scan_files(isolated_data) and not folder.exists()


def test_scans_stay_with_a_database_kept_in_a_folder_of_its_own(client, disc, isolated_data, recovery, tmp_path_factory, monkeypatch):
    """SYNTROPY_DB_PATH and SYNTROPY_DATA_DIR both set."""
    from app.core import db
    _bring_in(client, disc)
    before = _originals(client)
    client.__exit__(None, None, None)
    elsewhere = tmp_path_factory.mktemp("databases")
    for f in isolated_data.glob("syntropy.db*"):
        shutil.move(f, elsewhere / f.name)
    monkeypatch.setenv("SYNTROPY_DB_PATH", str(elsewhere / "syntropy.db"))
    db.reset_migration_cache()
    here = _start_again()
    older = tmp_path_factory.mktemp("copy") / "older.db"
    db.snapshot(older)
    named = _scan_files(isolated_data)
    _bring_in(here, phantom.disc(phantom.xray(phantom.study("Added since", "20260301", "ADDED"), 1, "PA")))
    added = _scan_files(isolated_data) - named
    here.__exit__(None, None, None)
    recovery.restore(older, elsewhere / "syntropy.db")
    again = _start_again()
    assert _originals(again) == before
    again.__exit__(None, None, None)
    assert added and added <= set().union(*(_scan_files(f) for f in isolated_data.glob("set-aside-*")))


def test_what_was_set_aside_in_the_same_second_stays_when_a_restore_fails(client, disc, isolated_data, recovery, tmp_path, monkeypatch):
    from app.core import db
    from app.services import backups
    older = tmp_path / "older.db"
    db.snapshot(older)
    _bring_in(client, disc)
    client.__exit__(None, None, None)
    monkeypatch.setattr(db.time, "strftime", lambda *a: "20260101-120000")
    first = recovery.set_aside(isolated_data / "syntropy.db")
    kept = _scan_files(first)
    _start_again(sign_in=False).__exit__(None, None, None)
    monkeypatch.setattr(backups, "add_scans", lambda *a, **k: (_ for _ in ()).throw(OSError("no room")))
    with pytest.raises(recovery.RestoreRefused):
        recovery.restore(older, isolated_data / "syntropy.db")
    assert kept and _scan_files(first) == kept and (first / "syntropy.db").exists()


def test_choosing_a_database_that_was_set_aside_brings_what_was_only_in_its_log(client, disc, isolated_data, recovery, tmp_path):
    """After a program that was stopped, the last changes are still in the file beside it."""
    _bring_in(client, disc)
    before = _originals(client)
    aside = tmp_path / "set-aside"
    aside.mkdir()
    for f in isolated_data.glob("syntropy.db*"):        # as it is while the server runs
        shutil.copyfile(f, aside / f.name)
    assert (aside / "syntropy.db-wal").stat().st_size
    client.__exit__(None, None, None)
    recovery.restore(aside / "syntropy.db", isolated_data / "syntropy.db")
    again = _start_again()
    assert _originals(again) == before
    again.__exit__(None, None, None)


def test_a_file_that_can_t_be_read_from_a_zip_is_said_and_the_rest_comes_in(client, isolated_data, recovery, tmp_path):
    from tests.test_backups import _make
    (isolated_data / "uploads").mkdir(exist_ok=True)
    (isolated_data / "uploads" / "report.txt").write_bytes(b"MADE-UP-REPORT-WORDS")
    backup = _make(tmp_path, unencrypted=True)
    with zipfile.ZipFile(backup) as z:
        kept = [(i, z.read(i)) for i in z.infolist()]
    with zipfile.ZipFile(backup, "w", zipfile.ZIP_STORED) as z:
        for info, data in kept:
            z.writestr(info.filename, data)
        if "uploads/report.txt" not in z.namelist():
            z.writestr("uploads/report.txt", b"MADE-UP-REPORT-WORDS")
    raw = backup.read_bytes()
    assert b"MADE-UP-REPORT-WORDS" in raw
    backup.write_bytes(raw.replace(b"MADE-UP-REPORT-WORDS", b"MADE-UP-REPORT-WORDZ", 1))
    (isolated_data / "uploads" / "report.txt").unlink()
    client.__exit__(None, None, None)
    said: list[str] = []
    recovery.restore(backup, isolated_data / "syntropy.db", say=said.append)
    assert len(said) == 1 and "1 of the files" in said[0]
    assert not (isolated_data / "uploads" / "report.txt").exists()
    _start_again().__exit__(None, None, None)


def _others_disc() -> bytes:
    return phantom.disc(phantom.xray(phantom.study("Their own", "20260301", "OWN"), 1, "PA"))


def _move_away(data: Path) -> Path:
    """The database, by hand, to somewhere the app doesn't know of."""
    away = data.parent / f"{data.name}-elsewhere-{len(list(data.parent.glob(f'{data.name}-elsewhere-*')))}"
    away.mkdir()
    for f in data.glob("syntropy.db*"):
        shutil.move(f, away / f.name)
    return away


def _bring_home(data: Path, away: Path) -> None:
    for f in data.glob("syntropy.db*"):
        f.unlink()
    for f in away.iterdir():
        shutil.move(f, data / f.name)


def _set_up(client) -> None:
    assert client.post("/api/setup", json={"passphrase": "correct horse battery", "profile_name": "Alex"}).status_code == 200


def _delete_scans(client) -> None:
    for study in client.get("/api/scans").json()["studies"]:
        assert client.delete(f"/api/scans/{study['id']}").status_code == 200


def test_a_scan_deleted_after_an_older_copy_was_here_is_gone_from_the_folder_too(client, disc, isolated_data, recovery, tmp_path_factory):
    from app.core import db
    _bring_in(client, disc)
    older = tmp_path_factory.mktemp("copy") / "older.db"
    db.snapshot(older)
    client.__exit__(None, None, None)
    recovery.restore(older, isolated_data / "syntropy.db")
    _start_again().__exit__(None, None, None)
    _put_back(isolated_data)
    again = _start_again()
    _delete_scans(again)
    again.__exit__(None, None, None)
    assert not _scan_files(isolated_data) and not any(_scan_files(f) for f in isolated_data.glob("set-aside-*"))


def test_a_scan_deleted_after_a_copy_of_the_same_database_was_here_is_gone_from_the_folder_too(client, disc, isolated_data, recovery, tmp_path_factory):
    """Both call themselves the same."""
    from app.core import db
    _bring_in(client, disc)
    older = tmp_path_factory.mktemp("copy") / "older.db"
    db.snapshot(older)
    _bring_in(client, _others_disc())
    client.__exit__(None, None, None)
    recovery.restore(older, isolated_data / "syntropy.db")
    _start_again().__exit__(None, None, None)
    recovery.restore(older, isolated_data / "syntropy.db")
    _start_again().__exit__(None, None, None)
    for name in ("syntropy.db", "syntropy.db-wal", "syntropy.db-shm"):
        (isolated_data / name).unlink(missing_ok=True)
    newest = min(isolated_data.glob("set-aside-*"))
    shutil.move(newest / "syntropy.db", isolated_data / "syntropy.db")
    again = _start_again()
    assert len(again.get("/api/scans").json()["studies"]) == 4 and all(_originals(again))
    _delete_scans(again)
    again.__exit__(None, None, None)
    assert not _scan_files(isolated_data) and not _scan_files(newest)


def test_what_one_database_deletes_stays_with_another_that_has_the_same_scan(client, disc, isolated_data, recovery):
    """Three of them, one after the other, two with the same disc."""
    _bring_in(client, disc)
    shown = _originals(client)
    client.__exit__(None, None, None)
    recovery.set_aside(isolated_data / "syntropy.db")
    second = _start_again(sign_in=False)
    _set_up(second)
    _bring_in(second, disc)
    second.__exit__(None, None, None)
    away = _move_away(isolated_data)
    _start_again(sign_in=False).__exit__(None, None, None)
    _put_back(isolated_data)
    first = _start_again()
    assert _originals(first) == shown
    _delete_scans(first)
    first.__exit__(None, None, None)
    _bring_home(isolated_data, away)
    second = _start_again()
    assert _originals(second) == shown
    second.__exit__(None, None, None)


def test_two_databases_can_take_turns_by_hand(client, disc, isolated_data):
    _bring_in(client, disc)
    shown = _originals(client)
    client.__exit__(None, None, None)
    first = _move_away(isolated_data)
    second = _start_again(sign_in=False)
    _set_up(second)
    _bring_in(second, _others_disc())
    theirs = _originals(second)
    second.__exit__(None, None, None)
    waiting, wanted, other = first, shown, theirs
    for turn in range(4):
        hold = isolated_data.parent / f"hold-{turn}"
        hold.mkdir()
        for f in isolated_data.glob("syntropy.db*"):
            shutil.move(f, hold / f.name)
        for f in waiting.iterdir():
            shutil.move(f, isolated_data / f.name)
        here = _start_again()
        assert _originals(here) == wanted
        here.__exit__(None, None, None)
        waiting, wanted, other = hold, other, wanted


def test_scans_that_came_back_stay_with_their_database_when_another_takes_its_place_again(client, disc, isolated_data, recovery):
    """The one in between has no scans, so nothing here said whose those that came back are."""
    _bring_in(client, disc)
    shown = _originals(client)
    client.__exit__(None, None, None)
    recovery.set_aside(isolated_data / "syntropy.db")
    second = _start_again(sign_in=False)
    _set_up(second)
    second.__exit__(None, None, None)
    away = _move_away(isolated_data)
    _put_back(isolated_data)
    first = _start_again()
    assert _originals(first) == shown
    first.__exit__(None, None, None)
    first_away = _move_away(isolated_data)
    _bring_home(isolated_data, away)
    _start_again().__exit__(None, None, None)
    _move_away(isolated_data)
    _bring_home(isolated_data, first_away)
    first = _start_again()
    assert _originals(first) == shown
    first.__exit__(None, None, None)


def test_a_restored_backup_s_scans_are_its_own_before_the_next_start(client, disc, isolated_data, tmp_path_factory):
    """Restored with the command, and another database put in its place before the server was started."""
    from app import cli
    from tests.test_backups import SECRET, _make
    client.__exit__(None, None, None)
    other = _move_away(isolated_data)
    second = _start_again(sign_in=False)
    _set_up(second)
    _bring_in(second, disc)
    shown = _originals(second)
    backup = _make(tmp_path_factory.mktemp("backup"))
    _delete_scans(second)               # or the copy made before the restore has them too
    second.__exit__(None, None, None)
    secret = backup.parent / "secret"
    secret.write_text(f"{SECRET}\n")
    cli.main(["restore", str(backup), "--yes", "--passphrase-file", str(secret)])
    restored = _move_away(isolated_data)
    _bring_home(isolated_data, other)
    _start_again().__exit__(None, None, None)
    _move_away(isolated_data)
    _bring_home(isolated_data, restored)
    again = _start_again()
    assert _originals(again) == shown
    again.__exit__(None, None, None)


def test_scans_from_before_there_was_a_note_aren_t_the_next_database_s(client, disc, isolated_data, monkeypatch):
    """They couldn't be moved at its first start, it has the same disc, and then deletes it."""
    from app.core.db import db as writing
    from app.store import imaging_objects
    _bring_in(client, disc)
    before, shown = _scan_files(isolated_data), _originals(client)
    with writing() as conn:
        conn.execute("DELETE FROM app_settings WHERE key = 'imaging.called'")
    (isolated_data / "imaging" / "whose.json").unlink()
    client.__exit__(None, None, None)
    away = _move_away(isolated_data)
    with monkeypatch.context() as m:
        m.setattr(imaging_objects.os, "replace", lambda a, b, real=os.replace: (_ for _ in ()).throw(PermissionError(13, "held open"))
                  if Path(a).name in before else real(a, b))
        fresh = _start_again(sign_in=False)
        _set_up(fresh)
        _bring_in(fresh, disc)
        fresh.__exit__(None, None, None)
    fresh = _start_again()
    _delete_scans(fresh)
    fresh.__exit__(None, None, None)
    _move_away(isolated_data)
    _bring_home(isolated_data, away)
    again = _start_again()
    assert _originals(again) == shown
    again.__exit__(None, None, None)


@pytest.mark.parametrize("note", ['{"id": null, "others": null}', "[]", '{"id": "x", "never": 3}', '"x"'])
def test_a_note_that_isn_t_one_doesn_t_stop_the_start(client, disc, isolated_data, note):
    _bring_in(client, disc)
    client.__exit__(None, None, None)
    (isolated_data / "imaging" / "whose.json").write_text(note)
    again = _start_again()
    assert all(_originals(again))
    again.__exit__(None, None, None)


def test_a_note_of_whose_the_scans_are_that_can_t_be_read_deletes_nothing(client, disc, isolated_data):
    _bring_in(client, disc)
    before = _scan_files(isolated_data)
    (isolated_data / "imaging" / "whose.json").write_text("{cut sho")
    _delete_scans(client)
    assert _scan_files(isolated_data) == before
    client.__exit__(None, None, None)
    _start_again().__exit__(None, None, None)
    assert not _scan_files(isolated_data) and set().union(*(_scan_files(f) for f in isolated_data.glob("set-aside-*"))) == before


@pytest.mark.parametrize("why", ["no room", "held open"])
@pytest.mark.parametrize("then", ["the same disc", "a backup"])
def test_scans_of_a_database_that_s_gone_outlast_what_the_new_one_does(client, disc, isolated_data, monkeypatch, tmp_path_factory, why, then):
    """They couldn't be moved yet. The new database has the same scan too and deletes it, or a backup takes its place."""
    from app.core import db
    from app.store import imaging_objects
    from tests.test_backups import SECRET, _check, _make
    backup = _make(tmp_path_factory.mktemp("backup")) if then == "a backup" else None
    _bring_in(client, disc)
    before, shown = _scan_files(isolated_data), _originals(client)
    client.__exit__(None, None, None)
    away = _move_away(isolated_data)
    with monkeypatch.context() as m:
        if why == "no room":
            m.setattr(db, "aside_folder", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        else:
            m.setattr(imaging_objects.os, "replace", lambda a, b, real=os.replace: (_ for _ in ()).throw(PermissionError(13, "held open"))
                      if Path(a).name in before else real(a, b))
        fresh = _start_again(sign_in=False)
        _set_up(fresh)
        if then == "a backup":
            checked = _check(fresh, backup.read_bytes(), passphrase=SECRET).json()
            assert fresh.post("/api/restore/apply", json={"id": checked["id"]}).status_code == 200
        else:
            _bring_in(fresh, disc)
        fresh.__exit__(None, None, None)
        fresh = _start_again()
        _delete_scans(fresh)
        fresh.__exit__(None, None, None)
        # Those both have may be in the other's folder already: that only takes a second name for the file.
        assert _scan_files(isolated_data).union(*(_scan_files(f) for f in isolated_data.glob("set-aside-*"))) == before
    _start_again().__exit__(None, None, None)
    assert not _scan_files(isolated_data)
    _bring_home(isolated_data, away)
    again = _start_again()
    assert _originals(again) == shown
    _delete_scans(again)
    again.__exit__(None, None, None)
    assert not _scan_files(isolated_data) and not any(_scan_files(f) for f in isolated_data.glob("set-aside-*"))


def test_scans_nobody_could_note_at_the_start_are_noted_before_someone_is_set_up(client, disc, isolated_data, monkeypatch):
    from app.store import imaging_objects
    _bring_in(client, disc)
    before = _scan_files(isolated_data)
    client.__exit__(None, None, None)
    _move_away(isolated_data)
    with monkeypatch.context() as m:
        m.setattr(imaging_objects, "note_whose", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        fresh = _start_again(sign_in=False)
    _set_up(fresh)
    _bring_in(fresh, _others_disc())
    _delete_scans(fresh)
    assert _scan_files(isolated_data) == before
    fresh.__exit__(None, None, None)


def test_a_scan_file_that_s_held_open_doesn_t_keep_the_others_from_coming_back(client, disc, isolated_data, recovery, monkeypatch):
    from app.store import imaging_objects
    _bring_in(client, disc)
    before = _scan_files(isolated_data)
    client.__exit__(None, None, None)
    recovery.set_aside(isolated_data / "syntropy.db")
    _start_again(sign_in=False).__exit__(None, None, None)
    _put_back(isolated_data)
    held = sorted(before)[0]
    with monkeypatch.context() as m:
        m.setattr(imaging_objects.os, "replace", lambda a, b, real=os.replace: (_ for _ in ()).throw(PermissionError(13, "held open"))
                  if Path(a).name == held else real(a, b))
        _start_again().__exit__(None, None, None)
        assert _scan_files(isolated_data) == before - {held}
    _start_again().__exit__(None, None, None)
    assert _scan_files(isolated_data) == before


def test_what_an_older_copy_deletes_stays_with_the_database_that_was_set_aside_from_a_folder_of_its_own(
        client, disc, isolated_data, recovery, tmp_path_factory, monkeypatch):
    from app.core import db
    _bring_in(client, disc)
    shown, before = _originals(client), _scan_files(isolated_data)
    older = tmp_path_factory.mktemp("copy") / "older.db"
    db.snapshot(older)
    client.__exit__(None, None, None)
    elsewhere = tmp_path_factory.mktemp("databases")
    for f in isolated_data.glob("syntropy.db*"):
        shutil.move(f, elsewhere / f.name)
    monkeypatch.setenv("SYNTROPY_DB_PATH", str(elsewhere / "syntropy.db"))
    db.reset_migration_cache()
    aside = recovery.restore(older, elsewhere / "syntropy.db")
    here = _start_again()
    _delete_scans(here)
    here.__exit__(None, None, None)
    assert not _scan_files(isolated_data) and set().union(*(_scan_files(f) for f in isolated_data.glob("set-aside-*"))) == before
    for f in elsewhere.glob("syntropy.db*"):
        f.unlink()
    for f in aside.glob("syntropy.db*"):
        shutil.move(f, elsewhere / f.name)
    again = _start_again()
    assert _originals(again) == shown
    again.__exit__(None, None, None)


@pytest.mark.parametrize("where", ["file", "keychain"])
def test_a_database_replaced_by_one_with_another_key_can_still_be_chosen(client, disc, isolated_data, recovery, tmp_path, monkeypatch, where, request):
    from app.core import db, keystore, security
    from tests.test_backups import _make, _move_to
    if where == "keychain":
        request.getfixturevalue("keychain_file")
    _bring_in(client, disc)
    backup = _make(tmp_path, unencrypted=True)
    new_computer = tmp_path / "new-computer"
    with monkeypatch.context() as m:
        _move_to(m, new_computer)
        if where == "keychain":
            m.setenv("SYNTROPY_KEY_STORE", keystore.KEYCHAIN)
        here = _start_again(sign_in=False)
        assert here.post("/api/setup", json={"passphrase": "another one here", "profile_name": "Sam"}).status_code == 200
        _bring_in(here, _others_disc())
        shown = _originals(here)
        here.__exit__(None, None, None)
        assert (new_computer / "secret.key").exists() == (where == "file")
        aside = recovery.restore(backup, new_computer / "syntropy.db")
        assert (new_computer / "secret.key").exists() == (where == "file")
        security.forget_key()
        _start_again().__exit__(None, None, None)
        security.forget_key()
        recovery.restore(aside / "syntropy.db", new_computer / "syntropy.db")
        security.forget_key()
        again = _start_again(sign_in=False)
        assert again.post("/api/auth/login", json={"password": "another one here"}).status_code == 200
        assert _originals(again) == shown
        again.__exit__(None, None, None)
        db.reset_migration_cache()
    db.reset_migration_cache()
    security.forget_key()


@pytest.mark.parametrize("form", ["encrypted", "plain"])
def test_a_database_with_its_key_beside_it_can_be_chosen(client, isolated_data, recovery, tmp_path, monkeypatch, form):
    from app.core import db, security
    from tests.test_backups import _move_to
    client.__exit__(None, None, None)
    aside = tmp_path / "set-aside"
    aside.mkdir()
    for name in ("syntropy.db", "secret.key"):
        shutil.copyfile(isolated_data / name, aside / name)
    if form == "plain":
        with db.open_copy(aside / "syntropy.db") as conn:
            conn.execute(f"ATTACH DATABASE '{aside / 'plain.db'}' AS plain KEY ''")
            conn.execute("SELECT sqlcipher_export('plain')")
            conn.execute(f"PRAGMA plain.user_version = {conn.execute('PRAGMA user_version').fetchone()[0]}")
            conn.execute("DETACH DATABASE plain")
        conn.close()
        os.replace(aside / "plain.db", aside / "syntropy.db")
        assert not db.is_encrypted(aside / "syntropy.db")
    with monkeypatch.context() as m:
        _move_to(m, tmp_path / "new-computer")
        here = _start_again(sign_in=False)
        assert here.post("/api/setup", json={"passphrase": "another one here", "profile_name": "Sam"}).status_code == 200
        here.__exit__(None, None, None)
        recovery.restore(aside / "syntropy.db", tmp_path / "new-computer" / "syntropy.db")
        _start_again().__exit__(None, None, None)
        db.reset_migration_cache()
    db.reset_migration_cache()
    security.forget_key()


@pytest.mark.parametrize("left", ["beside the backup", "from a restore that was cut off"])
def test_a_log_that_doesn_t_belong_with_a_backup_doesn_t_stop_it(client, isolated_data, recovery, tmp_path, left):
    from app.core import db
    backup = tmp_path / "older.db"
    db.snapshot(backup)
    with db.db() as conn:
        for n in range(300):
            conn.execute("INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, 0)", (f"made-up.{n}", json.dumps("x" * 900)))
    newer = (isolated_data / "syntropy.db-wal").read_bytes()
    assert newer
    client.__exit__(None, None, None)
    Path(f"{backup}-wal" if left.startswith("beside") else isolated_data / "syntropy.db.restoring-wal").write_bytes(newer)
    said: list[str] = []
    recovery.restore(backup, isolated_data / "syntropy.db", say=said.append)
    assert len(said) == (1 if left.startswith("beside") else 0)
    _start_again().__exit__(None, None, None)
    assert not list(isolated_data.glob("*.restoring*"))
