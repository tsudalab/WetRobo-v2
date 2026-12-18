"""The measurements every task needs from the cameras, so nobody writes them again.

Deterministic and model-free: these run on the frames the camera brokers publish,
offline, in milliseconds. Segmentation with SAM (hub/segment.py) produces masks;
everything that turns a mask or a pixel into a measurement is here.

Every result is in the **camera** frame: x right, y down, z forward, metres. That
is a measurement, not a position the arm can use. Placing anything for the arm
needs a registered camera-to-robot transform (site/registry/calibration/<camera>.json,
with its provenance); `to_robot` refuses without one rather than guessing, because
an identity or a remembered transform would put the gripper in the wrong place
with full confidence.

Knowledge that transfers is the point of this lab: measure positions at run time
with these, never write a coordinate down and replay it.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FRAMES = ROOT / "state" / "frames"
CALIBRATION = ROOT / "site" / "registry" / "calibration"


@dataclass
class Frame:
    camera: str
    rgb: np.ndarray            # H x W x 3, uint8, native resolution, unrotated
    depth: np.ndarray          # h x w, metres; 0 or nan where the sensor saw nothing
    fx: float
    fy: float
    cx: float
    cy: float
    scale_x: float             # rgb pixels per depth pixel
    scale_y: float
    unix_s: float
    confidence: np.ndarray | None = None   # h x w like depth: 0 low, 1 medium, 2 high (the phone's own estimate); None if the camera gives none

    @property
    def age_s(self) -> float:
        return time.time() - self.unix_s


def rgb_snapshot(camera: str) -> Frame:
    """The newest RGB of a camera that publishes no intrinsics yet (an uncalibrated USB
    camera): for looking, not for placing anything in 3D. Depth is empty and the
    intrinsics are NaN, so any 3D use fails loudly instead of quietly."""
    from PIL import Image
    meta = json.loads((FRAMES / f"{camera}.json").read_text())
    if meta.get("error"):
        raise RuntimeError(f"{camera}: {meta['error']}")
    rgb = np.asarray(Image.open(FRAMES / f"{camera}.analysis.jpg").convert("RGB"))
    nan = float("nan")
    return Frame(camera, rgb, np.zeros((0, 0), np.float32), nan, nan, nan, nan, 1.0, 1.0, float(meta["unix_s"]))


def snapshot(camera: str, attempts: int = 5) -> Frame:
    """The newest RGB and depth from one broker cycle, with the camera's intrinsics.

    The broker writes the image, the depth and the metadata one after another; a
    read that straddles two cycles would pair an image with the wrong depth. The
    frame counter is read before and after, and the read is retried until they match.
    """
    from PIL import Image
    meta_path = FRAMES / f"{camera}.json"
    for _ in range(attempts):
        before = json.loads(meta_path.read_text())
        if before.get("error"):
            raise RuntimeError(f"{camera}: {before['error']}")
        intr = before.get("intrinsics")
        if not intr:
            raise RuntimeError(f"{camera} publishes no intrinsics yet; nothing can be "
                               f"placed in 3D without them")
        rgb = np.asarray(Image.open(FRAMES / f"{camera}.analysis.jpg").convert("RGB"))
        depth = np.load(FRAMES / f"{camera}.depth.npy").astype(np.float32)
        confidence = None
        if before.get("depth_confidence"):
            try:
                confidence = np.load(FRAMES / f"{camera}.confidence.npy")
            except (OSError, ValueError):
                confidence = None
            if confidence is not None and confidence.shape != depth.shape:
                confidence = None
        after = json.loads(meta_path.read_text())
        if before.get("frames_published") == after.get("frames_published"):
            sx, sy = intr["depth_to_rgb_scale"]
            return Frame(camera, rgb, depth, intr["fx"], intr["fy"], intr["cx"], intr["cy"],
                         float(sx), float(sy), float(before["unix_s"]), confidence)
        time.sleep(0.05)
    raise RuntimeError(f"{camera}: could not read one consistent frame")


# ---- pixels and points -------------------------------------------------------
def valid_depth(depth: np.ndarray) -> np.ndarray:
    return np.isfinite(depth) & (depth > 0.05) & (depth < 5.0)


def backproject(frame: Frame, rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """Depth pixels (row, col) to camera-frame points, N x 3, metres."""
    z = frame.depth[rows, cols]
    u = (cols + 0.5) * frame.scale_x - 0.5
    v = (rows + 0.5) * frame.scale_y - 0.5
    return np.stack([(u - frame.cx) * z / frame.fx, (v - frame.cy) * z / frame.fy, z], axis=1)


def rgb_to_depth_index(frame: Frame, u: float, v: float) -> tuple[int, int]:
    h, w = frame.depth.shape
    col = int(np.clip(round((u + 0.5) / frame.scale_x - 0.5), 0, w - 1))
    row = int(np.clip(round((v + 0.5) / frame.scale_y - 0.5), 0, h - 1))
    return row, col


SMALL_THING_NOTE = ("the phone does not vouch for this depth (its confidence here is not all high). Its depth map is "
                    "filled in from far fewer measured points, so on something a few centimetres across - a cap, a "
                    "rim, a fingertip - the number comes from what lies around or behind it (2026-12-05: a tube's cap "
                    "read 6 cm and 46 cm too far in two cameras whose pictures placed it to 3 mm). Mark the point in "
                    "two cameras' pictures and triangulate instead (api/see/capture_and_triangulate_reviewed_point), "
                    "or use a recorded size (a rack's deck height: api/see/rack-holes).")


def confidence_in(frame: Frame, rows: slice | np.ndarray, cols: slice | np.ndarray) -> dict | None:
    """What the phone says of its own depth in these depth pixels, or None if it says nothing."""
    if frame.confidence is None or frame.confidence.shape != frame.depth.shape:
        return None
    part = frame.confidence[rows, cols]
    if not part.size:
        return None
    return {"min": int(part.min()), "high_fraction": round(float((part >= 2).mean()), 3),
            "levels": "0 low, 1 medium, 2 high"}


def point_at(frame: Frame, u: float, v: float, window: int = 2) -> dict:
    """The camera-frame point under an RGB pixel, from the median of a small window.

    With a LiDAR phone the answer also carries the phone's own confidence in that window
    and, where it is not all high, a note: the depth there is not a measurement of a small
    thing. The table and large faces read true (within a centimetre at 1.6 m, 2026-12-05).
    """
    row, col = rgb_to_depth_index(frame, u, v)
    h, w = frame.depth.shape
    rows, cols = slice(max(0, row - window), row + window + 1), slice(max(0, col - window), col + window + 1)
    patch = frame.depth[rows, cols]
    good = patch[valid_depth(patch)]
    if not good.size:
        return {"pixel": [u, v], "point_m": None, "valid_fraction": 0.0,
                "note": "no depth here — transparent glass and edges often read empty"}
    z = float(np.median(good))
    x = (u - frame.cx) * z / frame.fx
    y = (v - frame.cy) * z / frame.fy
    out = {"pixel": [u, v], "point_m": [round(x, 4), round(y, 4), round(z, 4)],
           "valid_fraction": round(good.size / patch.size, 3), "frame": "camera",
           "depth_spread_m": round(float(good.max() - good.min()), 4)}
    confidence = confidence_in(frame, rows, cols)
    if confidence is not None:
        out["confidence"] = confidence
        if confidence["high_fraction"] < 1.0:
            out["note"] = SMALL_THING_NOTE
    return out


# ---- the table -------------------------------------------------------------
def _fit_planes(points: np.ndarray, count: int, iterations: int, tolerance_m: float,
                rng) -> list[dict]:
    """Up to `count` planes, largest first, each removed before finding the next."""
    planes, remaining = [], points
    for _ in range(count):
        if len(remaining) < 300:
            break
        best, best_count = None, 0
        for _ in range(iterations):
            a, b, c = remaining[rng.choice(len(remaining), 3, replace=False)]
            normal = np.cross(b - a, c - a)
            norm = np.linalg.norm(normal)
            if norm < 1e-9:
                continue
            normal /= norm
            hits = int(np.sum(np.abs((remaining - a) @ normal) < tolerance_m))
            if hits > best_count:
                best, best_count = (normal, a), hits
        if best is None or best_count < 200:
            break
        normal, origin = best
        on = np.abs((remaining - origin) @ normal) < tolerance_m
        inliers = remaining[on]
        centroid = inliers.mean(axis=0)
        _, _, vt = np.linalg.svd(inliers - centroid, full_matrices=False)
        normal = vt[2] if vt[2] @ (-centroid) >= 0 else -vt[2]     # face the camera
        offset = -float(normal @ centroid)
        residual = np.abs(inliers @ normal + offset)
        planes.append({"normal": normal, "offset_m": offset, "share": len(inliers) / len(points),
                       "rms_mm": float(np.sqrt(np.mean(residual ** 2))) * 1000})
        remaining = remaining[~on]
    return planes


TABLE_WINDOW = (0.22, 0.15)           # half-width, half-height around a table pixel, as fractions of the depth image


def table_plane(frame: Frame, table_pixel: tuple | None = None, max_tilt_deg: float = 30.0,
                iterations: int = 250, tolerance_m: float = 0.006, sample: int = 8000,
                seed: int = 0) -> dict:
    """The table top: a horizontal plane, chosen by orientation, never by size.

    The biggest flat thing in view is often a wall. So the table is identified by
    which way it faces — the plane whose normal is closest to "up", from the phone's
    own gravity-aligned pose — or by a pixel known to be on it. With neither, the
    candidates are returned and the call refuses to pick, because a wrong table
    makes every height and every object below wrong.
    """
    up = _up_vector(frame.camera)
    configured = _configured_table_point(frame.camera)
    several = _configured_table_points(frame.camera) if table_pixel is None else []
    if len(several) > 1:
        # One point can be hidden: the side camera's lay under arm3 whenever it was folded, the plane found there
        # was a link's flank, and one frame in four read the table 11 degrees off (firstbench, 2026-12-02). The
        # table is the plane that two of the configured points agree on; an arm does not agree with the table.
        h, w = frame.rgb.shape[:2]
        found = []
        for fu, fv in several:
            try:
                found.append(table_plane(frame, (fu * (w - 1), fv * (h - 1)), max_tilt_deg, iterations, tolerance_m,
                                         sample, seed))
            except RuntimeError:
                found.append(None)
        best = []
        for i, a in enumerate(found):
            if a is None:
                continue
            group = [i] + [j for j, b in enumerate(found) if j != i and b is not None and _same_plane(a, b)]
            if len(group) > len(best):
                best = group
        if len(best) >= 2:
            chosen = found[best[0]]
            return {**chosen, "chosen_as": f"{chosen['chosen_as']}; {len(best)} of {len(several)} configured table "
                                           f"points agree on it"}
        alone = [f for f in found if f is not None]
        if not alone:
            raise RuntimeError(f"{frame.camera}: no plane at any of its {len(several)} configured table points")
        return {**alone[0], "chosen_as": alone[0]["chosen_as"] + "; no two configured table points agree"}
    if table_pixel is None and configured:
        # A fixed camera may carry a configured point on the table (registry, as
        # fractions): the camera's mounting, not an object's position, so it is fair to
        # remember; re-pick it if the camera moves. A pixel known to be on the table beats
        # the orientation guess even for a camera that senses gravity: the side iPhone,
        # re-placed on 2026-11-05, reported an "up" by which a 26-degree surface was the
        # most horizontal plane in view, and the check read the table 6.7 degrees off.
        h, w = frame.rgb.shape[:2]
        table_pixel = (configured[0] * (w - 1), configured[1] * (h - 1))

    rows, cols = np.nonzero(valid_depth(frame.depth))
    if table_pixel is not None:
        # Planes are fitted around the given pixel. Where the table is a thin strip at
        # the bottom of the view (the RealSense, 2026-10-21), a whole-image fit often
        # missed it: one frame in three refused, and one check read it 50 degrees off.
        # Fitted near the pixel, its normal held to about a degree.
        dh, dw = frame.depth.shape[:2]
        near = ((np.abs(rows - table_pixel[1] / frame.scale_y) <= TABLE_WINDOW[1] * dh)
                & (np.abs(cols - table_pixel[0] / frame.scale_x) <= TABLE_WINDOW[0] * dw))
        rows, cols = rows[near], cols[near]
    if rows.size < 500:
        raise RuntimeError(f"{frame.camera}: too little valid depth to find a plane")
    rng = np.random.default_rng(seed)
    pick = rng.choice(rows.size, size=min(sample, rows.size), replace=False)
    planes = _fit_planes(backproject(frame, rows[pick], cols[pick]), 4, iterations,
                         tolerance_m, rng)
    if not planes:
        raise RuntimeError(f"{frame.camera}: no plane found")
    chosen, how = None, ""
    if table_pixel is not None:
        point = point_at(frame, *table_pixel).get("point_m")
        if point is None:
            raise RuntimeError(f"no depth at the table pixel {table_pixel}; pick another")
        distances = [abs(np.asarray(point) @ p["normal"] + p["offset_m"]) for p in planes]
        chosen, how = planes[int(np.argmin(distances))], f"the plane through pixel {table_pixel}"
        if min(distances) > 0.02:
            raise RuntimeError(f"pixel {table_pixel} is not on any large plane "
                               f"({min(distances) * 1000:.0f} mm from the nearest)")
    elif up is not None:
        tilts = [float(np.degrees(np.arccos(np.clip(abs(p["normal"] @ up), -1, 1))))
                 for p in planes]
        best = int(np.argmin(tilts))
        if tilts[best] > max_tilt_deg:
            raise RuntimeError(f"no horizontal plane in view of {frame.camera} (closest is "
                               f"tilted {tilts[best]:.0f} degrees); give a table pixel")
        chosen, how = planes[best], f"the most horizontal plane (tilted {tilts[best]:.1f} degrees)"
        if chosen["normal"] @ up < 0:
            chosen = {**chosen, "normal": -chosen["normal"], "offset_m": -chosen["offset_m"]}
    else:
        raise RuntimeError(
            f"{frame.camera} does not report which way is up, so the table cannot be told "
            f"from a wall. Give a pixel on the table (table_pixel=(u, v)). Candidates: " +
            "; ".join(f"plane {i}: {p['share']:.0%} of points, normal "
                      f"{np.round(p['normal'], 2).tolist()}" for i, p in enumerate(planes)))
    others = [{"normal": [float(v) for v in p["normal"]], "offset_m": float(p["offset_m"])}
              for p in planes if p is not chosen and p["share"] >= 0.05]
    return {"normal": [round(float(v), 5) for v in chosen["normal"]],
            "offset_m": round(float(chosen["offset_m"]), 5),
            "other_surfaces": others,
            "distance_from_camera_m": round(abs(float(chosen["offset_m"])), 4),
            "share_of_points": round(float(chosen["share"]), 3),
            "rms_mm": round(float(chosen["rms_mm"]), 2), "chosen_as": how, "frame": "camera"}


SAME_PLANE_DEG = 4.0                   # two fits of one table at different spots of a LiDAR picture differ by ~2 degrees
SAME_PLANE_M = 0.03


def _same_plane(a: dict, b: dict) -> bool:
    na, nb = np.asarray(a["normal"], float), np.asarray(b["normal"], float)
    sign = 1.0 if na @ nb >= 0 else -1.0
    tilt = float(np.degrees(np.arccos(np.clip(abs(na @ nb), 0, 1))))
    return tilt <= SAME_PLANE_DEG and abs(a["offset_m"] - sign * b["offset_m"]) <= SAME_PLANE_M


def _configured_table_points(camera: str) -> list:
    """Every configured point on the table of a fixed camera: "table_point" first, then "table_points"."""
    from hub import registry
    for cam in registry.DEVICES["cameras"].values():
        if cam["name"] == camera:
            points = ([cam["table_point"]] if cam.get("table_point") else []) + list(cam.get("table_points") or [])
            return [list(p) for i, p in enumerate(points) if list(p) not in [list(q) for q in points[:i]]]
    return []


def _configured_table_point(camera: str) -> list | None:
    from hub import registry
    for cam in registry.DEVICES["cameras"].values():
        if cam["name"] == camera:
            return cam.get("table_point")
    return None


def _up_vector(camera: str) -> np.ndarray | None:
    try:
        up = json.loads((FRAMES / f"{camera}.json").read_text()).get("up_in_camera")
    except (OSError, json.JSONDecodeError):
        return None
    return np.asarray(up, dtype=float) if up else None


def ray_to_plane(frame: Frame, plane: dict, u: float, v: float) -> list | None:
    """Where the viewing ray through RGB pixel (u, v) meets the plane, camera frame.

    For an object depth cannot see — clear glass — the table under it can still be
    found this way: the ray through the object's image position, cut by the table.
    """
    direction = np.array([(u - frame.cx) / frame.fx, (v - frame.cy) / frame.fy, 1.0])
    normal = np.asarray(plane["normal"])
    denom = float(normal @ direction)
    if abs(denom) < 1e-6:
        return None
    t = -plane["offset_m"] / denom
    return [round(float(x), 4) for x in t * direction] if t > 0 else None


def height_above(plane: dict, points: np.ndarray) -> np.ndarray:
    return points @ np.asarray(plane["normal"]) + plane["offset_m"]


# ---- masks and objects -----------------------------------------------------
def _mask_to_depth(frame: Frame, mask_rgb: np.ndarray) -> np.ndarray:
    import cv2
    h, w = frame.depth.shape
    return cv2.resize(mask_rgb.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0


def measure_mask(frame: Frame, mask_rgb: np.ndarray, plane: dict | None = None) -> dict:
    """Where a masked object is and how big, in the camera frame.

    The mask is in RGB pixels (from SAM, or anything else); it is resampled onto the
    depth grid. A low valid fraction over glass is the sensor, not the mask, and the
    result says so: a centroid from a few surviving pixels is not a position.
    """
    mask = _mask_to_depth(frame, mask_rgb)
    total = int(mask.sum())
    if not total:
        return {"pixels": 0, "note": "the mask is empty at depth resolution"}
    good = mask & valid_depth(frame.depth)
    rows, cols = np.nonzero(good)
    out = {"mask_depth_pixels": total, "valid_fraction": round(rows.size / total, 3),
           "frame": "camera"}
    mask_rows, mask_cols = np.nonzero(mask)
    confidence = confidence_in(frame, mask_rows, mask_cols)
    if confidence is not None:
        out["confidence"] = confidence
    if rows.size < 20:
        out["note"] = ("almost no depth inside the mask — transparent or reflective; use "
                       "the mask's image position and the table plane instead")
        return out
    points = backproject(frame, rows, cols)
    lo, hi = np.percentile(points, [5, 95], axis=0)
    out.update({"centroid_m": [round(float(v), 4) for v in np.median(points, axis=0)],
                "extent_m": [round(float(v), 4) for v in (hi - lo)]})
    if plane is not None:
        heights = height_above(plane, points)
        out["height_above_table_m"] = round(float(np.percentile(heights, 95)), 4)
        ys, xs = np.nonzero(mask_rgb)
        out["table_under_mask_centre_m"] = ray_to_plane(frame, plane, float(xs.mean()),
                                                        float(ys.mean()))
        if out["height_above_table_m"] < 0.01:
            # Valid depth, all of it on the table: the sensor looked straight through
            # the object. The numbers above describe the table, not the object.
            out["see_through"] = True
            out["note"] = ("the depth inside this mask lies on the table — the object is "
                           "transparent and the sensor saw through it. Do not use centroid_m "
                           "as its position; table_under_mask_centre_m is where it rests, "
                           "an estimate from the image position and the table plane.")
    if out["valid_fraction"] < 0.5:
        out["note"] = "under half the mask has depth; treat the centroid as approximate"
    elif confidence is not None and confidence["high_fraction"] < 0.8 and "note" not in out:
        out["note"] = SMALL_THING_NOTE
    return out


def objects_on_table(frame: Frame, plane: dict | None = None, table_pixel: tuple | None = None,
                     min_height_m: float = 0.008,
                     max_height_m: float = 0.40, min_pixels: int = 25) -> list[dict]:
    """Things standing on the table, found from depth alone — no model needed.

    Every depth pixel more than min_height above the table plane is a candidate;
    connected regions of those are objects. Transparent glassware may not show up
    (it returns little depth); SAM finds those by appearance instead.
    """
    import cv2
    plane = plane or table_plane(frame, table_pixel)
    valid = valid_depth(frame.depth)
    rows, cols = np.nonzero(valid)
    heights = np.zeros(frame.depth.shape, dtype=np.float32)
    heights[rows, cols] = height_above(plane, backproject(frame, rows, cols))
    above = valid & (heights > min_height_m) & (heights < max_height_m)
    # A wall rises above the table too; it is a plane, and objects are not. Pixels on
    # any other large plane found while looking for the table are left out — without
    # this, the partition behind the bench came back as one object 38 cm tall.
    if plane.get("other_surfaces") and rows.size:
        points = backproject(frame, rows, cols)
        on_surface = np.zeros(rows.size, dtype=bool)
        for surface in plane["other_surfaces"]:
            on_surface |= np.abs(points @ np.asarray(surface["normal"]) + surface["offset_m"]) < 0.012
        flat = np.zeros(frame.depth.shape, dtype=bool)
        flat[rows[on_surface], cols[on_surface]] = True
        above &= ~flat
    # Things next to each other in the image can be far apart in space — the arm
    # passing in front of a flask. Cut wherever depth jumps between neighbours, so
    # each connected region is one surface in 3D.
    filled = np.where(valid, frame.depth, 0).astype(np.float32)
    jump = np.zeros(frame.depth.shape, dtype=bool)
    dz_x = np.abs(np.diff(filled, axis=1)) > 0.03
    dz_y = np.abs(np.diff(filled, axis=0)) > 0.03
    jump[:, 1:] |= dz_x
    jump[:, :-1] |= dz_x
    jump[1:, :] |= dz_y
    jump[:-1, :] |= dz_y
    above &= ~jump
    count, labels, stats, _ = cv2.connectedComponentsWithStats(above.astype(np.uint8), 4)
    found = []
    for label in range(1, count):
        x, y, w, h, area = stats[label]
        if area < min_pixels:
            continue
        r, c = np.nonzero(labels == label)
        points = backproject(frame, r, c)
        found.append({
            "box_rgb_xyxy": [int(x * frame.scale_x), int(y * frame.scale_y),
                             int((x + w) * frame.scale_x), int((y + h) * frame.scale_y)],
            "centroid_m": [round(float(v), 4) for v in np.median(points, axis=0)],
            "height_above_table_m": round(float(np.percentile(heights[r, c], 95)), 4),
            "footprint_m": [round(float(v), 4) for v in
                            (np.percentile(points, 95, axis=0) - np.percentile(points, 5, axis=0))[:2]],
            "depth_pixels": int(area), "frame": "camera"})
    return sorted(found, key=lambda o: -o["depth_pixels"])


# ---- pictures for people and agents -----------------------------------------
def overlay(frame: Frame, boxes: list | None = None, masks: list | None = None,
            labels: list | None = None, max_width: int = 640) -> bytes:
    """The analysis frame with boxes and masks drawn on it, as JPEG bytes."""
    import cv2
    image = frame.rgb.copy()
    palette = [(230, 80, 60), (60, 160, 230), (80, 200, 120), (230, 190, 60), (190, 90, 220)]
    for i, mask in enumerate(masks or []):
        colour = np.array(palette[i % len(palette)], dtype=np.float32)
        m = mask.astype(bool)
        image[m] = (0.55 * image[m] + 0.45 * colour).astype(np.uint8)
    for i, box in enumerate(boxes or []):
        x0, y0, x1, y1 = [int(v) for v in box]
        cv2.rectangle(image, (x0, y0), (x1, y1), palette[i % len(palette)], 2)
        if labels and i < len(labels):
            cv2.putText(image, str(labels[i]), (x0 + 3, max(14, y0 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, palette[i % len(palette)], 2)
    from PIL import Image
    picture = Image.fromarray(image)
    if picture.width > max_width:
        picture = picture.resize((max_width, int(picture.height * max_width / picture.width)))
    buf = BytesIO()
    picture.save(buf, "JPEG", quality=85)
    return buf.getvalue()


# ---- into the robot's frame, only with a registered transform ------------------
def calibrated_arms(camera: str) -> dict:
    """{arm: file} for every arm this camera has a transform into, accepted or not.

    <camera>.json is the camera's first arm (its "arm" field). A camera that sees two arms has one file per
    further arm, <camera>.<arm>.json: each arm has its own frame, and a point given in arm4's frame sent to arm3
    lands some 40 cm away (firstbench, 2026-12-02: side and front see both arm3 and arm4)."""
    out = {}
    first = CALIBRATION / f"{camera}.json"
    if first.is_file():
        try:
            out[json.loads(first.read_text()).get("arm") or "arm1"] = first
        except ValueError:
            pass
    for path in sorted(CALIBRATION.glob(f"{camera}.arm*.json")):
        out.setdefault(path.name[len(camera) + 1:-len(".json")], path)
    return out


def calibration_path(camera: str, arm: str | None = None) -> Path:
    """The file with the camera's transform into `arm`'s frame; with no arm, the camera's first arm."""
    if arm is None:
        return CALIBRATION / f"{camera}.json"
    have = calibrated_arms(camera)
    if arm not in have:
        raise PermissionError(
            f"no transform from {camera} into {arm}'s frame (it has one for {sorted(have) or 'no arm'}). Each arm "
            f"has its own frame; calibrate {camera} with {arm}: python3 hub/calibrate_tip.py --arm {arm} "
            f"--cameras {camera}")
    return have[arm]


def to_robot(camera: str, points_camera: np.ndarray, arm: str | None = None) -> np.ndarray:
    """Camera-frame points in an arm's frame: `arm`'s if given, else the camera's first arm's."""
    path = calibration_path(camera, arm)
    if not path.is_file():
        raise PermissionError(
            f"no registered camera-to-robot transform for {camera} "
            f"({path} is missing). Camera-frame measurements cannot place anything for "
            f"the arm until one is registered with its provenance; nothing here will "
            f"assume identity or reuse an old one.")
    record = json.loads(path.read_text())
    if not record.get("accepted"):
        raise PermissionError(f"the transform for {camera} is recorded but not accepted "
                              f"({record.get('reason', 'no reason given')})")
    transform = np.asarray(record["T_robot_camera"], dtype=float)
    homogeneous = np.c_[points_camera, np.ones(len(points_camera))]
    return (homogeneous @ transform.T)[:, :3]
