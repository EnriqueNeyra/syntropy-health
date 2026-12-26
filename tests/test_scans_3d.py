"""Scans in 3D: the even, smoothed copies a stack is drawn from, and the surfaces of skin and bone made from a CT."""

import gc
import gzip
import io
import struct
import threading
import time

import numpy as np
import pytest

from app.services import imaging_3d as d3
from tests import dicom_phantom as phantom
from tests.test_scans import _bring_in, _study_of


def _made_ahead():
    """Waits for what's being made for 3D in the background, so a test finds all of it. An import begins it just after it says it's done."""
    for name in ("import", "scans-3d"):
        for thread in threading.enumerate():
            if thread.name == name:
                thread.join(60)


def _sphere(n=60, radius=22.0):
    z, y, x = np.mgrid[0:n, 0:n, 0:n].astype(np.float32)
    middle = (n - 1) / 2
    return (radius - np.sqrt((x - middle) ** 2 + (y - middle) ** 2 + (z - middle) ** 2)) * 100, middle


def _edges_shared(points, triangles):
    ends = np.sort(np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]]).astype(np.int64), 1)
    return np.unique(ends[:, 0] * len(points) + ends[:, 1], return_counts=True)[1]


def test_a_surface_sits_where_the_numbers_cross_faces_out_and_is_closed():
    field, middle = _sphere()
    points, triangles = d3.surface_nets(field, 0.0)
    radius = np.sqrt(((points - middle) ** 2).sum(1))
    assert len(triangles) > 1000 and abs(radius.mean() - 22.0) < 0.05 and radius.max() - radius.min() < 0.2
    a, b, c = points[triangles[:, 0]], points[triangles[:, 1]], points[triangles[:, 2]]
    outward = (np.cross(b - a, c - a) * ((a + b + c) / 3 - middle)).sum(1)
    assert (outward > 0).all()
    assert (_edges_shared(points, triangles) == 2).all()        # every edge between two triangles: no holes, no flaps


def test_a_surface_the_scan_cut_short_is_capped():
    field, _ = _sphere()
    points, triangles = d3.surface_nets(field[:30], 0.0)          # the lower half of the sphere only
    assert len(triangles) and (_edges_shared(points, triangles) == 2).all()
    assert np.isclose(points[:, 2].max(), 29.0, atol=0.6)        # closed off at the last slice


def test_small_separate_pieces_are_left_out_and_smoothing_keeps_the_size():
    field, middle = _sphere()
    z, y, x = np.mgrid[0:60, 0:60, 0:60].astype(np.float32)
    speck = (2.5 - np.sqrt((x - 55) ** 2 + (y - 55) ** 2 + (z - 55) ** 2)) * 100
    points, triangles = d3.surface_nets(np.maximum(field, speck), 0.0)
    kept, kept_triangles = d3.keep_pieces(points, triangles, 0.05)
    assert len(kept_triangles) < len(triangles) and np.sqrt(((kept - middle) ** 2).sum(1)).max() < 23
    assert kept_triangles.max() < len(kept)
    smoothed = d3.smooth_surface(kept, kept_triangles, 20)
    assert abs(np.sqrt(((smoothed - middle) ** 2).sum(1)).mean() - 22.0) < 0.3


def test_slices_far_apart_are_laid_out_evenly_in_the_same_place():
    steps = (0.5, 0.5, 2.5)
    assert d3.thick(steps) and not d3.thick((0.7, 0.7, 0.6)) and not d3.thick((2.5, 2.5, 2.5))
    numbers = np.full((20, 100, 100), -3024, np.int16)              # all padding, but for one bright point
    numbers[10, 40, 60] = 3000
    affine = np.array([[-0.5, 0, 0, 30.0], [0, -0.5, 0, 20.0], [0, 0, 2.5, -40.0], [0, 0, 0, 1]])
    block, placed = d3.volume_copy(numbers, affine, "CT", "desktop")
    assert block.dtype == np.int16 and block.min() == d3.AIR              # padding reads as air
    assert np.allclose(d3.steps_of(placed), 1.0)
    brightest = np.unravel_index(np.argmax(block), block.shape)
    there = placed @ np.array([brightest[2], brightest[1], brightest[0], 1.0])
    point = affine @ np.array([60, 40, 10, 1.0])
    assert np.abs(there[:3] - point[:3]).max() <= 1.0                   # within a step of where it was


