"""Calibrate cameras against an arm with nobody marking anything: the closed gripper, pointing straight down.

    python3 hub/calibrate_tip.py --arm arm4 --cameras side front            # record, find, fit, check; print
    python3 hub/calibrate_tip.py --arm arm4 --cameras side --by labowner      # ... and record it in that person's name
    python3 hub/calibrate_tip.py --run state/calibration_runs/<run> --cameras side [--roi u0,v0,u1,v1]   # fit again

The arm closes its gripper, points it straight down and visits a grid of positions over the table. Pointing down,
the end of the closed fingers is the lowest thing the arm has in every camera's picture, and the arm is the only
thing that moves between the pictures - so the end is found by itself (what is darker than the brightest value
each pixel takes over the run is the arm; the lowest point of it is the fingers' end). Where that end is in the
arm's frame is plain kinematics: the flange plus TIP_M along the tool axis. The camera's pose is then fitted to
those pairs: reprojection, the measured depth as a loose prior, and the table level against the arm's vertical.

Why this and not hub/calibrate.py's marked run: that one needs a person or an agent to mark a spot on the gripper
in sixteen pictures per camera. On firstbench, 2026-12-02, three agents marking in parallel ran out of quota and the
fourth found five usable poses; this method gave 1.2-2.0 mm on side, front, head and phone5 in one unattended run
per arm, and every result passed the table-level check that the records it replaced had failed.

What can go wrong, and what was done about it (all seen that night):
  * another dark thing moves (arm3's own shoulder in the side camera) -> `roi` restricts where to look;
  * the arm covers one corner of a camera's picture only (front) -> `prior`, a rough transform that says where to
    look, and fit_two_arms, which uses two arms' ends through the arms' measured relation;
  * the depth at the fingers' very end is the wall behind -> depth is read 12 px up, inside the fingers;
  * a small cluster of points has more than one basin -> several starts, the lowest cost wins.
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
from hub import calibrate, vision  # noqa: E402

TIP_M = 0.1358                    # flange -> end of the closed fingers along the tool axis (stock and 2026 grippers alike:
#                                   arm3 and arm4 touching the same table agreed to 1 mm, 2026-12-02)
JAW_M = 0.121                     # flange -> the middle of the finger pads
ACCEPT_RMS_M = 0.004              # this method's own bar: every firstbench camera came in at or under 2 mm
MIN_POSES = 8
RESIDUAL_PX = 5.0
DEFAULT_GRID = {"forward": (0.20, 0.26, 0.32), "left": (-0.08, 0.0, 0.08), "height": (0.11, 0.05)}
ROTATE = {90: "ROTATE_90_CLOCKWISE", 180: "ROTATE_180", 270: "ROTATE_90_COUNTERCLOCKWISE"}


# ---- the arm's own table coordinates --------------------------------------------------------------------------
class TableFrame:
    """(forward, left, height) in metres from the arm's base axis: forward is where the arm faces at joint 1 = 0.
    The hub's robot frame is tilted 45 degrees (calibrate.arm_vertical), so targets are built here."""

    def __init__(self, arm, table_up_m: float | None = None):
        self.up = np.asarray(calibrate.arm_vertical(arm), float)
        self.down = -self.up
        home = np.array(arm.profile["home_q_rad"], float)
        pts = []
        for j1 in np.radians([-80, -40, 0, 40, 80]):          # the flange circles the base axis as joint 1 turns
            q = home.copy()
            q[0] = j1
            pts.append(np.asarray(arm.fk(q), float)[:3])
        pts = np.array(pts)
        mean = pts.mean(0)
        _, _, vt = np.linalg.svd(pts - mean)
        xy = np.c_[(pts - mean) @ vt[0], (pts - mean) @ vt[1]]
        sol = np.linalg.lstsq(np.c_[2 * xy, np.ones(len(xy))], (xy ** 2).sum(1), rcond=None)[0]
        centre = mean + sol[0] * vt[0] + sol[1] * vt[1]
        forward = pts[2] - centre
        forward -= (forward @ self.up) * self.up
        self.forward = forward / np.linalg.norm(forward)
        self.left = np.cross(self.up, self.forward)
        if table_up_m is None:
            table_up_m = float((arm.profile.get("frame") or {}).get("table_up_m", 0.3895))   # firstbench's tables, fingertips touching
        self.origin = centre - (centre @ self.up) * self.up + table_up_m * self.up

    def robot(self, forward: float, left: float, height: float) -> np.ndarray:
        return self.origin + forward * self.forward + left * self.left + height * self.up

    def table(self, point) -> np.ndarray:
        d = np.asarray(point, float) - self.origin
        return np.array([d @ self.forward, d @ self.left, d @ self.up])


