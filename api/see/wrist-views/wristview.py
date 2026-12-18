"""The line an arm's pads close on, and a scale at their depth, drawn into its wrist camera's picture.

A wrist picture looks along the fingers and has no depth (api/see/WRIST_VIEWS.md): on 2026-12-07 a cap that looked
between the fingers met a close of 0.0 mm. What can be drawn truly is where the two fingertips are for the
gripper's present opening, the line between them, and how long 10 mm is at that depth - measured once per arm
with the fingers themselves (admin/site/calibrate_wrist_view.py -> site/registry/calibration/wrist/<camera>.json).
A thing is between the pads only if it lies on that line between the two marks *and* is as large in the picture
as its size says at that scale; nearer or farther, it is larger or smaller.

snapshot_all draws this on every wrist view it returns (hub/multiview.py). Nothing here refuses anything.

A unit since 2026-12-11 (it was hub/wristview.py from 12-07): a way of seeing, which a better drawing may replace
(docs/OPERATIONS.md, "What goes in hub/"). `from hub import wristview` gives this same module.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
# the hub this copy belongs to: the common tree (<hub>/api/see/wrist-views) or a member's working copy of it
ROOT = Path(os.environ.get("WETROBO_HUB") or next(
    (p for p in HERE.parents if (p / "hub" / "vision.py").is_file()), HERE.parents[2]))
CAL = ROOT / "site" / "registry" / "calibration" / "wrist"


def calibration(camera: str) -> dict | None:
    try:
        cal = json.loads((CAL / f"{camera}.json").read_text())
    except (OSError, ValueError):
        return None
    return cal if cal.get("fitted") else None


def jaw_width_mm(arm: str) -> float | None:
    """The arm's present opening: its published gripper ratio times the gripper's full opening."""
    try:
        ratio = json.loads((ROOT / "state" / f"{arm}.json").read_text()).get("gripper_ratio")
        widest = json.loads((ROOT / "site" / "arms" / f"{arm}.json").read_text()).get("gripper", {}).get("max_opening_m", 0.07)
    except (OSError, ValueError):
        return None
    return None if ratio is None else float(ratio) * float(widest) * 1000


def marks(cal: dict, width_mm: float) -> dict:
    """Where the fingertips are for this opening, in fractions of the upright picture, and the scale there."""
    f = cal["fit"]
    at = lambda name: f[name][0] * width_mm + f[name][1]  # noqa: E731
    return {"left": [at("left_x"), at("left_y")], "right": [at("right_x"), at("right_y")],
            "ten_mm": 10.0 * float(cal["picture_widths_per_mm"])}


def draw(image_path: str | Path, camera: str, arm: str, width_mm: float | None = None) -> dict | None:
    """Draw the closing line, the two fingertip marks and 10 mm ticks into the picture file; None when this camera
    has no calibration or the arm's opening is not known."""
    cal = calibration(camera)
    width_mm = jaw_width_mm(arm) if width_mm is None else width_mm
    if cal is None or width_mm is None:
        return None
    import cv2
    img = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if img is None:
        return None
    h, w = img.shape[:2]
    m = marks(cal, width_mm)
    (lx, ly), (rx, ry) = m["left"], m["right"]
    p0, p1 = (int(lx * w), int(ly * h)), (int(rx * w), int(ry * h))
    slope = (p1[1] - p0[1]) / max(1, p1[0] - p0[0])
    line = lambda x: (int(x), int(p0[1] + slope * (x - p0[0])))  # noqa: E731
    cv2.line(img, line(0), line(w - 1), (0, 255, 255), 2)
    step, mid = m["ten_mm"] * w, (p0[0] + p1[0]) / 2
    k = 0
    while step > 4 and (mid + k * step < w or mid - k * step >= 0):            # ticks every 10 mm from the middle
        for x in {mid + k * step, mid - k * step}:
            if 0 <= x < w:
                cv2.line(img, (int(x), line(x)[1] - (10 if k % 5 == 0 else 6)), (int(x), line(x)[1] + (10 if k % 5 == 0 else 6)), (0, 255, 255), 2)
        k += 1
    for p in (p0, p1):
        if 0 <= p[0] < w:
            cv2.circle(img, p, 9, (0, 0, 255), 2)
    text = f"pads close on this line ({width_mm:.0f} mm open now); ticks: 10 mm at the pads' depth"
    cv2.rectangle(img, (0, h - 26), (w, h), (0, 0, 0), -1)
    cv2.putText(img, text, (6, h - 8), cv2.FONT_HERSHEY_SIMPLEX, max(0.4, w / 1500), (0, 255, 255), 1, cv2.LINE_AA)
    cv2.imwrite(str(image_path), img)
    return {"jaw_width_mm": round(width_mm, 1), "left": [round(v, 3) for v in m["left"]], "right": [round(v, 3) for v in m["right"]],
            "ten_mm_in_picture_widths": round(m["ten_mm"], 4)}