def test_a_copy_stays_within_what_each_kind_of_device_holds():
    for level, (most, side) in d3.VOLUME_LEVELS.items():
        spacing = d3.spacing_for((900, 512, 512), (0.7, 0.7, 0.6), most, side)
        counts = [512 * 0.7 / spacing, 512 * 0.7 / spacing, 900 * 0.6 / spacing]
        assert max(counts) <= side + 1 and np.prod(counts) <= most * 1.01, level
    assert d3.kept_will_do((250, 256, 256), (1.0, 1.0, 1.0), "phone") and not d3.kept_will_do((300, 512, 512), (0.5, 0.5, 0.5), "phone")
    assert not d3.kept_will_do((60, 512, 512), (0.5, 0.5, 2.5), "desktop")     # far apart: always its own copy


def test_only_the_body_is_left_in_a_ct_s_3d_copy():
    """A head holder or a speck apart from the body goes, with the smoothed edge around it, and so does anything faint
    apart from it (a strap); the body, its own edge, faint things joined to it (hair) and anything large beside it (an
    arm) stay as they were."""
    z, y, x = np.mgrid[0:60, 0:80, 0:80].astype(np.float32)
    r = np.sqrt((x - 40) ** 2 + (y - 40) ** 2 + (z - 30) ** 2)
    block = np.full(r.shape, float(d3.AIR), np.float32)
    block[(r >= 18) & (r < 20)] = -600.0                              # the head's smoothed edge
    block[r < 18] = 40.0
    arm = np.sqrt((x - 8) ** 2 + (y - 40) ** 2) < 4                    # all the way along, 10 steps from the head
    block[arm] = 40.0
    block[15:45, 25:55, 66] = 100.0                                    # a plate beside the head, apart from it
    block[15:45, 25:55, 67] = -600.0                                   # and its edge
    block[54:56, 74:76, 74:76] = 300.0                                 # a speck
    block[5:55, 72, 74] = -850.0                                       # a strap, too faint to be found as a piece
    block[30, 40, 17:21] = -850.0                                      # hair, as faint, from the head's edge
    before = block.copy()
    d3.loose_pieces_out(block)
    assert (block[15:45, 25:55, 66:68] == d3.AIR).all() and (block[54:56, 74:76, 74:76] == d3.AIR).all()
    assert (block[5:55, 72, 74] == d3.AIR).all() and (block[30, 40, 17:21] == -850.0).all()
    assert np.array_equal(block[r < 20], before[r < 20]) and np.array_equal(block[arm], before[arm])
    # Nothing loose: nothing changes.
    whole = before.copy()
    whole[15:45, 25:55, 66:68] = d3.AIR
    whole[54:56, 74:76, 74:76] = d3.AIR
    whole[5:55, 72, 74] = d3.AIR
    assert np.array_equal(d3.loose_pieces_out(whole.copy()), whole)


def test_a_table_under_the_body_is_left_out_of_its_surfaces():
    """A table is a piece apart from the body, little beside it but wide and flat: it has more surface than a piece kept
    for its size, so it's judged by its size, as in the 3D copy."""
    numbers = np.full((60, 80, 80), d3.AIR, np.int16)
    z, y, x = np.mgrid[0:60, 0:80, 0:80]
    numbers[(x - 40) ** 2 + (y - 35) ** 2 < 22 ** 2] = 40           # the body, the length of the scan
    numbers[:, 66, 12:68] = 100                                       # the table under it, apart from it
    points, triangles = d3.surface(numbers, np.eye(4), "skin", "phone")
    assert len(triangles) > 1000
    assert points[:, 1].max() < 60                                    # nothing reaches the table, 9 steps below the body


