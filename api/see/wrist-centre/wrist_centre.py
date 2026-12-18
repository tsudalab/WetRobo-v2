"""Put a thing between the pads with the arm's own wrist camera: look, move a little two ways, look again, and
move by what the pictures say.

The fixed cameras place a cap within a few millimetres at best; on 2026-12-08 a local model's approach ended with
the jaw point 3 mm from where they put the cap, and the wrist picture showed the cap below and right of the
line the pads close on: the close met nothing, and nine more tries by eye met nothing either. The wrist camera
sees the cap and the fingers' closing line in the same picture, so it can tell the hand where to go - if one
knows how the picture moves when the hand moves. That is measured here, each time, by two small moves across the
pointing axis (no calibration to go stale; the closing line and its scale come from see/wrist-views).

    import sys; sys.path.insert(0, "<hub>/api/see/wrist-centre")
    import wrist_centre as wc
    from hub.motion import Arm
    arm = Arm("arm1", token=TOKEN)                  # the hand at its approach: open, the cap at the pads' depth
    got = wc.centre(arm, ["blue cap", "blue lid", "blue object"])
    got["ok"], got["off_mm"], got["pictures"]       # off_mm: how far the thing's middle is from the pads' middle

Nothing here refuses anything; it moves the hand where the pictures say and reports what it saw.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROBE_MM = 12.0                                     # hub/motion.py: below ~10 mm the arm does not move at all
DEADBAND_M = 0.012                                  # a shorter correction is made as two legs: past it, and back
CLOSE_ENOUGH_MM = 1.5
WAIT_S = 20.0                                       # wrist cameras publish every ~6 s (2026-12-08: 6.15 s)
GRAB_S = 2.0                                        # a wrist frame's time is ~1.5 s after its grab began


def _hub() -> Path:
    root = next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file())
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root


def wrist_camera(arm_name: str) -> str | None:
    """The name of the camera on this arm's hand (devices.json "wrist_of"), or None."""
    _hub()
    from hub import registry
    return next((c.get("name") for c in registry.devices()["cameras"].values() if c.get("wrist_of") == arm_name), None)


def fresh(camera: str, since: float, wait_s: float = WAIT_S) -> tuple[np.ndarray, float] | None:
    """The first picture of this camera taken after `since` (upright, as state/frames keeps it), and its time."""
    from PIL import Image
    root = _hub()
    meta, image = root / "state" / "frames" / f"{camera}.json", root / "state" / "frames" / f"{camera}.jpg"
    end = time.time() + wait_s
    while time.time() < end:
        try:
            taken = float(json.loads(meta.read_text()).get("unix_s") or 0)
            if taken > since:
                return np.asarray(Image.open(image).convert("RGB")), taken
        except (OSError, ValueError):
            pass
        time.sleep(0.3)
    return None


def pads_middle(camera: str, arm_name: str, size: tuple[int, int]) -> dict | None:
    """Where the middle between the fingertips is in the picture (pixels), and pixels per mm at their depth."""
    root = _hub()
    if str(root / "api" / "see" / "wrist-views") not in sys.path:
        sys.path.insert(0, str(root / "api" / "see" / "wrist-views"))
    import wristview
    cal, width = wristview.calibration(camera), wristview.jaw_width_mm(arm_name)
    if cal is None or width is None:
        return None
    m = wristview.marks(cal, width)
    w, h = size
    return {"pixel": [(m["left"][0] + m["right"][0]) / 2 * w, (m["left"][1] + m["right"][1]) / 2 * h],
            "px_per_mm": m["ten_mm"] / 10.0 * w, "jaw_width_mm": round(width, 1)}


