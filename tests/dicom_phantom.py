"""Made-up medical images for the tests, so no real scan is ever needed: a small CT of an egg-shaped "head" (two
reconstructions, a scout, a dose page and scanned paperwork), a back MRI of a dozen thick slices, and a two-view chest X-ray,
packed the way a hospital's disc is: DICOM files with meaningless names under DICOM/, beside a viewer program and
its clutter. Everything is small (64 pixels a side) so a test imports it in a moment."""

from __future__ import annotations

import io
import zipfile
from typing import Iterable, Optional

import numpy as np
from pydicom import dcmread
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.encaps import encapsulate
from pydicom.uid import (CTImageStorage, DigitalXRayImageStorageForPresentation, ExplicitVRLittleEndian,
                         GrayscaleSoftcopyPresentationStateStorage, JPEG2000Lossless, JPEGLSLossless, MRImageStorage,
                         SecondaryCaptureImageStorage, generate_uid)

PERSON = {"name": "RIVERA^ALEX", "birth": "19810304", "sex": "M", "id": "MRN0042"}


def _file(sop_class: str, study: dict, series: dict, instance: int, *, person: dict = PERSON) -> Dataset:
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.MediaStorageSOPClassUID = sop_class
    ds.file_meta.MediaStorageSOPInstanceUID = generate_uid()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds.SOPClassUID, ds.SOPInstanceUID = sop_class, ds.file_meta.MediaStorageSOPInstanceUID
    ds.PatientName, ds.PatientID = person["name"], person["id"]
    ds.PatientBirthDate, ds.PatientSex = person["birth"], person["sex"]
    ds.StudyInstanceUID, ds.StudyDate, ds.StudyTime = study["uid"], study["date"], "101500"
    ds.StudyDescription, ds.AccessionNumber = study["description"], study["accession"]
    ds.InstitutionName = "Example Medical Center"
    ds.SeriesInstanceUID, ds.SeriesNumber = series["uid"], series["number"]
    ds.SeriesDescription, ds.Modality = series["description"], series["modality"]
    if series.get("body"):
        ds.BodyPartExamined = series["body"]
    ds.InstanceNumber = instance
    return ds


def _pixels(ds: Dataset, array: np.ndarray, *, signed: bool = False, bits: int = 16) -> None:
    ds.Rows, ds.Columns = array.shape
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit = bits, bits, bits - 1
    ds.PixelRepresentation = 1 if signed else 0
    kind = {(16, True): "<i2", (16, False): "<u2", (8, False): "u1"}[(bits, signed)]
    ds.PixelData = array.astype(kind).tobytes()


def _bytes(ds: Dataset, *, jpeg2000: bool = False) -> bytes:
    if jpeg2000:
        ds.compress(JPEG2000Lossless)
    out = io.BytesIO()
    ds.save_as(out, enforce_file_format=True)
    return out.getvalue()


def egg(slices: int = 24, size: int = 64) -> np.ndarray:
    """An egg of soft tissue with a bone shell, in CT numbers, indexed [slice, row, column]."""
    z, y, x = np.ogrid[:slices, :size, :size]
    r = np.sqrt(((x - size / 2) / (size * 0.38)) ** 2 + ((y - size / 2) / (size * 0.44)) ** 2 + ((z - slices / 2) / (slices * 0.47)) ** 2)
    volume = np.full((slices, size, size), -1000, np.int16)
    volume[r < 1.0] = 40
    volume[(r > 0.86) & (r < 1.0)] = 1100
    return volume


def study(description: str, date: str, accession: str) -> dict:
    return {"uid": generate_uid(), "description": description, "date": date, "accession": accession}


