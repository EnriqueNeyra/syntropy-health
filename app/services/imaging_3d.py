"""Scans in 3D: a copy of a stack ready to be drawn as a volume, and the surfaces of bone and skin made from a CT.

Slices taken far apart (5 mm in many CTs) draw in 3D as terraces: each slice's outline is sharp and the next
one is a jump away. So the 3D copy is laid out at even spacing and smoothed across the slices in proportion to how far
apart they were, which blends the jumps; a surface is drawn from such a copy and smoothed again as a surface. All of it
is how the scan is drawn, never what's in it: nothing here measures, finds or marks anything.

Only NumPy: SciPy and scikit-image would make the app half as large again for this.
"""

from __future__ import annotations

import math
import struct
import zlib
from typing import NamedTuple, Optional

import numpy as np

# The most numbers a 3D copy may hold, and its longest side, for each kind of device. A phone's comes first and stays
# small: a volume drawn in 3D takes several times its size in the graphics memory a phone shares with everything else.
VOLUME_LEVELS = {"desktop": (40 << 20, 512), "phone": (16 << 20, 256)}
# Surfaces are drawn from coarser copies: a desktop's skull comes to about half a million triangles. A phone's chest is
# about 350,000 of bone and 540,000 of skin, 4 and 6 MB to fetch; any coarser and ribs come out ragged.
MESH_LEVELS = {"desktop": (8 << 20, 320), "phone": (6 << 20, 224)}
THICK_MM = 1.5              # slices further apart than this are smoothed across
EVEN_MM = 1.0               # and the copy is laid out this finely, or as finely as the slices' own pixels if coarser
# Where each surface lies in a CT's own units (Hounsfield): between air and skin, and between soft tissue and bone.
# Bone begins a little below where radiology usually says it does: at 300 a thin shell of it (a rib's, the breastbone's)
# falls under the level in places, and its surface comes out full of holes.
TISSUES = {"skin": -400.0, "bone": 240.0}
# How far a surface's numbers are blurred first, in the copy's own steps. The edge of the skin is a jump from air to
# tissue within one step, so a gentle slope of it is a staircase, and each stair shows in the light as a ring.
SOFTEN = {"skin": 1.4, "bone": 0.6}
FAINT = -900.0              # the faintest a 3D look shows anything of (scan-3d.js); the air around a body is fainter still
AIR = -1024                 # a CT's padding outside the round field it reconstructs is lower still; it's taken as air
MAX_TRIANGLES = 3_000_000   # a surface with more than this is made again from a coarser copy
TOGETHER = 16               # slices read and smoothed at once: a large CT whole would take gigabytes


def steps_of(affine: np.ndarray) -> tuple[float, float, float]:
    """How far apart the numbers are, in millimetres: along a row, down a column, and from slice to slice."""
    return tuple(float(np.linalg.norm(affine[:3, k])) or 1.0 for k in range(3))  # type: ignore[return-value]


def thick(steps: tuple[float, float, float]) -> bool:
    """Whether the slices are far enough apart, against the pixels, to draw as terraces in 3D."""
    return steps[2] > THICK_MM and steps[2] > 1.5 * max(steps[0], steps[1])


def spacing_for(shape: tuple[int, int, int], steps: tuple[float, float, float], most: int, side: int) -> float:
    """The even spacing for a copy of a block of `shape` (slices, rows, columns): no finer than its pixels (or, for
    slices far apart, than EVEN_MM), and coarse enough to hold at most `most` numbers and `side` a side."""
    extent = [shape[2] * steps[0], shape[1] * steps[1], shape[0] * steps[2]]
    finest = max(steps[0], steps[1], min(steps[2], EVEN_MM)) if thick(steps) else max(steps)
    return max(finest, max(extent) / side, (extent[0] * extent[1] * extent[2] / most) ** (1 / 3))