def test_a_surface_is_written_as_niivue_reads_it():
    field, _ = _sphere(30, 10)
    points, triangles = d3.surface_nets(field, 0.0)
    raw = gzip.decompress(d3.mz3(points, triangles))
    magic, attributes, faces, count, skip = struct.unpack("<HHIII", raw[:16])
    assert (magic, attributes, faces, count, skip) == (23117, 3, len(triangles), len(points), 0)
    assert len(raw) == 16 + 12 * faces + 12 * count
    assert np.array_equal(np.frombuffer(raw, "<u4", faces * 3, 16).reshape(-1, 3), triangles)


# ---------------------------------------------------------------- through the app

@pytest.fixture
def thick_ct(client):
    """A head CT whose slices lie three times as far apart as its pixels."""
    st = phantom.study("CT HEAD", "20240311", "ACC-3D-1")
    result = _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "BRAIN AXIAL", slices=40, spacing=2.5, pixel=0.8, size=96), junk=False))["result"]
    study = _study_of(client, result)
    _made_ahead()
    return study, next(s for s in study["series_list"] if s["volume"])


def test_a_thick_ct_is_drawn_in_3d_from_its_own_copy(client, thick_ct):
    from app.services import imaging_files as files
    from app.store import imaging
    study, stack = thick_ct
    assert stack["kind"] == "volume" and stack["three_d"] == {"desktop": "own", "phone": "own"}
    assert stack["surfaces"] and stack["thick"]
    base = f"/api/scans/{study['id']}/series/{stack['id']}"
    r = client.get(f"{base}/volume", params={"level": "3d"})
    assert r.status_code == 200
    volume = files.read_nifti(r.content)
    assert np.allclose(d3.steps_of(volume.affine), 1.0) and volume.numbers.dtype == np.int16
    # Made once: asked again, it's the same file.
    made = imaging.objects_of(study["id"], series_id=stack["id"], role=imaging.VOLUME_3D)
    assert len(made) == 1 and client.get(f"{base}/volume", params={"level": "3d"}).content == r.content
    assert client.get(f"{base}/volume", params={"level": "3d-phone"}).status_code == 200
    assert len(imaging.objects_of(study["id"], series_id=stack["id"], role=imaging.VOLUME_3D)) == 2


def test_a_3d_copy_made_the_old_way_is_made_again(client, thick_ct):
    from app.services import imaging as scans
    from app.store import imaging, imaging_objects
    study, stack = thick_ct
    scans.forget_3d(study["id"])
    old, size = imaging_objects.put(b"a copy made before the body was kept alone")
    imaging.add_object(study["id"], stack["id"], imaging.VOLUME_3D, scans.PACKED, size, old, {"level": "desktop", "full_size": 1})
    r = client.get(f"/api/scans/{study['id']}/series/{stack['id']}/volume", params={"level": "3d"})
    assert r.status_code == 200 and b"made before" not in r.content
    made = imaging.objects_of(study["id"], series_id=stack["id"], role=imaging.VOLUME_3D)
    assert len(made) == 1 and made[0]["details"]["way"] == scans.VOLUME_3D_WAY and old not in imaging_objects.names()


def test_a_surface_made_the_old_way_is_made_again(client, thick_ct):
    from app.services import imaging as scans
    from app.store import imaging, imaging_objects
    study, stack = thick_ct
    scans.forget_3d(study["id"])
    old, size = imaging_objects.put(b"a surface made with the table still in it")
    imaging.add_object(study["id"], stack["id"], imaging.MESH, scans.PACKED, size, old, {"tissue": "skin", "level": "phone", "triangles": 1})
    r = client.get(f"/api/scans/{study['id']}/series/{stack['id']}/mesh", params={"tissue": "skin", "level": "phone"})
    assert r.status_code == 200 and b"table still" not in r.content
    made = imaging.objects_of(study["id"], series_id=stack["id"], role=imaging.MESH)
    assert len(made) == 1 and made[0]["details"]["way"] == scans.MESH_WAY and old not in imaging_objects.names()


def test_a_ct_is_always_drawn_in_3d_from_its_own_copy(client):
    """Even slices close together and few enough to draw as they are: a CT's copy is the one with only the body in it."""
    st = phantom.study("CT HEAD", "20240305", "ACC-3D-2")
    result = _bring_in(client, phantom.disc(phantom.ct_series(st, 3, "1.25MM", slices=48, spacing=1.25, pixel=1.25, size=64), junk=False))["result"]
    stack = next(s for s in _study_of(client, result)["series_list"] if s["volume"])
    assert not stack["thick"] and stack["three_d"] == {"desktop": "own", "phone": "own"}