def ct_series(st: dict, number: int, description: str, *, kernel: str = "STANDARD", tilt: float = 0.0, slices: int = 24,
              spacing: float = 2.5, pixel: float = 2.5, size: int = 64, jpeg2000: bool = False, missing: Iterable[int] = (),
              person: dict = PERSON) -> list[bytes]:
    """Axial CT slices, 2.5 mm apart, top of the head last. `tilt` leans the gantry (degrees), as head CTs often are.
    `missing` leaves slices out, as a damaged disc does. `pixel` and `size` are each slice's pixels: their spacing and
    how many a side."""
    series = {"uid": generate_uid(), "number": number, "description": description, "modality": "CT", "body": "HEAD"}
    volume, out = egg(slices, size), []
    lean = float(np.tan(np.radians(tilt)))
    for k in range(slices):
        if k in set(missing):
            continue
        ds = _file(CTImageStorage, st, series, k + 1, person=person)
        ds.ImageType = ["ORIGINAL", "PRIMARY", "AXIAL"]
        ds.ImagePositionPatient = [-80.0, -80.0 + k * spacing * lean, 10.0 + k * spacing]
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.PixelSpacing, ds.SliceThickness = [pixel, pixel], spacing
        ds.RescaleIntercept, ds.RescaleSlope = -1024, 1
        ds.WindowCenter, ds.WindowWidth = (500, 2000) if kernel != "STANDARD" else (35, 80)
        ds.ConvolutionKernel, ds.GantryDetectorTilt = kernel, tilt
        _pixels(ds, (volume[k] + 1024).clip(0), signed=False)
        out.append(_bytes(ds, jpeg2000=jpeg2000))
    return out


def scout(st: dict, number: int = 1) -> list[bytes]:
    series = {"uid": generate_uid(), "number": number, "description": "SCOUT", "modality": "CT", "body": "HEAD"}
    ds = _file(CTImageStorage, st, series, 1)
    ds.ImageType = ["DERIVED", "SECONDARY", "LOCALIZER"]
    ds.ImagePositionPatient, ds.ImageOrientationPatient = [0.0, 80.0, 70.0], [0, -1, 0, 0, 0, -1]
    ds.PixelSpacing, ds.RescaleIntercept, ds.RescaleSlope = [2.5, 2.5], -1024, 1
    _pixels(ds, (egg()[:, :, 32] + 1024).clip(0))
    return [_bytes(ds)]


def secondary_capture(st: dict, number: int, description: str, *, pages: int = 1, modality: str = "CT", image_type: Optional[list] = None,
                      shape: tuple[int, int] = (110, 85), bits: int = 8) -> list[bytes]:
    """Pictures that aren't the scan: scanned paperwork (big 8-bit pages) or the scanner's dose screen."""
    series = {"uid": generate_uid(), "number": number, "description": description, "modality": modality, "body": "HEAD"}
    out = []
    for k in range(pages):
        ds = _file(SecondaryCaptureImageStorage, st, series, k + 1)
        ds.ImageType = image_type or ["DERIVED", "SECONDARY"]
        page = np.full(shape, 250 if bits == 8 else 900, np.uint16)
        page[10:14, 8:-8] = 20
        _pixels(ds, page, bits=bits)
        out.append(_bytes(ds))
    return out


def presentation_state(st: dict, number: int = 1) -> list[bytes]:
    series = {"uid": generate_uid(), "number": number, "description": "0F1E2D3C4B5A69", "modality": "PR", "body": "HEAD"}
    ds = _file(GrayscaleSoftcopyPresentationStateStorage, st, series, 1)
    return [_bytes(ds)]


def mr_series(st: dict, number: int, description: str, *, plane: str = "sagittal", slices: int = 12, spacing: float = 4.0,
              jpeg2000: bool = False) -> list[bytes]:
    """A typical 2D MRI series: a dozen slices several millimetres apart."""
    series = {"uid": generate_uid(), "number": number, "description": description, "modality": "MR", "body": "LSPINE"}
    orientation = {"sagittal": [0, 1, 0, 0, 0, -1], "axial": [1, 0, 0, 0, 1, 0], "coronal": [1, 0, 0, 0, 0, -1]}[plane]
    step = {"sagittal": (spacing, 0, 0), "axial": (0, 0, spacing), "coronal": (0, spacing, 0)}[plane]
    rng, out = np.random.default_rng(number), []
    for k in range(slices):
        ds = _file(MRImageStorage, st, series, k + 1)
        ds.ImageType = ["ORIGINAL", "PRIMARY", "OTHER"]
        ds.ImagePositionPatient = [-24.0 + step[0] * k, -80.0 + step[1] * k, 80.0 + step[2] * k]
        ds.ImageOrientationPatient, ds.PixelSpacing, ds.SliceThickness = orientation, [2.5, 2.5], 3.0
        ds.WindowCenter, ds.WindowWidth = 600, 1300
        image = (np.hypot(*np.mgrid[-32:32, -32:32]) < 26) * 800 + rng.integers(0, 60, (64, 64))
        _pixels(ds, image)
        out.append(_bytes(ds, jpeg2000=jpeg2000))
    return out