def memory_for(shape: tuple[int, int, int], steps: tuple[float, float, float], what: str, level: str) -> int:
    """About how many bytes making a stack's 3D copy ("volume") or a surface takes, as measured: the slices smoothed at
    once, then the copy's own numbers and what finding the body in it (and a surface round it) holds beside each."""
    most, side = (VOLUME_LEVELS if what == "volume" else MESH_LEVELS)[level]
    spacing = spacing_for(shape, steps, most, side)
    numbers = shape[0] * shape[1] * shape[2] * steps[0] * steps[1] * steps[2] / spacing ** 3
    return int((40 << 20) + 20 * TOGETHER * shape[1] * shape[2] + numbers * (14 if what == "volume" else 64))


def kept_will_do(shape: tuple[int, int, int], steps: tuple[float, float, float], level: str) -> bool:
    """Whether a kept volume of this shape can be drawn in 3D as it is, on this kind of device."""
    most, side = VOLUME_LEVELS[level]
    return not thick(steps) and shape[0] * shape[1] * shape[2] <= most and max(shape) <= side


# ---------------------------------------------------------------- smoothing and laying out again

def _gaussian(sigma: float) -> np.ndarray:
    radius = max(1, int(math.ceil(2.5 * sigma)))
    weights = np.exp(-0.5 * (np.arange(-radius, radius + 1) / sigma) ** 2)
    return (weights / weights.sum()).astype(np.float32)


def _blur(block: np.ndarray, axis: int, sigma: float) -> np.ndarray:
    """Smoothed along one axis (sigma in that axis' steps), the edges carried on outward. Returns float32."""
    block = block.astype(np.float32, copy=False)
    if sigma < 0.3 or block.shape[axis] < 2:
        return block
    weights = _gaussian(sigma)
    radius = len(weights) // 2
    moved = np.moveaxis(block, axis, 0)
    n = moved.shape[0]
    padded = np.concatenate([np.repeat(moved[:1], radius, 0), moved, np.repeat(moved[-1:], radius, 0)], 0)
    out = np.zeros_like(moved)
    for k, w in enumerate(weights):
        out += w * padded[k:k + n]
    return np.moveaxis(out, 0, axis)


def _resample(block: np.ndarray, axis: int, count: int, scale: float) -> np.ndarray:
    """`count` numbers along one axis, each `scale` of the old steps apart, centre to centre, by straight lines between
    the old ones."""
    moved = np.moveaxis(block, axis, 0)
    n = moved.shape[0]
    at = np.clip((np.arange(count) + 0.5) * scale - 0.5, 0, n - 1)
    low = np.floor(at).astype(np.intp)
    high = np.minimum(low + 1, n - 1)
    w = (at - low).astype(np.float32).reshape((-1,) + (1,) * (moved.ndim - 1))
    out = moved[low] * (1 - w) + moved[high] * w
    return np.moveaxis(out, 0, axis)


def even_copy(numbers: np.ndarray, affine: np.ndarray, spacing: float, ct: bool) -> tuple[np.ndarray, np.ndarray]:
    """The block laid out again at `spacing` mm each way, smoothed so it draws without terraces or speckle, with the
    affine that puts it in the same place. `numbers` can be a kept volume, read as it's needed (imaging_dicom.Kept).
    Returns float32 numbers in [slice, row, column] order."""
    steps = steps_of(affine)
    far = thick(steps)
    counts = [max(1, round(numbers.shape[2] * steps[0] / spacing)), max(1, round(numbers.shape[1] * steps[1] / spacing)),
              max(1, round(numbers.shape[0] * steps[2] / spacing))]
    scales = [spacing / steps[0], spacing / steps[1], spacing / steps[2]]

    def sigma_mm(axis: int) -> float:
        """How much one way is smoothed: by half the new spacing where there are fewer numbers than before (so nothing
        flickers between them), lightly otherwise, and across slices far apart by about their own distance."""
        smooth = 0.5 * spacing if scales[axis] > 1 else 0.35 * spacing
        if far:
            smooth = max(smooth, steps[2] * (1.0 if axis == 2 else 0.6))
        return smooth

    def across(slices: np.ndarray) -> np.ndarray:
        if scales[2] > 1:                                # fewer slices than before: smoothed, then picked
            return _resample(_blur(slices, 0, sigma_mm(2) / steps[2]), 0, counts[2], scales[2])
        return _blur(_resample(slices, 0, counts[2], scales[2]), 0, sigma_mm(2) / spacing)     # more: drawn in between, then smoothed
    # A few slices at a time, each added to the new slices it's part of, so nothing but the copy itself is ever held whole.
    block = np.zeros((counts[2], counts[1], counts[0]), np.float32)
    for start in range(0, numbers.shape[0], TOGETHER):
        part = numbers[start:start + TOGETHER].astype(np.float32)
        if ct:
            np.maximum(part, AIR, out=part)
        for axis, along in ((0, 2), (1, 1)):            # along the rows, then down the columns
            part = _resample(_blur(part, along, sigma_mm(axis) / steps[axis]), along, counts[axis], scales[axis])
        ones = np.zeros((numbers.shape[0], len(part)), np.float32)
        ones[np.arange(start, start + len(part)), np.arange(len(part))] = 1
        shares = across(ones)                            # how much of each of these slices goes into each new one
        into = np.flatnonzero(shares.any(axis=1))
        if len(into):
            block[into[0]:into[-1] + 1] += np.tensordot(shares[into[0]:into[-1] + 1], part, 1)
    placed = affine.astype(np.float64).copy()
    for axis in range(3):
        placed[:3, 3] += affine[:3, axis] * (0.5 * scales[axis] - 0.5)
        placed[:3, axis] = affine[:3, axis] * scales[axis]
    return block, placed


