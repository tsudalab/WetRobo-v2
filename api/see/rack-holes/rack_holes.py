"""Racks: where their holes are, how big, which are free, and whether a held object is really in one.

Two questions came up when a 50 mL tube had to go into the blue rack on the left table (firstbench,
2026-12-02): which holes fit the tube, and is the tube really down in the hole before the gripper lets go.
Without an answer to the first, the agent spent half an hour finding out from pictures that the rack has
two hole sizes, and pushed a tube against a small hole's rim until it slipped in the fingers. Without the
second, it let go of a tube that rested on a rim a few millimetres deep, twice, and the tube fell twice.

    free_holes(29.5, "arm4")      holes of the rack that a 29.5 mm object fits into and nothing stands in,
                                  each with its centre on the top deck and its axis in arm4's frame
    holes("front", "arm4")        every hole one camera sees, round or not, free or not, with a picture
    insertion(hole, top, body, length_mm=115, object_dia_mm=29)
                                  from two points on the held object's visible part (top and a point lower on
                                  its body) and its length: how deep its bottom is below the top deck, whether
                                  its axis goes through the hole, and how tilted it is; call it before letting go

How the holes are measured. A rack's facts are kept with the object registry (`describe_object`, field
`rack`): its colour, how high its top deck is above the table, and the nominal hole sizes if someone knows
them. A camera picture is masked by the rack's colour; every enclosed gap in the mask is a candidate hole;
its outline is cut by the viewing rays with the top deck's plane, which is the arm's own table (where the
closed fingertips touch it, along the arm's true vertical) raised by the deck height; a circle is fitted to
the outline on that plane. The depth camera is not used for the deck: on a lattice of holes the iPhones'
depth mixes the deck with the table seen through the holes and puts the whole rack within 2 cm of the table
(front camera, 2026-12-02). Depth is used only to see whether something stands up out of a hole.

Accuracy. The fitted centre is only as good as the deck height: the front camera looks at the left table
about 22 degrees below horizontal, so a deck height wrong by 2 mm moves the centres by about 5 mm along the
view. Measure the deck height once with two cameras (a reviewed point on the deck, `deck_height_from_point`)
and record it. Holes are reported as round only when most of their outline fits one circle; a hole with a
tube in it, cut by the view's edge or hidden behind something is reported but not offered as free.

Nothing here moves an arm or refuses anything: the answers are for the agent to act on.

A unit of the common tree (api/see/rack-holes), not hub code: it is a way of seeing racks that someone may do
better (hub/README's rule, 2026-12-02). The hub tool `rack_holes` only calls it. It was hub/racks.py for its
first hours.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
# the hub this copy belongs to: the common tree (<hub>/api/see/rack-holes) or a member's working copy of it
ROOT = Path(os.environ.get("WETROBO_HUB") or next(
    (p for p in HERE.parents if (p / "hub" / "vision.py").is_file()), HERE.parents[2]))
sys.path.insert(0, str(ROOT))

OUT = ROOT / "state" / "racks"                 # pictures; a sandbox that cannot write there gets a temporary folder
DEFAULT_TABLE_UP_M = 0.3895        # firstbench's tables: closed fingertips touch them here along the arm's vertical

# OpenCV HSV (hue 0-179). First guesses for the bench's racks; look at the picture `holes` saves before
# trusting a mask, and record a rack's own range with `record --hue` when these do not fit.
COLOURS = {
    "blue": {"hue": [[100, 130]], "min_saturation": 120, "min_value": 60},
    "green": {"hue": [[40, 85]], "min_saturation": 100, "min_value": 60},
    "yellow": {"hue": [[18, 35]], "min_saturation": 110, "min_value": 90},
    "red": {"hue": [[0, 8], [170, 179]], "min_saturation": 120, "min_value": 60},
}

ROUND_TOL_M = 0.0015
SAME_HOLE_M = 0.006                # two cameras' holes closer than this are the same hole
STANDING_M = 0.015                 # something higher than this above the deck stands in the hole
STANDING_SHARE = 0.25


# ---- facts -------------------------------------------------------------------------------------------
def facts(rack: str) -> dict:
    """The rack's recorded facts (colour, deck height, hole sizes), from the object registry."""
    from hub import objects
    rec = objects.record(rack)
    out = dict((rec.get("facts") or {}).get("rack") or {})
    if not out:
        raise KeyError(f"{rack} has no rack facts yet: record its colour and deck height with the hub tool "
                       f"describe_object(name='{rack}', rack={{colour, deck_height_mm}}), or "
                       f"`python3 rack_holes.py record {rack} --colour blue --deck-height-mm H --by <name>`")
    return out


def record(rack: str, by: str, colour: str | None = None, hue: list | None = None,
           deck_height_mm: float | None = None, hole_dia_mm: list | None = None,
           how_measured: str = "", quote: str = "") -> dict:
    """Add or change a rack's facts. Fields given replace; others are kept."""
    from hub import objects
    try:
        current = dict((objects.record(rack).get("facts") or {}).get("rack") or {})
    except KeyError:
        current = {}
    if colour:
        current["colour"] = colour
    if hue:
        current["hue"] = [list(map(int, h)) for h in hue]
    if deck_height_mm is not None:
        current["deck_height_mm"] = round(float(deck_height_mm), 1)
    if hole_dia_mm:
        current["hole_dia_mm"] = [round(float(d), 1) for d in hole_dia_mm]
    if how_measured:
        current["how_measured"] = how_measured
    current["updated"] = time.strftime("%Y-%m-%d")
    return objects.describe(rack, by, quote, rack=current)


def colour_range(rack_facts: dict) -> dict:
    base = dict(COLOURS.get(rack_facts.get("colour") or "", {}))
    if rack_facts.get("hue"):
        base["hue"] = rack_facts["hue"]
    if not base.get("hue"):
        raise ValueError(f"no colour for this rack: give colour (one of {sorted(COLOURS)}) or hue ranges")
    base.setdefault("min_saturation", 100)
    base.setdefault("min_value", 60)
    return base


def colour_mask(rgb: np.ndarray, colour: dict) -> np.ndarray:
    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hue = hsv[..., 0]
    mask = np.zeros(hue.shape, bool)
    for lo, hi in colour["hue"]:
        mask |= (hue >= lo) & (hue <= hi)
    return mask & (hsv[..., 1] >= colour["min_saturation"]) & (hsv[..., 2] >= colour["min_value"])