def tool_axis(arm, q=None) -> np.ndarray:
    """Which way the tool points (flange to fingertips), in the robot frame."""
    from scipy.spatial.transform import Rotation
    from hub import clearance
    pose = arm._fk_pose(np.asarray(arm.q() if q is None else q, float))
    r6 = np.asarray(pose.rotation().as_matrix()) @ Rotation.from_euler("xyz", clearance.SITE_IN_LINK6).as_matrix().T
    return r6[:, 2]


# ---- recording ------------------------------------------------------------------------------------------------
def _settled(cameras: list[str]) -> dict:
    """One frame per camera, taken once its picture has stopped changing (a stream can run seconds behind)."""
    from PIL import Image

    def small(camera):
        frame = vision.snapshot(camera)
        return frame, np.asarray(Image.fromarray(frame.rgb).convert("L").resize((180, 240)), np.float32)
    time.sleep(1.0)
    out = {}
    for camera in cameras:
        previous = small(camera)[1]
        for _ in range(10):
            time.sleep(0.45)
            frame, now = small(camera)
            if float((np.abs(now - previous) > 25).mean()) < 0.002:
                break
            previous = now
        out[camera] = frame
    return out


def record(arm_name: str, cameras: list[str], grid: dict | None = None, keep_out: list | None = None) -> Path:
    """Move the arm through the grid, closed and pointing down; save <camera>_NN.jpg/.npz and run.json.

    A grid point the arm cannot reach pointing straight down is skipped, and so is one inside a keep-out:
    (forward, left, radius, height) in the table frame - things standing there up to that height (a rack, a
    tube) that nobody could clear (2026-12-07, night). The arm ends folded at zero and the lease is given
    back, whatever happens."""
    from PIL import Image
    from hub.motion import Arm
    grid = {**DEFAULT_GRID, **(grid or {})}
    token, ours = calibrate._take_arm(arm_name, "calibration recording (closed gripper pointing straight down on a grid)", 2400)
    arm = Arm(arm_name, token=token)
    run_dir = calibrate.RUNS / (time.strftime("%Y%m%d-%H%M%S") + f"-{arm_name}-down")
    run_dir.mkdir(parents=True)
    frame = TableFrame(arm)
    poses = []
    try:
        arm.grip(0.0, settle_s=0.8)
        arm.move_joints_to(np.array(arm.profile["home_q_rad"], float), duration_s=7.0)
        points = [(f, l, h) for h in sorted(grid["height"], reverse=True) for f in grid["forward"] for l in grid["left"]]
        for f0, l0, radius, top in keep_out or []:
            kept = [(f, l, h) for f, l, h in points if not (np.hypot(f - f0, l - l0) < radius and h < top + 0.03)]
            for gone in sorted(set(points) - set(kept)):
                print(json.dumps({"skipped": list(gone), "keep_out": [f0, l0, radius, top]}), flush=True)
            points = kept
        for f, l, h in points:                                   # the high layer first
            target = frame.robot(f, l, h) - JAW_M * frame.down
            stage = arm.plan_path([target], tool_axes=[frame.down])["stages"][0]
            if stage["axis_error_deg"] > 1.5 or not stage["valid"]:
                print(json.dumps({"skipped": [f, l, h], "axis_error_deg": round(stage["axis_error_deg"], 1)}), flush=True)
                continue
            arm.move_to(target, tool_axis=frame.down)
            k, q, flange, axis = len(poses), arm.q(), np.asarray(arm.ee(), float), tool_axis(arm)
            for camera, shot in _settled(cameras).items():
                Image.fromarray(shot.rgb).save(run_dir / f"{camera}_{k:02d}.jpg", quality=92)
                np.savez_compressed(run_dir / f"{camera}_{k:02d}.npz", depth=shot.depth, robot=flange, axis=axis, q=q,
                                    intr=np.asarray([shot.fx, shot.fy, shot.cx, shot.cy, shot.scale_x, shot.scale_y,
                                                     shot.unix_s]))
            poses.append({"index": k, "q_rad": q.round(5).tolist(), "flange_m": flange.round(5).tolist(),
                          "tool_axis": axis.round(5).tolist(), "jaw_table_m": [f, l, h]})
            print(json.dumps({"pose": k, "jaw_table_m": [f, l, h]}), flush=True)
        (run_dir / "run.json").write_text(json.dumps(
            {"arm": arm_name, "cameras": cameras, "created": time.strftime("%Y-%m-%d %H:%M"), "poses": poses,
             "marked_spot": "closed jaw tip, tool straight down", "tip_m": TIP_M}, indent=1))
    finally:
        try:
            arm.move_joints_to(np.array(arm.profile["home_q_rad"], float), duration_s=7.0)
            arm.to_zero(duration_s=6.0)
        finally:
            calibrate._give_back(arm_name, token, ours)
    return run_dir