def volume_copy(numbers: np.ndarray, affine: np.ndarray, modality: Optional[str], level: str) -> tuple[np.ndarray, np.ndarray]:
    """The 3D copy of a stack for one kind of device, in the stack's own kind of numbers. A CT's has only the body in it."""
    most, side = VOLUME_LEVELS[level]
    spacing = spacing_for(numbers.shape, steps_of(affine), most, side)
    block, placed = even_copy(numbers, affine, spacing, modality == "CT")
    if modality == "CT":
        loose_pieces_out(block)
    kind = numbers.dtype
    if kind.kind in "iu":
        info, rounded = np.iinfo(kind), np.empty(block.shape, kind)
        for k, one in enumerate(block):
            rounded[k] = np.clip(np.rint(one), info.min, info.max)
        block = rounded
    elif kind != np.float32:
        block = block.astype(np.float32)
    return block, placed


# ---------------------------------------------------------------- surfaces

_CORNERS = [(dz, dy, dx) for dz in (0, 1) for dy in (0, 1) for dx in (0, 1)]
_CORNER_XYZ = np.array([(dx, dy, dz) for dz, dy, dx in _CORNERS], np.float32)
_EDGES = [(a, b) for a in range(8) for b in range(a + 1, 8) if bin(a ^ b).count("1") == 1]


