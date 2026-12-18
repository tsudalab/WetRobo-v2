"""Where the jaws close, and whether a straight path keeps the gripper clear.

Two questions every reach must answer before it moves:

  grasp point   The point the jaws close on is not the arm's reference point (the
                wrist flange, "ee"). For the stock Piper gripper it lies on the tool
                axis 121 mm beyond the flange — the middle of the last 3 cm of the
                fingers, from the gripper's own meshes (hub/assets/piper_stock_gripper,
                piper_description). grasp_target(point) turns "close the jaws here"
                into the flange target that does it, at the current wrist orientation.

  collision     The gripper's real shape (flange, housing, both fingers) is swept
                along the path in 5 mm steps and kept `margin` away from everything
                the camera's depth sees in robot coordinates: walls, the table,
                objects. The arm's own links and the gripper are removed from the
                cloud first. One camera sees front surfaces only; what is hidden
                behind something is not in the cloud, so the margin is not optional.

Nothing here moves the arm. It needs an accepted camera calibration (vision.to_robot)
and refuses without one.
"""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "hub" / "assets" / "piper_stock_gripper"
JAW_POINT_LINK6 = np.array([0.0, 0.0, 0.121])     # middle of the finger pads
JAW_TIP_LINK6 = np.array([0.0, 0.0, 0.1358])      # finger ends
SITE_IN_LINK6 = (0.0, -1.57, 0.0)                 # MJCF: <site name="*_arm_ee" euler="0 -1.57 0">
CALIBRATION_DIR = ROOT / "site" / "registry" / "calibration"
FINGER_TRAVEL_M = 0.035                           # each stock finger, closed to fully open
DEFAULT_MARGIN_M = 0.02                           # side calibration ~12 mm + depth noise
STEP_M = 0.005
ARM_EXCLUDE_M = 0.06                              # cloud points this close to the arm's links are the arm


def _stl(path: Path) -> np.ndarray:
    data = path.read_bytes()
    count = struct.unpack("<I", data[80:84])[0]
    tri = np.frombuffer(data[84:84 + count * 50],
                        dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]))
    return tri["v"].reshape(-1, 3).astype(float)


