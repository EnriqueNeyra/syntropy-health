"""Scans that aren't DICOM files: volumes from research groups and some imaging services (NIfTI, NRRD, MetaImage), 3D
models (STL, OBJ, PLY, OFF), and plain pictures and videos (a photo of an X-ray, an ultrasound video). Each is known by
its first bytes, never its name. Nothing here touches the database or the disk: the import (app.services.imaging)
decides what to keep.

A volume is read into the same form a DICOM series becomes (numbers [slice, row, column] and where they sit in the
body, right-anterior-head), so the viewer treats them alike. Nothing is resampled or filled in."""

from __future__ import annotations

import bz2
import io
import re
import struct
import zlib
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Optional

import numpy as np

from app.services import imaging_dicom as dicom

VOLUME_FILE, MODEL_FILE, PICTURE_FILE, VIDEO_FILE = "volume", "model", "picture", "video"
MAX_MODEL = 512 * 1024 * 1024          # a model larger than this is more than a browser can turn
PICTURE_SIDE = 4096                    # a picture's viewing copy is at most this many pixels a side
MAX_PICTURE_PIXELS = 300_000_000       # what a picture may say it holds before it's opened
MAX_PAGES = 50                         # pages kept from one TIFF
MIN_PICTURE_SIDE = 96                  # smaller is an icon, not a picture of anything
HEIC_BRANDS = (b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1")
VIDEO_BRANDS = (b"isom", b"iso2", b"iso4", b"iso5", b"iso6", b"mp41", b"mp42", b"avc1", b"M4V ", b"M4VP", b"dash", b"3gp4", b"3gp5",
                b"3gp6", b"3g2a", b"MSNV", b"qt  ", b"mmp4")


class Unsupported(ValueError):
    """A file of a known kind, written in a way this can't show (colour volumes, a 5D series, a list of data files)."""


@dataclass
class Found:
    kind: str                          # VOLUME_FILE, MODEL_FILE, PICTURE_FILE or VIDEO_FILE
    format: str                        # nifti, nifti_gz, nifti_pair, nrrd, metaimage, stl, obj, ply, off, jpeg, png, mp4, …
    media_type: str
    data_file: Optional[str] = None    # a header whose numbers are in another file: that file's name, as the header says


@dataclass
class Volume:
    numbers: np.ndarray                # [slice, row, column], int16, uint16, uint8 or float32
    affine: np.ndarray                 # 4×4: a column step, a row step, a slice step, and where the first number sits
    window: Optional[tuple[float, float]] = None
    notes: list[dict[str, Any]] = field(default_factory=list)


def _text(head: bytes) -> Optional[str]:
    """The start of a file as text, when it is text."""
    sample = head[:4096]
    if b"\0" in sample:
        return None
    try:
        return sample.decode("utf-8")
    except UnicodeDecodeError:
        return sample.decode("latin-1") if not re.search(rb"[\x00-\x08\x0e-\x1f]", sample) else None


def _nifti_kind(head: bytes) -> Optional[str]:
    for order in "<>":
        if len(head) >= 348 and struct.unpack_from(f"{order}i", head, 0)[0] == 348:
            return {b"n+1\0": "nifti", b"ni1\0": "nifti_pair"}.get(head[344:348])
        if len(head) >= 540 and struct.unpack_from(f"{order}i", head, 0)[0] == 540:
            return {b"n+2\0": "nifti", b"ni2\0": "nifti_pair"}.get(head[4:8])
    return None


def _fields(text: str, separator: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in text.splitlines():
        if line.startswith("#") or separator not in line or (separator == ":" and ":=" in line):
            continue
        key, _, value = line.partition(separator)
        found[key.strip().lower()] = value.strip()
    return found


def identify(head: bytes, size: int) -> Optional[Found]:
    """What a file that isn't DICOM is, from its first bytes, or None when it's none of these."""
    if head[:2] == b"\x1f\x8b":
        try:
            inner = zlib.decompressobj(31).decompress(head, 1024)
        except zlib.error:
            return None
        return Found(VOLUME_FILE, "nifti_gz", "application/gzip") if _nifti_kind(inner) == "nifti" else None
    if kind := _nifti_kind(head):
        return Found(VOLUME_FILE, kind, "application/octet-stream")
    if head.startswith(b"NRRD000"):
        end = re.search(rb"\r?\n\r?\n", head)
        fields = _fields(head[:end.start() if end else len(head)].decode("latin-1"), ":")
        detached = fields.get("data file") or fields.get("datafile")
        return Found(VOLUME_FILE, "nrrd", "application/octet-stream", data_file=detached or None)
    text = _text(head)
    meta = _text(head[:head.find(b"\n", found) + 1]) if (found := head.find(b"ElementDataFile")) >= 0 else text   # an .mha's numbers follow its header
    if meta is not None and re.search(r"(?mi)^\s*ObjectType\s*=\s*Image\s*$", meta) and re.search(r"(?mi)^\s*DimSize\s*=", meta):
        data_file = _fields(meta, "=").get("elementdatafile", "")
        return Found(VOLUME_FILE, "metaimage", "application/octet-stream", data_file=None if data_file.upper() == "LOCAL" else data_file or None)
    if size >= 134 and size == 84 + 50 * struct.unpack_from("<I", head, 80)[0]:
        return Found(MODEL_FILE, "stl", "model/stl")
    if text is not None:
        stripped = text.lstrip()
        if stripped[:5].lower() == "solid" and "facet" in text:
            return Found(MODEL_FILE, "stl", "model/stl")
        if re.match(r"ply\r?\n", text) and "format " in text[:200]:
            return Found(MODEL_FILE, "ply", "application/octet-stream")
        if re.match(r"[CN]?OFF\b", stripped):
            return Found(MODEL_FILE, "off", "application/octet-stream")
        lines = [line.strip() for line in text.splitlines()[:60] if line.strip()]
        if (lines and any(line.startswith("v ") for line in lines)
                and all(re.match(r"(#|v |vt |vn |vp |f |l |p |o |g |s |mtllib |usemtl )", line + " ") for line in lines[:-1])):
            return Found(MODEL_FILE, "obj", "model/obj")
    if head[:3] == b"\xff\xd8\xff":
        return Found(PICTURE_FILE, "jpeg", "image/jpeg")
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return Found(PICTURE_FILE, "png", "image/png")
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return Found(PICTURE_FILE, "gif", "image/gif")
    if head[:4] in (b"II*\0", b"MM\0*"):
        return Found(PICTURE_FILE, "tiff", "image/tiff")
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return Found(PICTURE_FILE, "webp", "image/webp")
    if head[:2] == b"BM" and len(head) > 18 and struct.unpack_from("<I", head, 14)[0] in (12, 40, 52, 56, 108, 124):
        return Found(PICTURE_FILE, "bmp", "image/bmp")
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in HEIC_BRANDS:
            return Found(PICTURE_FILE, "heic", "image/heic")
        if brand in VIDEO_BRANDS:
            return Found(VIDEO_FILE, "mov" if brand == b"qt  " else "mp4", "video/quicktime" if brand == b"qt  " else "video/mp4")
    if head[:4] == b"\x1aE\xdf\xa3" and b"webm" in head[:64]:
        return Found(VIDEO_FILE, "webm", "video/webm")
    return None


# ---------------------------------------------------------------- volumes

NIFTI_NUMBERS = {2: "u1", 4: "i2", 8: "i4", 16: "f4", 64: "f8", 256: "i1", 512: "u2", 768: "u4", 1024: "i8", 1280: "u8"}
NRRD_NUMBERS = {"signed char": "i1", "int8": "i1", "int8_t": "i1", "uchar": "u1", "unsigned char": "u1", "uint8": "u1", "uint8_t": "u1",
                "short": "i2", "short int": "i2", "signed short": "i2", "signed short int": "i2", "int16": "i2", "int16_t": "i2",
                "ushort": "u2", "unsigned short": "u2", "unsigned short int": "u2", "uint16": "u2", "uint16_t": "u2",
                "int": "i4", "signed int": "i4", "int32": "i4", "int32_t": "i4", "uint": "u4", "unsigned int": "u4", "uint32": "u4",
                "uint32_t": "u4", "longlong": "i8", "long long": "i8", "int64": "i8", "int64_t": "i8", "ulonglong": "u8",
                "unsigned long long": "u8", "uint64": "u8", "uint64_t": "u8", "float": "f4", "double": "f8"}
META_NUMBERS = {"MET_CHAR": "i1", "MET_UCHAR": "u1", "MET_SHORT": "i2", "MET_USHORT": "u2", "MET_INT": "i4", "MET_UINT": "u4",
                "MET_LONG": "i4", "MET_ULONG": "u4", "MET_LONG_LONG": "i8", "MET_ULONG_LONG": "u8", "MET_FLOAT": "f4", "MET_DOUBLE": "f8"}


def _inflate(data: bytes, limit: int, wbits: int = 47) -> bytes:
    """Packed numbers unpacked, never past `limit` bytes: a small file can claim to unpack into anything."""
    unpacker = zlib.decompressobj(wbits)
    out = unpacker.decompress(data, limit + 1)
    if len(out) > limit:
        raise ValueError("unpacks larger than it says")
    return out


def _ours(numbers: np.ndarray) -> np.ndarray:
    """The numbers in the kinds the viewer reads, in this computer's byte order."""
    native = numbers.dtype.newbyteorder("=")
    if native in (np.dtype("int16"), np.dtype("uint16"), np.dtype("uint8")):
        return numbers.astype(native, copy=False)
    if np.issubdtype(numbers.dtype, np.integer):
        low, high = int(numbers.min()), int(numbers.max())
        kind = np.int16 if low >= -32768 and high <= 32767 else np.uint16 if low >= 0 and high <= 65535 else np.float32
        return numbers.astype(kind)
    return np.nan_to_num(numbers.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)


def _block(raw: bytes, kind: str, order: str, shape: tuple[int, int, int], offset: int = 0) -> np.ndarray:
    count = shape[0] * shape[1] * shape[2]
    dtype = np.dtype(order + kind)
    if count < 1 or count * 2 > dicom.MAX_VOLUME_BYTES:
        raise Unsupported("too large to show" if count >= 1 else "empty")
    if offset < 0:                          # "the numbers are the file's last bytes"
        offset = len(raw) - count * dtype.itemsize
    if offset < 0 or len(raw) < offset + count * dtype.itemsize:
        raise ValueError("shorter than its header says")
    return np.frombuffer(raw, dtype, count, offset).reshape(shape)


def _quaternion(b: float, c: float, d: float, steps: tuple[float, float, float], qfac: float, offset: tuple[float, float, float]) -> np.ndarray:
    a = np.sqrt(max(0.0, 1.0 - (b * b + c * c + d * d)))
    rotation = np.array([[a * a + b * b - c * c - d * d, 2 * (b * c - a * d), 2 * (b * d + a * c)],
                         [2 * (b * c + a * d), a * a + c * c - b * b - d * d, 2 * (c * d - a * b)],
                         [2 * (b * d - a * c), 2 * (c * d + a * b), a * a + d * d - c * c - b * b]])
    affine = np.eye(4)
    affine[:3, :3] = rotation @ np.diag([steps[0], steps[1], steps[2] * (qfac or 1.0)])
    affine[:3, 3] = offset
    return affine


def read_nifti(data: bytes, pair: Optional[bytes] = None) -> Volume:
    """NIfTI-1 or NIfTI-2, in one .nii file (packed or not), or a .hdr whose numbers are `pair` (its .img)."""
    if data[:2] == b"\x1f\x8b":
        head = zlib.decompressobj(31).decompress(data, 544)
        if _nifti_kind(head) != "nifti":
            raise ValueError("not a NIfTI file")
        data = _inflate(data, 4 * dicom.MAX_VOLUME_BYTES + 1024, 31)
    order = "<" if struct.unpack_from("<i", data, 0)[0] in (348, 540) else ">"
    two = struct.unpack_from(f"{order}i", data, 0)[0] == 540
    if two:
        kind_code = struct.unpack_from(f"{order}h", data, 12)[0]
        dims = struct.unpack_from(f"{order}8q", data, 16)
        steps = struct.unpack_from(f"{order}8d", data, 104)
        offset = struct.unpack_from(f"{order}q", data, 168)[0]
        slope, intercept, top, bottom = struct.unpack_from(f"{order}4d", data, 176)
        qcode, scode = struct.unpack_from(f"{order}2i", data, 344)
        quaternion = struct.unpack_from(f"{order}6d", data, 352)
        rows = struct.unpack_from(f"{order}12d", data, 400)
    else:
        kind_code = struct.unpack_from(f"{order}h", data, 70)[0]
        dims = struct.unpack_from(f"{order}8h", data, 40)
        steps = struct.unpack_from(f"{order}8f", data, 76)
        offset = int(struct.unpack_from(f"{order}f", data, 108)[0])
        slope, intercept = struct.unpack_from(f"{order}2f", data, 112)
        top, bottom = struct.unpack_from(f"{order}2f", data, 124)
        qcode, scode = struct.unpack_from(f"{order}2h", data, 252)
        quaternion = struct.unpack_from(f"{order}6f", data, 256)
        rows = struct.unpack_from(f"{order}12f", data, 280)
    if kind_code not in NIFTI_NUMBERS:
        raise Unsupported("colour or complex numbers")
    count = int(dims[0])
    if not 2 <= count <= 7 or any(n < 1 for n in dims[1:count + 1]):
        raise ValueError("no size")
    if any(n > 1 for n in dims[5:count + 1]):
        raise Unsupported("more than four dimensions")
    shape = (int(dims[3]) if count >= 3 else 1, int(dims[2]), int(dims[1]))
    volumes = int(dims[4]) if count >= 4 else 1
    numbers = _block(pair if pair is not None else data, NIFTI_NUMBERS[kind_code], order, shape, 0 if pair is not None else max(int(offset), 0))
    if slope and np.isfinite(slope) and (slope != 1 or intercept != 0):
        numbers = numbers.astype(np.float32) * np.float32(slope) + np.float32(intercept)
        if np.all(np.mod(numbers[::4, ::8, ::8], 1) == 0) and float(numbers.min()) >= -32768 and float(numbers.max()) <= 32767:
            numbers = numbers.astype(np.int16)
    if scode > 0:
        affine = np.vstack([np.array(rows, float).reshape(3, 4), [0, 0, 0, 1]])
    elif qcode > 0:
        affine = _quaternion(*quaternion[:3], tuple(abs(v) or 1.0 for v in steps[1:4]), steps[0] if steps[0] in (-1, 1) else 1.0, quaternion[3:6])
    else:
        affine = np.diag([abs(v) or 1.0 for v in steps[1:4]] + [1.0])
    notes = [{"kind": "first_volume", "count": volumes}] if volumes > 1 else []
    return Volume(_ours(numbers), affine, (float(bottom), float(top)) if top > bottom else None, notes)


def _vectors(value: str) -> list[Optional[list[float]]]:
    out: list[Optional[list[float]]] = []
    for part in re.findall(r"\(([^)]*)\)|\bnone\b", value):
        out.append([float(v) for v in part.split(",")] if part else None)
    return out


def _lps(affine: np.ndarray) -> np.ndarray:
    """Left-posterior-head (DICOM's and ITK's way) to right-anterior-head (NIfTI's and the viewer's)."""
    flipped = affine.copy()
    flipped[:2] *= -1
    return flipped


def read_nrrd(data: bytes, data_file: Callable[[str], Optional[bytes]]) -> Volume:
    """A NRRD volume, with its numbers after the header or in the file it names."""
    end = re.search(rb"\r?\n\r?\n", data)
    if not end:
        raise ValueError("no end to the header")
    fields = _fields(data[:end.start()].decode("latin-1"), ":")
    kind = NRRD_NUMBERS.get(fields.get("type", "").lower())
    if not kind:
        raise Unsupported("an unknown kind of number")
    sizes = [int(v) for v in fields.get("sizes", "").split()]
    if len(sizes) not in (2, 3) or int(fields.get("dimension", len(sizes))) != len(sizes):
        raise Unsupported("colour, or more than three dimensions")
    sizes += [1] * (3 - len(sizes))
    detached = fields.get("data file") or fields.get("datafile")
    if detached and (detached.upper().startswith("LIST") or "%" in detached):
        raise Unsupported("numbers in a list of files")
    raw = data_file(detached) if detached else data[end.end():]
    if raw is None:
        raise ValueError("its numbers' file isn't here")
    count = sizes[0] * sizes[1] * sizes[2]
    itemsize = np.dtype(kind).itemsize
    if count * 2 > dicom.MAX_VOLUME_BYTES:
        raise Unsupported("too large to show")
    encoding = fields.get("encoding", "raw").lower()
    if encoding in ("gzip", "gz"):
        raw = _inflate(raw, count * itemsize + 1024)
    elif encoding in ("bzip2", "bz2"):
        unpacker = bz2.BZ2Decompressor()
        raw = unpacker.decompress(raw, count * itemsize + 1024)
    elif encoding in ("ascii", "text", "txt"):
        numbers = np.array(raw.split()[:count], dtype=np.float64)
        raw, kind = numbers.astype("<f8").tobytes(), "f8"
    elif encoding != "raw":
        raise Unsupported(f"numbers written as {encoding}")
    skip = int(fields.get("byte skip", "0") or 0)
    order = ">" if fields.get("endian", "little").lower() == "big" and np.dtype(kind).itemsize > 1 and encoding not in ("ascii", "text", "txt") else "<"
    numbers = _block(raw, kind, order, (sizes[2], sizes[1], sizes[0]), skip)
    affine = np.eye(4)
    directions = _vectors(fields.get("space directions", ""))
    if len(directions) >= 3 and all(d is not None and len(d) == 3 for d in directions[:3]):
        for axis in range(3):
            affine[:3, axis] = directions[axis]                           # type: ignore[assignment]
    elif len(directions) == 2 and all(d is not None for d in directions):
        affine[:len(directions[0]), 0], affine[:len(directions[1]), 1] = directions[0], directions[1]   # type: ignore[misc]
    else:
        spacings = [float(v) for v in fields.get("spacings", "").split() if v.lower() != "nan"]
        for axis, step in enumerate(spacings[:3]):
            affine[axis, axis] = step
    origin = _vectors(fields.get("space origin", ""))
    if origin and origin[0] is not None:
        affine[:len(origin[0]), 3] = origin[0]
    space = fields.get("space", "").lower().replace(" ", "")
    if space in ("left-posterior-superior", "lps", "left-posterior-superior-time", "lpst"):
        affine = _lps(affine)
    elif space in ("left-anterior-superior", "las"):
        affine[0] *= -1
    return Volume(_ours(numbers), affine)


def read_metaimage(data: bytes, data_file: Callable[[str], Optional[bytes]]) -> Volume:
    """A MetaImage volume (.mha, or .mhd beside its numbers' file), as ITK and many research tools write them."""
    lines, at = [], 0
    while at < len(data) and len(lines) < 200:
        cut = data.find(b"\n", at)
        cut = len(data) if cut < 0 else cut
        line = data[at:cut].decode("latin-1").strip()
        at = cut + 1
        lines.append(line)
        if line.lower().startswith("elementdatafile"):
            break
    fields = _fields("\n".join(lines), "=")
    if int(fields.get("elementnumberofchannels", "1") or 1) != 1:
        raise Unsupported("colour")
    sizes = [int(v) for v in fields.get("dimsize", "").split()]
    if len(sizes) not in (2, 3):
        raise Unsupported("more than three dimensions")
    sizes += [1] * (3 - len(sizes))
    kind = META_NUMBERS.get(fields.get("elementtype", "").upper())
    if not kind:
        raise Unsupported("an unknown kind of number")
    source = fields.get("elementdatafile", "LOCAL")
    if source.upper().startswith("LIST") or "%" in source:
        raise Unsupported("numbers in a list of files")
    raw = data[at:] if source.upper() == "LOCAL" else data_file(source)
    if raw is None:
        raise ValueError("its numbers' file isn't here")
    count = sizes[0] * sizes[1] * sizes[2]
    if count * 2 > dicom.MAX_VOLUME_BYTES:
        raise Unsupported("too large to show")
    if fields.get("compresseddata", "false").lower() == "true":
        raw = _inflate(raw, count * np.dtype(kind).itemsize + 1024)
    big = (fields.get("binarydatabyteordermsb") or fields.get("elementbyteordermsb") or "false").lower() == "true"
    skip = int(fields.get("headersize", "0") or 0)
    numbers = _block(raw, kind, ">" if big else "<", (sizes[2], sizes[1], sizes[0]), skip)
    spacing = [float(v) for v in (fields.get("elementspacing") or fields.get("elementsize") or "1 1 1").split()][:3]
    spacing += [1.0] * (3 - len(spacing))
    origin = [float(v) for v in (fields.get("offset") or fields.get("origin") or fields.get("position") or "0 0 0").split()][:3]
    origin += [0.0] * (3 - len(origin))
    matrix = [float(v) for v in (fields.get("transformmatrix") or fields.get("rotation") or fields.get("orientation") or "").split()]
    directions = np.array(matrix[:9]).reshape(3, 3) if len(matrix) >= 9 else np.eye(3)     # each axis' direction, one after another
    affine = np.eye(4)
    for axis in range(3):
        affine[:3, axis] = directions[axis] * spacing[axis]
    affine[:3, 3] = origin
    return Volume(_ours(numbers), _lps(affine))


def data_file_of(found: Found, name: str) -> Optional[str]:
    """The other file a header's numbers are in: the one it names, or for a NIfTI pair the .img beside its .hdr."""
    if found.format == "nifti_pair":
        base = name.replace("\\", "/").rsplit("/", 1)[-1]
        return re.sub(r"\.hdr$", "", base, flags=re.I) + ".img"
    return found.data_file


def read_volume(found: Found, data: bytes, data_file: Callable[[str], Optional[bytes]], name: str = "") -> Volume:
    """`data_file(name)` gives the bytes of a file beside this one, or None when it isn't in the upload."""
    if found.format in ("nifti", "nifti_gz"):
        return upright(read_nifti(data))
    if found.format == "nifti_pair":
        pair = data_file(data_file_of(found, name) or "")
        if pair is None:
            raise ValueError("its .img file isn't here")
        return upright(read_nifti(data, pair))
    if found.format == "nrrd":
        return upright(read_nrrd(data, data_file))
    return upright(read_metaimage(data, data_file))


# Where the body's directions go on screen as radiology draws each view, right-anterior-head: [toward the screen's right, down].
# The viewer's own table (scan-viewer.js SCREEN) says the same.
_SCREEN = {"axial": ((-1, 0, 0), (0, -1, 0)), "coronal": ((-1, 0, 0), (0, 0, -1)), "sagittal": ((0, -1, 0), (0, 0, -1))}


def upright(volume: Volume) -> Volume:
    """The block laid out the way a scanner's own files are: its plane as radiology draws it, the person's right on the
    screen's left and the front (or the head) at the top. Research tools often store it the other way round, and the
    viewer draws a block's own plane exactly as stored. Only the order of the numbers changes, never where they lie."""
    numbers, affine = volume.numbers, volume.affine.copy()
    right, down = (np.array(v, float) for v in _SCREEN[plane_of(affine)])
    if abs(affine[:3, 1] @ right) > abs(affine[:3, 0] @ right):                # rows run across the screen: swap them
        numbers, affine[:3, [0, 1]] = numbers.transpose(0, 2, 1), affine[:3, [1, 0]]
    for axis, toward, numbers_axis in ((0, right, 2), (1, down, 1)):
        step = affine[:3, axis].copy()
        if step @ toward < 0:
            affine[:3, 3] += step * (numbers.shape[numbers_axis] - 1)       # the far end comes first
            affine[:3, axis] = -step
            numbers = np.flip(numbers, axis=numbers_axis)
    if numbers is volume.numbers:
        return volume
    return replace(volume, numbers=np.ascontiguousarray(numbers), affine=affine)


def plane_of(affine: np.ndarray) -> str:
    normal = np.cross(affine[:3, 0], affine[:3, 1])
    return dicom.PLANES[int(np.argmax(np.abs(normal)))] if np.linalg.norm(normal) > 1e-9 else "axial"


def volume_name(stem: str, plane: str) -> str:
    words = [dicom.PLANE_WORDS.get(plane, "Images")]
    low = stem.lower().replace("_", " ").replace("-", " ")
    for pattern, word in dicom.MR_WORDS:
        if re.search(pattern, low):
            words.append(word)
            break
    return " · ".join(words)


def plain_name(stem: str, fallback: str) -> str:
    """A file's own name in plain words: "baby_ultrasound_20wk" is "Baby ultrasound 20wk"."""
    words = re.sub(r"[_\s.-]+", " ", stem).strip()
    return (words[:1].upper() + words[1:])[:80] if words and not re.fullmatch(r"[\d ]+|IMG \d+|DSC\w* \d+|image \d+", words, re.I) else fallback


# ---------------------------------------------------------------- pictures

@dataclass
class Picture:
    data: bytes
    media_type: str
    width: int
    height: int


def taken_on(image: Any) -> Optional[str]:
    """The day a photo was taken, from its own record of it (EXIF), as YYYY-MM-DD."""
    try:
        exif = image.getexif()
        value = exif.get_ifd(0x8769).get(36867) or exif.get_ifd(0x8769).get(36868) or exif.get(306)
    except Exception:  # noqa: BLE001 - a photo with a broken record is still a photo
        return None
    found = re.match(r"(\d{4}):(\d{2}):(\d{2})", str(value or ""))
    return f"{found[1]}-{found[2]}-{found[3]}" if found and found[1] != "0000" else None


def pictures(data: bytes, found: Found) -> tuple[list[Picture], Optional[str]]:
    """A picture file's viewing copies (upright, at most PICTURE_SIDE a side, without the camera's record of where it
    was), and the day it was taken. A TIFF can hold many pages; a GIF's first frame stands for it."""
    from PIL import Image, ImageOps, ImageSequence

    if found.format == "heic":
        from app.services import lab_report
        data = lab_report._heic_to_jpeg(data)
    image = Image.open(io.BytesIO(data))
    if image.width * image.height > MAX_PICTURE_PIXELS:
        raise Unsupported("too large to open")
    when = taken_on(image)
    lossless = found.format in ("png", "tiff", "bmp", "gif")
    out: list[Picture] = []
    for page in ImageSequence.Iterator(image):
        if len(out) >= (MAX_PAGES if found.format == "tiff" else 1):
            break
        frame = ImageOps.exif_transpose(page)
        if frame.mode in ("I;16", "I;16B", "I;16L", "I;16N", "I", "F"):          # a 16-bit grey X-ray: spread into 8 bits
            numbers = np.asarray(frame, dtype=np.float32)
            frame, lossless = Image.fromarray(dicom._to_bytes(numbers, None)), True
        elif frame.mode not in ("L", "RGB"):
            frame = frame.convert("L" if frame.mode in ("1", "LA", "La") else "RGB")
        if max(frame.size) < MIN_PICTURE_SIDE:
            continue
        if max(frame.size) > PICTURE_SIDE:
            frame.thumbnail((PICTURE_SIDE, PICTURE_SIDE), Image.LANCZOS)
        buffer = io.BytesIO()
        if lossless:
            frame.save(buffer, "PNG", optimize=True)
        else:
            frame.save(buffer, "JPEG", quality=92)
        out.append(Picture(buffer.getvalue(), "image/png" if lossless else "image/jpeg", frame.width, frame.height))
    return out, when


def poster_of(picture: Picture) -> tuple[bytes, int, int]:
    from PIL import Image

    image = Image.open(io.BytesIO(picture.data))
    image.thumbnail((dicom.POSTER_SIDE, dicom.POSTER_SIDE), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return buffer.getvalue(), image.width, image.height