def surface_nets(field: np.ndarray, level: float) -> tuple[np.ndarray, np.ndarray]:
    """The surface where `field` ([slice, row, column]) crosses `level`, as naive surface nets: one point in each cell
    the surface passes through, at the middle of where it crosses the cell's edges, and a square between the four cells
    round each crossed edge, split in two. Points are (column, row, slice) in the field's own steps; triangles wind so
    they face away from what's above `level`. The field is closed off by a layer below `level` all round, so a surface
    the scan cut short is capped rather than left open."""
    # Far below the level, so a cap lies on the last slice itself rather than part way to the next.
    f = np.pad(field.astype(np.float32) - level, 1, constant_values=-1e6)
    inside = f > 0
    Z, Y, X = f.shape
    count = np.zeros((Z - 1, Y - 1, X - 1), np.uint8)
    for dz, dy, dx in _CORNERS:
        count += inside[dz:Z - 1 + dz, dy:Y - 1 + dy, dx:X - 1 + dx]
    cz, cy, cx = np.nonzero((count > 0) & (count < 8))
    del count
    if not len(cz):
        return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.uint32)
    values = np.stack([f[cz + dz, cy + dy, cx + dx] for dz, dy, dx in _CORNERS], 1)
    total = np.zeros((len(cz), 3), np.float32)
    crossings = np.zeros(len(cz), np.float32)
    for a, b in _EDGES:
        va, vb = values[:, a], values[:, b]
        crossed = (va > 0) != (vb > 0)
        t = np.where(crossed, va / np.where(crossed, va - vb, 1.0), 0.0).astype(np.float32)
        total += crossed[:, None] * (_CORNER_XYZ[a] + t[:, None] * (_CORNER_XYZ[b] - _CORNER_XYZ[a]))
        crossings += crossed
    del values
    points = total / crossings[:, None] + np.stack([cx, cy, cz], 1).astype(np.float32) - 1.0   # back to the unpadded field
    cells = (cz.astype(np.int64) * (Y - 1) + cy) * (X - 1) + cx            # in order: np.nonzero walks the array in order

    def cell(z: np.ndarray, y: np.ndarray, x: np.ndarray) -> np.ndarray:
        return np.searchsorted(cells, (z.astype(np.int64) * (Y - 1) + y) * (X - 1) + x)

    quads = []
    # An edge between two neighbouring numbers, one above the level and one not, is shared by four cells. Their points
    # make a square across it, wound by which end is inside.
    for axis in range(3):
        lo = [slice(1, Z - 1), slice(1, Y - 1), slice(1, X - 1)]
        hi = list(lo)
        lo[2 - axis] = slice(0, (Z, Y, X)[2 - axis] - 1)
        hi[2 - axis] = slice(1, (Z, Y, X)[2 - axis])
        start, end = inside[tuple(lo)], inside[tuple(hi)]
        ez, ey, ex = np.nonzero(start != end)
        lower_in = start[ez, ey, ex]
        ez, ey, ex = ez + (axis != 2), ey + (axis != 1), ex + (axis != 0)
        if axis == 0:     # along a row: the cells round it in (row, slice)
            ring = [cell(ez - 1, ey - 1, ex), cell(ez - 1, ey, ex), cell(ez, ey, ex), cell(ez, ey - 1, ex)]
        elif axis == 1:   # down a column: in (slice, column)
            ring = [cell(ez - 1, ey, ex - 1), cell(ez, ey, ex - 1), cell(ez, ey, ex), cell(ez - 1, ey, ex)]
        else:             # across slices: in (column, row)
            ring = [cell(ez, ey - 1, ex - 1), cell(ez, ey - 1, ex), cell(ez, ey, ex), cell(ez, ey, ex - 1)]
        quad = np.stack(ring, 1)
        quad[~lower_in] = quad[~lower_in][:, ::-1]
        quads.append(quad)
    quad = np.concatenate(quads, 0)
    triangles = np.concatenate([quad[:, [0, 1, 2]], quad[:, [0, 2, 3]]], 0).astype(np.uint32)
    return points, triangles


def triangles_in(field: np.ndarray, level: float) -> int:
    """How many triangles surface_nets would make of this: two for each pair of neighbours with the surface between them,
    or for each number above the level at the field's own edge. Counted first, since making too many takes gigabytes."""
    inside = field > level
    between = 0
    for axis in range(3):
        along = np.moveaxis(inside, axis, 0)
        between += np.count_nonzero(along[1:] != along[:-1]) + np.count_nonzero(along[0]) + np.count_nonzero(along[-1])
    return 2 * between