def angled_series(st: dict, number: int, description: str, *, stacks: Iterable[tuple[int, float]] = ((12, 0.0), (8, 18.0)), spacing: float = 4.0,
                  body: str = "LSPINE") -> list[bytes]:
    """Cross-sections of a back in one series, a stack along each disc: so many slices at each angle (degrees). Each slice
    suggests its own brightness, the outer ones a narrow, dark one."""
    series, out = {"uid": generate_uid(), "number": number, "description": description, "modality": "MR", "body": body}, []
    disc_image = (np.hypot(*np.mgrid[-32:32, -32:32]) < 26) * 800
    for s, (count, lean) in enumerate(stacks):
        c, n = float(np.cos(np.radians(lean))), float(np.sin(np.radians(lean)))
        for k in range(count):
            ds = _file(MRImageStorage, st, series, len(out) + 1)
            ds.ImageType = ["ORIGINAL", "PRIMARY", "OTHER"]
            ds.ImagePositionPatient = [-80.0, -80.0 - n * spacing * k, s * 90.0 + c * spacing * k]
            ds.ImageOrientationPatient, ds.PixelSpacing, ds.SliceThickness = [1, 0, 0, 0, c, n], [2.5, 2.5], 3.0
            inside = count // 4 <= k < count - count // 4
            ds.WindowCenter, ds.WindowWidth = (1000, 1800) if inside else (316, 551)
            _pixels(ds, disc_image + 10 * k)
            out.append(_bytes(ds))
    return out


def undrawable(files: list[bytes]) -> list[bytes]:
    """The same images, their pictures written in a way nothing here can open (and with nothing of it inside)."""
    out = []
    for data in files:
        ds = dcmread(io.BytesIO(data))
        ds.file_meta.TransferSyntaxUID = JPEGLSLossless
        ds.PixelData = encapsulate([b"\xff\xd8\xff\xf7nothing here"])
        ds["PixelData"].is_undefined_length = True
        out.append(_bytes(ds))
    return out


def xray(st: dict, number: int, view: str, *, body: str = "CHEST", laterality: str = "", shape: tuple[int, int] = (96, 80)) -> list[bytes]:
    series = {"uid": generate_uid(), "number": number, "description": view, "modality": "DX", "body": body}
    ds = _file(DigitalXRayImageStorageForPresentation, st, series, 1)
    ds.ImageType, ds.ViewPosition = ["ORIGINAL", "PRIMARY"], view[:2].upper()
    if laterality:
        ds.ImageLaterality = laterality
    ds.ImagerPixelSpacing, ds.WindowCenter, ds.WindowWidth = [0.4, 0.4], 2047, 4096
    image = np.linspace(400, 3600, shape[0] * shape[1]).reshape(shape)
    _pixels(ds, image)
    return [_bytes(ds)]


JUNK = {"autorun.inf": b"[autorun]\nopen=Viewer.exe\n", "Viewer.exe": b"MZ" + b"\0" * 200, "readme.txt": b"Insert the disc.\n",
        "COMMON/options.xml": b"<options/>", "Viewer.dmg": b"\0" * 300, "DICOMDIR": b"\0" * 128 + b"DICM" + b"\0" * 64}


def head_ct(*, tilt: float = 8.0, jpeg2000: bool = False, missing: Iterable[int] = ()) -> tuple[dict, list[bytes]]:
    """A head CT the way a disc holds one: scout, two reconstructions, a dose page, a presentation state and two pages
    of scanned paperwork."""
    st = study("CT HEAD WO CONTRAST", "20240311", "ACC-CT-1")
    files = (scout(st) + presentation_state(st)
             + ct_series(st, 2, "AXIAL SOFT", tilt=tilt, jpeg2000=jpeg2000, missing=missing)
             + ct_series(st, 3, "AXIAL BONE", kernel="BONE", tilt=tilt)
             + secondary_capture(st, 800, "Dose Report", image_type=["DERIVED", "SECONDARY", "SCREEN SAVE"], shape=(64, 64), bits=16)
             + secondary_capture(st, 900, "", pages=2))
    return st, files


def back_mri() -> tuple[dict, list[bytes]]:
    st = study("MRI LUMBAR SPINE WO CONTRAST", "20250618", "ACC-MR-2")
    return st, mr_series(st, 3, "SAG T2 TSE") + mr_series(st, 4, "SAG STIR TSE") + mr_series(st, 7, "AX T2 TSE", plane="axial", slices=14)