def tool_parts(opening_ratio: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """Housing and measured-open fingers in link6; shared by checks and overlay."""
    from scipy.spatial.transform import Rotation
    ratio = float(opening_ratio)
    if not np.isfinite(ratio):
        raise ValueError('Measured gripper opening must be finite')
    ratio = min(1.0, max(0.0, ratio))
    housing = np.vstack([_stl(ASSETS / "link6.stl"), _stl(ASSETS / "gripper_base.stl")])
    fingers = []
    for name, rpy, sign in (("link7", (1.5708, 0, 0), -1),
                            ("link8", (1.5708, 0, -3.1416), 1)):
        fingers.append(Rotation.from_euler("xyz", rpy).apply(_stl(ASSETS / f"{name}.stl"))
                       + [0, sign * FINGER_TRAVEL_M * ratio, 0.1358])
    return housing, np.vstack(fingers)


def tool_model(opening_ratio: float = 0.0) -> np.ndarray:
    """Tool surface vertices at the supplied opening, in link6 (metres)."""
    return np.unique(np.vstack(tool_parts(opening_ratio)).round(3), axis=0)


def link6_pose(arm) -> tuple[np.ndarray, np.ndarray]:
    """Rotation and origin of the gripper's frame in the robot frame.

    link6 from the arm's reported pose, then turned about the tool axis by the
    measured mounting rotation (site/arms/<arm>.json tool.mount_rotation_deg): the real
    gripper does not sit at the URDF's angle. The jaw point is on the axis, so only
    the gripper's shape — what check_path sweeps — depends on it.
    """
    from scipy.spatial.transform import Rotation
    pose = getattr(arm.rpc, f"get_{arm.side}_ee_pose")()
    r_site = np.asarray(pose.rotation().as_matrix())
    r6 = r_site @ Rotation.from_euler("xyz", SITE_IN_LINK6).as_matrix().T
    mount = float((arm.profile.get("tool") or {}).get("mount_rotation_deg", 0.0))
    if mount:
        r6 = r6 @ Rotation.from_euler("z", mount, degrees=True).as_matrix()
    return r6, np.asarray(pose.translation(), float)


def jaw_point(arm) -> dict:
    r6, origin = link6_pose(arm)
    return {"jaw_point_m": (origin + r6 @ JAW_POINT_LINK6).round(4).tolist(),
            "jaw_tip_m": (origin + r6 @ JAW_TIP_LINK6).round(4).tolist(),
            "tool_axis": r6[:, 2].round(3).tolist(), "ee_m": origin.round(4).tolist()}


def grasp_target(arm, point_robot) -> dict:
    """The flange target that puts the middle of the finger pads on this point."""
    r6, _ = link6_pose(arm)
    target = np.asarray(point_robot, float) - r6 @ JAW_POINT_LINK6
    return {"ee_target_m": target.round(4).tolist(), "jaw_point_m": list(point_robot),
            "tool_axis": r6[:, 2].round(3).tolist(),
            "note": "valid for the current wrist orientation; move_to keeps it"}


def _arm_segments(arm) -> list[tuple[np.ndarray, np.ndarray]]:
    prefix = f"{'left' if 'left_arm_ee' in str(getattr(arm.ik, 'ee_frame', 'left_arm_ee')) else arm.side}_arm"
    arm.ik.update_configuration(arm.q())
    points = []
    for i in range(1, 7):
        try:
            points.append(np.asarray(arm.ik.configuration.get_transform_frame_to_world(
                f"{prefix}_link{i}", "body").translation()))
        except Exception:                               # noqa: BLE001
            pass
    return list(zip(points[:-1], points[1:]))


def _near_segments(points: np.ndarray, segments, radius: float) -> np.ndarray:
    near = np.zeros(len(points), bool)
    for a, b in segments:
        axis = b - a
        t = np.clip((points - a) @ axis / max(axis @ axis, 1e-9), 0, 1)
        near |= np.linalg.norm(points - (a + t[:, None] * axis), axis=1) < radius
    return near


def obstacles(arm, camera: str = "side", ignore: list[str] | None = None,
              *, frame=None, opening_ratio: float | None = None,
              allow_table_contact: bool = False, table_point: tuple[float, float] | None = None) -> dict:
    """Depth obstacles; optional table_point is fresh raw-image fractions [0,1]."""
    return _obstacles(arm, camera, ignore, frame=frame, opening_ratio=opening_ratio,
                      allow_table_contact=allow_table_contact, table_point=table_point)


def _obstacles(arm, camera: str = "side", ignore: list[str] | None = None,
              *, frame=None, opening_ratio: float | None = None,
              allow_table_contact: bool = False, table_point: tuple[float, float] | None = None, _frame_validated: bool = False) -> dict:
    """Depth obstacles minus the arm and explicitly permitted support contact.

    Optional table_point is a fresh, visible point on the support surface, as
    (u, v) fractions in [0,1] of the full unrotated raw analysis image. It selects
    the measured plane, not a remembered plane or an exclusion region. None
    retains automatic plane choice. Explicit points require a frame under 2 s.
    """
    import cv2
    from hub import objects, vision
    frame = vision.snapshot(camera) if frame is None else frame
    if frame.camera != camera:
        raise ValueError('Obstacle frame belongs to a different camera')
    table_pixel = None
    if table_point is not None:
        point = np.asarray(table_point, dtype=float)
        if point.shape != (2,) or not np.isfinite(point).all() or np.any(point < 0) or np.any(point > 1):
            raise ValueError('table_point must be two finite raw-analysis fractions in [0, 1]')
        if not allow_table_contact:
            raise ValueError('table_point requires explicit allow_table_contact=True')
        h, w = frame.rgb.shape[:2]
        table_pixel = tuple((point * [w - 1, h - 1]).tolist())
    valid = vision.valid_depth(frame.depth)
    support = None
    support_pixels = np.zeros_like(valid)
    if allow_table_contact:
        support = vision.table_plane(frame) if table_pixel is None else vision.table_plane(frame, table_pixel=table_pixel)
        rows, cols = np.nonzero(valid)
        distances = np.abs(vision.height_above(support, vision.backproject(frame, rows, cols)))
        # The table fitter already defines plane inliers with a 6 mm tolerance.
        # Only that measured surface is contact-permitted; walls and objects stay.
        support_pixels[rows, cols] = distances <= .006
    if support is not None and table_point is not None:
        support = {**support, 'selected_by_raw_table_point': point.tolist(),
                   'selected_table_pixel': list(table_pixel)}
    removed = np.zeros_like(valid)
    for label in ["gripper"] + list(ignore or []):
        try:
            found_all = objects.find(label, frame, None)["found"]
        except KeyError:
            continue
        # A label the caller names is meant: its best match goes, down to 0.7 (the
        # cap matched 0.82 against older examples on 2026-10-16 and every descent
        # was refused on the cap's own points). The gripper keeps the strict bar.
        floor = 0.85 if label == "gripper" else 0.7
        best = max(found_all, key=lambda f: f["match"], default=None)
        for found in found_all:
            if found["match"] >= 0.85 or (found is best and found["match"] >= floor):
                removed |= vision._mask_to_depth(frame, found["_mask"])
    # Depth at the mask's edge mixes object and background; grow the removal a little.
    removed = cv2.dilate(removed.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    rows, cols = np.nonzero(valid & ~removed & ~support_pixels)
    # Transform a coordinate basis in the same call, retaining the exact camera
    # transform used for this cloud without a later calibration-file reread.
    transformed = vision.to_robot(camera, np.vstack([vision.backproject(frame, rows, cols),
                                                    np.zeros((1, 3)), np.eye(3)]))
    cloud = transformed[:-4]
    camera_transform = np.eye(4)
    camera_transform[:3, 3] = transformed[-4]
    camera_transform[:3, :3] = (transformed[-3:] - transformed[-4]).T
    r6, origin = link6_pose(arm)
    ratio = arm.gripper() if opening_ratio is None else opening_ratio
    model = origin + tool_model(ratio) @ r6.T
    from scipy.spatial import cKDTree
    own = cKDTree(model).query(cloud)[0] < 0.015
    own |= _near_segments(cloud, _arm_segments(arm), ARM_EXCLUDE_M)
    return {"points": cloud[~own], "camera": camera, "frame_age_s": round(frame.age_s, 2),
            "table_contact": {'allowed': allow_table_contact, 'plane': support,
                              'excluded_depth_pixels': int(support_pixels.sum())},
            "evidence_frame": frame,
            "evidence_transform": camera_transform,
            "removed_as_arm": int(own.sum())}


def clearance_now(arm, camera: str = "side") -> dict:
    """How far the gripper is from the nearest thing the depth sees, and where that is."""
    from scipy.spatial import cKDTree
    ratio = arm.gripper()
    cloud = obstacles(arm, camera, opening_ratio=ratio)
    r6, origin = link6_pose(arm)
    model = origin + tool_model(ratio) @ r6.T
    d, idx = cKDTree(cloud["points"]).query(model)
    i = int(np.argmin(d))
    nearest = cloud["points"][idx[i]]
    return {"clearance_m": round(float(d[i]), 4), "nearest_obstacle_m": nearest.round(4).tolist(),
            "gripper_point_m": model[i].round(4).tolist(),
            "direction_to_obstacle": ((nearest - model[i]) / max(d[i], 1e-9)).round(3).tolist(),
            "camera": camera, "obstacle_points": len(cloud["points"])}


def path_check_enabled() -> bool:
    """Whether this site checks paths against the depth cloud before moving (site.json).

    Off at firstbench since 2026-10-23 (operator): nothing on the bench would be harmed
    by a touch, the arm's torque and tracking guards stop on contact, and the check
    refused ~500 moves in five days, many on the very object being handled. Turn it
    back on (path_check: true) when something fragile is on the bench.
    """
    import json
    try:
        return bool(json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("path_check", True))
    except (OSError, ValueError):
        return True


def skipped_check(camera: str | None = None, arm=None, targets=()) -> dict:
    """The verdict shape callers read, with no obstacles: nothing is checked."""
    segments = []
    for k, b in enumerate(targets or [None]):
        segments.append({"segment": k, "to_m": None if b is None else np.asarray(b, float).round(4).tolist(),
                         "min_clearance_m": None, "closest_obstacle_m": None, "ok": True})
    return {"ok": True, "skipped": "path_check is off for this site (site/registry/site.json)",
            "segments": segments, "camera": camera, "frame_unix_s": None,
            "note": "no collision check: the arm's torque and tracking guards still stop on contact"}


def check_path(arm, waypoints, margin_m: float = DEFAULT_MARGIN_M, camera: str = "side",
               ignore: list[str] | None = None, final_ignore: list[str] | None = None,
               *, allow_table_contact: bool = False, table_point: tuple[float, float] | None = None) -> dict:
    """Sweep the gripper along straight segments from where it is through `waypoints`.

    `ignore`: labelled objects left out of the cloud for the whole path. `final_ignore`:
    left out only for the last segment — the object being grasped, which the fingers
    must reach. Returns ok=False with the first segment that comes closer than margin.
    Optional table_point uses raw-analysis normalized fractions and selects the
    support plane for both clouds from this call's single captured frame.
    """
    if not path_check_enabled():
        return skipped_check(camera, arm, waypoints)
    from scipy.spatial import cKDTree
    from hub import vision
    from hub.tool_roll import _nearest_surface_pair
    r6, origin = link6_pose(arm)
    ratio = arm.gripper()
    model = tool_model(ratio) @ r6.T
    frame = vision.snapshot(camera)
    table_options = {} if table_point is None else {"table_point": table_point}
    obstacle_builder = obstacles
    if table_point is not None:
        from functools import partial
        obstacle_builder = partial(_obstacles, _frame_validated=True)
    base = obstacle_builder(arm, camera, ignore, frame=frame, opening_ratio=ratio,
                     allow_table_contact=allow_table_contact, **table_options)
    final = obstacle_builder(arm, camera, list(ignore or []) + list(final_ignore or []),
                      frame=frame, opening_ratio=ratio, allow_table_contact=allow_table_contact, **table_options) \
        if final_ignore else base
    points = [origin] + [np.asarray(w, float) for w in waypoints]
    report, ok = [], True
    samples = []
    for k, (a, b) in enumerate(zip(points[:-1], points[1:])):
        cloud = final["points"] if k == len(points) - 2 else base["points"]
        tree = cKDTree(cloud)
        steps = max(2, int(np.ceil(np.linalg.norm(b - a) / STEP_M)) + 1)
        worst, where = np.inf, None
        for s in np.linspace(0, 1, steps):
            here = a + s * (b - a)
            distance, j, obstacle = _nearest_surface_pair(here + model, cloud, tree)
            samples.append({"segment": k, "fraction": float(s), "origin_m": here.tolist(),
                            "clearance_m": distance, "tool_point_m": (here + model[j]).tolist(),
                            "obstacle_m": cloud[obstacle].tolist()})
            if distance < worst:
                worst, where = distance, cloud[obstacle]
        seg_ok = worst >= margin_m
        report.append({"segment": k, "to_m": b.round(4).tolist(), "min_clearance_m": round(worst, 4),
                       "closest_obstacle_m": where.round(4).tolist(), "ok": seg_ok})
        ok &= seg_ok
        if not seg_ok:
            break
    if not ok:
        from hub import identity, lessons
        bad = report[-1]
        lessons.record(identity.current_member(), "path refused",
                       f"segment {bad['segment']} came {bad['min_clearance_m'] * 1000:.0f} mm from "
                       f"an obstacle at {bad['closest_obstacle_m']} (margin {margin_m * 1000:.0f} mm)", arm=arm.name)
    result = {"ok": ok, "margin_m": margin_m, "camera": camera, "segments": report,
              "contact_policy": 'tabletop_load_guard_required' if allow_table_contact else 'no_support_contact',
              "table_contact": base.get('table_contact'),
              "gripper_opening_ratio": ratio, "frame_unix_s": frame.unix_s,
              "note": "front surfaces only: what is hidden behind objects is not checked"}
    if not ok:
        # Observability only: save the exact rejected cloud/model and never alter
        # the verdict if rendering fails. No robot command exists in the renderer.
        try:
            from hub import refusal_video, registry
            source = final if report[-1]['segment'] == len(points)-2 else base
            frame = source['evidence_frame']
            transform = source['evidence_transform']
            bundle = {'model': model, 'cloud': cloud, 'start': origin,
                      'waypoints': np.asarray(waypoints), 'rgb': frame.rgb,
                      'transform': transform, 'up': arm.profile['frame']['vertical_m'],
                      'intrinsics': [frame.fx, frame.fy, frame.cx, frame.cy],
                      'frame_unix_s': frame.unix_s, 'created_unix_s': __import__('time').time(),
                      'arm': arm.name, 'camera': camera, 'samples': samples,
                      'result': dict(result), 'ignore': ignore, 'final_ignore': final_ignore,
                      'model_note': 'Exact fixed-orientation geometry used by check_path; not a physics or joint-trajectory simulation.'}
            result['refusal_evidence'] = refusal_video.save(bundle, ROOT / 'state/analysis',
                                                           identity.current_member(), registry.MONITOR_URL)
        except Exception as exc:
            result['refusal_evidence_error'] = str(exc)
    return result


def overlay(arm, camera: str = "side", rotations_deg=(0,), crop_m: float = 0.17, record_path=None) -> "np.ndarray":
    """The collision model drawn on the camera's image, so a refusal can be checked by eye.

    Red: housing and flange; green: fingers at their measured opening. One tile per
    extra rotation about the tool axis, for judging the mounting angle; the recorded
    mount_rotation_deg is already applied to the first. Returns an RGB array; the MCP
    tool saves it to the member's analysis page.
    """
    import json
    from PIL import Image, ImageDraw
    from scipy.spatial.transform import Rotation
    from hub import vision
    record = json.loads(((record_path and Path(record_path)) or (CALIBRATION_DIR / f"{camera}.json")).read_text())
    transform = np.asarray(record["T_robot_camera"], float)
    r6, origin = link6_pose(arm)
    ratio = arm.gripper()
    housing, fingers = tool_parts(ratio)
    frame = vision.snapshot(camera)

    def project(points):
        cam = (points - transform[:3, 3]) @ transform[:3, :3]
        return np.c_[cam[:, 0] / cam[:, 2] * frame.fx + frame.cx,
                     cam[:, 1] / cam[:, 2] * frame.fy + frame.cy]

    jaw_uv = project((origin + r6 @ JAW_POINT_LINK6)[None])[0]
    depth = float(((origin + r6 @ JAW_POINT_LINK6) - transform[:3, 3]) @ transform[:3, 2])
    half = int(crop_m / depth * frame.fx)
    tiles = []
    for angle in rotations_deg:
        turn = Rotation.from_euler("z", angle, degrees=True).as_matrix()
        image = Image.fromarray(frame.rgb.copy())
        draw = ImageDraw.Draw(image)
        for points, colour in ((housing, (255, 40, 40)), (fingers, (40, 220, 40))):
            for u, v in project(origin + (points[::4] @ turn.T) @ r6.T):
                draw.point((u, v), fill=colour)
        tile = image.crop((int(jaw_uv[0] - half), int(jaw_uv[1] - half),
                           int(jaw_uv[0] + half), int(jaw_uv[1] + half)))
        from hub import registry
        rotate = next((int(c.get("rotate_cw_deg", 0)) for c in registry.DEVICES["cameras"].values()
                       if c["name"] == camera), 0)
        if rotate:
            tile = tile.rotate(-rotate, expand=True)
        ImageDraw.Draw(tile).text((8, 6), f"model +{angle} deg", fill=(255, 255, 0))
        tiles.append(np.asarray(tile))
    height = max(t.shape[0] for t in tiles)
    return np.concatenate([np.pad(t, ((0, height - t.shape[0]), (0, 8), (0, 0))) for t in tiles], axis=1)
