"""Has a camera moved, fallen over or been covered? Its picture against the view it is meant to have.

    python3 hub/camview.py                      # every streaming camera: same, moved, changed, or why it cannot tell
    python3 hub/camview.py keep module2 --by labowner    # this camera's present view is the right one from now on

A camera that falls over keeps streaming: the monitor saw pictures arriving and called it fine. On firstbench,
2026-12-02, all four USB camera modules had turned since the day before (two looked at the ceiling, one at a
blank surface) and nothing said so. This compares each camera's picture now with a reference view: ORB features
of both, one similarity transform (shift, turn, scale) fitted by RANSAC. The bench's fixed things decide it;
a person or an arm in the way only removes matches.

  same      enough matches, and the view has not shifted, turned or zoomed beyond the limits below
  moved     enough matches, but the whole view has shifted or turned: the camera was knocked
  changed   the reference's features are not found at all: it fell, points elsewhere, or is covered
  unknown   too dark, or the reference has too little in it to tell

The reference, in this order: one kept with `keep` (state/camview/<camera>.jpg; a person saying "this view is
right"); the first image of the camera's calibration; the first view this module saw (recorded as such). A
camera is reported only when two checks in a row, at least MIN_GAP_S apart, say moved or changed, so a person
standing in front of it for a minute does not count. hub/monitor.py runs check_all in the background and the
problem screen lists what it finds.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FRAMES = ROOT / "state" / "frames"
REFS = ROOT / "state" / "camview"
STATUS = REFS / "status.json"
WIDTH = 640                     # both pictures are compared at this width
MIN_INLIERS = 25
MIN_REF_FEATURES = 150          # a reference with fewer features (a blank wall) cannot tell anything
SHIFT_PX = 12.0                 # at WIDTH: about 2 % of the view
TURN_DEG = 2.0
ZOOM = 0.05
DARK_BELOW = 35                 # mean brightness: the lights are off
MIN_GAP_S = 240.0
FRAME_MAX_AGE_S = 60.0


def _gray(image) -> np.ndarray:
    import cv2
    if image.ndim == 3:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    scale = WIDTH / image.shape[1]
    return cv2.resize(image, (WIDTH, max(1, int(round(image.shape[0] * scale)))), interpolation=cv2.INTER_AREA)


def current(camera: str) -> np.ndarray | None:
    """The camera's latest analysis picture, as the broker wrote it: the sensor's own orientation, like the images
    of a calibration (the display copy, <camera>.jpg, is turned upright and would read as a 90-degree turn)."""
    import cv2
    try:
        meta = json.loads((FRAMES / f"{camera}.json").read_text())
    except (OSError, ValueError):
        return None
    if meta.get("error") or time.time() - float(meta.get("unix_s", 0)) > FRAME_MAX_AGE_S:
        return None
    image = cv2.imread(str(FRAMES / f"{camera}.analysis.jpg"))
    if image is None:
        image = cv2.imread(str(FRAMES / f"{camera}.jpg"))
    return None if image is None else _gray(image)


def reference(camera: str) -> tuple[np.ndarray, dict] | None:
    """(the reference view, where it came from): the newer of the view kept with `keep` and the first image of the
    camera's calibration. A calibration made after a view was kept measures with the camera where it is now: on
    firstbench, 2026-12-15, front and side had been calibrated again on 12-10 and 12-13 and were still listed as moved
    against views kept on 12-02, among 62 problems the operator could see were mostly not true."""
    import cv2
    kept = REFS / f"{camera}.jpg"
    calibrated = None
    try:
        from hub import calibrate
        found = calibrate._reference(camera)
    except Exception:                                   # noqa: BLE001 - no calibration is fine
        found = None
    if found:
        run_dir, first = found
        path = Path(run_dir) / f"{camera}_{first['pose']:02d}.jpg"
        if path.is_file():
            calibrated = (path, run_dir)
    if kept.is_file() and (calibrated is None or kept.stat().st_mtime >= calibrated[0].stat().st_mtime):
        image = cv2.imread(str(kept), cv2.IMREAD_GRAYSCALE)
        meta = json.loads((REFS / f"{camera}.json").read_text()) if (REFS / f"{camera}.json").is_file() else {}
        if image is not None:
            mask = None
            if meta.get("mask_box"):                    # a part of the kept picture that is not the camera's view
                mask = np.full(image.shape, 255, np.uint8)
                x0, y0, x1, y1 = meta["mask_box"]
                mask[y0:y1, x0:x1] = 0
            return _gray(image), {**meta, "mask": mask}
    if calibrated is not None:
        image = cv2.imread(str(calibrated[0]))
        if image is not None:
            return _gray(image), {"how": f"the first image of its calibration ({Path(calibrated[1]).name})",
                                  "mask": None}
    return None


def keep(camera: str, by: str, how: str | None = None, image: np.ndarray | None = None,
         when: str | None = None, mask_box: list | None = None) -> dict:
    """Make the camera's present view (or `image`) its reference."""
    import cv2
    picture = image if image is not None else current(camera)
    if picture is None:
        raise RuntimeError(f"{camera} has no recent picture to keep")
    REFS.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(REFS / f"{camera}.jpg"), picture, [cv2.IMWRITE_JPEG_QUALITY, 92])
    meta = {"camera": camera, "kept": when or time.strftime("%Y-%m-%d %H:%M"), "by": by,
            "how": how or f"kept by {by} as the right view", **({"mask_box": mask_box} if mask_box else {})}
    (REFS / f"{camera}.json").write_text(json.dumps(meta, indent=1) + "\n")
    _forget(camera)
    return meta