def middle_of(mask: np.ndarray) -> tuple[np.ndarray, bool]:
    """The middle of a mask, and whether the picture's edge cuts it. A cut mask's centroid lies inside the picture,
    short of the thing's real middle (2026-12-08: a cap cut by the lower edge moved a third as far as the hand
    did); for a round thing (a cap) an ellipse through the outline away from the edge finds the real middle."""
    import cv2
    h, w = mask.shape
    ys, xs = np.nonzero(mask)
    cut = bool(xs.min() == 0 or ys.min() == 0 or xs.max() == w - 1 or ys.max() == h - 1)
    centroid = np.array([xs.mean(), ys.mean()])
    if not cut:
        return centroid, False
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    outline = max(contours, key=len).reshape(-1, 2)
    inside = outline[(outline[:, 0] > 2) & (outline[:, 0] < w - 3) & (outline[:, 1] > 2) & (outline[:, 1] < h - 3)]
    if len(inside) < 20:
        return centroid, True
    (cx, cy), _, _ = cv2.fitEllipse(inside.astype(np.float32))
    return np.array([cx, cy]), True


def find(rgb: np.ndarray, words, near_px=None) -> dict | None:
    """The thing in the picture: SAM 3 masks for the first words that find anything (close-ups need plainer words:
    on 2026-12-08 "blue cap" found nothing in a wrist picture where "blue lid" and "blue object" did), the one
    nearest `near_px`. `pixel` is its middle (middle_of); `mask` is kept for measuring how it moves."""
    _hub()
    from hub import segment
    for text in ([words] if isinstance(words, str) else list(words)):
        found = segment.segment_text(rgb, text, threshold=0.3)
        best = None
        for mask, score in zip(found["masks"], found["scores"]):
            if mask.sum() < 50:
                continue
            at, cut = middle_of(mask)
            gap = float(np.linalg.norm(at - np.asarray(near_px, float))) if near_px is not None else -score
            if best is None or gap < best["gap"]:
                best = {"pixel": at.tolist(), "score": round(float(score), 2), "words": text,
                        "area_px": int(mask.sum()), "touches_edge": cut, "gap": gap, "mask": mask}
        if best:
            best.pop("gap")
            return best
    return None


def moved(before: np.ndarray, mask: np.ndarray, after: np.ndarray, search_px: int = 260) -> dict:
    """How far the thing moved in the picture between two pictures: the patch of `before` under its mask, found
    again in `after` by template matching. Unlike the mask's middle it is not shortened by the picture's edge."""
    import cv2
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    grey = lambda im: cv2.cvtColor(np.ascontiguousarray(im), cv2.COLOR_RGB2GRAY)  # noqa: E731
    patch = grey(before)[y0:y1, x0:x1]
    h, w = mask.shape
    sx0, sy0 = max(0, x0 - search_px), max(0, y0 - search_px)
    sx1, sy1 = min(w, x1 + search_px), min(h, y1 + search_px)
    found = cv2.matchTemplate(grey(after)[sy0:sy1, sx0:sx1], patch, cv2.TM_CCOEFF_NORMED)
    _, score, _, (bx, by) = cv2.minMaxLoc(found)
    return {"px": [float(sx0 + bx - x0), float(sy0 + by - y0)], "score": round(float(score), 3)}


def across(tool_axis, up) -> tuple[np.ndarray, np.ndarray]:
    """Two directions square to the pointing axis: one level, one as near the vertical as the axis allows."""
    a = np.asarray(tool_axis, float)
    a = a / np.linalg.norm(a)
    one = np.cross(a, np.asarray(up, float))
    if np.linalg.norm(one) < 1e-3:                    # pointing straight down: any level direction
        one = np.cross(a, [1.0, 0.0, 0.0])
    one = one / np.linalg.norm(one)
    two = np.cross(a, one)
    return one, two / np.linalg.norm(two)


def step_for(jacobian: np.ndarray, off_px) -> np.ndarray:
    """The move (metres along the two directions) that brings the thing's middle onto the pads' middle."""
    return -np.linalg.solve(jacobian, np.asarray(off_px, float))


