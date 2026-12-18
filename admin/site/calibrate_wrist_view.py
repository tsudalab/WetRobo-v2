#!/usr/bin/env python3
"""Where an arm's fingertips come to lie in its own wrist camera's picture, for every opening of the gripper.

A wrist picture has no depth: a thing seen between the fingers may be beside them (api/see/WRIST_VIEWS.md).
What the picture can carry is the line the pads close on and a scale at their depth, if the hub knows where
the fingertips appear. This measures that, with the fingers themselves:

    python3 hub/cli.py acquire arm1 --purpose "wrist view"     # your own lease; the arm goes to zero
    python3 admin/site/calibrate_wrist_view.py arm1            # go_home, then open and close in steps; ~2 minutes
    python3 admin/site/calibrate_wrist_view.py arm1 --write    # ... and writes site/registry/calibration/wrist/<camera>.json
    python3 hub/cli.py release arm1

The arm stands at its working pose, in the open; only the gripper moves. At each opening the gripper's measured
width and one fresh wrist picture are kept. The camera sits on the hand, so the background does not change:
whatever is darker than the brightest picture of the sweep at a pixel is finger. From each picture: the two
fingertips' inner corners (fractions of the upright picture). A straight line is fitted through them against
the measured width: that is the closing line, and its slope is the scale (picture widths per millimetre) at
the fingertips' depth. A check picture with the fit drawn on every frame is saved; look at it before --write.
Operator, 2026-12-07 ("do it"): calibrate the wrist cameras so that the closing line and a scale can be drawn.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
RATIOS = [1.0, 0.0, 0.08, 0.16, 0.24, 0.32, 0.4, 0.5]


def fresh_frame(camera: str, after_s: float, timeout_s: float = 30.0):
    import cv2
    meta_path, image_path = ROOT / "state" / "frames" / f"{camera}.json", ROOT / "state" / "frames" / f"{camera}.jpg"
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            if json.loads(meta_path.read_text())["unix_s"] > after_s + 0.8:
                img = cv2.imread(str(image_path))
                if img is not None:
                    return img
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.4)
    raise RuntimeError(f"no fresh picture from {camera} in {timeout_s:.0f} s")


def fingertips(gray, background, jaw_width_mm: float = 0.0, closed_x: float | None = None):
    """The inner corners of the two fingertips in an upright wrist picture (fingers come up from the bottom), as
    ((x, y) left, (x, y) right) in pixels (one of them None when that finger is outside the picture), or None when
    no finger is in the picture."""
    import cv2
    import numpy as np
    h, w = gray.shape
    mask = ((background.astype(np.int16) - gray.astype(np.int16)) > 45).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    blobs = [k for k in range(1, n) if stats[k, cv2.CC_STAT_AREA] > 0.01 * h * w
             and stats[k, cv2.CC_STAT_TOP] + stats[k, cv2.CC_STAT_HEIGHT] >= h - 3]      # touches the bottom edge
    if not blobs:
        return None
    finger = np.isin(labels, blobs)
    top = int(np.argmax(finger.any(axis=1)))
    # the rows of both fingertips: a camera that sits a little turned on the hand shows one tip higher than the
    # other (arm2's, 2026-12-07: with a band of a few rows only the higher tip was found)
    band = finger[top:top + max(12, h // 12)]
    cols = np.nonzero(band.any(axis=0))[0]

    def tip_row(c0, c1):
        return top + int(np.argmax(band[:, c0:c1 + 1].any(axis=1)))
    gaps = np.nonzero(np.diff(cols) > 3)[0]
    if len(gaps):                                        # two tips with a gap between: its two edges
        g = gaps[np.argmax(np.diff(cols)[gaps])]
        return (int(cols[g]), tip_row(cols[0], cols[g])), (int(cols[g + 1]), tip_row(cols[g + 1], cols[-1]))
    if jaw_width_mm > 3.0:                               # open, and one blob: the other finger has left the picture
        if closed_x is None:
            return None
        if cols.max() < closed_x:                        # all of it left of where the tips meet: the left finger
            return (int(cols.max()), top), None
        if cols.min() > closed_x:
            return None, (int(cols.min()), top)
        return None                                      # across the meeting point: not a finger alone
    mid = int(cols.mean())                               # closed: the tips meet
    return (mid, top), (mid, top)


def measure(arm_name: str, out_dir: Path, turn_rad: float = 0.0) -> dict:
    import cv2
    import numpy as np
    from hub import registry
    from hub.motion import Arm
    camera = next((c["name"] for c in registry.devices()["cameras"].values() if c.get("wrist_of") == arm_name), None)
    if camera is None:
        raise SystemExit(f'no camera has "wrist_of": "{arm_name}" in site/registry/devices.json')
    arm = Arm(arm_name)
    arm.go_home(6.0)
    if turn_rad:                                        # look past what is dark behind the fingers at the working pose
        q = np.asarray(arm.q(), float)                  # (2026-12-07: arm4's black body behind arm3's fingers)
        q[0] += turn_rad
        arm.move_joints_to(q, duration_s=4.0)
    widest = float(arm.profile.get("gripper", {}).get("max_opening_m", 0.07)) * 1000
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = []
    for ratio in RATIOS:
        got = arm.grip(ratio)
        width = got.get("jaw_width_mm")
        width = float(width) if width is not None else float(arm.gripper()) * widest
        img = fresh_frame(camera, time.time())
        cv2.imwrite(str(out_dir / f"w{width:05.1f}.jpg"), img)
        shots.append((width, img))
        print(json.dumps({"ratio": ratio, "jaw_width_mm": round(width, 1)}), flush=True)
    arm.grip(0.0)
    return analyse(arm_name, camera, shots, out_dir)


def analyse(arm_name: str, camera: str, shots: list, out_dir: Path) -> dict:
    """From the sweep's pictures [(jaw width mm, picture)]: the fingertips in each, and the lines through them."""
    import cv2
    import numpy as np
    grays = [cv2.cvtColor(i, cv2.COLOR_BGR2GRAY) for _, i in shots]
    background = np.max(np.stack(grays), axis=0)
    h, w = grays[0].shape
    rows = []
    closed = min(range(len(shots)), key=lambda k: shots[k][0])          # where the tips meet, from the closed picture
    met = fingertips(grays[closed], background, 0.0)
    closed_x = None if met is None or met[0] is None else float(met[0][0])
    for (width, _), gray in zip(shots, grays):
        tips = fingertips(gray, background, width, closed_x) or (None, None)
        frac = lambda p: None if p is None else [round(p[0] / w, 4), round(p[1] / h, 4)]  # noqa: E731
        rows.append({"jaw_width_mm": round(width, 1), "left": frac(tips[0]), "right": frac(tips[1])})
    result = {"arm": arm_name, "camera": camera, "date": time.strftime("%Y-%m-%d"), "picture": [w, h], "rows": rows,
              "frames": str(out_dir), "fitted": False}
    fit, mirrored, used = {}, None, {}
    # A dark thing behind the hand is taken for a finger now and then (arm4, 2026-12-07: at 39 and 49 mm a point
    # a fifth of the picture higher; arm3: the other arm's black body behind the fingers broke every picture).
    # So: the fingertips stay at one height in the picture; a point away from that height, or off its finger's
    # own line, is left out, and a result that is not a finger's line at all is not written.
    heights = [r[s][1] for r in rows for s in ("left", "right") if r[s] is not None and r["jaw_width_mm"] < 35]
    level = float(np.median(heights)) if heights else None
    for side in ("left", "right"):                       # each finger's own line, from the pictures it is in
        have = [r for r in rows if r[side] is not None and level is not None and abs(r[side][1] - level) < 0.05]
        for _ in range(2):                               # fit, drop what lies off the line, fit again
            if len(have) < 3:
                break
            slope, offset = np.polyfit([r["jaw_width_mm"] for r in have], [r[side][0] for r in have], 1)
            have = [r for r in have if abs(r[side][0] - (slope * r["jaw_width_mm"] + offset)) < 0.04]
        if len(have) >= 4:
            used[side] = len(have)
            for axis, name in ((0, f"{side}_x"), (1, f"{side}_y")):
                slope, offset = np.polyfit([r["jaw_width_mm"] for r in have], [r[side][axis] for r in have], 1)
                fit[name] = [round(float(slope), 6), round(float(offset), 5)]
    result["points_used"] = used
    if ("left_x" in fit) != ("right_x" in fit) and closed_x is not None:
        # one finger leaves the picture as soon as the gripper opens (a camera off the hand's middle): its line
        # is the other's, mirrored about the point where the tips meet
        got, mirrored = ("left", "right") if "left_x" in fit else ("right", "left")
        fit[f"{mirrored}_x"] = [-fit[f"{got}_x"][0], round(2 * closed_x / w - fit[f"{got}_x"][1], 5)]
        fit[f"{mirrored}_y"] = list(fit[f"{got}_y"])
    if "left_x" in fit and "right_x" in fit and not 0.008 <= fit["right_x"][0] - fit["left_x"][0] <= 0.04:
        result["why_not"] = (f"the two lines open by {fit['right_x'][0] - fit['left_x'][0]:.4f} picture widths per mm; a hand's "
                             "fingers give 0.008 to 0.04: what was found is not the fingers")
    elif "left_x" not in fit and "right_x" not in fit:
        result["why_not"] = ("no finger was found on one line in four pictures: the background behind the fingers is too "
                             "dark or changes; turn the hand toward a bright plain surface and run again")
    elif "left_x" in fit and "right_x" in fit:
        scale = fit["right_x"][0] - fit["left_x"][0]
        seen = [r for r in rows if r["left"] is not None or r["right"] is not None]
        result.update(fitted=True, fit=fit, picture_widths_per_mm=round(float(scale), 6),
                      seen_up_to_mm=max(r["jaw_width_mm"] for r in seen),
                      **({"mirrored": f"the {mirrored} finger's line is the other's mirrored: it is in the picture only when closed"} if mirrored else {}),
                      note="fractions of the upright picture; x = slope * jaw_width_mm + offset. Beyond seen_up_to_mm the "
                           "fingers leave the picture and the line is the fit carried on.")
        check = []
        for (width, img), r in zip(shots, rows):         # the fit drawn on every frame, for a person to look at
            im = img.copy()
            lx, rx = (fit["left_x"][0] * width + fit["left_x"][1]) * w, (fit["right_x"][0] * width + fit["right_x"][1]) * w
            y = (fit["left_y"][0] * width + fit["left_y"][1]) * h
            cv2.line(im, (int(lx), int(y)), (int(rx), int(y)), (0, 255, 255), 2)
            for p in (r["left"], r["right"]):
                if p:
                    cv2.circle(im, (int(p[0] * w), int(p[1] * h)), 7, (0, 0, 255), 2)
            cv2.putText(im, f"{width:.0f} mm", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 255), 2)
            check.append(cv2.resize(im, (w // 3, h // 3)))
        cv2.imwrite(str(out_dir / "check.jpg"), np.hstack(check))
        result["check"] = str(out_dir / "check.jpg")
    return result


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("arm")
    p.add_argument("--write", action="store_true", help="write site/registry/calibration/wrist/<camera>.json")
    p.add_argument("--turn-rad", type=float, default=0.0,
                   help="turn joint 1 this far from the working pose before the sweep, so that a plain bright scene is "
                        "behind the fingers (the fit is the same: the camera rides on the hand)")
    p.add_argument("--from", dest="from_dir", type=Path, help="fit again from a sweep's saved pictures (nothing moves)")
    a = p.parse_args(argv)
    if a.from_dir:
        import cv2
        from hub import registry
        camera = next(c["name"] for c in registry.devices()["cameras"].values() if c.get("wrist_of") == a.arm)
        shots = [(float(f.stem[1:]), cv2.imread(str(f))) for f in sorted(a.from_dir.glob("w*.jpg"))]
        out = analyse(a.arm, camera, shots, a.from_dir)
    else:
        out = measure(a.arm, ROOT / "state" / "analysis" / f"wrist_view_{a.arm}_{time.strftime('%Y%m%d-%H%M%S')}", a.turn_rad)
    if a.write and out["fitted"]:                        # only a result that is the fingers' own lines
        path = ROOT / "site" / "registry" / "calibration" / "wrist" / f"{out['camera']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, indent=1) + "\n")
        out["written"] = str(path)
    print("RESULT " + json.dumps({k: v for k, v in out.items() if k != "rows"}))
    for r in out["rows"]:
        print("  ", r)
    return 0 if out["fitted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
