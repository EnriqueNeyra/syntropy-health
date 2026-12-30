"""Reading medical images (DICOM): what a file is, which study and series it belongs to, what kind of series that is,
and the things the viewer shows for it, a volume or a picture and a small poster. Nothing here touches the database or
the disk: the import (app.services.imaging) decides what to keep.

A file is known by what's in it, never by its name: a hospital's disc names its files IM000001 and puts a viewer
program beside them. Slices are ordered by where they lie in the body, never by their numbers. A gap is reported and
never filled in. Nothing is judged: a series is named by how it was taken ("Side view · T2"), not by what it shows.

Newer scanners put a whole series in one file, each frame saying where it lies: those frames are slices like any
other. A file of frames that don't say where they lie is a clip (an ultrasound, an angiogram run), played as recorded.
Discs also carry documents in DICOM: PDFs, the radiologist's report as structured text, a 3D model."""

from __future__ import annotations

import io
import re
import struct
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import TYPE_CHECKING, Any, BinaryIO, Callable, Iterable, Iterator, Optional

import numpy as np

if TYPE_CHECKING:
    from pydicom.dataset import Dataset

# Kinds of series. The viewer opens each in the view that fits it.
VOLUME, SLAB, PROJECTION, CINE, LOCALIZER, DOCUMENT, DOSE, OTHER = "volume", "slab", "projection", "cine", "localizer", "document", "dose", "other"
REPORT, MODEL = "report", "model"               # a report written as structured text; a 3D model (a surface, not slices)
SHOWN = (VOLUME, SLAB, PROJECTION, CINE, MODEL)  # what the series rail lists; the rest is filed on the study
STACKS = (VOLUME, SLAB)                          # kinds with a volume file
PICTURES = (PROJECTION, LOCALIZER, DOCUMENT, DOSE)   # kinds kept as one picture per image (a localizer is a few views in different directions)

MEDIA_DIRECTORY = "1.2.840.10008.1.3.10"         # DICOMDIR: the disc's own index, not an image
SECONDARY_CAPTURE = "1.2.840.10008.5.1.4.1.1.7"  # and .1 to .4 after it: the same, with many frames
# Documents a disc carries inside DICOM files, by kind of file. A PDF's pages are shown; a model is turned in 3D.
ENCAPSULATED = {"1.2.840.10008.5.1.4.1.1.104.1": "application/pdf", "1.2.840.10008.5.1.4.1.1.104.2": "text/xml",
                "1.2.840.10008.5.1.4.1.1.104.3": "model/stl", "1.2.840.10008.5.1.4.1.1.104.4": "model/obj",
                "1.2.840.10008.5.1.4.1.1.104.5": "model/mtl"}
STRUCTURED = "1.2.840.10008.5.1.4.1.1.88."       # structured reports: a radiologist's report, measurements, a dose record
DOSE_RECORDS = {"1.2.840.10008.5.1.4.1.1.88.67", "1.2.840.10008.5.1.4.1.1.88.68", "1.2.840.10008.5.1.4.1.1.88.73",
                "1.2.840.10008.5.1.4.1.1.88.74", "1.2.840.10008.5.1.4.1.1.88.75", "1.2.840.10008.5.1.4.1.1.88.76"}
KEY_IMAGES = "1.2.840.10008.5.1.4.1.1.88.59"     # a note of which images someone marked: nothing to read on its own
PER_FRAME, SHARED = "PerFrameFunctionalGroupsSequence", "SharedFunctionalGroupsSequence"
FLAT_MODALITIES = {"CR", "DX", "MG", "XA", "RF", "IO", "PX", "DXA", "BMD", "XC", "OP", "ES", "SM", "GM"}   # one picture, not a stack
MODALITY_NAMES = {"CT": "CT", "MR": "MRI", "CR": "X-ray", "DX": "X-ray", "MG": "Mammogram", "US": "Ultrasound", "PT": "PET", "NM": "Nuclear medicine",
                  "XA": "Angiogram", "RF": "Fluoroscopy", "IO": "Dental X-ray", "PX": "Dental X-ray", "DXA": "Bone density", "BMD": "Bone density",
                  "OP": "Eye photograph", "OCT": "OCT", "ES": "Endoscopy", "XC": "Photograph"}
# A volume is many thin slices close together; anything sparser is a slab, which 3D would show as a broken block.
VOLUME_MIN_SLICES, VOLUME_MAX_SPACING_MM = 30, 3.05       # 3 mm, and what scanners' rounding adds to it
ONE_WAY = 0.99985                   # two slices lie the same way within a degree: more is an angle someone chose
# How a kept series is read from its files. A series read an older way is read again, once, in the background (imaging_again).
READING = 2                         # 2: every angle of a series, the brightness of its middle slices, and what each picture is of
POSTER_SIDE = 512
CLIP_SIDE = 1024                    # a clip's frames are kept at most this size: what a screen plays smoothly
MAX_PAGES = 2000                    # pictures kept for one series; the originals hold any beyond
MAX_CLIP_FRAMES = 3000
# The largest volume built in memory (as 16-bit numbers): a series beyond it keeps its originals and shows no viewer.
MAX_VOLUME_BYTES = 768 * 1024 * 1024


@dataclass
class Instance:
    """One DICOM file, by its header."""
    name: str                      # where it sat in the upload: a path in the zip, or the file's name
    header: Dataset
    size: int
    key: str = ""                  # how the import finds its bytes again (the name, unless that's taken)
    frame: Optional[int] = None    # one frame of a file that holds many, each saying where it lies
    guessed: bool = False          # where the frame lies was worked out from a step between slices, not written for it

    @property
    def study_uid(self) -> str: return str(self.header.get("StudyInstanceUID", ""))
    @property
    def series_uid(self) -> str: return str(self.header.get("SeriesInstanceUID", ""))
    @property
    def sop_uid(self) -> str: return str(self.header.get("SOPInstanceUID", ""))


def _bare(head: bytes) -> bool:
    """A DICOM file written without its 128-byte start and "DICM", as older discs and some exports have them: it opens
    straight with a tag of the groups every such file starts with. Reading it settles whether it really is one."""
    if len(head) < 8:
        return False
    group, element = struct.unpack("<HH", head[:4])
    return group in (0x0002, 0x0008) and element <= 0x0020


def looks_like_dicom(head: bytes) -> bool:
    """Whether a file starts the way a DICOM file does: 128 bytes of anything, then "DICM"."""
    return (len(head) >= 132 and head[128:132] == b"DICM") or _bare(head)


@lru_cache(maxsize=1)
def _pydicom() -> Any:
    """What reads the files, loaded with the first one: it takes 85 MB of memory, as much as everything else together, and
    most servers never hold a scan."""
    from app.services import gdcm_runtime  # noqa: F401 - before pydicom
    import pydicom
    import pydicom.uid
    return pydicom


def open_file(data: bytes) -> Dataset:
    """A whole DICOM file, pixels and all, ready to decode."""
    library = _pydicom()
    if data[128:132] == b"DICM":
        return library.dcmread(io.BytesIO(data))
    ds = library.dcmread(io.BytesIO(data), force=True)
    if "TransferSyntaxUID" not in ds.file_meta:       # no header to say how it was written: as it was read
        implicit = ds.original_encoding[0] if ds.original_encoding[0] is not None else True
        ds.file_meta.TransferSyntaxUID = library.uid.ImplicitVRLittleEndian if implicit else library.uid.ExplicitVRLittleEndian
    return ds


