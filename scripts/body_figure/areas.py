"""Where each body area lies on the Scans page's figures, from where the fitted skeleton's bones lie in the renders.

    python scripts/body_figure/areas.py OUT/male-bones.json OUT/female-bones.json > app/static/js/scan-body-areas.js

The bones file is written by fit_skeleton.py beside its renders: for every bone, the box it fills in the front view
and the boxes of its top and bottom ends, as percentages of the picture's width and height. An area is drawn as a
few simple shapes in the picture's own pixels (1160 by 2000): a box, an ellipse, or a capsule along a bone. The page
lights the area by showing the lit render through those shapes, softened at the edges.

The shapes are an illustration: a scan's coordinates have no fixed place on a body, so this only shows which part of
the body a scan is of, as the person confirmed it. Beside the areas is the body's outline, row by row, so the page can
set labels clear of it."""

from __future__ import annotations

import json
import sys

W, H = 1160, 2000
SIDES = {"right": "R", "left": "L"}        # the body's own sides: its right is on the picture's left


def areas(bones: dict) -> dict:
    def box(name: str, part: str = "box") -> list[float]:
        x0, x1, y0, y1 = bones[name][part]
        return [x0 * W / 100, x1 * W / 100, y0 * H / 100, y1 * H / 100]

    def union(*boxes: list[float]) -> list[float]:
        return [min(b[0] for b in boxes), max(b[1] for b in boxes), min(b[2] for b in boxes), max(b[3] for b in boxes)]

    def centre(b: list[float]) -> tuple[float, float]:
        return ((b[0] + b[1]) / 2, (b[2] + b[3]) / 2)

    def along(a: tuple[float, float], b: tuple[float, float], t: float) -> tuple[float, float]:
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

    def rect(b: list[float], px: float = 0, py: float = 0, r: float = 24) -> dict:
        return {"rect": [b[0] - px, b[2] - py, b[1] - b[0] + 2 * px, b[3] - b[2] + 2 * py], "r": r}

    def ellipse(c: tuple[float, float], rx: float, ry: float) -> dict:
        return {"ellipse": [c[0], c[1], rx, ry]}

    def capsule(a: tuple[float, float], b: tuple[float, float], r: float) -> dict:
        return {"capsule": [a[0], a[1], b[0], b[1]], "r": r}

    skull, rib, hip = box("skull"), box("ripcage"), box("hip")
    body = box("_body")
    rows = {int(k): v for k, v in bones["_rows"].items()}
    neck_row = rows[int(bones["skull"]["box"][3]) + 1]          # just under the jaw, before it widens into the shoulders
    clav_top = min(box("clavicle.L")[2], box("clavicle.R")[2])
    rib_w, rib_h = rib[1] - rib[0], rib[3] - rib[2]
    mid = (rib[0] + rib[1]) / 2
    found: dict[str, dict] = {
        "head": {"shapes": [ellipse(centre([skull[0], skull[1], body[2], skull[3]]), (skull[1] - skull[0]) / 2 + 30, (skull[3] - body[2]) / 2 + 8)]},
        "face": {"shapes": [ellipse((mid, skull[2] + 0.64 * (skull[3] - skull[2])), (skull[1] - skull[0]) / 2 - 10, 0.37 * (skull[3] - skull[2]))]},
        "neck": {"shapes": [rect([neck_row[0] * W / 100, neck_row[1] * W / 100, skull[3] - 26, clav_top + 14], 8, 0, 34)]},
        "chest": {"shapes": [rect([rib[0], rib[1], clav_top, rib[3]], 18, 26, 60)]},
        "heart": {"shapes": [ellipse((mid + 0.06 * rib_w, rib[2] + 0.6 * rib_h), 0.15 * rib_w, 0.16 * rib_h)]},
        "upper_back": {"shapes": [rect(union(box("shoulder_scapula.L"), box("shoulder_scapula.R"), box("spine_thoracic_t1"), box("spine_thoracic_t12")), 10, 8, 50)]},
        "abdomen": {"shapes": [rect([hip[0], hip[1], rib[3] - 0.28 * rib_h, hip[2] + 60], 24, 0, 60)]},
        "lower_back": {"shapes": [rect(union(box("spine_lumbar_l1"), box("sacral")), 42, 6, 40)]},
        "pelvis": {"shapes": [rect(hip, 18, 14, 60)]},
        "whole_body": {"shapes": [{"rect": [0, 0, W, H], "r": 0}]},
    }
    for side, s in SIDES.items():
        def b(name: str, part: str = "box") -> list[float]:
            return box(f"{name}.{s}", part)
        outward = -1 if s == "R" else 1           # toward the picture's edge on this side
        breast_c = (mid + outward * 0.24 * rib_w, rib[2] + 0.46 * rib_h)
        hum_top, hum_bottom = centre(b("arm_humerus", "top")), centre(b("arm_humerus", "bottom"))
        fore_top = centre(union(b("arm_radius", "top"), b("arm_ulna", "top")))
        fore_bottom = centre(union(b("arm_radius", "bottom"), b("arm_ulna", "bottom")))
        carpus = centre(b("hand_center"))
        tips = centre(union(*(b(f"distal.{f}") for f in ("index", "middle", "ring", "little"))))
        fem_top, fem_bottom = centre(b("leg_femur", "top")), centre(b("leg_femur", "bottom"))
        knee = centre(b("leg_patella"))
        shin_top = centre(union(b("leg_tibula", "top"), b("leg_fibula", "top")))
        shin_bottom = centre(union(b("leg_tibula", "bottom"), b("leg_fibula", "bottom")))
        talus = centre(b("foot_talus"))
        foot = union(b("foot_talus"), b("foot_calcaneus"), *(b(f"metatarsal.{i}") for i in range(1, 6)), *(b(f"distal.{i}") for i in range(1, 6)))
        shoulder = centre(union(b("arm_humerus", "top"), b("clavicle", "top")))
        sided = {
            "breast": [ellipse(breast_c, 0.15 * rib_w, 0.14 * rib_h)],
            "shoulder": [ellipse((shoulder[0] + outward * 6, shoulder[1] + 8), 86, 92)],
            "arm": [capsule(along(hum_top, hum_bottom, 0.16), along(hum_top, hum_bottom, 0.86), 36)],
            "elbow": [ellipse(along(hum_bottom, fore_top, 0.5), 50, 52)],
            "forearm": [capsule(along(fore_top, fore_bottom, 0.14), along(fore_top, fore_bottom, 0.86), 32)],
            "wrist": [ellipse(along(fore_bottom, carpus, 0.45), 38, 36)],
            "hand": [capsule(carpus, tips, 48)],
            "hip": [ellipse((fem_top[0] - outward * 6, fem_top[1] + 6), 72, 68)],
            "thigh": [capsule(along(fem_top, fem_bottom, 0.2), along(fem_top, fem_bottom, 0.84), 58)],
            "knee": [ellipse(knee, 60, 58)],
            "leg": [capsule(along(shin_top, shin_bottom, 0.16), along(shin_top, shin_bottom, 0.86), 44)],
            "ankle": [ellipse(talus, 46, 38)],
            "foot": [rect(foot, 16, 10, 30)],
        }
        for key, shapes in sided.items():
            found.setdefault(key, {"sides": {}})["sides"][side] = shapes
    # How far the body reaches either way at each 1% of the picture's height, arms included: the page sets the areas'
    # labels beside the body, never over it.
    found["outline"] = [[v * W / 100 for v in rows[k]] if k in rows else None for k in range(100)]
    return {k: _rounded(v) for k, v in found.items()}


def _rounded(value):
    if isinstance(value, float):
        return round(value)
    if isinstance(value, list):
        return [_rounded(v) for v in value]
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    return value


def main() -> None:
    male, female = (json.load(open(path)) for path in sys.argv[1:3])
    data = {"size": [W, H], "male": areas(male), "female": areas(female)}
    print("// Made by scripts/body_figure/areas.py from the fitted skeletons: where each body area lies on the figures,")
    print("// in the pictures' own pixels. Don't edit by hand.")
    print(f"export const FIGURES = {json.dumps(data, separators=(',', ':'))};")


if __name__ == "__main__":
    main()