def compare(ref: np.ndarray, now: np.ndarray, ref_mask=None) -> dict:
    """How the view `now` sits against `ref`: matches, and the shift, turn and zoom of the best similarity."""
    import cv2
    if float(now.mean()) < DARK_BELOW:
        return {"state": "unknown", "why": f"too dark (mean brightness {now.mean():.0f})"}
    orb = cv2.ORB_create(2000)
    k1, d1 = orb.detectAndCompute(ref, ref_mask)
    k2, d2 = orb.detectAndCompute(now, None)
    if d1 is None or len(k1) < MIN_REF_FEATURES:
        return {"state": "unknown", "why": f"the reference has too little in it ({0 if d1 is None else len(k1)} features)"}
    if d2 is None or len(k2) < 10:
        return {"state": "changed", "why": "the picture now has almost nothing in it (covered, or facing a blank surface)",
                "inliers": 0}
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d1, d2)
    if len(matches) < MIN_INLIERS:
        return {"state": "changed", "why": f"{len(matches)} features in common with the reference", "inliers": len(matches)}
    p1 = np.float32([k1[m.queryIdx].pt for m in matches])
    p2 = np.float32([k2[m.trainIdx].pt for m in matches])
    A, inliers = cv2.estimateAffinePartial2D(p1, p2, ransacReprojThreshold=3.0, maxIters=4000)
    n = int(inliers.sum()) if inliers is not None else 0
    if A is None or n < MIN_INLIERS:
        return {"state": "changed", "why": f"only {n} features agree with the reference view", "inliers": n}
    keep_ = inliers.ravel().astype(bool)
    shift = float(np.median(np.linalg.norm(p2[keep_] - p1[keep_], axis=1)))
    turn = float(np.degrees(np.arctan2(A[1, 0], A[0, 0])))
    zoom = float(np.hypot(A[0, 0], A[1, 0]))
    moved = shift > SHIFT_PX or abs(turn) > TURN_DEG or abs(zoom - 1) > ZOOM
    return {"state": "moved" if moved else "same", "inliers": n, "shift_px": round(shift, 1),
            "turn_deg": round(turn, 2), "zoom": round(zoom, 3)}


def _load_status() -> dict:
    try:
        return json.loads(STATUS.read_text())
    except (OSError, ValueError):
        return {}


def _forget(camera: str) -> None:
    status = _load_status()
    if camera in status:
        status.pop(camera)
        STATUS.write_text(json.dumps(status, indent=1) + "\n")