def read_header(source: BinaryIO, name: str = "", size: int = 0) -> Optional[Instance]:
    """The file's header without its pixels, or None when it isn't an image to keep (not DICOM, or the disc's index)."""
    library = _pydicom()        # not below: a library that can't be loaded isn't a damaged file
    try:
        start = source.read(132)
        source.seek(0)
        header = library.dcmread(source, stop_before_pixels=True, force=start[128:132] != b"DICM")
        # Values are read when first used, so one a scanner wrote wrong ("x8" for a number) would break whatever used it
        # later. Read them all now and drop the ones that don't make sense: the image is still kept.
        for tag in list(header.keys()):
            try:
                element = header[tag]
                if element.VR in ("IS", "DS") and element.value not in (None, ""):
                    for value in element.value if element.VM > 1 else [element.value]:
                        int(value) if element.VR == "IS" else float(value)
            except Exception:  # noqa: BLE001
                del header[tag]
    except Exception:  # noqa: BLE001 - a damaged file is one to leave out, whatever broke in it
        return None
    header.buffer = None            # the bytes it was read from: held for every image of a disc, they add up to gigabytes
    if str(getattr(header.file_meta, "MediaStorageSOPClassUID", "")) == MEDIA_DIRECTORY:
        return None
    if not header.get("StudyInstanceUID") or not header.get("SeriesInstanceUID") or not header.get("SOPInstanceUID"):
        return None
    return Instance(name=name, header=header, size=size, key=name)


def frame_count(ds: Dataset) -> int:
    try:
        return max(1, int(ds.get("NumberOfFrames") or 1))
    except (TypeError, ValueError):
        return 1


def cut_short(ds: Dataset) -> bool:
    """Whether a header read from the start of a file stopped inside its frames' list: the rest is further in."""
    per = ds.get(PER_FRAME)
    return per is not None and len(per) < frame_count(ds)


def _flattened(ds: Dataset, groups: list[Optional[Dataset]], frame: int) -> Dataset:
    """One frame's header, as if it were a file of its own: the file's own values, then what all frames share, then
    what this one says (where it lies, its scaling, its brightness)."""
    header = _pydicom().Dataset()
    for element in ds:
        if element.keyword not in (PER_FRAME, SHARED):
            header.add(element)
    for group in groups:
        for macro in group or []:
            if macro.VR == "SQ" and macro.value:
                for element in macro.value[0]:
                    if element.VR != "SQ":
                        header.add(element)
    header.InstanceNumber = int(ds.get("InstanceNumber") or 0) * 1_000_000 + frame + 1
    return header


def _placed_frames(instance: Instance) -> Optional[list[Instance]]:
    """A file's frames as slices, when each says where it lies (or the file gives one place and a step between them)."""
    ds = instance.header
    count = frame_count(ds)
    if count < 2 or int(ds.get("SamplesPerPixel") or 1) > 1:
        return None
    shared = (ds.get(SHARED) or [None])[0]
    per = ds.get(PER_FRAME)
    if per is not None:
        if len(per) != count:
            return None
        frames = [Instance(name=instance.name, header=_flattened(ds, [shared, per[k]], k), size=instance.size, key=instance.key, frame=k)
                  for k in range(count)]
        return frames if all(_normal(f.header) is not None and _position(f.header) is not None for f in frames) else None
    # Nuclear medicine and some older files: the first frame's place and orientation, and the step to the next.
    image_type = {str(v).upper() for v in ds.get("ImageType") or []}
    if text(ds, "Modality") == "NM" and not ({"RECON TOMO", "RECON GATED TOMO"} & image_type):
        return None
    detector = (ds.get("DetectorInformationSequence") or [None])[0]
    orientation = ds.get("ImageOrientationPatient") or (detector.get("ImageOrientationPatient") if detector else None)
    position = ds.get("ImagePositionPatient") or (detector.get("ImagePositionPatient") if detector else None)
    try:
        step = float(ds.get("SpacingBetweenSlices") or ds.get("SliceThickness") or 0)
    except (TypeError, ValueError):
        step = 0.0
    if not orientation or len(orientation) != 6 or not position or len(position) != 3 or step <= 0:
        return None
    row, col = np.array(orientation[:3], float), np.array(orientation[3:], float)
    normal = np.cross(row, col)
    if np.linalg.norm(normal) < 1e-6:
        return None
    normal /= np.linalg.norm(normal)
    frames = []
    for k in range(count):
        header = _flattened(ds, [], k)
        header.ImageOrientationPatient = [float(v) for v in orientation]
        header.ImagePositionPatient = [float(v) for v in np.array(position, float) + normal * step * k]
        frames.append(Instance(name=instance.name, header=header, size=instance.size, key=instance.key, frame=k, guessed=True))
    return frames


def frames_of(instances: list[Instance]) -> list[Instance]:
    """The series with each file of placed frames opened out into its frames. Files of one picture stay as they are."""
    out: list[Instance] = []
    for instance in instances:
        out.extend(_placed_frames(instance) or [instance])
    return out


def is_clip(ds: Dataset) -> bool:
    """Frames that play one after another. A nuclear medicine file of a few views (front and back of a bone scan) is pictures."""
    if frame_count(ds) < 2:
        return False
    image_type = {str(v).upper() for v in ds.get("ImageType") or []}
    return not (text(ds, "Modality") == "NM" and {"STATIC", "WHOLE BODY"} & image_type)


def frame_rate(ds: Dataset) -> float:
    """Frames a second, as recorded. Fifteen when the file doesn't say."""
    for tag in ("RecommendedDisplayFrameRate", "CineRate"):
        try:
            if (rate := float(ds.get(tag) or 0)) > 0:
                return min(rate, 120.0)
        except (TypeError, ValueError):
            pass
    try:
        if (ms := float(ds.get("FrameTime") or 0)) > 0:
            return min(1000.0 / ms, 120.0)
        times = [float(v) for v in ds.get("FrameTimeVector") or []][1:]
        if times and (ms := sum(times) / len(times)) > 0:
            return min(1000.0 / ms, 120.0)
    except (TypeError, ValueError):
        pass
    return 15.0


# ---------------------------------------------------------------- what a study and a series are

def text(ds: Dataset, tag: str) -> str:
    value = ds.get(tag)
    return "" if value is None else str(value).strip()


def person_name(ds: Dataset) -> str:
    """The name in the files, as "Given Family": DICOM writes FAMILY^GIVEN^MIDDLE."""
    parts = [p.strip() for p in text(ds, "PatientName").split("^")]
    family, given = (parts + ["", ""])[:2]
    return " ".join(p for p in (given, family) if p).title()


def person_names(ds: Dataset) -> list[str]:
    """Every name in the files, family, given and middle alike: people go by any of them."""
    return sorted(set(re.findall(r"[^\W\d_]{2,}", text(ds, "PatientName").lower())))