@pytest.mark.parametrize("spacing, kind", [(3.000008, "volume"), (3.2, "slab")])
def test_slices_3_mm_apart_are_drawn_in_3d_whatever_rounding_adds(client, spacing, kind):
    st = phantom.study("CT HEAD", "20240305", "ACC-3D-3")
    result = _bring_in(client, phantom.disc(phantom.ct_series(st, 3, "3MM", slices=36, spacing=spacing), junk=False))["result"]
    stack = next(s for s in _study_of(client, result)["series_list"] if s["volume"])
    assert stack["kind"] == kind and bool(stack["three_d"]) is (kind == "volume")


@pytest.mark.parametrize("slices, spacing, drawn", [(60, 1.0, False), (60, 2.0, True)])
def test_a_thin_block_of_an_mri_isn_t_offered_in_3d(client, slices, spacing, drawn):
    """Six centimetres of a back sixteen wide is a slab from every side; twelve is a part of the body."""
    st = phantom.study("MRI LUMBAR SPINE", "20250618", "ACC-3D-4")
    result = _bring_in(client, phantom.disc(phantom.mr_series(st, 3, "SAG T2 SPACE", slices=slices, spacing=spacing), junk=False))["result"]
    study = _study_of(client, result)
    stack = study["series_list"][0]
    assert stack["kind"] == "volume" and bool(stack["three_d"]) is drawn and study["three_d"] is drawn
    assert client.get("/api/scans").json()["studies"][0]["three_d"] is drawn


def test_only_a_head_s_skin_is_drawn(client):
    """Nobody is shown a chest's, so it isn't made either."""
    from app.store import imaging
    st = phantom.study("CT CHEST", "20240311", "ACC-3D-5")
    result = _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "BRAIN AXIAL", slices=40, spacing=2.5, pixel=0.8, size=96), junk=False))["result"]
    study = _study_of(client, result)
    _made_ahead()
    assert study["body_area"] == "chest"
    made = [(o["role"], (o["details"] or {}).get("tissue")) for o in imaging.objects_of(study["id"]) if o["role"] in (imaging.VOLUME_3D, imaging.MESH)]
    assert made == [(imaging.VOLUME_3D, None)]
    stack = next(s for s in study["series_list"] if s["volume"])
    assert client.post(f"/api/scans/{study['id']}/series/{stack['id']}/prepare", params={"level": "desktop"}).json() == {"ready": True}


def test_what_3d_is_drawn_from_is_begun_as_a_scan_comes_in(client, thick_ct):
    from app.store import imaging
    study, stack = thick_ct
    url = f"/api/scans/{study['id']}/series/{stack['id']}/prepare"

    def made(level):
        return {(o["role"], o["details"].get("tissue")) for o in imaging.objects_of(study["id"], series_id=stack["id"])
                if o["role"] in (imaging.VOLUME_3D, imaging.MESH) and o["details"]["level"] == level}
    desktop = {(imaging.VOLUME_3D, None), (imaging.MESH, "skin")}
    assert made("desktop") == desktop and made("phone") == set()
    assert client.post(url, params={"level": "desktop"}).json() == {"ready": True}
    assert client.post(url, params={"level": "phone"}).json() == {"ready": False}      # begun now, for the phone that opened it
    _made_ahead()
    assert client.post(url, params={"level": "phone"}).json() == {"ready": True}
    assert made("phone") == {(imaging.VOLUME_3D, None), (imaging.MESH, "skin"), (imaging.MESH, "bone")} and made("desktop") == desktop
    assert client.post(f"/api/scans/{study['id']}/series/nope/prepare").status_code == 404
    assert client.post(url.replace(study["id"], "scan_nope")).status_code == 404