def chest_xray() -> tuple[dict, list[bytes]]:
    st = study("XR CHEST PA AND LATERAL", "20250205", "ACC-XR-3")
    return st, xray(st, 1, "LAT") + xray(st, 4, "PA")


def disc(*studies: list[bytes], junk: bool = True) -> bytes:
    """A zip laid out like a hospital's disc: the DICOM files under DICOM/ with names that say nothing."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        if junk:
            for name, data in JUNK.items():
                z.writestr(name, data)
        for s, files in enumerate(studies):
            for k, data in enumerate(files):
                z.writestr(f"DICOM/PAT001/STUDY{s + 1:03d}/IM{k:06d}", data)
    return out.getvalue()


def everything() -> bytes:
    """The three studies on one disc."""
    return disc(head_ct()[1], back_mri()[1], chest_xray()[1])


# ---------------------------------------------------------------- the other ways DICOM comes

def recompressed(files: list[bytes], syntax: str) -> list[bytes]:
    """The same files compressed another way, by GDCM: JPEG Lossless and JPEG-LS, which nothing in Python writes."""
    import os
    import tempfile

    import gdcm

    out = []
    with tempfile.TemporaryDirectory() as folder:
        for data in files:
            source, target = os.path.join(folder, "in.dcm"), os.path.join(folder, "out.dcm")
            with open(source, "wb") as f:
                f.write(data)
            reader = gdcm.ImageReader()
            reader.SetFileName(source)
            assert reader.Read()
            change = gdcm.ImageChangeTransferSyntax()
            change.SetTransferSyntax(gdcm.TransferSyntax(getattr(gdcm.TransferSyntax, syntax)))
            change.SetInput(reader.GetImage())
            assert change.Change()
            writer = gdcm.ImageWriter()
            writer.SetFileName(target)
            writer.SetFile(reader.GetFile())
            writer.SetImage(change.GetOutput())
            assert writer.Write()
            with open(target, "rb") as f:
                out.append(f.read())
            del reader, change, writer          # they keep their files open, which Windows won't delete
    return out


def bare(data: bytes) -> bytes:
    """A file as older discs write them: no 128-byte start, no "DICM", no file header; implicit VR little endian."""
    from pydicom import dcmread
    from pydicom.filebase import DicomBytesIO
    from pydicom.filewriter import write_dataset

    ds = dcmread(io.BytesIO(data))
    ds.remove_private_tags()
    for tag in list(ds.keys()):
        if tag.group == 0x0002:
            del ds[tag]
    out = DicomBytesIO()
    out.is_little_endian, out.is_implicit_VR = True, True
    write_dataset(out, ds)
    return out.getvalue()


def enhanced_ct(st: dict, number: int = 5, slices: int = 40) -> list[bytes]:
    """A newer scanner's CT: the whole series in one file, each frame saying where it lies."""
    from pydicom.sequence import Sequence
    from pydicom.uid import EnhancedCTImageStorage

    series = {"uid": generate_uid(), "number": number, "description": "1.0 x 1.0 Head", "modality": "CT", "body": "HEAD"}
    ds = _file(EnhancedCTImageStorage, st, series, 1)
    ds.ImageType = ["ORIGINAL", "PRIMARY", "AXIAL", "NONE"]
    volume = egg(slices)
    shared = Dataset()
    orientation, measures, scaling = Dataset(), Dataset(), Dataset()
    orientation.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
    measures.PixelSpacing, measures.SliceThickness = [2.5, 2.5], 1.0
    scaling.RescaleIntercept, scaling.RescaleSlope, scaling.RescaleType = -1024, 1, "HU"
    shared.PlaneOrientationSequence, shared.PixelMeasuresSequence = Sequence([orientation]), Sequence([measures])
    shared.PixelValueTransformationSequence = Sequence([scaling])
    frames = []
    for k in range(slices):
        item, position = Dataset(), Dataset()
        position.ImagePositionPatient = [-80.0, -80.0, 10.0 + k * 1.0]
        item.PlanePositionSequence = Sequence([position])
        frames.append(item)
    ds.SharedFunctionalGroupsSequence, ds.PerFrameFunctionalGroupsSequence = Sequence([shared]), Sequence(frames)
    ds.NumberOfFrames = slices
    _pixels(ds, (volume[0] + 1024).clip(0))
    ds.PixelData = (volume + 1024).clip(0).astype("<u2").tobytes()
    return [_bytes(ds)]