def iso_date(value: str) -> Optional[str]:
    return f"{value[:4]}-{value[4:6]}-{value[6:8]}" if re.fullmatch(r"\d{8}", value or "") else None


def description_of(ds: Dataset) -> Optional[str]:
    """What the scanner or the hospital called the study: None where it only says that nobody did."""
    said = text(ds, "StudyDescription")
    return None if re.sub(r"[^a-z]+", " ", said.lower()).strip() in ("", "no study description", "no description", "none", "unknown", "n a", "na") else said


def study_facts(instances: list[Instance]) -> dict:
    """What the files say about the study as a whole."""
    first = instances[0].header
    # Kinds of scan, not of the papers and settings that come with one: a report, a PDF, viewer settings, a registration.
    modalities = sorted({text(i.header, "Modality") for i in instances} - {"", "PR", "SR", "KO", "OT", "SC", "DOC", "REG", "SEG", "RWV", "PLAN"})
    return {"study_uid": instances[0].study_uid, "accession": text(first, "AccessionNumber") or None,
            "date": iso_date(text(first, "StudyDate")) or iso_date(text(first, "SeriesDate")) or iso_date(text(first, "ContentDate")),
            "time": text(first, "StudyTime")[:6] or None, "description": description_of(first),
            "place": text(first, "InstitutionName") or None, "modalities": modalities,
            "person": {"name": person_name(first) or None, "names": person_names(first), "birth_date": iso_date(text(first, "PatientBirthDate")), "sex": text(first, "PatientSex") or None}}


def _has_pixels(ds: Dataset) -> bool:
    return bool(ds.get("Rows")) and bool(ds.get("Columns"))


def _normal(ds: Dataset) -> Optional[np.ndarray]:
    orientation = ds.get("ImageOrientationPatient")
    if not orientation or len(orientation) != 6:
        return None
    row, col = np.array(orientation[:3], float), np.array(orientation[3:], float)
    normal = np.cross(row, col)
    length = np.linalg.norm(normal)
    return normal / length if length > 1e-6 else None


def _position(ds: Dataset) -> Optional[np.ndarray]:
    position = ds.get("ImagePositionPatient")
    return np.array(position, float) if position and len(position) == 3 else None


@dataclass
class Stack:
    """A series' slices in the order they lie in the body."""
    slices: list[Instance]
    spacing: float                                   # millimetres between neighbours, along the slices' normal
    missing: int = 0                                 # slices that should lie in the gaps found
    repeats: int = 0                                 # extra images at a place already filled (other phases or echoes), left out
    notes: list[str] = field(default_factory=list)


def stack_of(instances: list[Instance]) -> Optional[Stack]:
    """The series as a stack of parallel slices, the most there are one way, or None when it isn't one (no positions, or a
    single image)."""
    return next(iter(stacks_of(instances)), None)


def stacks_of(instances: list[Instance]) -> list[Stack]:
    """A series' slices as stacks of parallel ones, the largest first. A back's cross-sections are often two or three
    stacks in one series, each along its own discs. One image on its own, turned another way or of another size (a scout
    mixed into the series), is in none of them."""
    groups: list[tuple[tuple[int, int], np.ndarray, list[tuple[Instance, np.ndarray]]]] = []
    for instance in instances:
        header = instance.header
        normal, position = (_normal(header), _position(header)) if _has_pixels(header) else (None, None)
        if normal is None or position is None:
            continue
        size = (int(header.Rows), int(header.Columns))
        group = next((g for g in groups if g[0] == size and float(np.dot(g[1], normal)) >= ONE_WAY), None)
        if group is None:
            groups.append(group := (size, normal, []))
        group[2].append((instance, position))
    return [stack for _, normal, items in sorted(groups, key=lambda g: -len(g[2])) if (stack := _stacked(items, normal))]


def same_way(a: Stack, b: Stack) -> bool:
    """Whether two stacks are slices of one size that lie one way."""
    one, other = a.slices[0].header, b.slices[0].header
    ways = _normal(one), _normal(other)
    return ((one.Rows, one.Columns) == (other.Rows, other.Columns) and ways[0] is not None and ways[1] is not None
            and float(np.dot(ways[0], ways[1])) >= ONE_WAY)


def _stacked(items: list[tuple[Instance, np.ndarray]], normal: np.ndarray) -> Optional[Stack]:
    """Parallel images in the order they lie in, one at each place."""
    along = sorted(((float(np.dot(p, normal)), int(i.header.get("InstanceNumber") or 0), i) for i, p in items), key=lambda t: (t[0], t[1]))
    slices, places, repeats = [], [], 0
    for place, _, instance in along:
        if places and abs(place - places[-1]) < 1e-3:
            repeats += 1
            continue
        slices.append(instance)
        places.append(place)
    if len(slices) < 2:
        return None
    steps = np.diff(places)
    spacing = float(np.median(steps))
    missing = int(sum(round(step / spacing) - 1 for step in steps if step > spacing * 1.5)) if spacing > 0 else 0
    return Stack(slices=slices, spacing=spacing, missing=missing, repeats=repeats)


def classify(instances: list[Instance], stack: Optional[Stack]) -> str:
    """`instances` as frames_of gives them."""
    first = instances[0].header
    sop, modality = str(first.get("SOPClassUID", "")), text(first, "Modality")
    described = text(first, "SeriesDescription").lower()
    image_type = [str(v).upper() for v in (first.get("ImageType") or [])]
    if sop in ENCAPSULATED:
        return {"application/pdf": DOCUMENT, "text/xml": REPORT, "model/stl": MODEL, "model/obj": MODEL}.get(ENCAPSULATED[sop], OTHER)
    if sop.startswith(STRUCTURED):
        return DOSE if sop in DOSE_RECORDS else OTHER if sop == KEY_IMAGES else REPORT
    if not any(_has_pixels(i.header) for i in instances):
        return OTHER                                  # presentation states and the like: settings for another viewer
    placed = any(i.frame is not None for i in instances)
    if "dose" in described or (sop == SECONDARY_CAPTURE and "SCREEN SAVE" in image_type):
        return DOSE
    if not placed and (sop == SECONDARY_CAPTURE or sop.startswith(SECONDARY_CAPTURE + ".") or modality in ("OT", "SC", "DOC")):
        return DOCUMENT
    if "LOCALIZER" in image_type or re.search(r"\b(scout|localizer|localiser|topogram|surview|scanogram)\b", described):
        return LOCALIZER
    if any(is_clip(i.header) for i in instances if i.frame is None):
        return CINE
    if any(int(i.header.get("SamplesPerPixel") or 1) > 1 for i in instances):
        return PROJECTION                             # colour: kept as pictures, which keep it
    if modality in FLAT_MODALITIES or stack is None:
        return PROJECTION
    if any(i.guessed for i in stack.slices) or stack.missing:
        # Where its slices lie was worked out, or some are missing: drawn as they are, not cut the other ways or shown in 3D,
        # where the gap would stretch everything past it. Bringing the missing images in later makes it whole again.
        return SLAB
    if len(stack.slices) >= VOLUME_MIN_SLICES and stack.spacing <= VOLUME_MAX_SPACING_MM:
        return VOLUME
    return SLAB