def check(camera: str, previous: dict | None = None) -> dict:
    """One check, with what the earlier checks said: `reported` is true once two in a row disagree with the view."""
    previous = previous or {}
    now = current(camera)
    if now is None:
        return {"state": "unknown", "why": "no recent picture", "reported": False}
    ref = reference(camera)
    if ref is None:                                     # nothing to compare with yet: this is the view from now on
        keep(camera, "hub/camview.py", how="the first view seen (nobody said it is the right one)", image=now)
        return {"state": "same", "why": "first view kept as the reference", "reported": False}
    image, meta = ref
    out = compare(image, now, meta.get("mask"))
    out["reference"] = meta.get("how") or ""
    out["reference_kept"] = meta.get("kept")
    stamp = time.time()
    if out["state"] in ("moved", "changed"):
        first = previous.get("off_since_s") if previous.get("state") in ("moved", "changed") else None
        out["off_since_s"] = first or stamp
        out["reported"] = bool(first) and stamp - first >= MIN_GAP_S
        out["off_since"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(out["off_since_s"]))
    else:
        out["reported"] = False
    out["checked_s"] = round(stamp)
    return out


def calibrated_after_move(camera: str, previous: dict | None) -> dict | None:
    """The camera's accepted calibration, when it was approved after the camera was first seen moved and after the
    kept view: it was calibrated where it now stands, so its present view is the right one. The calibration's own
    pictures are archived after a few days (calibrate._reference skips such records), so on firstbench, 2026-12-15,
    front and side stayed "moved" for days against views kept on 12-02 although both had been calibrated again in
    their new places (12-10, 12-13). A camera that moved after its calibration, or whose calibration was withdrawn,
    is not this: it stays listed."""
    path = ROOT / "site" / "registry" / "calibration" / f"{camera}.json"
    off = (previous or {}).get("off_since_s")
    if not off or not path.is_file():
        return None
    try:
        rec = json.loads(path.read_text())
    except ValueError:
        return None
    approved = float(rec.get("approved_s") or 0)
    kept = REFS / f"{camera}.jpg"
    if rec.get("accepted") is not True or rec.get("withdrawn_s") or approved <= off \
            or (kept.is_file() and kept.stat().st_mtime >= approved):
        return None
    return {"approved": rec.get("approved"), "approved_by": rec.get("approved_by"), "approved_s": approved}


def check_all(cameras: list[str] | None = None) -> dict:
    """Every camera with a recent picture; the result is kept in state/camview/status.json."""
    if cameras is None:
        from hub import registry
        cameras = [c["name"] for c in registry.DEVICES["cameras"].values()]
    status = _load_status()
    from hub import registry
    wrist = {c.get("name"): c.get("wrist_of") for c in registry.devices().get("cameras", {}).values()
             if c.get("wrist_of")}
    for camera in cameras:
        if camera in wrist:                             # its view changes whenever the arm moves (2026-12-07)
            status[camera] = {"state": "on a wrist", "why": f"on {wrist[camera]}'s wrist: it moves with the arm",
                              "reported": False}
            continue
        try:
            calibrated = calibrated_after_move(camera, status.get(camera))
            if calibrated:
                off = status[camera].get("off_since") or "?"
                keep(camera, "auto-check", how=f"calibrated in this place {calibrated['approved']} (by "
                     f"{calibrated['approved_by']}) after it was seen moved {off}; the calibration is accepted")
                status.pop(camera, None)
            status[camera] = check(camera, status.get(camera))
        except Exception as exc:                        # noqa: BLE001 - one camera never stops the others
            status[camera] = {"state": "unknown", "why": f"{type(exc).__name__}: {exc}"[:160], "reported": False}
    REFS.mkdir(parents=True, exist_ok=True)
    tmp = STATUS.with_suffix(".tmp")
    tmp.write_text(json.dumps(status, indent=1) + "\n")
    tmp.replace(STATUS)
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd")
    k = sub.add_parser("keep", help="make a camera's present view its reference")
    k.add_argument("camera")
    k.add_argument("--by", required=True, help="who says this view is right")
    args = parser.parse_args()
    if args.cmd == "keep":
        print(json.dumps(keep(args.camera, args.by), indent=1))
        return 0
    for camera, result in check_all().items():
        print(f"{camera:11} {result['state']:8} {json.dumps({k: v for k, v in result.items() if k not in ('state', 'checked_s', 'off_since_s')})[:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