def ultrasound(st: dict, number: int = 1, frames: int = 12) -> list[bytes]:
    """An ultrasound series: a clip (colour frames, 25 a second) and a still."""
    from pydicom.uid import UltrasoundImageStorage, UltrasoundMultiFrameImageStorage

    series = {"uid": generate_uid(), "number": number, "description": "", "modality": "US", "body": "ABDOMEN"}
    clip = _file(UltrasoundMultiFrameImageStorage, st, series, 1)
    clip.Rows, clip.Columns, clip.SamplesPerPixel, clip.PhotometricInterpretation = 48, 64, 3, "RGB"
    clip.BitsAllocated, clip.BitsStored, clip.HighBit, clip.PixelRepresentation, clip.PlanarConfiguration = 8, 8, 7, 0, 0
    clip.NumberOfFrames, clip.FrameTime = frames, 40.0
    moving = np.zeros((frames, 48, 64, 3), np.uint8)
    for k in range(frames):
        at = 2 + (k * 4) % 48                                   # across and back in again, always in view
        moving[k, 10:30, at: at + 12] = (220, 200, 180)
    clip.PixelData = moving.tobytes()
    still = _file(UltrasoundImageStorage, st, series, 2)
    still.Rows, still.Columns, still.SamplesPerPixel, still.PhotometricInterpretation = 48, 64, 3, "RGB"
    still.BitsAllocated, still.BitsStored, still.HighBit, still.PixelRepresentation, still.PlanarConfiguration = 8, 8, 7, 0, 0
    still.PixelData = moving[0].tobytes()
    return [_bytes(clip), _bytes(still)]


def pdf_document(st: dict, number: int = 100) -> list[bytes]:
    """A PDF a disc carries inside a DICOM file: often the radiologist's report."""
    from PIL import Image
    from pydicom.uid import EncapsulatedPDFStorage

    from PIL import ImageDraw

    page, sheet = io.BytesIO(), Image.new("RGB", (300, 400), (255, 255, 255))
    for row, line in enumerate(("RADIOLOGY REPORT", "", "Exam: Ultrasound, abdomen", "Findings: example text only.")):
        ImageDraw.Draw(sheet).text((24, 28 + row * 16), line, fill=(20, 20, 20))
    sheet.save(page, "PDF")
    series = {"uid": generate_uid(), "number": number, "description": "Report", "modality": "DOC", "body": ""}
    ds = _file(EncapsulatedPDFStorage, st, series, 1)
    ds.DocumentTitle, ds.MIMETypeOfEncapsulatedDocument = "Radiology Report", "application/pdf"
    data = page.getvalue()
    ds.EncapsulatedDocument = data + (b"\0" if len(data) % 2 else b"")
    ds.EncapsulatedDocumentLength = len(data)
    return [_bytes(ds)]


def _concept(meaning: str, code: str = "121071") -> Dataset:
    item = Dataset()
    item.CodeValue, item.CodingSchemeDesignator, item.CodeMeaning = code, "DCM", meaning
    return item


def text_report(st: dict, number: int = 101) -> list[bytes]:
    """The radiologist's report written as structured text (a Basic Text SR), headings and all."""
    from pydicom.sequence import Sequence
    from pydicom.uid import BasicTextSRStorage

    series = {"uid": generate_uid(), "number": number, "description": "Report", "modality": "SR", "body": ""}
    ds = _file(BasicTextSRStorage, st, series, 1)
    ds.ValueType, ds.ConceptNameCodeSequence = "CONTAINER", Sequence([_concept("Imaging Report", "18748-4")])
    ds.ContinuityOfContent, ds.CompletionFlag, ds.VerificationFlag = "SEPARATE", "COMPLETE", "VERIFIED"
    observer = Dataset()
    observer.VerifyingObserverName, observer.VerificationDateTime = "WELBY^MARCUS", "20240311113000"
    ds.VerifyingObserverSequence = Sequence([observer])
    findings, finding, measured, size = Dataset(), Dataset(), Dataset(), Dataset()
    finding.RelationshipType, finding.ValueType, finding.ConceptNameCodeSequence = "CONTAINS", "TEXT", Sequence([_concept("Finding")])
    finding.TextValue = "No acute findings."
    unit = Dataset()
    unit.CodeValue, unit.CodingSchemeDesignator, unit.CodeMeaning = "mm", "UCUM", "millimeter"
    measured.NumericValue, measured.MeasurementUnitsCodeSequence = "4.50", Sequence([unit])
    size.RelationshipType, size.ValueType, size.ConceptNameCodeSequence = "CONTAINS", "NUM", Sequence([_concept("Diameter")])
    size.MeasuredValueSequence = Sequence([measured])
    findings.RelationshipType, findings.ValueType, findings.ConceptNameCodeSequence = "CONTAINS", "CONTAINER", Sequence([_concept("Findings")])
    findings.ContinuityOfContent, findings.ContentSequence = "SEPARATE", Sequence([finding, size])
    ds.ContentSequence = Sequence([findings])
    return [_bytes(ds)]