def rack_colour_component(mask: np.ndarray) -> tuple[np.ndarray, dict]:
    """Prefer the connected colour region enclosing most gaps, then most pixels.

    A distant blue cap/phone must not expand the rack's projected deck bounds.
    This selects image evidence only; no motion rule or physical threshold.
    An explicit image region in holes() keeps its original mask instead.
    """
    import cv2
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    candidates = []
    for label in range(1, count):
        x, y, w, h, _ = stats[label]
        component = (labels[y:y+h, x:x+w] == label).astype(np.uint8)
        _, hierarchy = cv2.findContours(component, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        enclosed = 0 if hierarchy is None else int(np.sum(hierarchy[0, :, 3] >= 0))
        candidates.append((enclosed, int(stats[label, cv2.CC_STAT_AREA]), label))
    if not candidates:
        return mask, dict(components=0, selected=None)
    gaps, area, selected = max(candidates)
    return labels == selected, dict(components=len(candidates), selected=selected,
                                   enclosed_gaps=gaps, colour_pixels=area)


# ---- the arm's table and the deck --------------------------------------------------------------------
def arm_table(arm: str) -> tuple[np.ndarray, float]:
    """(true up in the arm's frame, the table's height along it), from the arm's profile."""
    from hub import registry
    profile = {a["name"]: a for a in registry.arms()}[arm]
    frame = profile.get("frame") or {}
    up = np.asarray(frame.get("vertical_m", [0.0, 0.0, 1.0]), float)
    return up / np.linalg.norm(up), float(frame.get("table_up_m", DEFAULT_TABLE_UP_M))


def transform(camera: str, arm: str) -> np.ndarray:
    """The accepted camera-to-arm transform (4x4)."""
    from hub import vision
    path = vision.calibration_path(camera, arm)
    rec = json.loads(path.read_text()) if path.is_file() else {}
    if not rec.get("accepted"):
        raise PermissionError(f"no accepted transform from {camera} into {arm} ({path.name})")
    return np.asarray(rec["T_robot_camera"], float)


def deck_height_from_point(arm: str, point_m) -> float:
    """Height (mm) above the arm's table of a point measured on the deck in the arm's frame — e.g. a
    reviewed point picked on the deck in two calibrated cameras and triangulated
    (cap/cap_rotation/triangulate_reviewed_point.py)."""
    up, table_up = arm_table(arm)
    return round((float(np.asarray(point_m, float) @ up) - table_up) * 1000, 1)


def _plane_in_camera(T: np.ndarray, up: np.ndarray, height_m: float) -> tuple[np.ndarray, float]:
    """The plane {p_arm . up = height_m} in camera coordinates: (normal, offset) with p.normal + offset = 0."""
    R, t = T[:3, :3], T[:3, 3]
    return R.T @ up, float(t @ up - height_m)


def _rays_to_plane(frame, uv: np.ndarray, normal: np.ndarray, offset: float) -> np.ndarray:
    d = np.c_[(uv[:, 0] - frame.cx) / frame.fx, (uv[:, 1] - frame.cy) / frame.fy, np.ones(len(uv))]
    denom = d @ normal
    with np.errstate(divide="ignore", invalid="ignore"):
        s = -offset / denom
    s[(np.abs(denom) < 1e-9) | (s <= 0)] = np.nan
    return d * s[:, None]


def fit_circle(xy: np.ndarray, tol: float = ROUND_TOL_M, iterations: int = 300, seed: int = 0) -> dict | None:
    """A circle through most of these 2-D points (metres): centre, radius, the share within tol, rms."""
    xy = xy[np.all(np.isfinite(xy), axis=1)]
    if len(xy) < 8:
        return None

    def through(p):
        a = np.c_[2 * p, np.ones(len(p))]
        sol = np.linalg.lstsq(a, (p ** 2).sum(1), rcond=None)[0]
        c = sol[:2]
        r2 = sol[2] + c @ c
        return (c, float(np.sqrt(r2))) if r2 > 0 else (None, None)

    rng = np.random.default_rng(seed)
    best, best_in = None, None
    for _ in range(iterations):
        c, r = through(xy[rng.choice(len(xy), 3, replace=False)])
        if c is None:
            continue
        inliers = np.abs(np.linalg.norm(xy - c, axis=1) - r) < tol
        if best_in is None or inliers.sum() > best_in.sum():
            best, best_in = (c, r), inliers
    if best is None or best_in.sum() < 3:
        return None
    c, r = through(xy[best_in])                       # refine on the inliers
    if c is None:
        return None
    resid = np.linalg.norm(xy - c, axis=1) - r
    inliers = np.abs(resid) < tol
    return {"centre": c, "radius": r, "inlier_share": float(inliers.mean()),
            "rms_m": float(np.sqrt(np.mean(resid[inliers] ** 2))) if inliers.any() else None}


# ---- measuring ---------------------------------------------------------------------------------------
class Deck:
    """The rack's top deck as a plane seen by one camera, with a top-down picture of it.

    Points on the deck are (x, y) metres in the plane's own basis; `pixels` takes them into the camera's
    picture and `arm` into the arm's frame. A view straight down onto a plane is a homography of the camera's
    picture, so in `top` (PX_PER_MM pixels per millimetre) the holes are circles again, whatever the slant.
    """

    def __init__(self, frame, T: np.ndarray, up: np.ndarray, height_m: float):
        self.frame, self.T, self.up = frame, T, up
        self.normal, self.offset = _plane_in_camera(T, up, height_m)
        # the top view as a person at the camera would see the deck from above: the camera's side at the
        # bottom (e2, picture rows, toward the camera), not mirrored (e1 x e2 = down)
        forward = np.array([0.0, 0, 1]) - self.normal[2] * self.normal
        if np.linalg.norm(forward) < 1e-6:                    # looking straight down
            forward = np.array([0.0, -1, 0]) - self.normal[1] * self.normal
        self.e2 = -forward / np.linalg.norm(forward)
        self.e1 = np.cross(self.normal, self.e2)
        self.origin = -self.offset * self.normal              # the plane's point nearest the camera

    def from_pixels(self, uv: np.ndarray) -> np.ndarray:
        p = _rays_to_plane(self.frame, np.asarray(uv, float), self.normal, self.offset)
        return np.c_[(p - self.origin) @ self.e1, (p - self.origin) @ self.e2]

    def camera_points(self, xy: np.ndarray) -> np.ndarray:
        xy = np.atleast_2d(xy)
        return self.origin + xy[:, :1] * self.e1 + xy[:, 1:2] * self.e2

    def pixels(self, xy: np.ndarray) -> np.ndarray:
        p = self.camera_points(xy)
        f = self.frame
        return np.c_[f.fx * p[:, 0] / p[:, 2] + f.cx, f.fy * p[:, 1] / p[:, 2] + f.cy]

    def arm(self, xy: np.ndarray) -> np.ndarray:
        p = self.camera_points(xy)
        return p @ self.T[:3, :3].T + self.T[:3, 3]

    def top_view(self, mask: np.ndarray, margin_m: float = 0.01):
        """A top-down picture of the deck around the rack's pixels: (picture, mask, xy of pixel (0, 0))."""
        import cv2
        vs, us = np.nonzero(mask)
        if len(us) < 50:
            return None, None, None
        step = max(1, len(us) // 20000)
        xy = self.from_pixels(np.c_[us[::step], vs[::step]])
        xy = xy[np.all(np.isfinite(xy), axis=1)]
        lo = np.percentile(xy, 0.5, axis=0) - margin_m
        hi = np.percentile(xy, 99.5, axis=0) + margin_m
        size = np.ceil((hi - lo) * 1000 * PX_PER_MM).astype(int)
        if np.any(size <= 0) or np.prod(size) > 4e6:
            return None, None, None
        gx, gy = np.meshgrid(lo[0] + np.arange(size[0]) / PX_PER_MM / 1000,
                             lo[1] + np.arange(size[1]) / PX_PER_MM / 1000)
        uv = self.pixels(np.c_[gx.ravel(), gy.ravel()]).reshape(size[1], size[0], 2).astype(np.float32)
        top = cv2.remap(self.frame.rgb, uv[..., 0], uv[..., 1], cv2.INTER_LINEAR, borderValue=(0, 0, 0))
        top_mask = cv2.remap(mask.astype(np.uint8), uv[..., 0], uv[..., 1], cv2.INTER_NEAREST, borderValue=0) > 0
        return top, top_mask, lo


PX_PER_MM = 4.0
HOUGH_VOTES = 18                   # circle-finder threshold in the top view; the rim checks below weed it out
RIM_COVERAGE = 0.5                 # share of the rim (in 10-degree steps) that must be seen for "round"
SIZE_GAP_MM = 4.0                  # round holes whose sizes differ by more than this are of different kinds
MEASURED_SLACK = 0.12              # with no nominal sizes recorded, a kind fits an object at least 88 % its size
RACK_AROUND = 0.6                  # share of a ring just outside the hole that must be the rack's colour


def holes(camera: str, arm: str, rack: str = "blue_rack", frame=None, T: np.ndarray | None = None,
          rack_facts: dict | None = None, radius_mm: tuple = (6.0, 20.0), save: bool = True) -> dict:
    """Every hole of the rack this camera sees well, in the arm's frame: its centre on the top deck, its
    diameter, how much of its rim was seen, and whether something stands in it. Saves a picture.

    The picture is turned into a top-down view of the deck's plane; circles are found there, kept only if
    a ring just outside them is the rack's colour, and refitted to the edge points along their rim.
    Holes seen at a slant into a dark lower deck have a weak rim and may be missed; a missed hole is not
    reported, never guessed."""
    import cv2
    from hub import vision
    rf = rack_facts if rack_facts is not None else facts(rack)
    if rf.get("deck_height_mm") is None:
        raise ValueError(f"{rack}: no deck height recorded; measure it (deck_height_from_point) and record it")
    frame = frame if frame is not None else vision.snapshot(camera)
    T = T if T is not None else transform(camera, arm)
    if rack_facts is not None and "up" in rf:
        up, table_up = np.asarray(rf["up"], float), float(rf["table_up_m"])
    else:
        up, table_up = arm_table(arm)
    deck_h = rf["deck_height_mm"] / 1000
    deck = Deck(frame, T, up, table_up + deck_h)
    mask = colour_mask(frame.rgb, colour_range(rf))
    # Optional reviewed RAW image region excludes unrelated objects of the same colour.
    box = (rf.get('image_regions') or {}).get(camera)
    selection = dict(method='reviewed_image_region', box=box)
    if box is not None:
        h, w = mask.shape
        x0, y0, x1, y1 = np.rint(np.asarray(box) * [w, h, w, h]).astype(int)
        region = np.zeros_like(mask)
        region[y0:y1, x0:x1] = True
        mask &= region
    else:
        mask, selection = rack_colour_component(mask)
        selection['method'] = 'connected_colour_region_with_enclosed_gaps'
    top, top_mask, lo = deck.top_view(mask)
    result = {"rack": rack, "camera": camera, "arm": arm, "up": [round(float(v), 4) for v in up],
              "deck_height_mm": rf["deck_height_mm"], "frame_s": getattr(frame, "unix_s", None),
              "holes": [], "picture": None, "image_selection": selection}
    if top is None:
        result["note"] = f"the rack's colour is hardly in {camera}'s picture"
        return result
    gray = cv2.GaussianBlur(cv2.cvtColor(top, cv2.COLOR_RGB2GRAY), (5, 5), 1.5)
    found = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, dp=1, minDist=int(radius_mm[0] * 2 * PX_PER_MM),
                             param1=80, param2=HOUGH_VOTES, minRadius=int(radius_mm[0] * PX_PER_MM),
                             maxRadius=int(radius_mm[1] * PX_PER_MM))
    edges = cv2.Canny(gray, 40, 100)
    ey, ex = np.nonzero(edges)
    heights = _depth_heights(frame, T, up, table_up)
    H, W = top_mask.shape
    yy, xx = np.mgrid[0:H, 0:W]
    holes_ = []
    for cx, cy, r in (found[0] if found is not None else []):
        ring = ((xx - cx) ** 2 + (yy - cy) ** 2 >= (r + 2 * PX_PER_MM) ** 2) & \
               ((xx - cx) ** 2 + (yy - cy) ** 2 <= (r + 5 * PX_PER_MM) ** 2)
        if not ring.any() or top_mask[ring].mean() < RACK_AROUND:
            continue                                          # not surrounded by the rack: not its hole
        near = np.abs(np.hypot(ex - cx, ey - cy) - r) < 3 * PX_PER_MM
        pts = np.c_[ex[near], ey[near]] / PX_PER_MM / 1000 + lo
        # The whole rim, although across the hole the strong edge is the deck's underside seen past its inner
        # wall, which lands inside the circle by the deck's thickness over the tangent of the slant: sizes read
        # 1-3 mm small. Fitting only the camera's side of the rim was tried and scattered more (24-29 mm for
        # the blue rack's large holes, 26.5-28 with the whole rim; front, 2026-12-02); free_holes allows for it.
        fit = fit_circle(pts, tol=0.0008)
        if fit is None:
            continue
        angles = np.degrees(np.arctan2(*(pts - fit["centre"]).T[::-1]))
        on_rim = np.abs(np.linalg.norm(pts - fit["centre"], axis=1) - fit["radius"]) < 0.0008
        coverage = len(np.unique(((angles[on_rim] + 180) // 10).astype(int))) / 36
        centre_xy = fit["centre"]
        pixel = deck.pixels(centre_xy)[0]
        standing = _standing(heights, deck, centre_xy, fit["radius"], deck_h, frame)
        holes_.append({
            "camera": camera, "pixel": [round(float(v), 1) for v in pixel],
            "centre_m": [round(float(v), 4) for v in deck.arm(centre_xy)[0]],
            "dia_mm": round(fit["radius"] * 2000, 1),
            "rim_seen": round(coverage, 2), "rms_mm": None if fit["rms_m"] is None else round(fit["rms_m"] * 1000, 2),
            "round": bool(coverage >= RIM_COVERAGE),
            "standing_share": standing,
            "occupied": None if standing is None else bool(standing >= STANDING_SHARE),
            "_top": (float((centre_xy[0] - lo[0]) * 1000 * PX_PER_MM),
                     float((centre_xy[1] - lo[1]) * 1000 * PX_PER_MM), float(fit["radius"] * 1000 * PX_PER_MM))})
    # a circle spanning two holes, or a second guess at the same hole: keep the one whose rim was seen best
    kept: list[dict] = []
    for h in sorted(holes_, key=lambda h: (-h["rim_seen"], h["rms_mm"] or 9)):
        c, r = np.asarray(h["_top"][:2]), h["_top"][2]
        if all(np.linalg.norm(c - np.asarray(k["_top"][:2])) > 0.8 * max(r, k["_top"][2]) for k in kept):
            kept.append(h)
    holes_ = sorted(kept, key=lambda h: (h["pixel"][1], h["pixel"][0]))
    for k, h in enumerate(holes_):
        h["id"] = f"{camera}-{k}"
    if save:
        result["picture"] = _draw(frame, top, holes_, camera)
    for h in holes_:
        h.pop("_top", None)
    result["holes"] = holes_
    return result


def _depth_heights(frame, T, up, table_up) -> np.ndarray | None:
    from hub import vision
    depth = getattr(frame, "depth", None)
    if depth is None or not np.size(depth):
        return None
    rows, cols = np.mgrid[0:depth.shape[0], 0:depth.shape[1]]
    pts = vision.backproject(frame, rows.ravel(), cols.ravel())
    heights = (pts @ T[:3, :3].T + T[:3, 3]) @ up - table_up
    heights = heights.reshape(depth.shape)
    heights[~vision.valid_depth(depth)] = np.nan
    return heights


def _standing(heights, deck: Deck, centre_xy, radius: float, deck_h: float, frame) -> float | None:
    """Share of depth readings over the hole that stand higher than the deck: a tube in it reads up to its
    cap; an empty hole reads the deck, the floor below or nothing."""
    if heights is None:
        return None
    from hub import vision
    angles = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    samples = [centre_xy] + [centre_xy + f * radius * np.array([np.cos(a), np.sin(a)])
                             for f in (0.4, 0.75) for a in angles]
    values = []
    for u, v in deck.pixels(np.asarray(samples)):
        if not (0 <= u < frame.rgb.shape[1] and 0 <= v < frame.rgb.shape[0]):
            continue
        row, col = vision.rgb_to_depth_index(frame, u, v)
        values.append(heights[row, col])
    values = np.asarray(values, float)
    values = values[np.isfinite(values)]
    if values.size < 5:
        return None
    return round(float((values > deck_h + STANDING_M).mean()), 2)


def _draw(frame, top: np.ndarray, found: list, camera: str) -> str:
    """The top-down view of the deck with each hole drawn: green free, red something stands in it, grey
    rim mostly unseen. Saved under state/racks/."""
    import cv2
    image = top[..., ::-1].copy()
    for h in found:
        colour = (0, 0, 230) if h.get("occupied") else (0, 200, 0) if h["round"] else (150, 150, 150)
        cx, cy, r = h["_top"]
        cv2.circle(image, (int(cx), int(cy)), int(r), colour, 2)
        label = f"{h['id'].split('-')[-1]}: {h['dia_mm']:.0f}"
        for thickness, ink in ((3, (0, 0, 0)), (1, colour)):
            cv2.putText(image, label, (int(cx - r * 0.6), int(cy + 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, ink, thickness)
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{camera}.jpg"
    for folder in (OUT, Path(tempfile.gettempdir()) / "rack_holes"):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if cv2.imwrite(str(folder / name), image):
                return str(folder / name)
        except OSError:
            continue
    return ""


def cameras_for(arm: str) -> list[str]:
    """Cameras with an accepted transform into this arm."""
    from hub import vision
    names = sorted({p.name.split(".")[0] for p in vision.CALIBRATION.glob("*.json")})
    out = []
    for camera in names:
        path = vision.calibrated_arms(camera).get(arm)
        try:
            if path and json.loads(Path(path).read_text()).get("accepted"):
                out.append(camera)
        except ValueError:
            continue
    return out


def merge(per_camera: list[dict]) -> list[dict]:
    """One entry per physical hole: holes from different cameras within SAME_HOLE_M are the same."""
    merged: list[dict] = []
    for result in per_camera:
        for h in result["holes"]:
            c = np.asarray(h["centre_m"])
            same = next((m for m in merged if np.linalg.norm(np.asarray(m["centre_m"]) - c) < SAME_HOLE_M), None)
            if same is None:
                merged.append({**h, "views": [h["id"]]})
                continue
            n = len(same["views"])
            same["centre_m"] = [round(float(v), 4) for v in (np.asarray(same["centre_m"]) * n + c) / (n + 1)]
            same["dia_mm"] = round((same["dia_mm"] * n + h["dia_mm"]) / (n + 1), 1)
            same["round"] = bool(same["round"] or h["round"])
            if h.get("occupied") is not None:
                same["occupied"] = bool(same.get("occupied") or h["occupied"])
            same["views"].append(h["id"])
    return merged


def size_kinds(holes_: list[dict], nominal_mm: list | None = None) -> list[dict]:
    """Group round holes into kinds by size (a gap of SIZE_GAP_MM between kinds), smallest first; with the
    rack's nominal sizes recorded, the kinds take them in order of size."""
    sizes = sorted(h["dia_mm"] for h in holes_ if h["round"])
    kinds: list[list[float]] = []
    for d in sizes:
        if kinds and d - kinds[-1][-1] <= SIZE_GAP_MM:
            kinds[-1].append(d)
        else:
            kinds.append([d])
    out = [{"measured_mm": round(float(np.median(k)), 1), "range_mm": [k[0], k[-1]], "count": len(k)} for k in kinds]
    nominal = sorted(nominal_mm or [])
    if nominal and len(nominal) >= len(out):
        for kind in out:                                   # each kind takes the nearest nominal size
            kind["nominal_mm"] = min(nominal, key=lambda n: abs(n - kind["measured_mm"]))
    return out


def free_holes(diameter_mm: float, arm: str, rack: str = "blue_rack", cameras: list | None = None,
               rack_facts: dict | None = None) -> dict:
    """Holes an object of this diameter goes into and nothing stands in, the smallest kind that fits first.

    The rack's round holes are grouped into kinds by size. A kind fits when its nominal size (recorded with
    the rack) is at least the object's diameter; with none recorded, when its measured size is at least 88 %
    of it, because a slanted view reads holes 1-3 mm small: the blue rack's large holes, which took a
    50 mL tube on 2026-12-02, read 26.5-28 mm in the front camera, its small ones 14-16 mm. The kind is
    chosen this way, never a sliding fit promised: the last millimetres are the approach's job."""
    rf = rack_facts if rack_facts is not None else facts(rack)
    cameras = cameras or cameras_for(arm)
    per_camera, problems = [], {}
    for camera in cameras:
        try:
            per_camera.append(holes(camera, arm, rack, rack_facts=rack_facts))
        except Exception as exc:                          # noqa: BLE001 - another camera may still see it
            problems[camera] = f"{type(exc).__name__}: {exc}"
    every = merge(per_camera)
    kinds = size_kinds(every, rf.get("hole_dia_mm"))

    def size(kind):
        return kind.get("nominal_mm", kind["measured_mm"])

    def fits(kind):
        if "nominal_mm" in kind:
            return kind["nominal_mm"] >= diameter_mm
        return kind["measured_mm"] >= (1 - MEASURED_SLACK) * diameter_mm

    chosen = next((k for k in kinds if fits(k)), None)
    for h in every:
        kind = next((k for k in kinds if k["range_mm"][0] <= h["dia_mm"] <= k["range_mm"][1]), None) \
            if h["round"] else None
        h["kind_mm"] = size(kind) if kind else None
    fitting = [h for h in every if h["round"] and chosen and h["kind_mm"] is not None and h["kind_mm"] >= size(chosen)]
    free = [h for h in fitting if h.get("occupied") is not True]
    free.sort(key=lambda h: (h["kind_mm"], -len(h["views"])))
    return {"rack": rack, "arm": arm, "diameter_mm": diameter_mm,
            "kinds": kinds, "kind_chosen": chosen,
            "free": free,
            "too_small": [h for h in every if h["round"] and h not in fitting],
            "occupied": [h for h in fitting if h.get("occupied")],
            "rim_mostly_unseen": [h for h in every if not h["round"]],
            "pictures": [r["picture"] for r in per_camera if r.get("picture")],
            "cameras": cameras, "problems": problems,
            "note": "Look at the pictures (top-down views of the deck) before going to a hole: green = rim seen, "
                    "red = something stands in it, grey = rim mostly unseen. Centres are on the top deck; the "
                    "hole's axis is `up`. A centre is only as good as the recorded deck height (2 mm off moves "
                    "it about 5 mm along the view). Holes the camera does not see well are not listed."}


# ---- a rack of many alike holes, as rows and columns -------------------------------------------------
def hole_radii(rack_facts: dict) -> tuple:
    """The radii (mm) holes() looks for: around the rack's recorded hole sizes, else its default. A microtube
    rack's 11 mm holes are under the default's 6 mm smallest radius and were not found at all (2026-12-10)."""
    sizes = rack_facts.get("hole_dia_mm") or []
    return (0.3 * min(sizes), 0.75 * max(sizes)) if sizes else (6.0, 20.0)


SITE_MATCH = 0.35                  # a found hole within this share of the pitch of a grid site is that site's hole


def lattice(xy: np.ndarray, pitch_m=(0.005, 0.045)) -> dict | None:
    """A rectangular lattice O + c*v1 + r*v2 through most of these points (n x 2, metres, on the deck):
    the long way first. Directions from the neighbours' offsets (folded to 90 degrees), the phase from all the
    points together, then refitted by least squares on the points within a quarter pitch of a site."""
    xy = np.asarray(xy, float)
    if len(xy) < 6:
        return None
    d = xy[:, None, :] - xy[None, :, :]
    dist = np.linalg.norm(d, axis=2) + np.eye(len(xy)) * 9
    near = [d[m, k] for k in range(len(xy)) for m in np.argsort(dist[k])[:4]
            if pitch_m[0] <= dist[k, m] <= pitch_m[1]]
    if len(near) < 6:
        return None
    near = np.asarray(near)
    angle = np.arctan2(near[:, 1], near[:, 0])
    theta = np.angle(np.mean(np.exp(4j * angle))) / 4
    e1 = np.array([np.cos(theta), np.sin(theta)])
    e2 = np.array([-e1[1], e1[0]])
    lengths = np.linalg.norm(near, axis=1)

    def pitch(e):
        along = np.abs(near @ e) / lengths > 0.95
        return float(np.median(lengths[along])) if along.any() else None
    p1, p2 = pitch(e1), pitch(e2)
    if not p1 or not p2:
        return None
    v1, v2, origin = e1 * p1, e2 * p2, xy[0].copy()
    for _ in range(6):
        B = np.stack([v1, v2], 1)
        ab = np.linalg.solve(B, (xy - origin).T).T
        origin = origin + B @ (np.angle(np.mean(np.exp(2j * np.pi * ab), axis=0)) / (2 * np.pi))
        ab = np.linalg.solve(B, (xy - origin).T).T
        idx = np.round(ab)
        inlier = np.abs(ab - idx).max(axis=1) < 0.25
        if inlier.sum() < 6:
            return None
        sol = np.linalg.lstsq(np.c_[np.ones(inlier.sum()), idx[inlier]], xy[inlier], rcond=None)[0]
        origin, v1, v2 = sol
    B = np.stack([v1, v2], 1)
    ab = np.linalg.solve(B, (xy - origin).T).T
    idx = np.round(ab).astype(int)
    inlier = np.abs(ab - idx).max(axis=1) < 0.25
    if np.ptp(idx[inlier, 1]) > np.ptp(idx[inlier, 0]):           # the long way first
        v1, v2, idx = v2, v1, idx[:, ::-1].copy()
    low = idx[inlier].min(axis=0)
    origin, idx = origin + low[0] * v1 + low[1] * v2, idx - low
    fitted = origin + idx[:, :1] * v1 + idx[:, 1:] * v2
    return {"origin": origin, "v1": v1, "v2": v2, "index": idx, "inlier": inlier,
            "extent": [int(v) for v in idx[inlier].max(axis=0) + 1],
            "rms_m": float(np.sqrt((np.linalg.norm(xy - fitted, axis=1)[inlier] ** 2).mean()))}


def grid(rows: int, cols: int, arm: str, rack: str = "blue_rack", cameras: list | None = None,
         rack_facts: dict | None = None, base_axis_m=None, per_camera: list | None = None,
         frames: dict | None = None, transforms: dict | None = None) -> dict:
    """Every hole of a rack of rows x cols alike holes (a microtube rack: 5 x 16), by row and column, and which
    of them were seen open. Holes alike are where eyes go wrong: asked for "the empty hole next to the tube",
    a local model's two cameras picked the same hole 3 times in 96, and its corner holes came out one or two
    holes off (2026-12-10, Gemma-4 31B and Qwen3.8 on the yellow and green microtube racks). Here the holes
    `holes()` finds in every camera are put on the deck together and a lattice is fitted through them; each
    site of it is then a hole by row and column, also where no camera saw an open hole (a tube stands in it,
    or something lies across it, or it was hidden).

    rows x cols: across the short side and along the long side. Column 0 is the end nearer the arm's base
    axis, row 0 the long side nearer it. base_axis_m: a point on that axis in the arm's frame (default: from
    the arm's kinematics).

    Returns ok, sites ([{row, col, centre_m, open, views}]), map (one line per row: o open, . not seen open),
    pitch_mm, extent (rows and columns the open holes span), complete (they span rows x cols: else the indices
    may be off by the missing rows or columns, and `why` says so), pictures. A site's centre is on the top
    deck; for the hole's axis use `up`. Nothing moves."""
    rf = rack_facts if rack_facts is not None else facts(rack)
    up, table_up = (np.asarray(rf["up"], float), float(rf["table_up_m"])) if "up" in rf else arm_table(arm)
    up = up / np.linalg.norm(up)
    deck_up = table_up + rf["deck_height_mm"] / 1000
    problems, frames, transforms = {}, dict(frames or {}), dict(transforms or {})
    if per_camera is None:
        from hub import vision
        per_camera = []
        for camera in cameras or cameras_for(arm):
            try:
                frames[camera] = vision.snapshot(camera)
                per_camera.append(holes(camera, arm, rack, frame=frames[camera], rack_facts=rack_facts,
                                        radius_mm=hole_radii(rf)))
            except Exception as exc:                      # noqa: BLE001 - another camera may still see it
                problems[camera] = f"{type(exc).__name__}: {exc}"
    found = [h for r in per_camera for h in r["holes"]]
    out = {"ok": False, "rack": rack, "arm": arm, "rows": rows, "cols": cols, "up": [round(float(v), 4) for v in up],
           "deck_height_mm": rf["deck_height_mm"], "pictures": [r["picture"] for r in per_camera if r.get("picture")],
           "cameras": [r["camera"] for r in per_camera], "problems": problems}
    if len(found) < 6:
        out["why"] = f"{len(found)} holes found in {out['cameras'] or 'no camera'}: too few for a grid"
        return out
    size = float(np.median([h["dia_mm"] for h in found]))
    alike = [h for h in found if abs(h["dia_mm"] - size) <= max(2.5, 0.2 * size)]   # a lying tube's circle is wider
    e1 = np.cross(up, [1.0, 0.0, 0.0]) if abs(up[0]) < 0.9 else np.cross(up, [0.0, 1.0, 0.0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(up, e1)
    on_deck = lambda p: np.array([np.asarray(p, float) @ e1, np.asarray(p, float) @ e2])     # noqa: E731
    in_arm = lambda xy: xy[0] * e1 + xy[1] * e2 + deck_up * up                              # noqa: E731
    fit = lattice(np.array([on_deck(h["centre_m"]) for h in alike if h["round"]]))
    if fit is None:
        out["why"] = f"the {len(alike)} holes found do not lie on a lattice"
        return out
    if base_axis_m is None:
        from hub.calibrate_tip import TableFrame
        from hub.motion import Arm
        base_axis_m = TableFrame(Arm(arm)).origin
    base = on_deck(base_axis_m)
    n_cols, n_rows = fit["extent"]
    O, v1, v2 = fit["origin"], fit["v1"], fit["v2"]
    if np.linalg.norm(O + (n_cols - 1) * v1 - base) < np.linalg.norm(O - base):   # column 0 nearer the arm
        O, v1 = O + (n_cols - 1) * v1, -v1
    if np.linalg.norm(O + (n_rows - 1) * v2 - base) < np.linalg.norm(O - base):   # row 0 nearer the arm
        O, v2 = O + (n_rows - 1) * v2, -v2
    pitch = (np.linalg.norm(v1) + np.linalg.norm(v2)) / 2
    sites = []
    for r in range(n_rows):
        for c in range(n_cols):
            xy = O + c * v1 + r * v2
            seen = [h for h in alike if np.linalg.norm(on_deck(h["centre_m"]) - xy) < SITE_MATCH * pitch]
            sites.append({"row": r, "col": c, "centre_m": [round(float(v), 4) for v in in_arm(xy)],
                          "open": bool(seen), "views": sorted({h["id"] for h in seen})})
    out.update(ok=True, sites=sites, extent={"rows": n_rows, "cols": n_cols},
               complete=(n_rows, n_cols) == (rows, cols),
               pitch_mm={"along": round(float(np.linalg.norm(v1)) * 1000, 1),
                         "across": round(float(np.linalg.norm(v2)) * 1000, 1)},
               fit_rms_mm=round(fit["rms_m"] * 1000, 2), hole_dia_mm=round(size, 1),
               map=["".join("o" if s["open"] else "." for s in sites if s["row"] == r) for r in range(n_rows)],
               not_on_grid=[h["id"] for h in alike if not any(h["id"] in s["views"] for s in sites)])
    if not out["complete"]:
        out["why"] = (f"the open holes span {n_rows} rows x {n_cols} columns, not {rows} x {cols}: a row or column "
                      f"at an end was not seen open (tubes stand in all of it, or no camera sees it). Row and "
                      f"column numbers count from the nearest one seen; look at the pictures")
    out["pictures"] += [p for p in (_draw_grid(r["camera"], frames[r["camera"]], sites, arm,
                                               transforms.get(r["camera"])) for r in per_camera
                                    if frames.get(r["camera"]) is not None) if p]
    return out


def _draw_grid(camera: str, frame, sites: list, arm: str, T=None) -> str:
    """One camera's picture, upright, with every site of the grid: green open, orange not seen open; the row
    and column numbers along the edges. Saved under state/racks/."""
    import cv2
    from hub import vision
    try:
        frame = frame if frame is not None else vision.snapshot(camera)
        T = T if T is not None else transform(camera, arm)
    except Exception:                                     # noqa: BLE001 - a picture is a convenience
        return ""
    Tinv = np.linalg.inv(T)
    last_row = max(s["row"] for s in sites)
    last_col = max(s["col"] for s in sites)
    at = []
    for s in sites:
        p = Tinv[:3, :3] @ np.asarray(s["centre_m"]) + Tinv[:3, 3]
        if p[2] > 0:
            at.append((s, frame.fx * p[0] / p[2] + frame.cx, frame.fy * p[1] / p[2] + frame.cy))
    if not at:
        return ""
    # the rack cut out and blown up: on the whole picture an 11 mm hole is a few pixels and the marks hide it
    h, w = frame.rgb.shape[:2]
    us, vs = [u for _, u, _ in at], [v for _, _, v in at]
    x0, y0 = int(max(min(us) - 40, 0)), int(max(min(vs) - 40, 0))
    x1, y1 = int(min(max(us) + 40, w)), int(min(max(vs) + 40, h))
    if x1 <= x0 or y1 <= y0:
        return ""
    k = float(min(4.0, 900.0 / max(x1 - x0, y1 - y0)))
    image = cv2.resize(np.ascontiguousarray(frame.rgb[y0:y1, x0:x1, ::-1]), None, fx=k, fy=k,
                       interpolation=cv2.INTER_CUBIC)
    for s, u, v in at:
        X, Y = int((u - x0) * k), int((v - y0) * k)
        cv2.circle(image, (X, Y), max(3, int(1.5 * k)), (0, 200, 0) if s["open"] else (0, 140, 255), -1)
        label = f"r{s['row']}" if s["col"] == 0 else f"c{s['col']}" if s["row"] in (0, last_row) and (
            s["col"] % 5 == 0 or s["col"] == last_col) else ""
        if label:
            for thickness, ink in ((3, (0, 0, 0)), (1, (255, 255, 255))):
                cv2.putText(image, label, (X + 6, Y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, ink, thickness)
    rotation = 0
    try:
        rotation = int(json.loads((ROOT / "state" / "frames" / f"{camera}.json").read_text())
                       .get("display_rotated_cw_deg") or 0)
    except (OSError, ValueError):
        pass
    turn = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(rotation)
    if turn is not None:
        image = cv2.rotate(image, turn)
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{camera}-grid.jpg"
    for folder in (OUT, Path(tempfile.gettempdir()) / "rack_holes"):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if cv2.imwrite(str(folder / name), image):
                return str(folder / name)
        except OSError:
            continue
    return ""


# ---- is it in? ---------------------------------------------------------------------------------------
def insertion(hole: dict, top_m, body_m, length_mm: float, object_dia_mm: float | None = None,
              deck_height_mm: float | None = None, min_depth_mm: float | None = None) -> dict:
    """Whether a held object is down in a hole, from two points on its visible part.

    hole: from free_holes/holes (centre_m on the top deck, dia_mm) with up = the arm's true up.
    top_m: the object's top on its axis (the centre of a tube's cap top); body_m: a point lower on its
    axis that a camera still sees (the centre of the body just above the deck). Both in the hole's arm
    frame, e.g. reviewed points triangulated with cap/cap_rotation/triangulate_reviewed_point.py.
    length_mm: top to bottom (a 50 mL conical tube with its cap: about 115 mm).

    The bottom cannot be seen once it is in the hole, so it is placed on the axis, length_mm below the top.
    offset_at_deck_m: where the axis meets the deck minus the hole's centre (in the deck plane): aim that much
    the other way to re-centre.
    Verdicts: "in" (the axis passes through the hole and the bottom is at least min_depth_mm below the
    deck), "shallow" (through the hole, not deep enough), "above" (the bottom has not reached the deck),
    "outside" (the axis meets the deck outside the hole: on the rim or beside it). min_depth_mm defaults to
    80 % of the deck height (most of the way to what holds the bottom), or a quarter of the length.
    """
    up = np.asarray(hole.get("up") or [0.0, 0.707, 0.707], float)
    up /= np.linalg.norm(up)
    centre = np.asarray(hole["centre_m"], float)
    top, body = np.asarray(top_m, float), np.asarray(body_m, float)
    axis = top - body
    if np.linalg.norm(axis) < 1e-4:
        raise ValueError("top and body points are the same point")
    axis /= np.linalg.norm(axis)
    if axis @ up < 0:
        axis = -axis
    bottom = top - axis * length_mm / 1000
    depth_mm = float((centre - bottom) @ up) * 1000
    tilt_deg = float(np.degrees(np.arccos(np.clip(axis @ up, -1, 1))))
    if abs(axis @ up) > 1e-6:
        s = float((top - centre) @ up) / float(axis @ up)
        crossing = top - axis * s
        off = crossing - centre
        off -= (off @ up) * up
        offset_mm = float(np.linalg.norm(off)) * 1000
    else:
        off = np.full(3, np.nan)
        offset_mm = float("inf")
    radius = hole["dia_mm"] / 2
    clearance = radius - (object_dia_mm or 0) / 2
    deck_h = deck_height_mm if deck_height_mm is not None else hole.get("deck_height_mm")
    if min_depth_mm is None:
        min_depth_mm = 0.8 * deck_h if deck_h else 0.25 * length_mm
    if offset_mm > radius:
        verdict = "outside"
        advice = (f"the object's axis meets the deck {offset_mm:.1f} mm from the hole's centre, outside its "
                  f"{radius:.1f} mm radius: it rests on the rim or beside the hole. Lift, re-centre over the "
                  f"hole and lower again before letting go.")
    elif depth_mm <= 0:
        verdict = "above"
        advice = f"the bottom is {-depth_mm:.1f} mm above the deck: lower further before letting go."
    elif depth_mm < min_depth_mm:
        verdict = "shallow"
        advice = (f"the bottom is only {depth_mm:.1f} mm into the hole (want {min_depth_mm:.0f} mm): lower "
                  f"further along the hole's axis; if it stops, it is probably caught on the rim.")
    else:
        verdict = "in"
        advice = f"the bottom is {depth_mm:.1f} mm into the hole and the axis passes through it."
    tilt_allowed = float(np.degrees(np.arctan2(max(clearance, 0.0) * 2, max(depth_mm, 1.0))))
    out = {"verdict": verdict, "advice": advice, "depth_below_deck_mm": round(depth_mm, 1),
           "min_depth_mm": round(min_depth_mm, 1), "axis_offset_at_deck_mm": round(offset_mm, 1),
           "hole_radius_mm": round(radius, 1), "tilt_deg": round(tilt_deg, 1),
           "bottom_m": [round(float(v), 4) for v in bottom],
           "offset_at_deck_m": [round(float(v), 5) for v in off]}
    if object_dia_mm:
        out["clearance_mm"] = round(clearance, 1)
        if clearance < 0:
            out["note"] = f"the object ({object_dia_mm} mm) is wider than the hole ({hole['dia_mm']} mm)"
        elif verdict == "in" and tilt_deg > tilt_allowed + 5:
            out["note"] = (f"tilted {tilt_deg:.0f} degrees, more than a {hole['dia_mm']:.0f} mm hole allows at this "
                           f"depth (about {tilt_allowed:.0f}): check the two points, or it leans on the rim")
    return out


# ---- following a held point between two pictures -----------------------------------------------------
FOLLOW_MIN_SCORE = 0.6   # normalised correlation below this: not found (the arm's own estimate is used)


def project(camera: str, arm: str, point_m, frame) -> list:
    """Pixel (raw RGB image of `frame`) where a point in `arm`'s frame appears in `camera`."""
    T = transform(camera, arm)
    p = np.linalg.inv(T) @ np.r_[np.asarray(point_m, float), 1.0]
    return [float(frame.fx * p[0] / p[2] + frame.cx), float(frame.fy * p[1] / p[2] + frame.cy)]


def follow(before_rgb, before_uv, after_rgb, near_uv, patch_px: int | None = None,
           search_px: int | None = None) -> dict:
    """Find, in `after_rgb`, the spot that looked like `before_uv` in `before_rgb`, searching around `near_uv`.

    For a point on something the arm holds (a tube's cap top): pick it once before a move, predict where
    it went from the arm's motion, and look for it there. Normalised cross-correlation of a square patch;
    score near 1 = same look. Sizes default to the image width (patch 2.5 %, search 8 %)."""
    import cv2
    a = cv2.cvtColor(np.asarray(before_rgb), cv2.COLOR_RGB2GRAY)
    b = cv2.cvtColor(np.asarray(after_rgb), cv2.COLOR_RGB2GRAY)
    w = a.shape[1]
    half = int(patch_px or max(8, round(0.025 * w)))
    reach = int(search_px or max(24, round(0.08 * w)))
    u0, v0 = (int(round(x)) for x in before_uv)
    if not (half <= u0 < a.shape[1] - half and half <= v0 < a.shape[0] - half):
        return {"uv": None, "score": 0.0, "why": "the picked point is too near the edge of the first picture"}
    patch = a[v0 - half:v0 + half + 1, u0 - half:u0 + half + 1]
    un, vn = (int(round(x)) for x in near_uv)
    x0, y0 = max(0, un - reach - half), max(0, vn - reach - half)
    x1, y1 = min(b.shape[1], un + reach + half + 1), min(b.shape[0], vn + reach + half + 1)
    window = b[y0:y1, x0:x1]
    if window.shape[0] <= patch.shape[0] or window.shape[1] <= patch.shape[1]:
        return {"uv": None, "score": 0.0, "why": "the predicted point is outside the second picture"}
    scores = cv2.matchTemplate(window, patch, cv2.TM_CCOEFF_NORMED)
    _, best, _, (bx, by) = cv2.minMaxLoc(scores)
    return {"uv": [float(x0 + bx + half), float(y0 + by + half)], "score": round(float(best), 3),
            "patch_px": 2 * half + 1, "search_px": reach}


def triangulate(views: dict, arm: str) -> dict:
    """One point from pixels in two or more cameras: views = {camera: (frame, [u, v])} (raw RGB pixels)."""
    from hub import vision
    origins, directions = [], []
    for camera, (frame, uv) in views.items():
        ray = np.array([(uv[0] - frame.cx) / frame.fx, (uv[1] - frame.cy) / frame.fy, 1.0])
        ends = vision.to_robot(camera, np.array([np.zeros(3), ray]), arm=arm)
        d = ends[1] - ends[0]
        origins.append(ends[0]); directions.append(d / np.linalg.norm(d))
    projectors = [np.eye(3) - np.outer(d, d) for d in directions]
    point = np.linalg.solve(sum(projectors), sum(m @ o for m, o in zip(projectors, origins)))
    return {"point_m": point.tolist(),
            "ray_distance_mm": [round(float(np.linalg.norm(m @ (point - o))) * 1000, 1)
                                for m, o in zip(projectors, origins)]}


# ---- command line ------------------------------------------------------------------------------------
def _print(value) -> None:
    print(json.dumps(value, indent=1, ensure_ascii=False, default=float))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("free", help="holes an object of this diameter fits into and nothing stands in")
    p.add_argument("--diameter-mm", type=float, required=True)
    p.add_argument("--arm", required=True)
    p.add_argument("--rack", default="blue_rack")
    p.add_argument("--camera", action="append", help="default: every camera calibrated for the arm")
    p = sub.add_parser("holes", help="every hole one camera sees, with a picture")
    p.add_argument("--camera", required=True)
    p.add_argument("--arm", required=True)
    p.add_argument("--rack", default="blue_rack")
    p = sub.add_parser("record", help="record a rack's colour, deck height and hole sizes")
    p.add_argument("rack")
    p.add_argument("--by", required=True)
    p.add_argument("--colour", choices=sorted(COLOURS))
    p.add_argument("--hue", action="append", help="lo,hi (OpenCV hue 0-179); repeat for two ranges")
    p.add_argument("--deck-height-mm", type=float)
    p.add_argument("--hole-dia-mm", help="nominal sizes, comma separated")
    p.add_argument("--how-measured", default="")
    p.add_argument("--quote", default="")
    p = sub.add_parser("insertion", help="is a held object down in a hole (points in the arm's frame)")
    p.add_argument("--hole", required=True, help="JSON of one hole from `free`/`holes`")
    p.add_argument("--top", required=True, help="x,y,z of the object's top on its axis")
    p.add_argument("--body", required=True, help="x,y,z of a lower point on its axis")
    p.add_argument("--length-mm", type=float, required=True)
    p.add_argument("--object-dia-mm", type=float)
    p.add_argument("--min-depth-mm", type=float)
    args = parser.parse_args(argv)
    if args.command == "free":
        _print(free_holes(args.diameter_mm, args.arm, args.rack, args.camera))
    elif args.command == "holes":
        _print(holes(args.camera, args.arm, args.rack))
    elif args.command == "record":
        _print(record(args.rack, args.by, args.colour,
                      [list(map(int, h.split(","))) for h in args.hue] if args.hue else None,
                      args.deck_height_mm,
                      [float(d) for d in args.hole_dia_mm.split(",")] if args.hole_dia_mm else None,
                      args.how_measured, args.quote))
    else:
        _print(insertion(json.loads(args.hole), [float(v) for v in args.top.split(",")],
                         [float(v) for v in args.body.split(",")], args.length_mm, args.object_dia_mm,
                         min_depth_mm=args.min_depth_mm))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