def _roots(count: int, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Which piece each of `count` things belongs to, where a[k] is joined to b[k]: the lowest numbered one it's joined
    to, through any number of others."""
    parent = np.arange(count, dtype=np.int64)
    while True:
        pa, pb = parent[a], parent[b]
        differ = pa != pb
        if not differ.any():
            return parent
        np.minimum.at(parent, np.maximum(pa[differ], pb[differ]), np.minimum(pa[differ], pb[differ]))
        while True:                                       # every point straight to its piece's lowest point
            hop = parent[parent]
            if np.array_equal(hop, parent):
                break
            parent = hop


def keep_pieces(points: np.ndarray, triangles: np.ndarray, share: float) -> tuple[np.ndarray, np.ndarray]:
    """The surface without its small separate pieces (speckle, the edge of a table): only pieces with at least `share`
    of the largest one's triangles stay. Points no triangle uses are dropped."""
    if not len(triangles):
        return points, triangles
    root = _roots(len(points), triangles.reshape(-1), triangles[:, [1, 2, 0]].reshape(-1))
    piece = root[triangles[:, 0]]
    sizes = np.bincount(piece, minlength=len(points))
    triangles = triangles[sizes[piece] >= share * sizes.max()]
    used = np.zeros(len(points), bool)
    used[triangles.reshape(-1)] = True
    renumber = np.cumsum(used) - 1
    return points[used], renumber[triangles].astype(np.uint32)


def _grow(mask: np.ndarray, steps: int) -> np.ndarray:
    """The mask and everything within `steps` of it, a step being to a neighbour across a face."""
    grown = mask.copy()
    for _ in range(steps):
        was = grown.copy()
        for axis in range(3):
            ahead = [slice(None)] * 3
            behind = [slice(None)] * 3
            ahead[axis], behind[axis] = slice(1, None), slice(None, -1)
            grown[tuple(ahead)] |= was[tuple(behind)]
            grown[tuple(behind)] |= was[tuple(ahead)]
    return grown


class Runs(NamedTuple):
    """A mask's runs along its rows, in order: each one's slice, row, first column and the column after its last, and
    the piece it belongs to (the number of the piece's first run)."""
    slice: np.ndarray
    row: np.ndarray
    start: np.ndarray
    end: np.ndarray
    piece: np.ndarray


def pieces(mask: np.ndarray) -> Runs:
    """The separate pieces of a mask, found a row at a time: each run along a row is joined to the runs it touches in the
    row before and in the same row a slice before, and a piece is everything joined."""
    _, rows, columns = mask.shape
    edges = np.diff(np.pad(mask, ((0, 0), (0, 0), (1, 1))).astype(np.int8), axis=2)
    run_slice, run_row, starts = np.nonzero(edges == 1)
    ends = np.nonzero(edges == -1)[2]
    del edges
    count = len(starts)
    line = run_slice.astype(np.int64) * rows + run_row      # which row of the whole block each run lies along
    width = columns + 1
    begin, finish = line * width + starts, line * width + ends
    a: list[np.ndarray] = []
    b: list[np.ndarray] = []
    for back, has in ((1, run_row > 0), (rows, run_slice > 0)):
        other = line - back
        # The runs along the other row that share a column with this one: a stretch of the sorted runs.
        first = np.searchsorted(finish, other * width + starts, side="right")
        last = np.searchsorted(begin, other * width + ends, side="left")
        touching = np.where(has, np.maximum(last - first, 0), 0)
        total = int(touching.sum())
        a.append(np.repeat(np.arange(count), touching))
        b.append(np.repeat(first, touching) + np.arange(total) - np.repeat(np.cumsum(touching) - touching, touching))
    return Runs(run_slice, run_row, starts, ends, _roots(count, np.concatenate(a), np.concatenate(b)))


def filled(shape: tuple[int, ...], runs: Runs, chosen: np.ndarray) -> np.ndarray:
    """A mask of the chosen runs."""
    slices, rows, columns = shape
    marks = np.zeros((slices, rows, columns + 1), np.int8)
    marks[runs.slice[chosen], runs.row[chosen], runs.start[chosen]] = 1
    marks[runs.slice[chosen], runs.row[chosen], runs.end[chosen]] = -1
    return np.cumsum(marks, axis=2, dtype=np.int8)[:, :, :columns] > 0


def loose_pieces_out(block: np.ndarray, share: float = 0.05, reach: int = 6) -> np.ndarray:
    """A CT's 3D copy with only the body in it: whatever is above the skin's level but apart from the body and small
    beside it (a head holder, a pad's edge, the rim of a table) becomes air, and so does the smoothed edge around it, up
    to `reach` steps out, short of the body's own edge. So does anything fainter, down to where a 3D look begins to show
    it (a strap, a wisp of hair, what's left of a holder's edge), that isn't joined to the body even through other faint
    things. In place; returns the block."""
    runs = pieces(block > TISSUES["skin"])
    if not len(runs.piece):
        return block
    sizes = np.bincount(runs.piece, weights=runs.end - runs.start, minlength=len(runs.piece))
    small = sizes[runs.piece] < share * sizes.max()
    if small.any():
        gone = _grow(filled(block.shape, runs, small), reach) & ~_grow(filled(block.shape, runs, ~small), reach // 2)
        block[gone] = AIR
    faint = pieces(block > FAINT)
    # Each of the body's runs lies within one of the faint runs: the one starting last at or before it, in order.
    rows, width = block.shape[1], block.shape[2] + 1

    def order(r: Runs) -> np.ndarray:
        return (r.slice.astype(np.int64) * rows + r.row) * width + r.start
    within = np.searchsorted(order(faint), order(runs)[~small], side="right") - 1
    joined = np.zeros(len(faint.piece), bool)
    joined[faint.piece[within]] = True
    apart = ~joined[faint.piece]
    if apart.any():
        block[filled(block.shape, faint, apart)] = AIR
    return block


def smooth_surface(points: np.ndarray, triangles: np.ndarray, rounds: int) -> np.ndarray:
    """Taubin's smoothing: each point moved toward its neighbours' middle, then back out a little more, so the surface
    loses its steps and speckle without shrinking."""
    if not rounds or not len(triangles):
        return points
    n = len(points)
    # Each edge once: two triangles share most of them.
    edges = np.unique(np.concatenate([np.minimum(triangles[:, a], triangles[:, b]).astype(np.int64) * n + np.maximum(triangles[:, a], triangles[:, b])
                                      for a, b in ((0, 1), (1, 2), (2, 0))]))
    low, high = (edges // n).astype(np.intp), (edges % n).astype(np.intp)
    del edges
    neighbours = np.maximum(np.bincount(low, minlength=n) + np.bincount(high, minlength=n), 1).astype(np.float32)
    p = points.astype(np.float32).copy()
    for _ in range(rounds):
        for factor in (0.5, -0.53):
            middle = np.stack([np.bincount(low, weights=p[high, k], minlength=n) + np.bincount(high, weights=p[low, k], minlength=n)
                               for k in range(3)], 1) / neighbours[:, None]
            p += factor * (middle - p)
    return p


def surface(numbers: np.ndarray, affine: np.ndarray, tissue: str, level: str) -> tuple[np.ndarray, np.ndarray]:
    """A CT's surface of skin or bone for one kind of device: points in millimetres, in the scan's space, and triangles
    facing out."""
    most, side = MESH_LEVELS[level]
    spacing = spacing_for(numbers.shape, steps_of(affine), most, side)
    for _ in range(4):
        block, placed = even_copy(numbers, affine, spacing, ct=True)
        # Only the body, as in the 3D copy: a table under it is a piece of its own, little beside the body but wide and
        # flat, so it has more surface than many a piece kept for its size.
        loose_pieces_out(block)
        for axis in range(3):
            block = _blur(block, axis, SOFTEN[tissue])
        count = triangles_in(block, TISSUES[tissue])
        if count <= MAX_TRIANGLES:
            break
        spacing *= math.sqrt(count / MAX_TRIANGLES) * 1.05
    points, triangles = surface_nets(block, TISSUES[tissue])
    del block
    points, triangles = keep_pieces(points, triangles, 0.05 if tissue == "skin" else 0.005)
    # Steps left by slices far apart are a few points wide: more rounds the further apart they were.
    steps = steps_of(affine)
    rounds = 12 + (int(round(8 * steps[2] / spacing)) if thick(steps) else 0)
    points = smooth_surface(points, triangles, min(rounds, 60))
    mm = points.astype(np.float64) @ placed[:3, :3].T + placed[:3, 3]
    if np.linalg.det(placed[:3, :3]) < 0:                   # a mirrored layout turns the triangles inside out
        triangles = triangles[:, [0, 2, 1]]
    return mm.astype(np.float32), np.ascontiguousarray(triangles, dtype=np.uint32)


def mz3(points: np.ndarray, triangles: np.ndarray) -> bytes:
    """A surface in NiiVue's own compact format (MZ3: triangles and points, no colours), packed with gzip, which NiiVue
    unpacks itself."""
    header = struct.pack("<HHIII", 23117, 3, len(triangles), len(points), 0)
    packer = zlib.compressobj(6, zlib.DEFLATED, 31)
    body = packer.compress(header) + packer.compress(np.ascontiguousarray(triangles, "<u4").tobytes())
    return body + packer.compress(np.ascontiguousarray(points, "<f4").tobytes()) + packer.flush()