def test_a_kind_corrected_while_its_3d_is_being_made_leaves_nothing_of_the_old_kind(client, thick_ct, monkeypatch):
    """The dialog that asks for a scan's kind opens just as its 3D copies are being made."""
    from app.services import imaging as scans
    from app.store import imaging
    study, stack = thick_ct
    scans.forget_3d(study["id"])
    copy, surface = d3.volume_copy, d3.surface

    def corrected(make):
        def inner(*args):
            made = make(*args)
            imaging.set_modality(study["id"], "MR")
            return made
        return inner
    monkeypatch.setattr(d3, "volume_copy", corrected(copy))
    monkeypatch.setattr(d3, "surface", corrected(surface))
    assert scans.volume_3d_of(study["id"], stack["id"], "desktop") is None
    imaging.set_modality(study["id"], "CT")
    assert scans.mesh_of(study["id"], stack["id"], "skin", "desktop") is None
    assert not [o for o in imaging.objects_of(study["id"]) if o["role"] in (imaging.VOLUME_3D, imaging.MESH)]


def test_a_volume_read_in_part_lets_go_of_its_file():
    """At once, not when Python next clears up: Windows doesn't delete a file that's open, so a deleted scan's would stay."""
    from app.services import imaging_dicom
    open_now = []

    def parts():
        open_now.append(True)
        try:
            data = phantom.nifti(phantom.egg(12, 16))
            for start in range(0, len(data), 1000):
                yield data[start:start + 1000]
        finally:
            open_now.pop()
    gc.disable()
    try:
        volume = imaging_dicom.Kept(parts)
        volume[2]
        assert open_now
        del volume
        assert not open_now
    finally:
        gc.enable()


def test_a_ct_has_surfaces_of_skin_and_bone(client, thick_ct):
    from app.services import imaging as scans
    from app.store import imaging
    study, stack = thick_ct
    scans.forget_3d(study["id"])
    base = f"/api/scans/{study['id']}/series/{stack['id']}/mesh"
    for tissue in ("bone", "skin"):
        r = client.get(base, params={"tissue": tissue, "level": "phone"})
        assert r.status_code == 200, r.text
        raw = r.content if r.content[:2] != b"\x1f\x8b" else gzip.decompress(r.content)
        magic, _, faces, count, _ = struct.unpack("<HHIII", raw[:16])
        assert magic == 23117 and faces > 100 and count > 50
    kept = client.get(f"/api/scans/{study['id']}").json()["series_list"]
    meshes = next(s for s in kept if s["id"] == stack["id"])["meshes"]
    assert {(m["tissue"], m["level"]) for m in meshes} == {("bone", "phone"), ("skin", "phone")} and all(m["triangles"] for m in meshes)
    assert client.get(base, params={"tissue": "liver", "level": "phone"}).status_code == 404
    assert client.get(base, params={"tissue": "bone", "level": "watch"}).status_code == 404
    # Deleting the scan takes its 3D files with it.
    names = [o["object"] for o in imaging.objects_of(study["id"])]
    assert client.delete(f"/api/scans/{study['id']}").status_code == 200
    from app.store import imaging_objects
    until = time.monotonic() + 60       # on Windows one that's being read goes once it isn't (3D for a desktop is made meanwhile)
    while (left := set(names) & set(imaging_objects.names())) and time.monotonic() < until:
        time.sleep(0.1)
    assert not left


def test_only_a_ct_has_surfaces_and_only_a_volume_is_drawn_in_3d(client):
    mri = _study_of(client, _bring_in(client, phantom.disc(phantom.back_mri()[1], junk=False))["result"])
    slab = next(s for s in mri["series_list"] if s["volume"])
    assert slab["three_d"] == {} and not slab["surfaces"]
    assert client.get(f"/api/scans/{mri['id']}/series/{slab['id']}/mesh", params={"tissue": "bone"}).status_code == 404
    assert client.get(f"/api/scans/{mri['id']}/series/{slab['id']}/volume", params={"level": "3d"}).status_code == 404