def order_of(instances: list[Instance], stack: Optional[Stack] = None) -> list[tuple[tuple[str, Optional[int]], Optional[float]]]:
    """A series' images in the order the viewer counts them: each one's id and frame, and for a slice where it lies along
    the stack, in millimetres. `stack` is one of its angles, in place of the largest."""
    frames = frames_of(instances)
    stack = stack or stack_of(frames)
    kind = classify(frames, stack)
    if stack and kind in STACKS:
        normal = _normal(stack.slices[0].header)
        return [((i.sop_uid, i.frame), float(np.dot(_position(i.header), normal))) for i in stack.slices]
    out: list[tuple[tuple[str, Optional[int]], Optional[float]]] = []
    for i in sorted(instances, key=lambda i: int(i.header.get("InstanceNumber") or 0)):
        whole = kind == CINE and is_clip(i.header)          # a clip counts once, a file of several pictures once for each
        out += [((i.sop_uid, k), None) for k in range(1 if whole else frame_count(i.header))]
    return out


PLANES = {0: "sagittal", 1: "coronal", 2: "axial"}
PLANE_WORDS = {"sagittal": "Side view", "coronal": "Front view", "axial": "Cross-section"}
VIEW_WORDS = [(r"\b(lat|lateral)\b", "Side view"), (r"\b(ap|pa)\b", "Front view"), (r"\bobl(ique)?\b", "Angled view"),
              (r"\bodontoid\b", "Open-mouth view"), (r"\bflex(ion)?\b", "Bent forward"), (r"\bext(ension)?\b", "Bent back"),
              (r"\bsunrise|skyline|merchant\b", "Kneecap view"), (r"\bmlo\b", "Angled view"), (r"\bcc\b", "Top view")]
MR_WORDS = [(r"stir", "STIR"), (r"t1\W*flair", "T1"), (r"flair", "FLAIR"), (r"dwi|diffusion", "Diffusion"), (r"adc", "ADC"), (r"t2\s*\*|merge|gre|swi|medic", "T2*"),
            (r"\bpd\b|proton", "PD"), (r"t1", "T1"), (r"t2", "T2")]


def _titled(said: str) -> str:
    """What a scanner wrote in capitals, as a name: "US RENAL COMPLETE" as "US Renal Complete"."""
    return re.sub(r"\b(us|ct|mri?|ap|pa|iv|nm|pet)\b", lambda m: m[0].upper(), said.title(), flags=re.IGNORECASE)


def _spelled(said: str) -> str:
    """What a scanner wrote, for finding words in: "Chest a.p." as "chest ap"."""
    return re.sub(r"\b([a-z])\.\s?([a-z])\b\.?", r"\1\2", (said or "").lower())


def plane_of(ds: Dataset) -> Optional[str]:
    normal = _normal(ds)
    return PLANES[int(np.argmax(np.abs(normal)))] if normal is not None else None


def plain_name(instances: list[Instance], kind: str) -> str:
    """The series in plain words, by how it was taken. The scanner's own name is kept beside it."""
    first = instances[0].header
    described, modality = text(first, "SeriesDescription"), text(first, "Modality")
    low = described.lower()
    if kind == DOSE:
        return "Dose report"
    if kind == DOCUMENT:
        return text(first, "DocumentTitle")[:80] or ("Document" if str(first.get("SOPClassUID", "")) in ENCAPSULATED else "Paperwork")
    if kind == REPORT:
        return text(first, "DocumentTitle")[:80] or _code(first.get("ConceptNameCodeSequence")) or "Report"
    if kind == MODEL:
        return text(first, "DocumentTitle")[:80] or "3D model"
    if kind == LOCALIZER:
        return "Positioning image"
    if kind == OTHER:
        return "Viewer settings" if modality == "PR" else "Other file"
    if kind == CINE:
        clips = sum(1 for i in instances if is_clip(i.header))
        return _titled(described) if described else f"{MODALITY_NAMES.get(modality, 'Image')} {'clips' if clips > 1 else 'clip'}"
    if kind == PROJECTION:
        said = " | ".join(dict.fromkeys([_spelled(described), *(_spelled(text(i.header, "ViewPosition")) for i in instances)]))
        views = [word for pattern, word in VIEW_WORDS if re.search(pattern, said)]
        if {"Front view", "Side view"} <= set(views):
            return "Front and side views"
        if views:
            return views[0]
        described = re.sub(r"^[A-Z] (?=\w{3})", "", described)         # the stand or table it was taken at: "W Chest"
        return _titled(described) if described else MODALITY_NAMES.get(modality, "Image")
    words = [PLANE_WORDS.get(plane_of(first) or "", "Images")]
    if modality == "MR":
        fat = "fat-suppressed" if re.search(r"fs\b|fat\s*sat|fatsat", low) and "stir" not in low else ""
        for pattern, word in MR_WORDS:
            if re.search(pattern, low):
                words.append(f"{word}{', ' + fat if fat else ''}")
                break
    elif modality == "CT":
        kernel = text(first, "ConvolutionKernel").lower()
        if re.search(r"bone|boneplus|edge|sharp|\bb[6-9]\d", f"{low} {kernel}"):
            words.append("Bone detail")
        elif re.search(r"lung", f"{low} {kernel}"):
            words.append("Lung detail")
        else:
            words.append("Soft tissue")
        if re.search(r"\b(c\+|contrast|post|w/c|with c)\b", low) and "non" not in low and "without" not in low:
            words.append("with contrast")
    return " · ".join(words)


# The app's body areas, head to foot, then the limbs. A study's area is suggested from the files and confirmed by the
# person: the tag is wrong often enough (about one image in six, in published audits) that it's never taken as settled.
BODY_AREAS = [("head", "Head"), ("face", "Face and jaw"), ("neck", "Neck"), ("chest", "Chest"), ("breast", "Breast"), ("heart", "Heart"),
              ("upper_back", "Upper back"), ("abdomen", "Abdomen"), ("lower_back", "Lower back"), ("pelvis", "Pelvis"), ("shoulder", "Shoulder"),
              ("arm", "Upper arm"), ("elbow", "Elbow"), ("forearm", "Forearm"), ("wrist", "Wrist"), ("hand", "Hand"), ("hip", "Hip"),
              ("thigh", "Thigh"), ("knee", "Knee"), ("leg", "Lower leg"), ("ankle", "Ankle"), ("foot", "Foot"), ("whole_body", "Whole body")]