def _leg(arm, by_m, duration_s: float) -> dict:
    target = np.asarray(arm.ee(), float) + np.asarray(by_m, float)
    got = arm.move_path([target.tolist()], duration_s=duration_s, preserve_rotation=True)
    return {"residual_mm": round(float(got.get("residual_mm", float("nan"))), 1),
            "rotation_error_deg": round(float(got.get("rotation_error_deg", float("nan"))), 2)}


def _shift(arm, by_m, duration_s: float) -> dict:
    """Move the hand by `by_m`, keeping its rotation; a move shorter than the arm's deadband is made as two legs,
    DEADBAND_M past the goal and back, each long enough to move. Returns how far the hand really moved."""
    by_m = np.asarray(by_m, float)
    start = np.asarray(arm.ee(), float)
    length = float(np.linalg.norm(by_m))
    if 0 < length < DEADBAND_M:
        past = by_m / length * DEADBAND_M
        _leg(arm, by_m + past, duration_s)
        got = _leg(arm, start + by_m - np.asarray(arm.ee(), float), duration_s)
        got["legs"] = 2
    else:
        got = _leg(arm, by_m, duration_s)
    got["moved_m"] = (np.asarray(arm.ee(), float) - start).round(5).tolist()
    return got


def centre(arm, words, *, probe_mm: float = PROBE_MM, rounds: int = 3, close_enough_mm: float = CLOSE_ENOUGH_MM,
           duration_s: float = 2.0, out_dir: str | Path | None = None) -> dict:
    """Bring the thing named by `words` between the pads, as the arm's wrist camera sees it. The hand keeps its
    rotation; it moves only across its pointing axis. Two probe moves of `probe_mm` measure how the thing moves in
    the picture per metre of hand motion (the thing's own patch, found again: moved()); then up to `rounds` moves
    bring its middle onto the pads' middle. A correction much longer than the offset the picture shows (at the
    pads' scale) means the probes measured badly: they are made again twice as long once, and if it is still so
    the hand stays and `why` says it (2026-12-08: a cap cut by the picture's edge gave a 13 cm "correction" for
    a 28 mm offset; the hand went there). Returns ok (within close_enough_mm), off_mm before and after, every move,
    and the pictures it looked at (the pads' middle and the thing's middle drawn)."""
    root = _hub()
    camera = wrist_camera(arm.name)
    out = {"ok": False, "camera": camera, "moves": [], "pictures": [], "seen": []}
    if camera is None:
        out["why"] = f"{arm.name} has no wrist camera in devices.json"
        return out
    folder = Path(out_dir) if out_dir else root / "state" / "analysis" / "wrist_centre" / time.strftime("%Y%m%d")
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")

    def look(tag: str) -> dict | None:
        got = fresh(camera, time.time() + GRAB_S)       # grabbed after the hand stopped, not during the move
        if got is None:
            return None
        rgb, _ = got
        pads = pads_middle(camera, arm.name, (rgb.shape[1], rgb.shape[0]))
        if pads is None:
            return None
        thing = find(rgb, words, near_px=pads["pixel"])
        path = folder / f"{stamp}-{arm.name}-{tag}.jpg"
        _save(rgb, pads, thing, path)
        out["pictures"].append(str(path))
        out["seen"].append({"tag": tag, "pads": pads,
                            "thing": {k: v for k, v in thing.items() if k != "mask"} if thing else None})
        view = {"rgb": rgb, "pads": pads, "thing": thing}
        if thing is not None:
            view["off_px"] = np.asarray(thing["pixel"]) - np.asarray(pads["pixel"])
            view["off_mm"] = float(np.linalg.norm(view["off_px"])) / pads["px_per_mm"]
        return view

    def probes(size_m: float, start: dict) -> tuple[np.ndarray | None, dict]:
        """Picture pixels per metre of hand motion along `one` and `two`, from what the hand really did."""
        shifts, went, last = [], [], start
        for k, direction in enumerate((one, two)):
            out["moves"].append({"probe": k + 1, "by_m": (direction * size_m).round(5).tolist(),
                                 **_shift(arm, direction * size_m, duration_s)})
            now = look(f"probe{k + 1}-{size_m * 1000:.0f}mm")
            if now is None or now["thing"] is None:
                out["why"] = f"the thing was lost from the wrist picture after probe {k + 1}"
                return None, last
            shift = moved(last["rgb"], last["thing"]["mask"], now["rgb"])
            out["moves"][-1]["picture_shift"] = shift
            shifts.append(shift["px"])
            d = np.asarray(out["moves"][-1]["moved_m"], float)
            went.append([d @ one, d @ two])
            last = now
        hand = np.asarray(went, float).T                 # columns: where the hand went, in (one, two)
        if abs(np.linalg.det(hand)) < (0.3 * size_m) ** 2:
            out.setdefault("notes", []).append(f"the {size_m * 1000:.0f} mm probes moved the hand {np.round(hand * 1000, 1).tolist()} mm")
            return np.zeros((2, 2)), last
        return np.asarray(shifts, float).T @ np.linalg.inv(hand), last

    up = np.asarray((arm.profile.get("frame") or {}).get("vertical_m", [0.0, 0.0, 1.0]), float)
    one, two = across(arm.tool_axis(), up / np.linalg.norm(up))
    now = look("before")
    if now is None or now["thing"] is None:
        out["why"] = "no fresh wrist picture or no wrist calibration for this camera" if now is None else \
            "the thing was not found in the wrist picture"
        return out
    out["off_mm_before"] = round(now["off_mm"], 1)
    if now["off_mm"] <= close_enough_mm:
        out.update(ok=True, off_mm=out["off_mm_before"])
        return out
    size = probe_mm / 1000.0
    for attempt in range(2):
        jac, now = probes(size, now)
        if jac is None:
            return out
        out["px_per_mm_measured"] = [round(float(np.linalg.norm(c)) / 1000, 2) for c in jac.T]
        sane = abs(np.linalg.det(jac)) > 1e-6 * max(1.0, float(np.abs(jac).max()) ** 2)
        step = step_for(jac, now["off_px"]) if sane else None
        if sane and np.linalg.norm(step) * 1000 <= 2.5 * now["off_mm"] + 5.0:
            break
        out.setdefault("reprobed", []).append(
            {"probe_mm": round(size * 1000, 1), "correction_mm": None if step is None else round(float(np.linalg.norm(step)) * 1000, 1),
             "offset_mm": round(now["off_mm"], 1)})
        size *= 2
    else:
        out["why"] = ("the probe moves do not say where to go: the correction they give is far longer than the "
                      "offset the picture shows")
        return out
    for r in range(rounds):
        a, b = step_for(jac, now["off_px"])
        move = one * a + two * b
        out["moves"].append({"round": r + 1, "by_m": move.round(5).tolist(), **_shift(arm, move, duration_s)})
        now = look(f"round{r + 1}")
        if now is None or now["thing"] is None:
            out["why"] = f"the thing was lost from the wrist picture after round {r + 1}"
            return out
        out["off_mm"] = round(now["off_mm"], 1)
        if now["off_mm"] <= close_enough_mm:
            out["ok"] = True
            break
    out["ee_m"] = [round(float(v), 4) for v in arm.ee()]
    return out


def _save(rgb, pads, thing, path: Path) -> None:
    from PIL import Image, ImageDraw
    image = Image.fromarray(rgb)
    pen = ImageDraw.Draw(image)
    px, py = pads["pixel"]
    pen.line([(px - 25, py), (px + 25, py)], fill=(255, 255, 0), width=3)
    pen.line([(px, py - 25), (px, py + 25)], fill=(255, 255, 0), width=3)
    if thing:
        tx, ty = thing["pixel"]
        pen.ellipse([tx - 12, ty - 12, tx + 12, ty + 12], outline=(255, 0, 0), width=4)
        pen.line([(px, py), (tx, ty)], fill=(255, 0, 0), width=2)
    image.save(path, quality=90)