def test_a_research_volume_s_kind_decides_its_surfaces(client):
    """A volume from a NIfTI file says nothing of its kind: once it's called a CT it has surfaces, and they're made
    again (from scratch) if it's called something else."""
    from app.store import imaging
    volume = phantom.egg(40, 64)
    r = client.post("/api/imports/imaging", files={"file": ("head.nii.gz", phantom.nifti(volume, step=(0.8, 0.8, 2.5)), "application/gzip")})
    from tests.test_scans import _wait
    study = _study_of(client, _wait(client, r.json()["job_id"])["result"])
    stack = next(s for s in study["series_list"] if s["volume"])
    base = f"/api/scans/{study['id']}/series/{stack['id']}"
    assert client.get(f"{base}/mesh", params={"tissue": "bone", "level": "phone"}).status_code == 404       # not a CT yet
    assert client.patch(f"/api/scans/{study['id']}", json={"kind": "CT"}).status_code == 200
    assert client.get(f"{base}/mesh", params={"tissue": "bone", "level": "phone"}).status_code == 200
    assert client.get(f"{base}/volume", params={"level": "3d-phone"}).status_code == 200
    assert imaging.objects_of(study["id"], role=imaging.MESH) and imaging.objects_of(study["id"], role=imaging.VOLUME_3D)
    assert client.patch(f"/api/scans/{study['id']}", json={"kind": "MR"}).status_code == 200
    assert not imaging.objects_of(study["id"], role=imaging.MESH) and not imaging.objects_of(study["id"], role=imaging.VOLUME_3D)


# ---------------------------------------------------------------- the memory it takes

def _peak(work):
    """The most memory Python and NumPy held during `work`, beyond what they held before it, in megabytes."""
    import tracemalloc
    tracemalloc.start()
    try:
        before = tracemalloc.get_traced_memory()[0]
        tracemalloc.reset_peak()
        work()
        return (tracemalloc.get_traced_memory()[1] - before) / (1 << 20)
    finally:
        tracemalloc.stop()


@pytest.fixture
def long_ct(client):
    """A CT of many slices: 45 MB unpacked, as a long chest CT is hundreds."""
    from app.services import imaging as scans
    st = phantom.study("CT CHEST", "20240402", "ACC-3D-9")
    result = _bring_in(client, phantom.disc(phantom.ct_series(st, 2, "THIN", slices=360, spacing=1.0, pixel=1.4, size=256), junk=False))["result"]
    study = _study_of(client, result)
    _made_ahead()
    scans.forget_3d(study["id"])
    return study["id"], next(s for s in study["series_list"] if s["volume"])["id"]


def test_making_3d_never_holds_the_whole_scan(long_ct):
    from app.services import imaging as scans
    copy = []
    assert _peak(lambda: copy.append(scans.volume_3d_of(*long_ct, "desktop"))) < 3.2 * copy[0]["details"]["full_size"] * 2 / (1 << 20)
    assert _peak(lambda: scans.mesh_of(*long_ct, "skin", "phone")) < 130       # from the half-size copy
    assert _peak(lambda: scans.mesh_of(*long_ct, "bone", "desktop")) < 200
    assert _peak(lambda: scans.key_images(*long_ct, 4)) < 12


def test_a_scan_is_read_in_without_being_held_twice():
    from app.services import imaging_dicom as dicom
    st = phantom.study("CT CHEST", "20240402", "ACC-3D-10")
    files = phantom.ct_series(st, 2, "THIN", slices=200, size=256)
    found = [dicom.read_header(io.BytesIO(data), str(k), len(data)) for k, data in enumerate(files)]
    stack = dicom.stack_of(found)
    built = []
    assert _peak(lambda: built.append(dicom.build_volume(stack, lambda i: dicom.open_file(files[int(i.name)])))) < 1.15 * 200 * 256 * 256 * 2 / (1 << 20)
    assert built[0][0].dtype == np.int16 and np.array_equal(built[0][0], phantom.egg(200, 256))