SIDED_AREAS = {"breast", "shoulder", "arm", "elbow", "forearm", "wrist", "hand", "hip", "thigh", "knee", "leg", "ankle", "foot"}
AREA_WORDS = [  # first match wins, so the specific comes before the general
    ("neck", r"c[\s_-]?spine|cspine|cervical|c_sp|\bneck\b|thyroid|carotid|larynx|soft tissue neck"),
    ("upper_back", r"t[\s_-]?spine|tspine|thoracic spine|dorsal spine|t_sp"),
    ("lower_back", r"l[\s_-]?spine|lspine|lumbar|lumbosacral|sacrum|coccyx|l_sp"),
    ("face", r"\bface|facial|sinus|orbit|mandible|jaw|tmj|dental|teeth|maxill|\bnasal"),
    ("head", r"\bhead\b|brain|skull|cranial|cranium|iac\b|pituitary|\bneuro"),
    ("breast", r"breast|mammo"), ("heart", r"heart|cardiac|coronary|\becho"),
    ("chest", r"chest|thorax|lung|\brib|sternum|clavicle|pulmon"),
    ("abdomen", r"abdomen|abdominal|liver|kidney|renal|pancrea|spleen|gallbladder|\bkub\b|enterography|\babd\b"),
    ("pelvis", r"pelvi|bladder|prostate|uter|ovar|sacroiliac|\bsi joint"),
    ("shoulder", r"shoulder|scapula|humeral head"), ("elbow", r"elbow"), ("wrist", r"wrist"), ("hand", r"\bhand|finger|thumb"),
    ("forearm", r"forearm|radius|ulna"), ("arm", r"humerus|upper arm|\barm\b"),
    ("hip", r"\bhips?\b"), ("knee", r"knee|patella"), ("ankle", r"ankle"), ("foot", r"\bfoot|\bfeet|\btoe|calcaneus|heel"),
    ("thigh", r"femur|thigh"), ("leg", r"tibia|fibula|tib\W{0,3}fib|lower leg|\bcalf|\bleg\b"),
    ("whole_body", r"whole body|wholebody|total body|(?:skeletal|bone|osseous) survey|\bpet\b"),
]


MIXED = 4                           # this many parts of the body in one study is the whole of it: a survey from head to shin


def _areas_in(instances: list[Instance]) -> list[str]:
    """The part of the body each series says it's of, for those that say."""
    firsts = {i.series_uid: i.header for i in reversed(instances)}
    return [area for area in (_area_of_header(ds) for ds in firsts.values()) if area]


def _area_of_header(ds: Dataset) -> Optional[str]:
    return area_of_text(text(ds, "SeriesDescription")) or area_of_text(text(ds, "BodyPartExamined"))


def suggest_area(instances: list[Instance]) -> Optional[str]:
    """The part of the body a study is of: what the study is called, else what its series say. Where they say different
    parts, the one most of them say, or the whole body when there are many. None when that leaves it open."""
    named, said = area_of_text(text(instances[0].header, "StudyDescription")), _areas_in(instances)
    if named or not said:
        return named
    parts = {area: said.count(area) for area in said}
    if len(parts) >= MIXED:
        return "whole_body"
    most = max(parts, key=lambda area: parts[area])
    return most if parts[most] * 2 > len(said) else None


def area_is_certain(instances: list[Instance], area: Optional[str], side: Optional[str]) -> bool:
    """Whether the files leave nothing to ask about the part of the body: the study's name says it, every series that says
    one says the same, and the side is there for a part that has two."""
    return bool(area) and area_of_text(text(instances[0].header, "StudyDescription")) == area and set(_areas_in(instances)) == {area} \
        and (area not in SIDED_AREAS or bool(side))


def area_of_text(said: str) -> Optional[str]:
    """The body area a name speaks of ("CT HEAD WO CONTRAST"), for matching a report to its images."""
    said = (said or "").lower().replace("_", " ")
    return next((area for area, pattern in AREA_WORDS if re.search(pattern, said)), None)


MODALITY_WORDS = {"CT": r"\bct\b|\bcta\b|computed tomograph|cat scan", "MR": r"\bmr[ia]?\b|magnetic resonance",
                  "CR": r"x-?ray|\bxr\b|radiograph|\b\d\s*(?:or more\s*)?v(?:ie)?ws?\b", "DX": r"x-?ray|\bxr\b|radiograph|\b\d\s*(?:or more\s*)?v(?:ie)?ws?\b",
                  "US": r"ultrasound|sonogra|\bus\b|doppler|\becho", "MG": r"mammo", "PT": r"\bpet\b", "NM": r"nuclear|scintigra|\bnm\b|bone scan",
                  "XA": r"angiogra", "RF": r"fluoro"}


def speaks_of(said: str, modalities: list[str]) -> bool:
    """Whether a report's name is about this kind of scan."""
    said = (said or "").lower()
    return any(re.search(MODALITY_WORDS[m], said) for m in modalities if m in MODALITY_WORDS)


def suggest_side(instances: list[Instance]) -> Optional[str]:
    """Left or right, only when the files say so in a tag or a whole word. Never guessed from the picture."""
    sides = set()
    for i in instances:
        for tag in ("ImageLaterality", "Laterality", "FrameLaterality"):
            value = text(i.header, tag).upper()
            if value in ("L", "R"):
                sides.add(value)
    if not sides:
        said = f" {text(instances[0].header, 'StudyDescription')} {text(instances[0].header, 'SeriesDescription')} ".lower()
        sides = {s for s, pattern in (("L", r"\b(left|lt)\b"), ("R", r"\b(right|rt)\b")) if re.search(pattern, said)}
    return {"L": "left", "R": "right"}.get(next(iter(sides))) if len(sides) == 1 else None


# ---------------------------------------------------------------- pixels

CT_WIDEST, CT_SOFT_TISSUE = 4096, (-160.0, 240.0)      # in CT numbers: air is -1000, water 0, the densest bone about 3000


def _window(ds: Dataset) -> Optional[tuple[float, float]]:
    """The brightness range the scanner suggested, as (low, high), in the units the pixels end up in."""
    center, width = ds.get("WindowCenter"), ds.get("WindowWidth")
    try:
        center = float(center[0] if hasattr(center, "__len__") and not isinstance(center, str) else center)
        width = float(width[0] if hasattr(width, "__len__") and not isinstance(width, str) else width)
    except (TypeError, ValueError, IndexError):
        return None
    if width > CT_WIDEST and text(ds, "Modality") == "CT":
        return CT_SOFT_TISSUE                         # wider than all there is to see in a CT: the picture would be black
    return (center - width / 2, center + width / 2) if width > 0 else None