# ---- finding the fingers' end -----------------------------------------------------------------------------------
def _display_rotation(camera: str) -> int:
    try:
        return int(json.loads((ROOT / "state" / "frames" / f"{camera}.json").read_text()).get("display_rotated_cw_deg") or 0)
    except (OSError, ValueError):
        return 0


def _tips(run_dir: Path, camera: str, poses: list[int], tip_m: float) -> dict:
    out = {}
    for k in poses:
        d = np.load(run_dir / f"{camera}_{k:02d}.npz")
        out[k] = d["robot"].astype(float) + tip_m * d["axis"].astype(float)
    return out


def find_tips(run_dir: Path, camera: str, roi: tuple | None = None, prior=None, threshold: float = 45.0,
              opening_px: int = 7, window_px: int = 45, tip_m: float = TIP_M, rotation: int | None = None) -> dict:
    """The end of the closed fingers in each picture of a straight-down run, in sensor pixels.

    roi (u0, v0, u1, v1, sensor pixels) restricts where to look; prior (a rough T_robot_camera) says where the end
    should be and the search is made within window_px of it. Every mark is checked against one pinhole camera
    with this camera's own intrinsics (PnP by RANSAC); marks more than RESIDUAL_PX from it are looked for again
    near where that camera says, then dropped. Writes marks.json, depth_at.json and sheet_<camera>.jpg."""
    import cv2
    run_dir = Path(run_dir)
    poses = [p["index"] for p in json.loads((run_dir / "run.json").read_text())["poses"]]
    rot = _display_rotation(camera) if rotation is None else rotation
    colour = {k: cv2.imread(str(run_dir / f"{camera}_{k:02d}.jpg")) for k in poses}
    poses = [k for k in poses if colour[k] is not None]

    def upright(image):
        return cv2.rotate(image, getattr(cv2, ROTATE[rot])) if rot in ROTATE else image
    gray = {k: cv2.GaussianBlur(cv2.cvtColor(upright(colour[k]), cv2.COLOR_BGR2GRAY), (3, 3), 0).astype(np.float32)
            for k in poses}
    background = np.max(np.stack(list(gray.values())), axis=0)
    hd, wd = background.shape
    hs, ws = colour[poses[0]].shape[:2]

    def to_sensor(xd, yd):
        return {0: (xd, yd), 90: (yd, hs - 1 - xd), 270: (ws - 1 - yd, xd), 180: (ws - 1 - xd, hs - 1 - yd)}[rot]

    def to_display(u, v):
        return {0: (u, v), 90: (hs - 1 - v, u), 270: (v, ws - 1 - u), 180: (ws - 1 - u, hs - 1 - v)}[rot]
    box = None
    if roi:
        a, b = to_display(roi[0], roi[1]), to_display(roi[2], roi[3])
        box = (int(min(a[0], b[0])), int(min(a[1], b[1])), int(max(a[0], b[0])), int(max(a[1], b[1])))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (opening_px, opening_px))
    tips = _tips(run_dir, camera, poses, tip_m)
    intr = np.load(run_dir / f"{camera}_{poses[0]:02d}.npz")["intr"]
    K = np.array([[intr[0], 0, intr[2]], [0, intr[1], intr[3]], [0, 0, 1.0]])
    T_cr = None if prior is None else np.linalg.inv(np.asarray(prior, float))

    def lowest(mask, x0, y0, x1, y1, least, near_px=25):
        """The bottom edge's middle of what is in the window, as (x, y) in the upright picture."""
        if x1 <= x0 or y1 <= y0:
            return None
        ys, xs = np.nonzero(mask[y0:y1, x0:x1])
        if len(ys) < least:
            return None
        low = ys.max()
        x_low = float(np.median(xs[ys >= low - 1]))
        sel = (ys >= low - 3) & (np.abs(xs - x_low) < near_px)
        return x0 + float(xs[sel].mean()), y0 + float(low)

    marks, masks, why = {}, {}, {}
    for k in poses:
        mask = ((background - gray[k]) > threshold).astype(np.uint8)
        if box:
            kept = np.zeros_like(mask)
            kept[box[1]:box[3], box[0]:box[2]] = mask[box[1]:box[3], box[0]:box[2]]
            mask = kept
        mask = masks[k] = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)      # the opening drops the thin cable
        if T_cr is not None:
            pc = T_cr[:3, :3] @ tips[k] + T_cr[:3, 3]
            xd, yd = to_display(K[0, 0] * pc[0] / pc[2] + K[0, 2], K[1, 1] * pc[1] / pc[2] + K[1, 2])
            found = lowest(mask, int(max(0, xd - window_px)), int(max(0, yd - window_px)),
                           int(min(wd, xd + window_px + 1)), int(min(hd, yd + window_px + 1)), 15)
        else:
            n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
            found = None
            if n >= 2:
                piece = (labels == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
                found = lowest(piece, 0, 0, wd, hd, 1)
        if found is None:
            why[k] = "nothing dark against a lighter background there"
            continue
        marks[k] = list(to_sensor(*found))

    def pnp(idx, guess=None):
        obj = np.array([tips[i] for i in idx], np.float64)
        img = np.array([marks[i] for i in idx], np.float64)
        if guess is None:
            ok, rv, tv, inl = cv2.solvePnPRansac(obj, img, K, None, iterationsCount=3000, reprojectionError=4.0,
                                                 flags=cv2.SOLVEPNP_EPNP)
            return (rv, tv, [idx[int(j)] for j in inl.ravel()]) if ok and inl is not None else (None, None, [])
        ok, rv, tv = cv2.solvePnP(obj, img, K, None, guess[0].copy(), guess[1].copy(), True, cv2.SOLVEPNP_ITERATIVE)
        return rv, tv, idx

    def projected(model, k):
        return cv2.projectPoints(np.array([tips[k]], np.float64), model[0], model[1], K, None)[0].ravel()

    def residual(model, k):
        return float(np.hypot(*(projected(model, k) - marks[k])))
    rv, tv, idx = pnp(list(marks)) if len(marks) >= 6 else (None, None, [])
    model = (rv, tv) if rv is not None else None
    for _ in range(3):
        if model is None or len(idx) < 6:
            break
        for k in poses:                                   # look again, near where that one camera says the end is
            if k in idx:
                continue
            xd, yd = to_display(*projected(model, k))
            found = lowest(masks[k], int(max(0, xd - 16)), int(max(0, yd - 30)), int(min(wd, xd + 17)),
                           int(min(hd, yd + 31)), 12, near_px=10 ** 6)
            if found is None:
                marks.pop(k, None)
                why[k] = "the end is not against a lighter background here"
                continue
            marks[k] = list(to_sensor(*found))
        idx = [i for i in marks if residual(model, i) < RESIDUAL_PX]
        if len(idx) >= 6:
            rv, tv, _ = pnp(idx, model)
            model = (rv, tv)
    idx = sorted(i for i in marks if model is not None and residual(model, i) < RESIDUAL_PX)
    res = {i: round(residual(model, i), 1) for i in marks} if model is not None else {}
    out_marks = {str(k): [round(float(x), 1) for x in marks[k]] for k in idx}
    # depth is read inside the fingers, a little above their end: the end itself is an edge, and the depth there
    # is the wall behind
    depth_at = {}
    for k in idx:
        xd, yd = to_display(*marks[k])
        depth_at[str(k)] = [round(float(x), 1) for x in to_sensor(xd, yd - 12)]
    for name, mine in (("marks.json", out_marks), ("depth_at.json", depth_at)):
        path = run_dir / name
        everything = json.loads(path.read_text()) if path.is_file() else {}
        everything[camera] = mine
        path.write_text(json.dumps(everything))
    half, zoom, tiles = 55, 3, []
    for k in poses:                                       # a sheet for the eye: every mark, kept or dropped
        if k not in marks:
            continue
        xd, yd = (int(round(v)) for v in to_display(*marks[k]))
        padded = cv2.copyMakeBorder(upright(colour[k]), half, half, half, half, cv2.BORDER_CONSTANT)
        tile = cv2.resize(padded[yd:yd + 2 * half, xd:xd + 2 * half], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_LANCZOS4)
        cv2.drawMarker(tile, (half * zoom, half * zoom), (0, 255, 255) if k in idx else (0, 0, 255), cv2.MARKER_CROSS, 30, 1)
        label = f"{k}: {res.get(k, 0):.1f} px" + ("" if k in idx else " DROPPED")
        cv2.putText(tile, label, (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3)
        cv2.putText(tile, label, (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
        tiles.append(tile)
    sheet = None
    if tiles:
        rows = [np.hstack(tiles[i:i + 6] + [np.zeros_like(tiles[0])] * (6 - len(tiles[i:i + 6]))) for i in range(0, len(tiles), 6)]
        sheet = run_dir / f"sheet_{camera}.jpg"
        cv2.imwrite(str(sheet), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
    return {"camera": camera, "marks": out_marks, "depth_at": depth_at, "kept": len(idx), "poses": len(poses),
            "residual_px": res, "dropped": sorted(set(marks) - set(idx)), "not_found": {k: v for k, v in why.items() if k not in marks},
            "sheet": str(sheet) if sheet else None}


# ---- fitting the camera's pose ----------------------------------------------------------------------------------
def _fit_points(points, pixels, K, up, normal, depth=None, starts=()) -> dict | None:
    """T_robot_camera from robot points and their pixels: reprojection, loose depth, the table level. Several
    starts; the lowest cost wins. None when nothing converged with every point in front of the camera."""
    import cv2
    from scipy.optimize import least_squares
    from scipy.spatial.transform import Rotation
    points, pixels = np.asarray(points, float), np.asarray(pixels, float)
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    z = np.full(len(points), np.nan) if depth is None else np.asarray(depth, float)
    starts = list(starts)
    for flag in (cv2.SOLVEPNP_EPNP, cv2.SOLVEPNP_SQPNP, cv2.SOLVEPNP_ITERATIVE):
        try:
            ok, rvec, tvec = cv2.solvePnP(points, pixels, K, None, flags=flag)
            if ok:
                starts.append(np.r_[rvec.ravel(), tvec.ravel()])
        except cv2.error:
            pass
    try:
        ok, rvec, tvec, _ = cv2.solvePnPRansac(points, pixels, K, None, iterationsCount=5000, reprojectionError=6.0,
                                               flags=cv2.SOLVEPNP_EPNP)
        if ok:
            starts.append(np.r_[rvec.ravel(), tvec.ravel()])
    except cv2.error:
        pass
    seen = np.isfinite(z)
    if seen.sum() >= 4:                                    # the depth picture's own rigid fit
        cam = np.c_[(pixels[:, 0] - cx) * z / fx, (pixels[:, 1] - cy) * z / fy, z]
        T0 = np.linalg.inv(calibrate.fit(cam[seen], points[seen])[0])
        starts.append(np.r_[Rotation.from_matrix(T0[:3, :3]).as_rotvec(), T0[:3, 3]])

    def project(x):
        pc = points @ Rotation.from_rotvec(x[:3]).as_matrix().T + x[3:6]
        return pc, np.c_[fx * pc[:, 0] / pc[:, 2] + cx, fy * pc[:, 1] / pc[:, 2] + cy]
    best = None
    for x0 in starts:
        # depth counts only where it agrees with this start to 12 cm: at a picture's edge it is the background
        use_z = seen & (np.abs(z - project(x0)[0][:, 2]) < 0.12)

        def residuals(x, keep, use_z=use_z):
            pc, uv = project(x)
            r = [((uv[keep] - pixels[keep]) / calibrate.RGB_SIGMA_PX).ravel()]
            zz = use_z & keep
            if zz.any():
                r.append((pc[zz, 2] - z[zz]) / calibrate.DEPTH_SIGMA_M)
            if normal is not None:
                c = abs(float(np.clip((Rotation.from_rotvec(x[:3]).as_matrix() @ up) @ normal, -1, 1)))
                r.append(np.array([np.degrees(np.arccos(c)) / calibrate.TABLE_SIGMA_DEG]))
            return np.concatenate(r)
        keep, x = np.ones(len(points), bool), np.asarray(x0, float)
        try:
            for _ in range(3):
                sol = least_squares(residuals, x, args=(keep,), loss="soft_l1")
                x = sol.x
                pc, uv = project(x)
                err = np.linalg.norm(uv - pixels, axis=1)
                again = err < max(3 * np.median(err), 8.0)
                if again.sum() < 6 or (again == keep).all():
                    break
                keep = again
        except Exception:                                  # noqa: BLE001 - a start that diverges is just not the answer
            continue
        if (pc[:, 2] <= 0.05).any():
            continue
        if best is None or sol.cost < best["cost"]:
            best = {"cost": float(sol.cost), "x": x, "keep": keep, "err_px": err, "pc": pc, "use_z": use_z}
    if best is None:
        return None
    R = Rotation.from_rotvec(best["x"][:3]).as_matrix()
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = R.T, -R.T @ best["x"][3:6]
    lateral = best["err_px"] * best["pc"][:, 2] / fx
    tilt = None if normal is None else float(np.degrees(np.arccos(np.clip(abs((T[:3, :3] @ normal) @ up), 0, 1))))
    return {"T_robot_camera": T, "keep": best["keep"], "err_px": best["err_px"], "lateral_m": lateral,
            "depth_m": np.abs(best["pc"][:, 2] - z), "tilt_deg": tilt, "distance_m": float(np.median(best["pc"][:, 2]))}


def _load(run_dir: Path, camera: str, marks: dict | None, tip_m: float):
    """(pose indices, robot points, pixels, depths, K, first frame's intrinsics) of a run's marks."""
    from PIL import Image
    marks = marks if marks is not None else json.loads((run_dir / "marks.json").read_text())[camera]
    try:
        depth_at = json.loads((run_dir / "depth_at.json").read_text()).get(camera, {})
    except (OSError, ValueError):
        depth_at = {}
    idx, points, pixels, depths, K = [], [], [], [], None
    for k, (u, v) in sorted((int(k), uv) for k, uv in marks.items()):
        d = np.load(run_dir / f"{camera}_{k:02d}.npz")
        fx, fy, cx, cy, sx, sy, t = d["intr"].tolist()
        rgb = np.asarray(Image.open(run_dir / f"{camera}_{k:02d}.jpg").convert("RGB"))
        frame = vision.Frame(camera, rgb, d["depth"], fx, fy, cx, cy, sx, sy, t)
        du, dv = depth_at.get(str(k), [u, v])
        seen = calibrate._marked_point(frame, float(du), float(dv))
        idx.append(k)
        points.append(d["robot"].astype(float) + tip_m * d["axis"].astype(float))
        pixels.append([u, v])
        depths.append(seen["centroid_m"][2] if seen else np.nan)
        K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1.0]])
    return idx, np.array(points), np.array(pixels, float), np.array(depths), K


def run_table_normal(run_dir: Path, camera: str, most: int = 9) -> np.ndarray | None:
    """The table's normal in the camera's frame from the run's own pictures (their depth is saved with them), not
    from a picture taken later: by then the arms may stand somewhere else, over the very spot the plane is read at.
    The median of the poses that gave a plane; None with fewer than three (a camera without depth)."""
    from PIL import Image
    run_dir = Path(run_dir)
    poses = [p["index"] for p in json.loads((run_dir / "run.json").read_text())["poses"]]
    normals = []
    for k in poses[::max(1, len(poses) // most)]:
        try:
            d = np.load(run_dir / f"{camera}_{k:02d}.npz")
            fx, fy, cx, cy, sx, sy, t = d["intr"].tolist()
            rgb = np.asarray(Image.open(run_dir / f"{camera}_{k:02d}.jpg").convert("RGB"))
            normals.append(np.asarray(vision.table_plane(vision.Frame(camera, rgb, d["depth"], fx, fy, cx, cy, sx, sy, t))["normal"], float))
        except Exception:                                  # noqa: BLE001 - a pose in which the arm hides the table
            pass
    if len(normals) < 3:
        return None
    normals = np.array([n if n @ normals[0] > 0 else -n for n in normals])
    middle = np.median(normals, axis=0)
    near = normals[np.degrees(np.arccos(np.clip(normals @ (middle / np.linalg.norm(middle)), -1, 1))) < 3.0]
    mean = (near if len(near) >= 3 else normals).mean(0)
    return mean / np.linalg.norm(mean)


def _record(camera: str, arm_name: str, run_dir: Path, fitted: dict, idx: list, pixels, points, method: str, extra=None) -> dict:
    keep = fitted["keep"]
    transform = fitted["T_robot_camera"]
    record = {
        "camera": camera, "arm": arm_name, "created_s": time.time(), "created": time.strftime("%Y-%m-%d %H:%M"),
        "T_robot_camera": transform.round(6).tolist(), "pairs": len(idx), "inliers": int(keep.sum()),
        "method": method, "frame": "robot frame of hub.motion (the frame move_to and ee() use)",
        "valid_while": "this camera and the arm's base have not moved",
        "run_dir": str(run_dir), "rms_m": round(float(np.sqrt(np.mean(fitted["lateral_m"][keep] ** 2))), 4),
        "depth_rms_m": (round(float(np.sqrt(np.nanmean(fitted["depth_m"][keep] ** 2))), 4)
                        if np.isfinite(fitted["depth_m"][keep]).any() else None),
        "table_vs_vertical_deg_at_fit": None if fitted["tilt_deg"] is None else round(fitted["tilt_deg"], 2),
        "camera_distance_m": round(fitted["distance_m"], 3), "tip_m": TIP_M,
        "marked_spot": "the end of the closed fingers, tool straight down (flange + tip_m along the tool axis)",
        "per_pose_image_px": [round(float(e), 1) for e in fitted["err_px"]],
        "per_pose_residual_mm": [round(float(e) * 1000, 1) for e in fitted["lateral_m"]],
        "samples": [{"pose": int(k), "marked_px": [float(pixels[i][0]), float(pixels[i][1])],
                     "robot_m": np.round(points[i], 5).tolist(), "used": bool(keep[i])} for i, k in enumerate(idx)],
        **(extra or {})}
    return record


def fit(run_dir: Path, camera: str, marks: dict | None = None, tip_m: float = TIP_M, table: bool = True) -> dict:
    """A calibration record (not yet accepted) for `camera` from a run's marks."""
    from scipy.spatial.transform import Rotation
    from hub.motion import Arm
    run_dir = Path(run_dir)
    arm_name = json.loads((run_dir / "run.json").read_text())["arm"]
    idx, points, pixels, depths, K = _load(run_dir, camera, marks, tip_m)
    if len(idx) < 6:
        return {"camera": camera, "arm": arm_name, "fitted": False, "reason": f"only {len(idx)} poses with the fingers' end found"}
    starts = []
    for path in vision.calibrated_arms(camera).values():           # any earlier record of this camera is a start
        try:
            T = np.linalg.inv(np.asarray(json.loads(path.read_text())["T_robot_camera"], float))
            starts.append(np.r_[Rotation.from_matrix(T[:3, :3]).as_rotvec(), T[:3, 3]])
        except (OSError, ValueError, KeyError):
            pass
    up = calibrate.arm_vertical(Arm(arm_name))
    fitted = _fit_points(points, pixels, K, up, run_table_normal(run_dir, camera) if table else None, depths, starts)
    if fitted is None:
        return {"camera": camera, "arm": arm_name, "fitted": False, "reason": "no start converged"}
    return {"fitted": True, **_record(
        camera, arm_name, run_dir, fitted, idx, pixels, points,
        f"closed fingers pointing straight down, their end found in the images of {run_dir.name} by itself "
        f"(hub/calibrate_tip.py); camera pose by reprojection of that end (flange + {tip_m} m along the tool), depth "
        f"as a loose prior, table level")}


def arm_relation(camera: str, arm_a: str, arm_b: str) -> np.ndarray:
    """T_a_b (arm b's coordinates into arm a's frame) through a camera that has a record for both."""
    have = vision.calibrated_arms(camera)
    T_a, T_b = (np.asarray(json.loads(have[n].read_text())["T_robot_camera"], float) for n in (arm_a, arm_b))
    return T_a @ np.linalg.inv(T_b)


def fit_two_arms(camera: str, run_a: Path, run_b: Path, T_a_b, tip_m: float = TIP_M) -> dict:
    """One camera from the fingers' ends of two arms: arm b's are brought into arm a's frame through the arms'
    relation (arm_relation through a camera that sees both well), so the points span the picture and not one
    corner of it. No depth (at a picture's edge it is the background). Returns {arm: record} for both."""
    from hub.motion import Arm
    run_a, run_b, T_a_b = Path(run_a), Path(run_b), np.asarray(T_a_b, float)
    arm_a, arm_b = (json.loads((r / "run.json").read_text())["arm"] for r in (run_a, run_b))
    idx_a, pts_a, px_a, _, K = _load(run_a, camera, None, tip_m)
    idx_b, pts_b, px_b, _, _ = _load(run_b, camera, None, tip_m)
    points = np.vstack([pts_a, pts_b @ T_a_b[:3, :3].T + T_a_b[:3, 3]])
    pixels = np.vstack([px_a, px_b])
    normal = run_table_normal(run_a, camera)
    fitted = _fit_points(points, pixels, K, calibrate.arm_vertical(Arm(arm_a)), normal if normal is not None else run_table_normal(run_b, camera))
    if fitted is None:
        return {"fitted": False, "reason": "no start converged"}
    method = (f"closed fingers of {arm_a} ({run_a.name}) and {arm_b} ({run_b.name}) pointing straight down, their ends "
              f"found in the images by themselves (hub/calibrate_tip.py); {arm_b}'s brought into {arm_a}'s frame through "
              f"the arms' relation; reprojection + table level")
    n = len(idx_a)
    out = {}
    for name, run, sl, T in ((arm_a, run_a, slice(0, n), fitted["T_robot_camera"]),
                             (arm_b, run_b, slice(n, None), np.linalg.inv(T_a_b) @ fitted["T_robot_camera"])):
        part = {**fitted, "T_robot_camera": T, "keep": fitted["keep"][sl], "err_px": fitted["err_px"][sl],
                "lateral_m": fitted["lateral_m"][sl], "depth_m": fitted["depth_m"][sl]}
        idx, px = (idx_a, px_a) if name == arm_a else (idx_b, px_b)
        pts = pts_a if name == arm_a else pts_b
        out[name] = {"fitted": True, **_record(camera, name, run, part, idx, px, pts, method, {
            "joint_fit": {"arms": [arm_a, arm_b], "points": {arm_a: len(idx_a), arm_b: len(idx_b)},
                          "rms_m_all": round(float(np.sqrt(np.mean(fitted["lateral_m"][fitted["keep"]] ** 2))), 4),
                          "T_a_b": T_a_b.round(6).tolist()}})}
    return out


# ---- judging and recording --------------------------------------------------------------------------------------
def judge(record: dict) -> dict:
    """Does a fitted record pass? Its own residual and number of poses, then the physical check - the table's
    normal seen now against the arm's vertical - which owes nothing to the fit's own points."""
    if not record.get("fitted", True):
        return {"pass": False, "reason": record.get("reason")}
    problems = []
    if record["inliers"] < MIN_POSES:
        problems.append(f"{record['inliers']} poses used; {MIN_POSES} needed")
    if record["rms_m"] > ACCEPT_RMS_M:
        problems.append(f"rms {record['rms_m'] * 1000:.1f} mm; {ACCEPT_RMS_M * 1000:.0f} mm allowed")
    checks = calibrate.robust_checks(record["camera"], frames=5, transform=np.asarray(record["T_robot_camera"], float))
    if "reason" not in checks and not checks["pass"]:
        problems.append(f"physical check: table {checks.get('table_vs_vertical_deg')} deg from the arm's vertical")
    return {"pass": not problems, "reason": "; ".join(problems) or None, "independent_checks": checks}


def register(record: dict, by: str, note: str = "") -> dict:
    """Judge a fitted record and, if it passes, make it the camera's record for its arm in `by`'s name."""
    verdict = judge(record)
    if not verdict["pass"]:
        path = calibrate.write_candidate(record["camera"], {**record, "independent_checks": verdict.get("independent_checks")},
                                         f"did not pass: {verdict['reason']}", source=f"tip.{record.get('arm')}")
        return {"accepted": False, "camera": record["camera"], "arm": record.get("arm"), "reason": verdict["reason"],
                "candidate": str(path)}
    record = {k: v for k, v in record.items() if k != "fitted"}
    record["independent_checks"] = verdict["independent_checks"]
    return calibrate.register_for_arm(record["camera"], record["arm"], record, by, note,
                                      source=f"automatic fingers'-end run {Path(record['run_dir']).name} (hub/calibrate_tip.py)")


def run(arm_name: str, cameras: list[str], by: str | None = None, note: str = "", grid: dict | None = None,
        run_dir: Path | None = None, roi: dict | None = None, keep_out: list | None = None) -> dict:
    """Record (unless run_dir is given), find, fit and judge each camera; record the passing ones if `by` is given.
    A camera whose first search finds too few ends is searched again around where its earlier record puts them."""
    run_dir = Path(run_dir) if run_dir else record(arm_name, cameras, grid, keep_out)
    out = {"run_dir": str(run_dir), "arm": arm_name}
    for camera in cameras:
        found = find_tips(run_dir, camera, roi=(roi or {}).get(camera))
        if found["kept"] < MIN_POSES:
            have = vision.calibrated_arms(camera)
            if arm_name in have:
                prior = json.loads(have[arm_name].read_text())["T_robot_camera"]
                again = find_tips(run_dir, camera, roi=(roi or {}).get(camera), prior=prior)
                found = again if again["kept"] > found["kept"] else found
        fitted = fit(run_dir, camera) if found["kept"] >= 6 else {"camera": camera, "arm": arm_name, "fitted": False,
                                                                 "reason": f"the fingers' end was found in {found['kept']} of {found['poses']} pictures"}
        verdict = register(fitted, by, note) if by and fitted.get("fitted") else judge(fitted)
        out[camera] = {"found": found["kept"], "of": found["poses"], "sheet": found["sheet"], "fitted": fitted.get("fitted"),
                       "rms_m": fitted.get("rms_m"), "inliers": fitted.get("inliers"), **verdict}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arm")
    parser.add_argument("--cameras", nargs="+", required=True)
    parser.add_argument("--run", type=Path, help="fit an existing run again instead of recording")
    parser.add_argument("--by", help="the person who allowed this calibration: passing results are recorded in their name")
    parser.add_argument("--note", default="")
    parser.add_argument("--roi", action="append", default=[], metavar="CAMERA=u0,v0,u1,v1",
                        help="only look for the fingers' end inside this box of that camera's picture (sensor pixels)")
    for axis in ("forward", "left", "height"):
        parser.add_argument(f"--{axis}", help=f"comma-separated grid values in metres (default {DEFAULT_GRID[axis]})")
    parser.add_argument("--keep-out", action="append", default=[], metavar="F,L,RADIUS,HEIGHT",
                        help="skip grid points within RADIUS of (F, L) in the table frame lower than HEIGHT + 3 cm "
                             "(a thing standing there; metres)")
    args = parser.parse_args()
    arm_name = args.arm or json.loads((args.run / "run.json").read_text())["arm"]
    grid = {axis: tuple(float(x) for x in getattr(args, axis).split(",")) for axis in ("forward", "left", "height")
            if getattr(args, axis)}
    roi = {c: tuple(float(x) for x in box.split(",")) for c, box in (item.split("=", 1) for item in args.roi)}
    keep_out = [tuple(float(x) for x in item.split(",")) for item in args.keep_out]
    print(json.dumps(run(arm_name, args.cameras, by=args.by, note=args.note, grid=grid, run_dir=args.run, roi=roi,
                         keep_out=keep_out), indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