def test_slices_stored_in_different_kinds_of_number_make_one_block():
    """Some scanners write a series' first slices one way and the rest another: signed and not, or scaled apart."""
    from pydicom import dcmread

    from app.services import imaging_dicom as dicom
    st = phantom.study("CT HEAD", "20240402", "ACC-3D-11")
    files = phantom.ct_series(st, 2, "THIN", slices=30, spacing=1.0)
    for k in range(10, 30):
        ds = dcmread(io.BytesIO(files[k]))
        numbers = ds.pixel_array.astype(np.int32) - 1024
        ds.PixelRepresentation, ds.RescaleIntercept, ds.PixelData = 1, 0, numbers.astype("<i2").tobytes()
        out = io.BytesIO()
        ds.save_as(out, enforce_file_format=True)
        files[k] = out.getvalue()
    found = [dicom.read_header(io.BytesIO(data), str(k), len(data)) for k, data in enumerate(files)]
    volume, _, _ = dicom.build_volume(dicom.stack_of(found), lambda i: dicom.open_file(files[int(i.name)]))
    assert volume.dtype == np.int16 and np.array_equal(volume, phantom.egg(30, 64))


def test_a_kept_volume_reads_the_same_a_slice_at_a_time():
    from app.services import imaging as scans
    from app.services import imaging_dicom as dicom
    rng = np.random.default_rng(3)
    affine = np.array([[-0.7, 0, 0, 90], [0, -0.7, 0.1, 80], [0, 0.1, 1.2, -40], [0, 0, 0, 1]])
    for kind in (np.int16, np.uint16, np.uint8, np.float32):
        block = rng.integers(0, 200, (37, 20, 31)).astype(kind)
        parts, _ = scans._volume_parts(block, affine, (10.0, 90.0))
        packed = b"".join(parts)
        for data in (packed, gzip.decompress(packed)):
            kept = dicom.Kept(lambda data=data: (data[k:k + 1000] for k in range(0, len(data), 1000)))
            assert kept.shape == block.shape and kept.dtype == block.dtype and kept.window == (10.0, 90.0) and np.allclose(kept.affine, affine)
            assert np.array_equal(kept[5], block[5]) and np.array_equal(kept[30:99], block[30:]) and np.array_equal(kept[2], block[2])
            assert np.array_equal(kept[::9], block[::9]) and np.array_equal(kept[:], block)
    cut = dicom.Kept(lambda: iter([gzip.decompress(packed)[:20000]]))
    with pytest.raises(ValueError):
        cut[36]


def test_the_3d_copy_is_the_same_however_many_slices_are_read_at_once(monkeypatch):
    """Smoothing across slices reaches past the ones read together: no seam where one lot ends."""
    block = np.random.default_rng(4).normal(0, 300, (70, 24, 24)).astype(np.int16)
    for step in (0.5, 1.0, 2.5):                                # more slices than before, and fewer
        affine = np.diag([0.8, 0.8, step, 1.0])
        together = []
        for lot in (70, 16, 7):
            monkeypatch.setattr(d3, "TOGETHER", lot)
            together.append(d3.even_copy(block, affine, 1.1, ct=True))
        for copy, placed in together[1:]:
            assert np.allclose(copy, together[0][0], atol=0.01) and np.array_equal(placed, together[0][1])


def test_a_surfaces_triangles_are_counted_before_it_is_made():
    field = np.random.default_rng(5).normal(0, 1, (9, 12, 15)).astype(np.float32)
    for level in (-0.5, 0.3, 2.0):
        assert d3.triangles_in(field, level) == len(d3.surface_nets(field, level)[1])


def test_3d_isnt_begun_without_the_memory_for_it(client, thick_ct, monkeypatch):
    from app.core import memory
    from app.services import imaging as scans
    from app.store import imaging
    study, stack = thick_ct
    scans.forget_3d(study["id"])
    base = f"/api/scans/{study['id']}/series/{stack['id']}"
    made = []
    monkeypatch.setattr(d3, "volume_copy", lambda *args, real=d3.volume_copy: made.append(1) or real(*args))
    monkeypatch.setattr(memory, "free", lambda: 30 << 20)
    assert client.post(f"{base}/prepare").json() == {"ready": False}
    _made_ahead()
    for path in ("volume?level=3d", "volume?level=3d-phone", "mesh?tissue=skin", "mesh?tissue=bone&level=phone"):
        r = client.get(f"{base}/{path}")
        assert r.status_code == 503 and r.json()["detail"].startswith("There isn't enough free memory for 3D on the computer")
    assert not made and not [o for o in imaging.objects_of(study["id"]) if o["role"] in (imaging.VOLUME_3D, imaging.MESH)]
    assert client.get(f"{base}/volume").status_code == 200                      # its slices need none of it
    monkeypatch.setattr(memory, "free", lambda: 2 << 30)
    assert client.get(f"{base}/volume?level=3d").status_code == 200 and made == [1]