def window_of(stack: Stack) -> Optional[tuple[float, float]]:
    """The brightness range for a whole stack: the middle one of those its middle third suggests. An MRI's slices each
    suggest their own, and the first, at the edge of the body, asks for one that washes the rest out."""
    count = len(stack.slices)
    middle = stack.slices[count // 3:count - count // 3]
    found = [w for w in (_window(i.header) for i in middle) if w] or [w for w in (_window(i.header) for i in stack.slices) if w]
    if not found:
        return None
    low, high = (float(v) for v in np.median(np.array(found), axis=0))
    return (low, high) if high > low else found[len(found) // 2]


def _spread(array: np.ndarray) -> tuple[float, float]:
    """A brightness range from the pixels themselves, for images that suggest none."""
    sample = array[:: max(1, array.shape[0] // 64)] if array.ndim == 3 else array
    low, high = np.percentile(sample, [0.5, 99.7])
    return (float(low), float(high)) if high > low else (float(array.min()), float(array.max()) + 1.0)


def _array(ds: Dataset, frame: Optional[int] = None) -> np.ndarray:
    """One frame's pixels, decoding only that frame: a file of a thousand frames is never opened out whole. Colour comes
    out as red, green and blue whatever the file stored it as."""
    if frame is None and frame_count(ds) == 1:
        return ds.pixel_array
    from pydicom.pixels import pixel_array
    return pixel_array(ds, index=frame or 0)


def _scaling(header: Dataset) -> tuple[float, float]:
    try:
        return float(header.get("RescaleSlope") or 1), float(header.get("RescaleIntercept") or 0)
    except (TypeError, ValueError):
        return 1.0, 0.0


def _raw_frame(pixels_of, instance: Instance) -> tuple[np.ndarray, float, float]:
    """One slice as stored, with the scaling that turns it into the units the scanner meant (CT numbers). A frame's own
    scaling is in its own header."""
    array = _array(pixels_of(instance), instance.frame)
    return (array if array.ndim == 2 else array[..., 0]), *_scaling(instance.header)


def build_volume(stack: Stack, pixels_of) -> tuple[np.ndarray, np.ndarray, Optional[tuple[float, float]]]:
    """The stack as one block of numbers [slice, row, column], where it sits in the body, and its suggested brightness
    range. `pixels_of(instance)` reads a file with its pixels. Whole numbers stay 16-bit; anything else becomes 32-bit
    fractions (PET, some MRI maps). The slices go into one block as they were stored, and once the block's type is known
    each is scaled where it is: a large CT is never held twice."""
    first = stack.slices[0].header
    rows, cols, count = int(first.Rows), int(first.Columns), len(stack.slices)
    if rows * cols * count * 2 > MAX_VOLUME_BYTES:
        raise ValueError("too large to build")
    stored: Any = None
    apart: dict[int, np.ndarray] = {}           # slices stored in another kind of number than the first
    scaling: list[tuple[float, float]] = []
    low, high, whole = float("inf"), float("-inf"), True
    for index, instance in enumerate(stack.slices):
        frame, slope, intercept = _raw_frame(pixels_of, instance)
        if frame.shape != (rows, cols):
            raise ValueError("slices of different sizes")
        if stored is None:
            stored = np.empty((count, rows, cols), frame.dtype)
        if frame.dtype == stored.dtype:
            stored[index] = frame
        else:
            apart[index] = frame
        scaling.append((slope, intercept))
        ends = (float(frame.min()) * slope + intercept, float(frame.max()) * slope + intercept)
        low, high = min(low, *ends), max(high, *ends)
        whole = whole and bool((np.issubdtype(frame.dtype, np.integer) or np.all(np.mod(frame[::8, ::8], 1) == 0))
                               and slope == int(slope) and intercept == int(intercept))
    kind = (np.int16 if low >= -32768 and high <= 32767 else np.uint16 if low >= 0 and high <= 65535 else np.float32) if whole else np.float32
    flip = text(first, "PhotometricInterpretation") == "MONOCHROME1"     # stored white-on-black reversed: turn it the usual way
    volume = stored.view(kind) if stored.dtype.itemsize == np.dtype(kind).itemsize else np.empty((count, rows, cols), kind)
    for index, (slope, intercept) in enumerate(scaling):
        array = apart.pop(index, stored[index])
        values = array.astype(np.float32) * slope + intercept if (slope != 1 or intercept != 0 or flip) else array
        volume[index] = (low + high - values) if flip else values

    # Where the block sits: a column step, a row step, and the step from the first slice to the last. Taking the last
    # from the slices' real positions (not their thickness) is what keeps a tilted head CT from leaning.
    row_dir, col_dir = np.array(first.ImageOrientationPatient[:3], float), np.array(first.ImageOrientationPatient[3:], float)
    spacing = [float(v) for v in (first.get("PixelSpacing") or first.get("ImagerPixelSpacing") or [1, 1])]
    start, end = _position(first), _position(stack.slices[-1].header)
    affine = np.eye(4)
    affine[:3, 0], affine[:3, 1] = row_dir * spacing[1], col_dir * spacing[0]
    affine[:3, 2], affine[:3, 3] = (end - start) / (count - 1), start
    affine[:2] *= -1                                    # DICOM counts toward the left and the back; NIfTI toward the right and the front
    return volume, affine, window_of(stack)


NIFTI_KINDS = {np.dtype("int16"): (4, 16), np.dtype("uint16"): (512, 16), np.dtype("uint8"): (2, 8), np.dtype("float32"): (16, 32)}


def nifti(volume: np.ndarray, affine: np.ndarray, window: Optional[tuple[float, float]] = None) -> bytes:
    """The block as a NIfTI-1 file, the plain format the viewer reads: a 352-byte header, then the numbers."""
    header, numbers = nifti_parts(volume, affine, window)
    return header + numbers.tobytes()


def nifti_parts(volume: np.ndarray, affine: np.ndarray, window: Optional[tuple[float, float]] = None) -> tuple[bytes, np.ndarray]:
    """A NIfTI-1 file as its header and its numbers, for writing out without first copying the numbers into one string."""
    code, bits = NIFTI_KINDS[volume.dtype]
    count, rows, cols = volume.shape
    steps = [float(np.linalg.norm(affine[:3, k])) or 1.0 for k in range(3)]
    header = bytearray(348)
    struct.pack_into("<i", header, 0, 348)
    struct.pack_into("<8h", header, 40, 3, cols, rows, count, 1, 1, 1, 1)
    struct.pack_into("<hh", header, 70, code, bits)
    struct.pack_into("<8f", header, 76, 1, *steps, 1, 1, 1, 1)
    struct.pack_into("<f", header, 108, 352)
    struct.pack_into("<ff", header, 112, 1.0, 0.0)
    header[123] = 2                                                # millimetres
    if window:
        struct.pack_into("<ff", header, 124, window[1], window[0])   # cal_max, cal_min
    struct.pack_into("<hh", header, 252, 0, 2)                      # no qform; sform says where it sits, in scanner space
    for row in range(3):
        struct.pack_into("<4f", header, 280 + 16 * row, *[float(v) for v in affine[row]])
    header[344:348] = b"n+1\0"
    return bytes(header) + b"\0\0\0\0", np.ascontiguousarray(volume.astype(volume.dtype.newbyteorder("<"), copy=False))


class Kept:
    """A volume as the server kept it (nifti_parts', packed with gzip or not), read as its slices are asked for: a large CT
    whole takes hundreds of megabytes. Its slices are asked for as an array's are, `kept[k]` or `kept[a:b]`. They're read
    in order, so going back begins again from the first. `parts` gives the file's bytes, a piece at a time."""

    def __init__(self, parts: Callable[[], Iterable[bytes]]):
        self._parts = parts
        head = self._start()
        cols, rows, count = struct.unpack_from("<3h", head, 42)
        code = struct.unpack_from("<h", head, 70)[0]
        top, bottom = struct.unpack_from("<2f", head, 124)
        self.shape, self.ndim = (count, rows, cols), 3
        self.dtype = next(kind for kind, (number, _) in NIFTI_KINDS.items() if number == code)
        self.affine = np.vstack([np.array(struct.unpack_from("<12f", head, 280), float).reshape(3, 4), [0, 0, 0, 1]])
        self.window = (float(bottom), float(top)) if top > bottom else None

    def _start(self) -> bytes:
        self._bytes, self._held, self._next = self._unpacked(self._parts), bytearray(), 0
        return self._take(352)

    @staticmethod
    def _unpacked(parts: Callable[[], Iterable[bytes]]) -> Iterator[bytes]:
        # Without `self`: each would keep the other, and the file open, until Python next looks for such pairs. Windows
        # doesn't delete a file that's open, so a deleted scan's would stay.
        unpacker: Any = None
        for piece in parts():
            unpacker = unpacker or (zlib.decompressobj(31) if piece[:2] == b"\x1f\x8b" else None)
            if unpacker is None:
                yield piece
            while unpacker and piece:
                yield unpacker.decompress(piece, 1 << 20)     # never more at once: a slice of air packs a thousandfold
                piece = unpacker.unconsumed_tail
        if unpacker:
            yield unpacker.flush()

    def _take(self, count: int) -> bytes:
        while len(self._held) < count:
            piece = next(self._bytes, None)
            if piece is None:
                raise ValueError("shorter than its header says")
            self._held += piece
        out = bytes(self._held[:count])
        del self._held[:count]
        return out

    def _slice(self, k: int) -> np.ndarray:
        if k < self._next:
            self._start()
        while True:
            one = self._take(self.shape[1] * self.shape[2] * self.dtype.itemsize)
            self._next += 1
            if self._next > k:
                return np.frombuffer(one, self.dtype.newbyteorder("<")).reshape(self.shape[1:])

    def __getitem__(self, at: int | slice) -> np.ndarray:
        if not isinstance(at, slice):
            return self._slice(at)
        wanted = range(*at.indices(self.shape[0]))
        out = np.empty((len(wanted), *self.shape[1:]), self.dtype)
        for n, k in enumerate(wanted):
            out[n] = self._slice(k)
        return out


def smaller(volume: np.ndarray, affine: np.ndarray, side: int = 256) -> tuple[np.ndarray, np.ndarray]:
    """The block at the size a phone handles: every direction at most `side`, by keeping every second (or third…)
    number. The steps in `affine` grow to match, so it sits in the same place."""
    strides = [max(1, -(-n // side)) for n in volume.shape]       # slice, row, column
    small = np.ascontiguousarray(volume[:: strides[0], :: strides[1], :: strides[2]])
    scaled = affine.copy()
    scaled[:3, 0] *= strides[2]
    scaled[:3, 1] *= strides[1]
    scaled[:3, 2] *= strides[0]
    return small, scaled


_WAYS = (("right", "left"), ("front", "back"), ("head", "feet"))      # which way each of the body's axes counts, and what's behind


def edges_of(affine: np.ndarray) -> dict[str, str]:
    """Which side of the person each edge of a block's slices is, as the viewer's words at a picture's edges say it."""
    def toward(step: np.ndarray) -> tuple[str, str]:
        k = int(np.argmax(np.abs(step)))
        return _WAYS[k] if step[k] > 0 else _WAYS[k][::-1]
    right, left = toward(affine[:3, 0])
    bottom, top = toward(affine[:3, 1])
    return {"left": left, "right": right, "top": top, "bottom": bottom}


def _to_bytes(array: np.ndarray, window: Optional[tuple[float, float]]) -> np.ndarray:
    low, high = window or _spread(array)
    return (np.clip((array.astype(np.float32) - low) / max(high - low, 1e-6), 0, 1) * 255).astype(np.uint8)


def _png(array: np.ndarray, side: Optional[int] = None) -> tuple[bytes, int, int]:
    from PIL import Image
    image = Image.fromarray(array)
    if side and max(image.size) > side:
        image.thumbnail((side, side), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue(), image.width, image.height


def _shades(array: np.ndarray, header: Dataset, window: Optional[tuple[float, float]] = None) -> np.ndarray:
    """A frame as 8-bit pixels to show: colour as it is, grey at the brightness the scanner suggested (or `window`)."""
    if array.ndim == 3 and array.shape[-1] in (3, 4):
        if array.dtype == np.uint8:
            return array[..., :3]
        top = float(array.max()) or 1.0
        return (np.clip(array[..., :3].astype(np.float32) / top, 0, 1) * 255).astype(np.uint8)
    if array.ndim == 3:
        array = array[0]
    slope, intercept = _scaling(header)
    values = array.astype(np.float32) * slope + intercept
    grey = _to_bytes(values, window or (_window(header) if text(header, "Modality") not in FLAT_MODALITIES else None))
    return 255 - grey if text(header, "PhotometricInterpretation") == "MONOCHROME1" else grey


def picture(pixels_of, instance: Instance, side: Optional[int] = None, frame: Optional[int] = None) -> tuple[bytes, int, int]:
    """One file (or one of its frames) as a PNG, and its width and height. For X-rays, paperwork pages and posters."""
    return _png(_shades(_array(pixels_of(instance), frame), instance.header), side)


def clip(pixels_of, instance: Instance, facts: dict[str, Any]) -> Iterator[bytes]:
    """A clip's frames as JPEG pictures one after another, made a frame at a time. `facts` is filled in as they're made:
    each picture's length (to find them again), the size, and the frame rate. Grey frames all get the first one's
    brightness, so the clip doesn't flicker."""
    from PIL import Image

    ds = pixels_of(instance)
    count = min(frame_count(ds), MAX_CLIP_FRAMES)
    facts.update(frames=count, lengths=[], fps=round(frame_rate(instance.header), 3))
    window: Optional[tuple[float, float]] = None
    for k in range(count):
        array = _array(ds, k)
        if array.ndim == 2 and window is None:
            slope, intercept = _scaling(instance.header)
            window = _window(instance.header) or _spread(array.astype(np.float32) * slope + intercept)
        image = Image.fromarray(_shades(array, instance.header, window))
        if max(image.size) > CLIP_SIDE:
            image.thumbnail((CLIP_SIDE, CLIP_SIDE), Image.LANCZOS)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=88)
        facts.update(width=image.width, height=image.height)
        facts["lengths"].append(out.tell())
        yield out.getvalue()


# ---------------------------------------------------------------- documents in DICOM

def document(ds: Dataset) -> Optional[tuple[str, bytes]]:
    """The file a DICOM document carries (a PDF, a 3D model, a CDA report) and its type, as it was put in."""
    kind = ENCAPSULATED.get(str(ds.get("SOPClassUID", "")))
    data = ds.get("EncapsulatedDocument")
    if not kind or not data:
        return None
    data = bytes(data)
    try:
        length = int(ds.get("EncapsulatedDocumentLength") or 0)
    except (TypeError, ValueError):
        length = 0
    if 0 < length <= len(data):
        data = data[:length]
    elif kind == "application/pdf" and data.endswith(b"\0"):
        data = data[:-1]                                    # DICOM pads to an even length
    return kind, data


def _code(sequence: Any) -> str:
    item = (sequence or [None])[0] if not isinstance(sequence, _pydicom().Dataset) else sequence
    return text(item, "CodeMeaning")[:200] if item is not None else ""


def _number(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{number:.6g}" if abs(number) < 1e15 else str(value)


def _unit(sequence: Any) -> str:
    item = (sequence or [None])[0]
    if item is None:
        return ""
    code = text(item, "CodeValue")
    if code in ("1", "{ratio}") or not code:
        return ""
    return text(item, "CodeMeaning") if code.startswith("{") else code


def _when(kind: str, value: str) -> str:
    value = (value or "").strip()
    if kind == "DATE":
        return iso_date(value[:8]) or value
    if kind == "TIME":
        return f"{value[:2]}:{value[2:4]}" if re.fullmatch(r"\d{4}.*", value) else value
    if kind == "DATETIME":
        day = iso_date(value[:8])
        return f"{day} {value[8:10]}:{value[10:12]}".strip() if day and len(value) >= 12 else day or value
    return value


def report_outline(ds: Dataset, limit: int = 5000) -> dict[str, Any]:
    """A structured report as headings and lines, in the order it was written: what the radiologist (or the scanner)
    said, word for word. References to images and marks drawn on them are left out: they mean nothing as text."""
    count = 0

    def walk(items: Any, depth: int) -> list[dict[str, Any]]:
        nonlocal count
        out: list[dict[str, Any]] = []
        for item in items or []:
            if count >= limit or depth > 12:
                break
            try:
                kind, label = text(item, "ValueType"), _code(item.get("ConceptNameCodeSequence"))
                entry: dict[str, Any] = {"label": label}
                if kind == "TEXT":
                    entry["text"] = str(item.get("TextValue") or "")[:20000]
                elif kind == "CODE":
                    entry["text"] = _code(item.get("ConceptCodeSequence"))
                elif kind == "NUM":
                    measured = (item.get("MeasuredValueSequence") or [None])[0]
                    if measured is None:
                        continue
                    entry["text"] = " ".join(p for p in (_number(measured.get("NumericValue")), _unit(measured.get("MeasurementUnitsCodeSequence"))) if p)
                elif kind in ("DATE", "TIME", "DATETIME"):
                    entry["text"] = _when(kind, str(item.get(kind.title() if kind != "DATETIME" else "DateTime") or ""))
                elif kind == "PNAME":
                    parts = [p.strip() for p in str(item.get("PersonName") or "").split("^")]
                    entry["text"] = " ".join(p for p in (parts + [""])[1::-1] if p).title()
                elif kind != "CONTAINER":
                    continue                    # an image, a mark on one, a reference to another file
                count += 1
                children = walk(item.get("ContentSequence"), depth + 1)
                if children:
                    entry["items"] = children
                if entry.get("text") or children:
                    out.append(entry)
            except Exception:  # noqa: BLE001 - one line written wrong costs that line
                continue
        return out

    outline: dict[str, Any] = {"title": _code(ds.get("ConceptNameCodeSequence")) or text(ds, "SeriesDescription") or "Report",
                               "items": walk(ds.get("ContentSequence"), 0)}
    if text(ds, "VerificationFlag").upper() == "VERIFIED":
        observer = (ds.get("VerifyingObserverSequence") or [None])[0]
        if observer is not None:
            parts = [p.strip() for p in text(observer, "VerifyingObserverName").split("^")]
            outline["signed"] = {"by": " ".join(p for p in (parts + [""])[1::-1] if p).title() or None,
                                 "on": _when("DATETIME", text(observer, "VerificationDateTime")) or None}
    return outline


def poster_of_volume(volume: np.ndarray, affine: np.ndarray, window: Optional[tuple[float, float]]) -> tuple[bytes, int, int]:
    """The middle slice as a small PNG, with its pixels made square (slices are often finer one way than the other)."""
    from PIL import Image
    middle = volume[volume.shape[0] // 2]
    image = Image.fromarray(_to_bytes(middle, window or _spread(volume)))
    width_mm, height_mm = np.linalg.norm(affine[:3, 0]) * middle.shape[1], np.linalg.norm(affine[:3, 1]) * middle.shape[0]
    scale = POSTER_SIDE / max(width_mm, height_mm)
    image = image.resize((max(1, round(width_mm * scale)), max(1, round(height_mm * scale))), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue(), image.width, image.height


LOOP_FRAMES = 20                    # a stack's moving preview: this many slices, evenly through its middle
LOOP_SIDE = 224


def loop_of_volume(volume: np.ndarray, affine: np.ndarray, window: Optional[tuple[float, float]]) -> tuple[bytes, dict[str, int]]:
    """A stack's moving preview: slices from its middle four fifths, each drawn like the poster, one under another in a
    WebP picture. Returns the picture and the size and number of its frames."""
    from PIL import Image
    count = volume.shape[0]
    frames = min(LOOP_FRAMES, count)
    picks = sorted({int(round(count * 0.1 + i * (count * 0.8 - 1) / max(frames - 1, 1))) for i in range(frames)})
    width_mm, height_mm = np.linalg.norm(affine[:3, 0]) * volume.shape[2], np.linalg.norm(affine[:3, 1]) * volume.shape[1]
    scale = LOOP_SIDE / max(width_mm, height_mm)
    size = (max(1, round(width_mm * scale)), max(1, round(height_mm * scale)))
    window = window or _spread(volume)
    strip = Image.new("L", (size[0], size[1] * len(picks)))
    for n, k in enumerate(picks):
        strip.paste(Image.fromarray(_to_bytes(volume[min(k, count - 1)], window)).resize(size, Image.LANCZOS), (0, n * size[1]))
    out = io.BytesIO()
    strip.save(out, "WEBP", quality=72, method=4)
    return out.getvalue(), {"width": size[0], "height": size[1], "frames": len(picks)}


def series_facts(instances: list[Instance], kind: str, stack: Optional[Stack]) -> dict[str, Any]:
    """What the series list shows and the viewer needs, from the headers alone."""
    first = (stack.slices[0] if stack else instances[0]).header
    spacing = [float(v) for v in (first.get("PixelSpacing") or first.get("ImagerPixelSpacing") or [])][:2]
    facts: dict[str, Any] = {
        "series_uid": instances[0].series_uid, "number": int(first.get("SeriesNumber") or 0), "modality": text(first, "Modality") or None,
        "kind": kind, "name": plain_name(stack.slices if stack and kind in STACKS else instances, kind), "scanner_name": text(first, "SeriesDescription") or None,
        "plane": plane_of(first) if kind in STACKS else None, "rows": int(first.get("Rows") or 0) or None, "columns": int(first.get("Columns") or 0) or None,
        "images": len(stack.slices) if stack and kind in STACKS else sum(1 for i in instances if _has_pixels(i.header)),
        "pixel_mm": spacing or None, "slice_mm": round(stack.spacing, 4) if stack and kind in STACKS else None,
        "thickness_mm": float(first.get("SliceThickness")) if first.get("SliceThickness") else None, "read": READING,
    }
    notes = []
    if stack and kind in STACKS:
        if stack.missing:
            notes.append({"kind": "missing", "count": stack.missing})
        if stack.repeats:
            notes.append({"kind": "repeats", "count": stack.repeats})
    facts["notes"] = notes
    if kind == PROJECTION:                          # what each picture is of, for telling a study's pictures apart
        facts["area"], facts["side"] = _area_of_header(first), suggest_side(instances)
    return facts