# ---------------------------------------------------------------- files that aren't DICOM

def nifti(volume: np.ndarray, *, step: tuple[float, float, float] = (1.0, 1.0, 1.0), qform: bool = False, packed: bool = True) -> bytes:
    """A NIfTI-1 file of `volume` ([slice, row, column]), placed by its sform, or by its quaternion only."""
    import gzip
    import struct

    from app.services import imaging_dicom

    affine = np.diag([*step, 1.0])
    affine[:3, 3] = (-50.0, -60.0, -20.0)
    data = bytearray(imaging_dicom.nifti(volume, affine))
    if qform:
        struct.pack_into("<hh", data, 252, 1, 0)                            # quaternion only, no sform
        struct.pack_into("<6f", data, 256, 0, 0, 0, -50.0, -60.0, -20.0)
    return gzip.compress(bytes(data), mtime=0) if packed else bytes(data)


def nrrd(volume: np.ndarray, space: str = "left-posterior-superior") -> bytes:
    import gzip

    count, rows, cols = volume.shape
    header = (f"NRRD0004\n# made up\ntype: short\ndimension: 3\nspace: {space}\nsizes: {cols} {rows} {count}\n"
              "space directions: (0.9,0,0) (0,0.9,0) (0,0,2.0)\nkinds: domain domain domain\nendian: little\nencoding: gzip\n"
              "space origin: (10,20,30)\n\n")
    return header.encode() + gzip.compress(volume.astype("<i2").tobytes(), mtime=0)


def metaimage(volume: np.ndarray, data_file: str = "LOCAL") -> bytes:
    count, rows, cols = volume.shape
    header = (f"ObjectType = Image\nNDims = 3\nBinaryData = True\nBinaryDataByteOrderMSB = False\nCompressedData = False\n"
              f"TransformMatrix = 1 0 0 0 1 0 0 0 1\nOffset = 5 6 7\nElementSpacing = 1.5 1.5 3\nDimSize = {cols} {rows} {count}\n"
              f"ElementType = MET_SHORT\nElementDataFile = {data_file}\n")
    return header.encode() + (volume.astype("<i2").tobytes() if data_file == "LOCAL" else b"")


def photo(*, taken: str = "", size: tuple[int, int] = (320, 240), kind: str = "JPEG") -> bytes:
    from PIL import Image

    image = Image.new("L", size, 90)
    out = io.BytesIO()
    exif = Image.Exif()
    if taken:
        exif.get_ifd(0x8769)[36867] = taken
    image.save(out, kind, exif=exif) if kind == "JPEG" else image.save(out, kind)
    return out.getvalue()


def grey16_png(size: tuple[int, int] = (200, 160)) -> bytes:
    from PIL import Image

    numbers = np.linspace(0, 4000, size[0] * size[1]).reshape(size[1], size[0]).astype(np.uint16)
    out = io.BytesIO()
    Image.fromarray(numbers).save(out, "PNG")
    return out.getvalue()


def stl(triangles: int = 12) -> bytes:
    import struct

    out = bytearray(b"made up model".ljust(80, b" ") + struct.pack("<I", triangles))
    for k in range(triangles):
        out += struct.pack("<12fH", 0, 0, 1, k, 0, 0, k + 1, 0, 0, k, 1, 0, 0)
    return bytes(out)


OBJ = b"# made up\nv 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\nf 1 2 3\nf 1 2 4\nf 1 3 4\nf 2 3 4\n"
MP4 = b"\0\0\0\x18ftypisom\0\0\x02\0isomiso2" + b"\0\0\0\x08free" + b"\0" * 64


def folder_zip(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()