def test_a_try_at_3d_that_took_the_server_down_isnt_begun_again_and_again(client, thick_ct, monkeypatch):
    from app.core import memory
    from app.services import imaging as scans
    from app.store import imaging
    study, stack = thick_ct
    scans.forget_3d(study["id"])
    begun = []

    def stopped(*_):
        begun.append(imaging.get_series(study["id"], stack["id"])["details"]["tried_3d"])
        raise MemoryError                              # the note of the try stays, as it does when the system ends the server
    monkeypatch.setattr(memory, "free", lambda: 250 << 20)
    real = d3.volume_copy
    monkeypatch.setattr(d3, "volume_copy", stopped)
    for _ in range(8):
        with pytest.raises(scans.NoMemory):
            scans.volume_3d_of(study["id"], stack["id"], "desktop")
    assert 1 <= len(begun) <= 3, begun
    # With the memory for it, it's made, and the tries are forgotten.
    monkeypatch.setattr(d3, "volume_copy", real)
    monkeypatch.setattr(memory, "free", lambda: 8 << 30)
    assert scans.volume_3d_of(study["id"], stack["id"], "desktop")
    details = imaging.get_series(study["id"], stack["id"])["details"]
    assert "tried_3d" not in details and details["shape"] == stack["shape"]


def test_stopping_the_server_isnt_a_try_that_failed(client, thick_ct, monkeypatch):
    from app.services import imaging as scans
    from app.store import imaging
    study, stack = thick_ct
    scans.forget_3d(study["id"])
    tried = lambda: imaging.get_series(study["id"], stack["id"])["details"].get("tried_3d")       # noqa: E731
    real, seen = d3.volume_copy, []

    def stopped_meanwhile(*args):
        seen.append(tried())
        scans.leave_3d()
        seen.append(tried())
        return real(*args)
    monkeypatch.setattr(d3, "volume_copy", stopped_meanwhile)
    try:
        scans.volume_3d_of(study["id"], stack["id"], "desktop")
        assert list(seen[0].values()) == [1] and not seen[1] and not tried()
        scans.forget_3d(study["id"])
        monkeypatch.setattr(d3, "volume_copy", lambda *_: seen.append(tried()) or real(*_))
        scans.volume_3d_of(study["id"], stack["id"], "desktop")             # nor is one that's begun as it stops
        assert not seen[2]
    finally:
        scans.begin_3d()


def test_how_much_memory_is_free(monkeypatch, tmp_path):
    import sys

    from app.core import memory
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(memory, "PROC", tmp_path / "proc")
    monkeypatch.setattr(memory, "CGROUP", tmp_path / "group")
    assert memory.free() is None
    (tmp_path / "proc").mkdir()
    (tmp_path / "proc" / "meminfo").write_text("MemTotal:  4000000 kB\nMemFree:  100000 kB\nMemAvailable:  1500000 kB\n")
    assert memory.free() == 1500000 * 1024
    # A container's own limit, less what it uses that can't be let go.
    (tmp_path / "group").mkdir()
    (tmp_path / "group" / "memory.max").write_text("1000000000\n")
    (tmp_path / "group" / "memory.current").write_text("700000000\n")
    (tmp_path / "group" / "memory.stat").write_text("anon 400000000\ninactive_file 250000000\n")
    assert memory.free() == 550000000
    (tmp_path / "group" / "memory.max").write_text("max\n")
    assert memory.free() == 1500000 * 1024
    old = tmp_path / "group" / "memory"
    old.mkdir()
    (old / "memory.limit_in_bytes").write_text("600000000")
    (old / "memory.usage_in_bytes").write_text("500000000")
    (old / "memory.stat").write_text("total_inactive_file 100000000\n")
    assert memory.free() == 200000000
    monkeypatch.undo()
    assert memory.free() is None or memory.free() > 100 << 20
