"""Where do the fixed cameras see the closed fingertips, and how far is that from where the arm says they are?

    before = scene(cameras)                 pictures of the place BEFORE the hand comes (the hand is elsewhere)
    before = background(scene_a, scene_b)   ... or of two such moments merged (the hand in two different places)
    ... the arm goes to its hover, fingers closed ...
    seen = tip_seen(arm, before)            the fingers' end found in each camera, triangulated in the arm's frame
    seen["off_m"]                           seen minus kinematics: what the cameras' numbers are off by, HERE
    step = toward(arm, before, point_m)     how to move so that the cameras see the fingers' end over point_m

Why: a point taken from the cameras (a cap's centre from two views) and sent to the arm lands 1.5-4 cm
beside the thing on this bench, every time (2026-12-06 right table: finger gap 36.6 mm beside the cap,
closed on nothing; 12-07 left table: 20.6 mm, closed on nothing; 12-07 right table: a cap radius off, the
closed fingertips pressed on the rim and the standing tube fell). Each camera's transform is good to a
few mm where it was fitted and worse elsewhere, and two arms' frames disagree by 2.5 cm. What worked
every time, done by hand by the agents on 12-06 and 12-07: find the fingers' end and the thing in the SAME
pictures and move by the difference - the cameras' error is the same for both and cancels. This is that
step with nobody marking anything.

The fingers' end is found much as hub/calibrate_tip.py finds it: the hand is the only thing that moved between
the two pictures and its fingers are black, so near where the arm's own numbers put the end, what changed
and is black now is the hand, and the far end of it along the gripper's direction is the fingers' end. Found in two
cameras, the two rays give a point in the arm's frame; found in one, only that picture's offset.

Nothing here moves the arm: `toward` returns the step, the caller makes it and looks again.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
WINDOW_PX = 110            # the fingers' end is looked for this far around where kinematics puts it (4 cm is ~35 px)
CHANGED = 35               # some colour channel changed by this much: the hand came in front of the scene there
DARK = 85                  # ... and what is there now is no brighter than this in any channel (black fingers; a
                           # blue cap or a purple rack in the hand's shadow is brighter in blue)
END_BAND_PX = 7            # the fingers' end: the centre of the last pixels of the hand along the gripper's direction
LEAST_PX = 60              # fewer changed pixels than this near the end: the hand was not seen there
SHAFT_BACK_PX, SHAFT_NEAR_PX = 90, 30   # the fingers' shaft is looked for this far behind the expected end ...
SHAFT_SEARCH_PX = 50       # ... and this far to either side of the line kinematics draws (4 cm is ~35 px)
STRIP_HALF_PX = 20         # the strip followed along the gripper: about the fingers' width
BREAK_PX = 5               # black stopping for more than this along the strip: the hand has ended (what is black
                           # farther on is something else: the other arm, a rack's shadow)
RAY_GAP_M = 0.008          # two cameras' rays passing farther apart than this did not find the same thing


def _hub() -> Path:
    root = next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file())
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root


def cameras_for(arm_name: str) -> list[str]:
    """The cameras that have a transform into this arm's frame and publish intrinsics (the ones that can place)."""
    _hub()
    from hub import registry, vision
    out = []
    for key, info in registry.devices()["cameras"].items():     # keyed by device id; the camera's name is inside
        name = (info or {}).get("name") or key
        try:
            if name not in out and arm_name in vision.calibrated_arms(name):
                vision.snapshot(name)
                out.append(name)
        except Exception:                               # noqa: BLE001 - a camera that is not up places nothing
            continue
    return out


def scene(cameras: list[str], newer_than_s: float | None = None, wait_s: float = 8.0, arm=None) -> dict:
    """One fresh frame of each camera (taken after `newer_than_s`, default: now). With `arm`, each frame also
    keeps where that arm's hand was (`hand`: fingers' end and direction), so that a later look can tell where
    this picture cannot serve as the scene without the hand."""
    _hub()
    from hub import vision
    since = time.time() if newer_than_s is None else newer_than_s
    hand = None if arm is None else tuple(np.asarray(v, float).tolist() for v in tip_of(arm))
    out, deadline = {}, time.time() + wait_s
    for camera in cameras:
        frame = vision.snapshot(camera)
        while frame.unix_s < since and time.time() < deadline:
            time.sleep(0.2)
            frame = vision.snapshot(camera)
        if hand is not None:
            frame.hand = hand
        out[camera] = frame
    return out


HAND_LENGTH_M = 0.16       # fingers' end back to behind the wrist: what of the hand a picture shows
HAND_WIDTH_M = 0.06        # across the open or closed fingers and the wrist camera


def _hands(frame) -> list:
    hands = getattr(frame, "hands", None)
    if hands is not None:
        return list(hands)
    hand = getattr(frame, "hand", None)
    return [] if hand is None else [hand]


def in_the_way(before: dict, arm_name: str, tip_m, axis) -> dict:
    """For each camera of `before` whose frames know where the hand was (scene(..., arm=), or background() of
    such scenes): is some part of the place where the fingers' end at `tip_m` (pointing along `axis`) and the
    shaft behind it will be looked for covered by the hand in EVERY picture `before` was made from? Where one
    picture had the hand and another did not, the merged picture shows what is behind the hand. {camera:
    True/False}; cameras without a recorded hand are left out. (2026-12-07, phone5 over the rack tube: against
    the working pose's picture alone the end was found 17 cm away; over a tube nearer the base the folded hand
    was in the way too, in both cameras.)"""
    out = {}
    tip_m, axis = np.asarray(tip_m, float), np.asarray(axis, float)
    for camera, frame in before.items():
        hands = _hands(frame)
        if not hands:
            continue
        T = transform(camera, arm_name)
        expected = project(T, frame, tip_m)
        along = expected - project(T, frame, tip_m - axis * 0.04)
        norm = float(np.linalg.norm(along))
        if norm < 1e-6:
            out[camera] = False
            continue
        along /= norm
        across = np.array([-along[1], along[0]])
        samples = np.array([expected + along * t + across * r for t in np.linspace(-SHAFT_BACK_PX, 10, 21)
                            for r in np.linspace(-SHAFT_SEARCH_PX, SHAFT_SEARCH_PX, 11)])
        covered_by_all = np.ones(len(samples), bool)
        for old_tip, old_axis in hands:
            old_tip, old_axis = np.asarray(old_tip, float), np.asarray(old_axis, float)
            depth = float((np.linalg.inv(T) @ np.append(old_tip, 1.0))[2])
            half_px = frame.fx * HAND_WIDTH_M / 2 / max(depth, 0.05)
            a_px, b_px = project(T, frame, old_tip), project(T, frame, old_tip - old_axis * HAND_LENGTH_M)
            ab = b_px - a_px
            u = np.clip(((samples - a_px) @ ab) / (float(ab @ ab) or 1.0), 0.0, 1.0)
            covered_by_all &= np.linalg.norm(samples - (a_px + np.outer(u, ab)), axis=1) < half_px
        out[camera] = bool(covered_by_all.any())
    return out


def background(*scenes: dict) -> dict:
    """One `before` from several scene()s taken with the hand in different places: per pixel the brighter of them
    (the hand is black, so where one picture has the hand the other has what is behind it). With one picture
    only, the fingers' end is not found where the hand already was: at the working pose the hand hides part of
    the place in front of the arm, folded at the base it hides the place near the base (2026-12-07: either one
    alone gave a wrong or no point somewhere; both together did not)."""
    import types
    out = {}
    for camera in scenes[0]:
        frames = [scene[camera] for scene in scenes if camera in scene and scene[camera].rgb.shape == scenes[0][camera].rgb.shape]
        stack = np.stack([f.rgb for f in frames])
        pick = stack.max(axis=3).argmax(axis=0)
        rgb = np.take_along_axis(stack, pick[None, :, :, None], axis=0)[0]
        first = frames[0]
        hands = [h for f in frames for h in _hands(f)]
        out[camera] = types.SimpleNamespace(camera=camera, rgb=rgb, fx=first.fx, fy=first.fy, cx=first.cx, cy=first.cy,
                                            unix_s=min(f.unix_s for f in frames),
                                            hands=hands if all(_hands(f) for f in frames) else None)
    return out


def transform(camera: str, arm_name: str) -> np.ndarray:
    """T_robot_camera for this arm (the accepted one)."""
    _hub()
    import json
    from hub import vision
    record = json.loads(vision.calibration_path(camera, arm_name).read_text())
    return np.asarray(record["T_robot_camera"], float)


def withdrawn(cameras, arm_name: str) -> dict:
    """{camera: why} for each camera whose transform into this arm's frame is recorded but no longer accepted.
    transform() still uses such a record, so a point from it can be centimetres off: 2026-12-10 the watcher withdrew
    side.arm3 at 12:06 (the table 11.5 deg off vertical - the camera had moved), and the afternoon's microtube runs
    went on measuring with it (arm3's fingertips in free air seen 45-61 mm from kinematics in front and side)."""
    _hub()
    import json
    from hub import vision
    out = {}
    for camera in cameras:
        try:
            record = json.loads(vision.calibration_path(camera, arm_name).read_text())
        except (OSError, ValueError, PermissionError):
            continue
        if record.get("accepted") is False:
            out[camera] = (f"{record.get('reason') or 'withdrawn'}; points from it may be centimetres off - "
                           f"recalibrate: python3 hub/calibrate_tip.py --arm {arm_name} --cameras {camera}")
    return out


def project(T_robot_camera, frame, point_m) -> np.ndarray:
    p = np.linalg.inv(T_robot_camera) @ np.append(np.asarray(point_m, float), 1.0)
    return np.array([frame.fx * p[0] / p[2] + frame.cx, frame.fy * p[1] / p[2] + frame.cy])


def ray(T_robot_camera, frame, pixel) -> tuple[np.ndarray, np.ndarray]:
    d = T_robot_camera[:3, :3] @ np.array([(pixel[0] - frame.cx) / frame.fx, (pixel[1] - frame.cy) / frame.fy, 1.0])
    return T_robot_camera[:3, 3].copy(), d / np.linalg.norm(d)


def meet(rays: list) -> tuple[np.ndarray, float]:
    """The point nearest to all rays (least squares) and the farthest any ray passes from it."""
    A, b = np.zeros((3, 3)), np.zeros(3)
    for origin, direction in rays:
        P = np.eye(3) - np.outer(direction, direction)
        A += P
        b += P @ origin
    point = np.linalg.solve(A, b)
    gap = max(float(np.linalg.norm((np.eye(3) - np.outer(d, d)) @ (point - o))) for o, d in rays)
    return point, gap


def find_end(before_rgb, now_rgb, expected_px, along_px, window_px: int = WINDOW_PX) -> dict | None:
    """The fingers' end in one picture. Near `expected_px`, the pixels that changed between the two pictures and
    are black now are the hand (and anything else black that moved: the other arm). The hand is followed along
    `along_px` (the gripper's direction in the picture) from behind the expected end, in a strip as wide as the
    fingers around where the fingers' shaft is; where it stops for more than BREAK_PX is its end, and the centre
    of its last END_BAND_PX pixels is returned. None when no hand is seen behind the expected end."""
    import cv2
    h, w = now_rgb.shape[:2]
    x0, y0 = int(max(0, expected_px[0] - window_px)), int(max(0, expected_px[1] - window_px))
    x1, y1 = int(min(w, expected_px[0] + window_px)), int(min(h, expected_px[1] + window_px))
    if x1 - x0 < 20 or y1 - y0 < 20:
        return None
    was = cv2.GaussianBlur(before_rgb[y0:y1, x0:x1], (3, 3), 0).astype(np.int16)
    now = cv2.GaussianBlur(now_rgb[y0:y1, x0:x1], (3, 3), 0).astype(np.int16)
    # Changed in ANY channel, not "became darker": black fingers in front of a dark purple rack hardly get
    # darker, and the end was taken to be where the bright table stopped (2026-12-07, head camera: the same
    # pixel before and after a 14 mm move).
    hand = ((np.abs(was - now).max(axis=2) > CHANGED) & (now.max(axis=2) < DARK)).astype(np.uint8)
    hand = cv2.morphologyEx(hand, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    ys, xs = np.nonzero(hand)
    if len(xs) < LEAST_PX:
        return None
    along = np.asarray(along_px, float)
    along /= np.linalg.norm(along)
    across = np.array([-along[1], along[0]])
    rel = np.c_[xs + x0, ys + y0].astype(float) - np.asarray(expected_px, float)
    t, r = rel @ along, rel @ across
    # where the fingers' shaft is, sideways: behind the expected end, the black that changed nearest to the line
    shaft = (t > -SHAFT_BACK_PX) & (t < -SHAFT_NEAR_PX) & (np.abs(r) < SHAFT_SEARCH_PX)
    if int(shaft.sum()) < LEAST_PX:
        return None
    centre = float(np.median(r[shaft]))
    strip = np.abs(r - centre) <= STRIP_HALF_PX
    bins = np.zeros(2 * window_px + 2, int)
    np.add.at(bins, np.clip(np.round(t[strip]).astype(int) + window_px, 0, len(bins) - 1), 1)
    filled = bins >= 2
    start = window_px - SHAFT_BACK_PX
    while start < len(filled) and not filled[start]:
        start += 1
    if start >= window_px:                               # nothing black behind the expected end: not the hand
        return None
    end, gap = start, 0
    for k in range(start, len(filled)):
        if filled[k]:
            end, gap = k, 0
        else:
            gap += 1
            if gap > BREAK_PX:
                break
    t_end = end - window_px
    last = strip & (t <= t_end + 0.5) & (t >= t_end - END_BAND_PX)
    if int(last.sum()) < 4:
        return None
    pixel = np.asarray(expected_px, float) + along * float(t[last].mean()) + across * float(r[last].mean())
    return {"pixel": [round(float(pixel[0]), 1), round(float(pixel[1]), 1)], "hand_px": int(strip.sum()),
            "end_px": int(last.sum()), "from_expected_px": round(float(np.linalg.norm(pixel - np.asarray(expected_px, float))), 1)}


def tip_of(arm) -> tuple[np.ndarray, np.ndarray]:
    """The closed fingers' end and the gripper's direction by the arm's own numbers (robot frame)."""
    axis = np.asarray(arm.tool_axis(), float)
    axis /= np.linalg.norm(axis)
    return np.asarray(arm.ee(), float) + axis * float(arm.profile["tool"]["jaw_tip_link6_m"][2]), axis


def tip_seen(arm, before: dict, now: dict | None = None, tip_m=None, axis=None) -> dict:
    """Find the fingers' end in each camera of `before` and say where the cameras put it.

    `before`: scene() taken when the hand was elsewhere. `now`: frames with the hand in place (default: fresh
    ones). Returns per camera what was found (`pixel`, and `expected_pixel` from kinematics), and with two or
    more cameras `seen_m` (the rays' meeting point in the arm's frame), `ray_gap_mm`, and `off_m` = seen minus
    kinematics: add it to a kinematic point to get what the cameras will call it; subtract it from a camera
    point to get where to send the arm. `ok` is False when fewer than two cameras found the end or their rays
    do not meet (`why`)."""
    if tip_m is None or axis is None:
        tip_m, axis = tip_of(arm)
    tip_m, axis = np.asarray(tip_m, float), np.asarray(axis, float)
    now = now or scene(list(before))
    out = {"arm": arm.name, "ok": False, "kinematic_m": [round(float(v), 5) for v in tip_m], "cameras": {}}
    rays = []
    for camera, frame in now.items():
        row = out["cameras"].setdefault(camera, {})
        try:
            T = transform(camera, arm.name)
            expected = project(T, frame, tip_m)
            along = expected - project(T, frame, tip_m - axis * 0.04)
            row["expected_pixel"] = [round(float(expected[0]), 1), round(float(expected[1]), 1)]
            if before[camera].rgb.shape != frame.rgb.shape:
                row["not_seen"] = "the two pictures are not the same size"
                continue
            if float(np.linalg.norm(along)) < 2.0:
                row["not_seen"] = "the gripper points along this camera's view: its end cannot be told from its body"
                continue
            if in_the_way({camera: before[camera]}, arm.name, tip_m, axis).get(camera):
                row["not_seen"] = ("the hand was there in the picture taken before: take it with the hand folded at "
                                   "the base (scene(..., arm=arm) after arm.park())")
                continue
            found = find_end(before[camera].rgb, frame.rgb, expected, along)
            if found is None:
                row["not_seen"] = "nothing became dark near where the fingers should be (hidden, or the hand was already there before)"
                continue
            row.update(found)
            rays.append(ray(T, frame, found["pixel"]))
        except Exception as exc:                        # noqa: BLE001 - one camera failing leaves the others
            row["not_seen"] = f"{type(exc).__name__}: {str(exc)[:140]}"
    if len(rays) < 2:
        out["why"] = f"the fingers' end was found in {len(rays)} camera(s); two are needed for a point"
        return out
    point, gap = meet(rays)
    off = point - tip_m
    out.update(seen_m=[round(float(v), 5) for v in point], ray_gap_mm=round(gap * 1000, 1),
               off_m=[round(float(v), 5) for v in off], off_mm=round(float(np.linalg.norm(off)) * 1000, 1))
    if gap > RAY_GAP_M:
        out["why"] = f"the cameras' rays pass {gap * 1000:.0f} mm apart: they did not find the same thing"
        return out
    out["ok"] = True
    return out


def toward(arm, before: dict, point_m, up=None, now: dict | None = None) -> dict:
    """The sideways step that puts the fingers' end, as the cameras see it, over `point_m` (a point from the
    same cameras). Height is left alone (`up`: the arm's vertical): a touch measures height better than cameras.
    Returns tip_seen()'s answer plus `step_m` (add to the flange position) and `sideways_mm` (its length)."""
    seen = tip_seen(arm, before, now)
    if not seen["ok"]:
        return seen
    if up is None:
        up = np.asarray((arm.profile.get("frame") or {}).get("vertical_m", [0.0, 0.0, 1.0]), float)
    up = np.asarray(up, float) / np.linalg.norm(up)
    error = np.asarray(point_m, float) - np.asarray(seen["seen_m"], float)
    step = error - up * float(error @ up)
    seen.update(step_m=[round(float(v), 5) for v in step], sideways_mm=round(float(np.linalg.norm(step)) * 1000, 1))
    return seen


# The words for the closed fingertips. 2026-12-11, arm3 held still 3-8 cm over the green rack at four places, each
# look compared with kinematics (front + side): "the lowest end of the closed black gripper fingers, where the two
# fingertips meet" - Gemma-4 31B placed 11 of 18 looks, 5 within 5 mm, 3 over 10 mm; Qwen3.8 13 of 15, 9 within
# 5 mm, 4 over 10 mm (70-90 mm: the zoomed second look took the wrist camera's bracket). These words - Gemma 17 of
# 18, 15 within 5 mm, none over 10 mm; Qwen 9 of 9, 5 within 5 mm, 1 over 10 mm. Gemma's 06:19 run had stepped
# 13.8 mm and then 12.8 mm back with the old words, and never gripped.
FINGERS_END = "the pointed bottom end of the black V-shaped gripper"


def toward_by_eye(arm, point_m, cameras: list[str] | None = None, model: str | None = None, also: str | None = None,
                  up=None, save_to=None, looks: int = 3) -> dict:
    """toward() with the model's eye in place of the change finder: the closed fingers' end placed by point_by_eye
    in the same cameras that placed `point_m`, and the sideways step that puts it over `point_m`. The cameras'
    error is the same for both points and cancels; so does the arm's own (move_to stopping 3-5 mm short, or a
    sagging reach).

    Why: 2026-12-11 00:10, Codex moving a microtube on the green rack. Over the tube, the wrist picture showed the
    tube off toward one pad; the change finder took the gripper's body in front (arm3's wrist cable hangs below
    the fingers), so toward() gave no step. Codex marked the closed fingertips in front and side itself and met
    the rays (0.8 mm apart): 8.7 mm sideways was needed. After that step the tube was gripped, lifted and put in
    its new hole. This is that step without anyone marking.

    Hold the gripper closed and pointing down, 2-4 cm above the point, so the cameras see the fingertips apart
    from the thing below. Returns point_by_eye's answer for the fingertips (`seen_m`, `ray_gap_mm`, `picture`:
    look at it), `kinematic_m` and `seen_minus_kinematics_mm`, and `step_m` (add it to the flange position; height
    left alone) with `sideways_mm`. ok False: the fingertips were not placed (`why`). Nothing moves.

    looks: the fingertips are asked for this many times and the middle answer (per axis) is taken; `looks` lists
    each answer and `spread_mm` how far the farthest is from the middle. One look is not enough: 2026-12-11, arm3
    held still over the green rack, Gemma-4 31B's answers for the same fingertips spread 5-9 mm, and Gemma's 12:12
    run gripped after one look's 7.5 mm step (the next look said 9.3 mm back): the tube came out off-centre in the
    jaws and its bottom met the deck beside the new hole at every one of five lowerings."""
    cameras = cameras or [c for c in cameras_for(arm.name) if c != "orbbec"]
    folder = _eye_folder(save_to)
    answers = [point_by_eye(arm.name, FINGERS_END, cameras=cameras, model=model, also=also if k == 0 else None,
                            save_to=folder if max(1, looks) == 1 else folder / f"look{k}")
               for k in range(max(1, looks))]
    placed = [a for a in answers if a.get("ok")]
    seen = placed[0] if placed else answers[0]
    tip, _ = tip_of(arm)
    out = {"ok": False, "arm": arm.name, "kinematic_m": [round(float(v), 5) for v in tip],
           "ray_gap_mm": seen.get("ray_gap_mm"), "picture": seen.get("picture"), "cameras": seen.get("cameras")}
    if seen.get("second_opinion"):
        out["second_opinion"] = seen["second_opinion"]
    if seen.get("calibration_withdrawn"):
        out["calibration_withdrawn"] = seen["calibration_withdrawn"]
    if not seen.get("ok"):
        out["why"] = f"the fingertips were not placed: {seen.get('why')}"
        return out
    if up is None:
        up = np.asarray((arm.profile.get("frame") or {}).get("vertical_m", [0.0, 0.0, 1.0]), float)
    up = np.asarray(up, float) / np.linalg.norm(up)
    points = np.array([a["point_m"] for a in placed], float)
    found = np.median(points, axis=0)
    out["looks"] = [{"ok": bool(a.get("ok")), "point_m": a.get("point_m"), "ray_gap_mm": a.get("ray_gap_mm"),
                     **({} if a.get("ok") else {"why": a.get("why")})} for a in answers]
    out["spread_mm"] = round(float(np.linalg.norm(points - found, axis=1).max()) * 1000, 1)
    error = np.asarray(point_m, float) - found
    step = error - up * float(error @ up)
    out.update(ok=True, seen_m=[round(float(v), 5) for v in found],
               seen_minus_kinematics_mm=round(float(np.linalg.norm(found - tip)) * 1000, 1),
               step_m=[round(float(v), 5) for v in step], sideways_mm=round(float(np.linalg.norm(step)) * 1000, 1),
               above_mm=round(float((found - np.asarray(point_m, float)) @ up) * 1000, 1))
    return out


def toward_on_plane_by_eye(arm, point_m, camera: str, looks: int = 3, model: str | None = None, up=None,
                           save_to=None) -> dict:
    """The closed fingertips by ONE camera, met with the plane of their own height by the arm's numbers, and where to
    send them so that this camera sees them over `point_m` - a point the same camera placed (point_on_plane_by_eye,
    as the microtube task places a tube's top on side). Nothing moves.

    Returns `seen_m` (the middle of `looks` answers), `kinematic_m`, `offset_mm` (seen minus kinematic, sideways),
    `spread_mm`, `sideways_mm` (how far the seen fingertips are beside point_m now) and `aim_m`: point_m less the
    offset. Send the fingertips there by the arm's numbers (grip_cap.grip_camera_height(arm, aim_m, ...)) and this
    camera sees them over point_m: the camera's own error is in both and cancels. The arm's landing error is not in
    aim_m - unlike toward_by_eye's step_m, which is added to where the arm stood and so repeats the last move's miss
    (arm3 lands 2-5 mm from where it is sent, differently each time).

    Why: 2026-12-11 23:35-23:53, arm3 held still 45 mm over five holes of the green rack, three-five looks each. Two
    cameras (toward_by_eye, front and side) placed the fingertips at two places of five: near the arm's base the
    front camera sees the gripper's body, not its fingertips (rays 162 mm apart). The side camera alone placed all
    15 looks, 1.0-3.4 mm apart at a place, and its offset from the arm's numbers stayed within 2.7 mm of one mean
    (3.7 mm) over the rack.

    Hold the gripper closed, pointing down, 2-4 cm above the point, in this camera's view."""
    if up is None:
        up = np.asarray((arm.profile.get("frame") or {}).get("vertical_m", [0.0, 0.0, 1.0]), float)
    up = np.asarray(up, float) / np.linalg.norm(up)
    table_up = float((arm.profile.get("frame") or {}).get("table_up_m", 0.0))
    tip, _ = tip_of(arm)
    tip = np.asarray(tip, float)
    height = float(tip @ up) - table_up
    folder = _eye_folder(save_to)
    answers = [point_on_plane_by_eye(arm.name, FINGERS_END, camera, height, model=model,
                                     save_to=folder if max(1, looks) == 1 else folder / f"look{k}")
               for k in range(max(1, looks))]
    placed = [a for a in answers if a.get("point_m")]
    out = {"ok": False, "arm": arm.name, "camera": camera, "kinematic_m": [round(float(v), 5) for v in tip],
           "height_over_table_mm": round(height * 1000, 1),
           "looks": [{"ok": bool(a.get("point_m")), "point_m": a.get("point_m"),
                      **({} if a.get("point_m") else {"why": a.get("why")})} for a in answers],
           "picture": (placed[0] if placed else answers[0]).get("picture")}
    if not placed:
        out["why"] = f"the fingertips were not placed in {camera}: {answers[0].get('why')}"
        return out
    points = np.array([a["point_m"] for a in placed], float)
    seen = np.median(points, axis=0)

    def sideways(d):
        d = np.asarray(d, float)
        return d - up * float(d @ up)

    offset = sideways(seen - tip)
    aim = np.asarray(point_m, float) - offset
    out.update(ok=True, seen_m=[round(float(v), 5) for v in seen], offset_m=[round(float(v), 5) for v in offset],
               offset_mm=round(float(np.linalg.norm(offset)) * 1000, 1),
               spread_mm=round(float(np.linalg.norm(points - seen, axis=1).max()) * 1000, 1),
               sideways_mm=round(float(np.linalg.norm(sideways(np.asarray(point_m, float) - seen))) * 1000, 1),
               aim_m=[round(float(v), 5) for v in aim])
    return out


PAIR_MM_PER_MM = 10.0     # in point_of: 1 mm of ray gap weighs as 10 mm farther from the place given


def point_of(arm_name: str, prompt: str, near_m, frames: dict | None = None, cameras: list[str] | None = None,
             within_m: float = 0.05, threshold: float = 0.3) -> dict:
    """Where the cameras put a thing named in words ("blue cap"), in the arm's frame: SAM 3 finds it in each
    picture, and of each picture's masks the one nearest to where `near_m` (a rough place: a rack hole, an
    earlier measurement) projects is taken; the masks' centres' rays meet in the point. Sideways this is
    as good as the cameras' calibration - which is why the fingers are then brought over it by the same
    cameras (toward()); for height a touch is better. `ok` False with `why` when a camera has no such mask
    within `within_m` of near_m, or the rays do not meet."""
    _hub()
    from hub import segment
    frames = frames or scene(cameras or cameras_for(arm_name))
    near_m = np.asarray(near_m, float)
    out = {"ok": False, "prompt": prompt, "cameras": {}}
    near_by_camera = {}                                 # camera -> [(distance px, centre, score, size, ray)], nearest first
    for camera, frame in frames.items():
        row = out["cameras"].setdefault(camera, {})
        try:
            T = transform(camera, arm_name)
            found = segment.segment_text(frame.rgb, prompt, threshold=threshold)
            want = project(T, frame, near_m)
            depth = float((np.linalg.inv(T) @ np.append(near_m, 1.0))[2])
            limit_px = frame.fx * within_m / max(depth, 0.05)
            near = []
            for mask, score in zip(found["masks"], found["scores"]):
                ys, xs = np.nonzero(mask)
                if len(xs) < 20:
                    continue
                centre = np.array([xs.mean(), ys.mean()])
                distance = float(np.linalg.norm(centre - want))
                if distance <= limit_px:
                    near.append((distance, centre, score, len(xs), ray(T, frame, centre)))
            if not near:
                row["not_seen"] = (f"no '{prompt}' within {within_m * 100:.0f} cm of the place given "
                                   f"({len(found['masks'])} found elsewhere)")
                continue
            near_by_camera[camera] = sorted(near, key=lambda c: c[0])
        except Exception as exc:                        # noqa: BLE001 - one camera failing leaves the others
            row["not_seen"] = f"{type(exc).__name__}: {str(exc)[:140]}"
    if len(near_by_camera) < 2:
        out["why"] = f"'{prompt}' was found in {len(near_by_camera)} camera(s) near the place given; two are needed"
        return out
    # Each picture's masks near the place, paired across the pictures: the same thing's rays meet closely, two
    # different things' rays further apart (two look-alikes side by side - a 50 mL and a 15 mL tube's blue caps
    # in one rack, 2026-12-08 - had each picture's nearest mask be a different cap: rays 10 mm apart, or a
    # point between the two caps). The pair whose rays meet best wins, a millimetre of gap weighing as much as
    # PAIR_MM_PER_MM of distance from the place given.
    import itertools
    nearest = tuple(near[0] for near in near_by_camera.values())
    pairs = []
    for combo in itertools.product(*near_by_camera.values()):
        p, g = meet([c[4] for c in combo])
        pairs.append((g * 1000 + float(np.linalg.norm(p - near_m)) * 1000 / PAIR_MM_PER_MM, combo, p, g))
    _, combo, point, gap = min(pairs, key=lambda x: x[0])
    chosen = dict(zip(near_by_camera, combo))
    if any(c is not n for c, n in zip(combo, nearest)):
        out["paired"] = "the masks nearest the place were not the same thing in every picture: the pair whose rays meet was taken"
    for camera, c in chosen.items():
        out["cameras"][camera].update(pixel=[round(float(c[1][0]), 1), round(float(c[1][1]), 1)],
                                      score=round(float(c[2]), 2), mask_px=int(c[3]), from_given_px=round(c[0], 1))
    out.update(point_m=[round(float(v), 5) for v in point], ray_gap_mm=round(gap * 1000, 1),
               from_given_mm=round(float(np.linalg.norm(point - near_m)) * 1000, 1))
    if gap > RAY_GAP_M:
        out["why"] = f"the cameras' rays pass {gap * 1000:.0f} mm apart: they did not find the same thing"
        return out
    out["ok"] = True
    return out


def candidates(arm_name: str, prompt: str, cameras: list[str] | None = None, frames: dict | None = None,
               threshold: float = 0.3, max_gap_m: float = 0.012) -> list[dict]:
    """Every thing SAM 3 finds by these words in two cameras' pictures that both cameras see: each picture's masks
    paired across the two cameras where their centres' rays meet (closest pairs first, each mask used once).
    Each: point_m (the arm's frame), table_m (forward, left, height above the table from the arm's base),
    radius_m (from the base axis), ray_gap_mm, score, pixels. Nearest to the arm first.

    For choosing among look-alikes by where they are - "the cap of the tube lying nearest arm1" is the one with a
    height of 1-3 cm and the smallest radius - instead of finding the same one by eye in two pictures (2026-12-08:
    a local model's picks of one of three blue caps never matched between head and phone5)."""
    _hub()
    from hub import segment
    from hub.calibrate_tip import TableFrame
    from hub.motion import Arm
    frames = frames or scene(cameras or cameras_for(arm_name)[:2])
    names = list(frames)[:2]
    if len(names) < 2:
        return []
    T = {c: transform(c, arm_name) for c in names}
    found = {}
    for camera in names:
        got = segment.segment_text(frames[camera].rgb, prompt, threshold=threshold)
        found[camera] = []
        for mask, score in zip(got["masks"], got["scores"]):
            ys, xs = np.nonzero(mask)
            if len(xs) >= 20:
                found[camera].append((np.array([xs.mean(), ys.mean()]), float(score)))
    a, b = names
    pairs = []
    for i, (pa, sa) in enumerate(found[a]):
        for j, (pb, sb) in enumerate(found[b]):
            point, gap = meet([ray(T[a], frames[a], pa), ray(T[b], frames[b], pb)])
            if gap <= max_gap_m:
                pairs.append((gap, i, j, point, min(sa, sb)))
    used_a, used_b, out = set(), set(), []
    tf = TableFrame(Arm(arm_name))
    for gap, i, j, point, score in sorted(pairs, key=lambda x: x[0]):
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        table = tf.table(point)
        out.append({"point_m": [round(float(v), 4) for v in point], "table_m": [round(float(v), 3) for v in table],
                    "radius_m": round(float(np.hypot(table[0], table[1])), 3), "ray_gap_mm": round(gap * 1000, 1),
                    "score": round(score, 2),
                    "pixels": {a: [round(float(v), 1) for v in found[a][i][0]], b: [round(float(v), 1) for v in found[b][j][0]]},
                    "upright_0_1000": {c: [round(float(v)) for v in to_upright(c, frames[c], *found[c][k][0])]
                                       for c, k in ((a, i), (b, j))}})
    return sorted(out, key=lambda c: c["radius_m"])


def _rotation(camera: str) -> int:
    import json as _json
    root = _hub()
    try:
        return int(_json.loads((root / "state" / "frames" / f"{camera}.json").read_text()).get("display_rotated_cw_deg") or 0)
    except (OSError, ValueError):
        return 0


def to_sensor(camera: str, frame, x: float, y: float, scale: float = 1000.0, on: str = "look") -> tuple[float, float]:
    """A point picked on a camera's picture, as fractions of `scale` across its width and down its height, in the
    camera's own pixels. on="look": the picture the hub's look tool shows (the camera's own orientation);
    on="upright": the picture turned upright, as snapshot_all and the videos show it."""
    h, w = frame.rgb.shape[:2]
    rot = _rotation(camera) if on == "upright" else 0
    if rot in (90, 270):
        xd, yd = x / scale * h, y / scale * w                 # the upright picture is h wide and w high
    else:
        xd, yd = x / scale * w, y / scale * h
    return {0: (xd, yd), 90: (yd, h - 1 - xd), 270: (w - 1 - yd, xd), 180: (w - 1 - xd, h - 1 - yd)}[rot]


def to_upright(camera: str, frame, u: float, v: float, scale: float = 1000.0) -> tuple[float, float]:
    """A camera's own pixel as a point on its upright picture, on a 0-`scale` scale (the inverse of to_sensor)."""
    h, w = frame.rgb.shape[:2]
    rot = _rotation(camera)
    xd, yd = {0: (u, v), 90: (h - 1 - v, u), 270: (v, w - 1 - u), 180: (w - 1 - u, h - 1 - v)}[rot]
    W, H = (h, w) if rot in (90, 270) else (w, h)
    return xd / W * scale, yd / H * scale


def from_cut(camera: str, frame, pick, cut, scale: float = 1000.0, on: str = "upright") -> tuple[float, float]:
    """A point picked on a blown-up cut-out, as a point on the whole picture, on the same 0-`scale` scale.
    `cut` is [x0, y0, side] in the whole picture's pixels, as the look tool reports it when asked to come closer.

    A second look costs one more picture and makes the pick about twice as true (measured 2026-12-09 on the 14
    calibration pictures, Qwen3.8 with no thinking, on upright pictures: the fingers' end a median 4.2 px out at
    one look, 2.2 px after a second look at a 320 px cut-out blown up to 768, 12 of 14 within 5 px; 0.6 s each).
    Cut tighter and it gets worse again - a 160 px cut-out took the median back to 8.2 px, the thing having lost
    what is around it."""
    h, w = frame.rgb.shape[:2]
    rot = _rotation(camera) if on == "upright" else 0
    W, H = (h, w) if rot in (90, 270) else (w, h)
    x0, y0, side = float(cut[0]), float(cut[1]), float(cut[2])
    return ((x0 + pick[0] / scale * side) / W * scale, (y0 + pick[1] / scale * side) / H * scale)


def point_on_table(arm_name: str, camera: str, pick, height_m: float, frame=None, scale: float = 1000.0,
                   on: str = "upright") -> dict:
    """Where a point picked in ONE camera's picture lies, for a thing whose height above the table is known: the
    pick's ray meets the plane `height_m` above this arm's table (frame.table_up_m, measured by touch). For things
    lying on the table - a lying 50 mL tube's cap centre is about 17 mm up - no second camera, so no question of
    whether two pictures show the same thing (2026-12-08: a local model's picks in two cameras never met; in one
    picture it puts a cap within a few pixels). `grazing_deg`: how flat the ray meets the plane; below ~15 deg a
    height error of 1 cm moves the point by 4 cm or more. `read_as` says which pixel of that picture the pick was
    taken to be: a pick given in pixels where the 0-1000 scale is meant lands far off (2026-12-08: a local model gave
    (430, 415) pixels; read as 0-1000 the point lay 60 cm from the cap and it spent 18 steps finding out why)."""
    _hub()
    from hub.calibrate_tip import TableFrame
    from hub.motion import Arm
    frame = frame or scene([camera])[camera]
    T = transform(camera, arm_name)
    origin, direction = ray(T, frame, to_sensor(camera, frame, *pick, scale=scale, on=on))
    tf = TableFrame(Arm(arm_name))
    p0 = tf.robot(0.0, 0.0, height_m)
    normal = tf.robot(0.0, 0.0, height_m + 1.0) - p0
    normal = normal / np.linalg.norm(normal)
    along = float(direction @ normal)
    if abs(along) < 1e-6:
        return {"ok": False, "why": "the ray runs along the table"}
    s = float((p0 - origin) @ normal) / along
    point = origin + direction * s
    grazing = float(np.degrees(np.arcsin(min(1.0, abs(along)))))
    h, w = frame.rgb.shape[:2]
    W, H = (h, w) if on == "upright" and _rotation(camera) in (90, 270) else (w, h)
    seen = f"{'upright' if on == 'upright' else 'look'} picture"
    return {"ok": s > 0, "point_m": [round(float(v), 5) for v in point], "table_m": [round(float(v), 3) for v in tf.table(point)],
            "grazing_deg": round(grazing, 1),
            "read_as": f"({pick[0]:g}, {pick[1]:g}) on a 0-{scale:g} scale = pixel ({pick[0] / scale * W:.0f}, "
                       f"{pick[1] / scale * H:.0f}) of the {W}x{H} {seen}"}


def long_axis(mask: np.ndarray) -> dict:
    """The long axis of a mask: its two ends in the picture (the 2nd and 98th percentile along the main direction,
    so a stray pixel does not stretch it) and how long it is for its width. For a tube lying on the table the ends
    are the tube's ends; a model asked to pick the far end of a clear tube by eye put it 10-20 cm off in three runs
    of 2026-12-08 (the approach then came 96 degrees off the tube's axis and pushed it off the table)."""
    ys, xs = np.nonzero(mask)
    points = np.column_stack([xs, ys]).astype(float)
    centre = points.mean(axis=0)
    values, vectors = np.linalg.eigh(np.cov((points - centre).T))
    main = vectors[:, -1]
    along = (points - centre) @ main
    low, high = np.percentile(along, [2, 98])
    return {"ends_px": [(centre + main * low).tolist(), (centre + main * high).tolist()],
            "elongation": round(float(np.sqrt(values[-1] / max(values[0], 1e-9))), 1)}


def point_from_picks(arm_name: str, picks: dict, frames: dict | None = None, scale: float = 1000.0,
                     on: str = "look", cuts: dict | None = None) -> dict:
    """Where two or more cameras' picked points meet, in the arm's frame. picks: {camera: (x, y)} as fractions of
    `scale` (1000 for a model that answers on a 0-1000 scale, as Qwen3.8 does whatever it is asked; 1 for fractions)
    on the picture named by `on` (see to_sensor). The same thing must be picked in every picture: `ray_gap_mm`
    says how well the rays meet; over 8 mm they did not pick the same thing.

    cuts: {camera: [x0, y0, side]} for a camera whose pick was made on a cut-out (look(around=...) reports the cut
    in its answer). The arithmetic back to the whole picture is done here, not by the model (see from_cut)."""
    frames = frames or scene(list(picks))
    for camera, cut in (cuts or {}).items():
        if camera in picks:
            picks = dict(picks) | {camera: from_cut(camera, frames[camera], picks[camera], cut, scale=scale, on=on)}
    rays = [ray(transform(c, arm_name), frames[c], to_sensor(c, frames[c], *picks[c], scale=scale, on=on)) for c in picks]
    if len(rays) < 2:
        return {"ok": False, "why": "a point needs picks in two cameras"}
    point, gap = meet(rays)
    out = {"ok": gap <= RAY_GAP_M, "point_m": [round(float(v), 5) for v in point], "ray_gap_mm": round(gap * 1000, 1)}
    if not out["ok"]:
        out["why"] = f"the rays pass {gap * 1000:.0f} mm apart: the picks are not of the same thing"
    return out


# ---- by eye: the model's own picks, made the way that measured best ---------------------------------------------
EYE_RULE = ('Answer only with JSON {"x": X, "y": Y}: integers from 0 to 1000, x across the picture\'s width from '
            'the left, y down its height from the top.')
EYE_WHOLE = "This is a picture from a camera looking at a laboratory bench. Where is the centre of {thing}? {rule}"
EYE_CLOSER = ("This picture is a close-up cut out of a larger picture of a laboratory bench. Where is the centre of "
              "{thing}? {rule}")
EYE_HALF_PX = 160          # the second look's square: 320 px of the upright picture (160 half: 8.2 px out, worse)
EYE_SIDE_PX = 768          # ... blown up to this


def eye_model(name: str | None = None) -> dict:
    """The model asked to point: a site.json "local_models" entry by name, else the model this run's agent is
    (hub/localagent.settings(): the benchmark's entry, or the lab's "local_model")."""
    _hub()
    from hub import localagent, registry
    if name:
        entry = (registry.site().get("local_models") or {}).get(name)
        if not isinstance(entry, dict):
            raise ValueError(f"no site.json local_models entry {name!r}")
        return {**entry, "entry": name}
    try:
        return dict(localagent.settings())
    except SystemExit as exc:                           # settings() was written for the command line
        raise RuntimeError(str(exc)) from None


def upright_jpeg(camera: str, frame) -> bytes:
    """The camera's picture turned the way people see it, as the look tool shows it (upright=true)."""
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(np.asarray(frame.rgb)).save(buf, "JPEG", quality=85)
    rot = _rotation(camera)
    if rot in (90, 180, 270):
        image = Image.open(io.BytesIO(buf.getvalue())).rotate(-rot, expand=True)
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def cut_out(jpeg: bytes, around_px, half_px: int = EYE_HALF_PX, side_px: int = EYE_SIDE_PX) -> tuple[bytes, list]:
    """A square around a point of the picture, blown up to side_px, and the square [x0, y0, side] in the picture's
    pixels. The square is kept inside the picture. (The look tool's around=[x, y] cuts the same way.)"""
    import io
    from PIL import Image
    image = Image.open(io.BytesIO(jpeg))
    w, h = image.size
    side = max(16, min(2 * int(half_px), w, h))
    x0 = int(min(max(float(around_px[0]) - side / 2, 0), w - side))
    y0 = int(min(max(float(around_px[1]) - side / 2, 0), h - side))
    cut = image.crop((x0, y0, x0 + side, y0 + side)).resize((side_px, side_px), Image.LANCZOS)
    buf = io.BytesIO()
    cut.convert("RGB").save(buf, "JPEG", quality=92)
    return buf.getvalue(), [x0, y0, side]


def look(camera: str, upright: bool = False, around=None, half_px: int = EYE_HALF_PX) -> tuple[dict, bytes]:
    """The picture the hub's look tool gives (payload, jpeg): the analysis frame itself, to pick points on.
    upright=True turns it the way people see it (snapshot_all, the videos): a model finds a thing in two cameras far
    more surely when neither picture lies on its side (2026-12-08: a local model's picks in head and phone5, both
    sideways, were of different things - rays 80-100 mm apart - where Codex, on upright pictures, picked the same cap).

    around=[x, y] (on the 0-1000 scale picks are given in) comes closer: a square cut out around that point, blown
    up, so the same words can be answered again on more pixels. Measured 2026-12-09 on the 14 calibration pictures
    (Qwen3.8, no thinking, upright): the fingers' end a median 4.2 px out at one look, 2.2 px after the second.
    Give the cut-out pick straight to point_from_picks with cuts={camera: cut}; the arithmetic back to the whole
    picture is done there, not by the model.

    One closer look per camera is the whole of it. Half that square and it reads worse, not better (half_px 80:
    8.2 px against 2.2), and a third look on the same thing adds nothing. 2026-12-09: a run given these words still
    cut 80, 60, 40 and spent all twelve steps looking, so both the tool and the card say to stop.
    (The look tool's own code until 2026-12-11, hub/mcp_server.py: a way of seeing, so it lives in this unit.)"""
    import io
    from PIL import Image
    _hub()
    from hub import vision
    plain = False
    try:
        frame = vision.snapshot(camera)
    except RuntimeError as exc:
        if "intrinsics" not in str(exc):
            raise
        # A wrist camera has no calibration yet, and a look needs none: the picture is still the way to see whether
        # the thing is between the pads (2026-12-10: a local model told to look before closing got only this error,
        # and never closed).
        frame, plain = vision.rgb_snapshot(camera), True
    h, w = frame.rgb.shape[:2]
    if plain:
        buf = io.BytesIO()
        Image.fromarray(frame.rgb).save(buf, "JPEG", quality=90)
        jpeg = buf.getvalue()
    else:
        jpeg = vision.overlay(frame, max_width=w)
    turned = _rotation(camera) if upright else 0
    if turned in (90, 180, 270):
        image = Image.open(io.BytesIO(jpeg)).rotate(-turned, expand=True)
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=90)
        jpeg = buf.getvalue()
        if turned in (90, 270):
            w, h = h, w
    payload = {"camera": camera, "size": [w, h], "age_s": round(frame.age_s, 2),
               "upright": bool(upright), "turned_cw_deg": turned,
               "coordinates": f"pixels 0..{w - 1} x 0..{h - 1} on this picture (as marks gives them); "
                              f"tip_in_cameras functions take points on a 0-1000 scale of width and height "
                              f"(scale=1000): pixel (x, y) is (x*1000/{w}, y*1000/{h})",
               "note": ("upright, as people see it: give points with on='upright' to "
                        "tip_in_cameras.point_from_picks" if upright else
                        "unrotated, full resolution; the picture you see may be scaled for display, "
                        "so prefer fractions")}
    if plain:
        payload["note"] = ("this camera has no calibration yet: a picture to look at (is the thing between the pads?), "
                           "not one to place points in 3D from")
    if around:
        at = [float(around[0]) / 1000 * w, float(around[1]) / 1000 * h]
        jpeg, cut = cut_out(jpeg, at, int(half_px or EYE_HALF_PX), EYE_SIDE_PX)
        side = EYE_SIDE_PX
        payload.update(cut=cut, cut_size=[side, side], whole_picture=[w, h],
                       coordinates=f"give your pick on the 0-1000 scale of THIS cut-out, across and down - that is "
                                   f"what point_from_picks reads. If you measured it in the cut-out's "
                                   f"{side} pixels, send (x*1000/{side}, y*1000/{side}). The "
                                   f"point on the whole {w}x{h} picture is worked out for you "
                                   f"(2026-12-09: picks sent as 768-pixels put the rays 50 mm apart)",
                       note=f"a cut-out {cut[2]} px square of the {camera} picture, blown up. Pick on it as "
                            f"you would on the whole picture, then give that pick with the cut: "
                            f"tic.point_from_picks(arm, {{'{camera}': (x, y)}}, "
                            f"cuts={{'{camera}': {cut}}}, on='upright')")
    return payload, jpeg


def marks(camera: str, text: str, arm: str | None = None, height_m: float | None = None,
          threshold: float = 0.3) -> tuple[dict, bytes]:
    """Numbered marks on everything SAM 3 finds by these words in one camera's picture (shown upright), each with
    where it lies on the table for `arm` (its ray meets the plane `height_m` above the arm's touched table height):
    (payload, jpeg). Choose a thing by its number, not by giving coordinates: a model that could not match one of three
    blue caps between two cameras' pictures (2026-12-08) need only say which number is the one it was asked for.
    For a long thing lying on the table, ends_m / length_m / elongation come from its mask's long axis (long_axis),
    so no far end is picked by eye. (The hub's marks tool's own code until 2026-12-11, hub/mcp_server.py.)"""
    import cv2
    _hub()
    from hub import segment, vision
    frame = vision.snapshot(camera)
    found = segment.segment_text(frame.rgb, text, threshold=float(threshold))
    image = cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR)
    out = []
    for k, (mask, score) in enumerate(zip(found["masks"], found["scores"]), start=1):
        ys, xs = np.nonzero(mask)
        if len(xs) < 20:
            continue
        u, v = float(xs.mean()), float(ys.mean())
        image[mask.astype(bool)] = (0.55 * image[mask.astype(bool)] + 0.45 * np.array([0, 255, 255])).astype(np.uint8)
        mark = {"number": k, "score": round(float(score), 2), "pixel": [round(u, 1), round(v, 1)]}
        if arm and height_m is not None:
            x, y = to_upright(camera, frame, u, v)
            got = point_on_table(arm, camera, (x, y), float(height_m), frame=frame)
            mark.update(point_m=got.get("point_m"), table_m=got.get("table_m"),
                        radius_m=round(float(np.hypot(*got["table_m"][:2])), 3) if got.get("table_m") else None)
            axis = long_axis(mask)
            ends = [point_on_table(arm, camera, to_upright(camera, frame, *end), float(height_m),
                                   frame=frame).get("point_m") for end in axis["ends_px"]]
            if all(ends):
                mark.update(ends_m=ends, length_m=round(float(np.linalg.norm(np.subtract(*ends))), 3),
                            elongation=axis["elongation"])
        out.append(mark)
    turned = _rotation(camera)
    rotate = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(turned)
    upright = cv2.rotate(image, rotate) if rotate is not None else image
    for mark in out:
        x, y = to_upright(camera, frame, *mark["pixel"], scale=1.0)
        px, py = int(x * upright.shape[1]), int(y * upright.shape[0])
        cv2.circle(upright, (px, py), 16, (0, 0, 255), 2)
        for colour, width in (((255, 255, 255), 6), ((0, 0, 255), 2)):
            cv2.putText(upright, str(mark["number"]), (px + 18, py - 10), cv2.FONT_HERSHEY_SIMPLEX, 1.1, colour, width)
    ok, jpeg = cv2.imencode(".jpg", upright, [cv2.IMWRITE_JPEG_QUALITY, 90])
    payload = {"camera": camera, "text": text, "marks": out,
               "note": "the picture is upright; each red number marks one thing found by the words. "
                       "Say which number you mean; its point_m / table_m (forward, left, height from the "
                       "arm's base) / radius_m are where it lies, if arm and height_m were given. For a long "
                       "thing lying on the table, ends_m are the two ends of its long axis (the arm's frame), "
                       "length_m its length there and elongation how long it is for its width (about 1: "
                       "round, no axis): its direction is ends_m[1] - ends_m[0], no point to pick by eye."}
    return payload, jpeg.tobytes()


def ask_point(conf: dict, jpeg: bytes, question: str, timeout_s: float = 120.0) -> dict:
    """One picture, one question, the model's point on the 0-1000 scale: {"pick": (x, y) or None, "said", "s"}.
    Asked without thinking (the entry's "plain_request"): on the 14 fingertip pictures thinking gave 5.9 px against
    4.2 and took four times as long (2026-12-09)."""
    import base64
    import re
    _hub()
    from hub import localagent
    body = {"model": conf["model"], "max_tokens": 1000, "temperature": 0.2,
            **(conf.get("plain_request") or {"chat_template_kwargs": {"enable_thinking": False}}),
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}},
                {"type": "text", "text": question}]}]}
    t0 = time.time()
    out = localagent._post(conf, body, timeout_s)
    said = (out["choices"][0]["message"].get("content") or "").split("</think>")[-1].strip()
    found = re.findall(r'"x"\s*:\s*(-?[\d.]+)[^{}]*?"y"\s*:\s*(-?[\d.]+)', said) or \
        re.findall(r"[\[(]\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*[\])]", said)
    pick = (float(found[-1][0]), float(found[-1][1])) if found else None
    return {"pick": pick, "said": said[:200], "s": round(time.time() - t0, 2)}


def _two_looks(conf: dict, camera: str, frame, thing: str) -> dict:
    """The whole upright picture, then the 320 px square around the model's own answer blown up to 768, the same
    words both times. The pick on the cut-out goes back to the whole picture by arithmetic (from_cut)."""
    import io
    from PIL import Image
    whole = upright_jpeg(camera, frame)
    W, H = Image.open(io.BytesIO(whole)).size
    first = ask_point(conf, whole, EYE_WHOLE.format(thing=thing, rule=EYE_RULE))
    row = {"first": first["pick"], "seconds": first["s"], "_whole": (W, H)}
    if first["pick"] is None or not all(0 <= v <= 1000 for v in first["pick"]):
        row["why"] = f"no point on the 0-1000 scale in the answer: {first['said']!r}"
        return row
    jpeg, cut = cut_out(whole, (first["pick"][0] / 1000 * W, first["pick"][1] / 1000 * H))
    second = ask_point(conf, jpeg, EYE_CLOSER.format(thing=thing, rule=EYE_RULE))
    row.update(cut=cut, seconds=round(first["s"] + second["s"], 2), _cut_jpeg=jpeg)
    if second["pick"] is None or not all(0 <= v <= 1000 for v in second["pick"]):
        row["why"] = f"no point on the 0-1000 scale in the closer answer: {second['said']!r}"
        return row
    row["second"] = second["pick"]
    row["pick"] = [round(v, 1) for v in from_cut(camera, frame, second["pick"], cut, on="upright")]
    return row


def _eye_picture(rows: dict, label: str, output: Path) -> str:
    """Each camera's cut-out with the model's second pick (red ring) and its first (yellow cross), side by side."""
    import io
    from PIL import Image, ImageDraw
    tiles = []
    for camera, row in rows.items():
        if not row.get("_cut_jpeg"):
            continue
        tile = Image.open(io.BytesIO(row["_cut_jpeg"])).convert("RGB")
        draw_ = ImageDraw.Draw(tile)
        x0, y0, side = row["cut"]
        scale = tile.width / side
        if row.get("first"):
            fx = (row["first"][0] / 1000 * row["_whole"][0] - x0) * scale
            fy = (row["first"][1] / 1000 * row["_whole"][1] - y0) * scale
            draw_.line([(fx - 12, fy), (fx + 12, fy)], fill=(255, 220, 0), width=3)
            draw_.line([(fx, fy - 12), (fx, fy + 12)], fill=(255, 220, 0), width=3)
        if row.get("second"):
            sx, sy = row["second"][0] / 1000 * tile.width, row["second"][1] / 1000 * tile.height
            draw_.ellipse([sx - 14, sy - 14, sx + 14, sy + 14], outline=(255, 0, 0), width=3)
        caption = f"{camera} - {label}: red = second look, yellow = first"
        draw_.rectangle([0, 0, tile.width, 26], fill=(0, 0, 0))
        draw_.text((8, 6), caption, fill=(255, 255, 255))
        tiles.append(tile)
    if not tiles:
        return ""
    sheet = Image.new("RGB", (sum(t.width for t in tiles), max(t.height for t in tiles)), (0, 0, 0))
    x = 0
    for tile in tiles:
        sheet.paste(tile, (x, 0))
        x += tile.width
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, "JPEG", quality=85)
    return str(output)


def _eye_folder(save_to) -> Path:
    if save_to:
        return Path(save_to)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = _hub() / "state" / "analysis" / "eye" / stamp
    try:
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    except OSError:                                     # a sandboxed run: only its own folder is writable
        return Path.cwd() / f"eye_{stamp}"


def point_by_eye(arm_name: str, thing: str, cameras: list[str] | None = None, model: str | None = None,
                 frames: dict | None = None, also: str | None = None, near_m=None, save_to=None) -> dict:
    """Where a thing is, in the arm's frame, from a model's own eye in two cameras - no SAM 3. In one call, the way
    that measured best on 2026-12-09: each camera's picture upright, the centre of `thing` asked for in the same
    words in every camera, then once more on a 320 px square around that answer blown up to 768; the picks go back
    to the whole picture and into rays by arithmetic, never by the model.

    Why one call: the same steps done by an agent tool by tool came out 5-11 mm from SAM 3's point for a lying
    cap, done by a script 0.9-2.1 mm (Qwen3.8 and Gemma-4 31B alike), with the jaws leaving about 5 mm. The agent
    runs named a different part in each camera, took third and fourth looks, or sent picks in the cut-out's pixels.

    thing: the thing itself in plain words, as it looks ("the blue screw cap of the 50 mL tube lying on its side");
    "the centre of" is put in front of it here. model: a site.json local_models entry (default: the model this run
    is, else the lab's local_model). also: a second entry asked the same, served elsewhere (the RTX PRO 6000 serves
    one model at a time): its point and how far it is from the first (`second_opinion.apart_mm`) - two models that
    land within the jaws' 5 mm of each other is a check ray_gap_mm cannot give, which says only that one model's two
    picks agree. near_m: a rough place, to say how far the point is from it (nothing is chosen by it).

    Returns ok, point_m, ray_gap_mm (over 8 mm: the picks are not of the same thing - ok False), one_look (the point
    from the first picks alone), cameras (first, second, cut, pick, seconds), model, picture (each camera's cut-out
    with both picks drawn: look at it before closing on the point). Nothing moves."""
    import concurrent.futures
    conf = eye_model(model)
    confs = [conf]
    second = None
    if also:
        second = eye_model(also)
        if (second.get("base_url"), second.get("model")) == (conf.get("base_url"), conf.get("model")):
            second, also = None, None                   # the same server and model: no second opinion to be had
        else:
            confs.append(second)
    frames = frames or scene(cameras or cameras_for(arm_name))
    names = list(frames)
    if len(names) < 2:
        return {"ok": False, "by": "eye", "thing": thing, "cameras": {c: {} for c in names},
                "why": f"a point needs two cameras calibrated for {arm_name}; there are {names or 'none'}"}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(names) * len(confs)) as pool:
        jobs = {(k, camera): pool.submit(_two_looks, c, camera, frames[camera], thing)
                for k, c in enumerate(confs) for camera in names}
        done = {key: _settled(job) for key, job in jobs.items()}
    label = conf.get("label") or conf.get("model")
    folder = _eye_folder(save_to)
    results = []
    for k, c in enumerate(confs):
        rows = {camera: done[(k, camera)] for camera in names}
        out = {"ok": False, "by": "eye", "thing": thing, "model": c.get("label") or c.get("model"),
               "cameras": {camera: {key: v for key, v in row.items() if not key.startswith("_")}
                           for camera, row in rows.items()}}
        picks = {camera: row["pick"] for camera, row in rows.items() if row.get("pick")}
        firsts = {camera: row["first"] for camera, row in rows.items() if row.get("first") and "cut" in row}
        if len(firsts) >= 2:
            one = point_from_picks(arm_name, firsts, frames=frames, on="upright")
            out["one_look"] = {k_: one.get(k_) for k_ in ("point_m", "ray_gap_mm")}
        if len(picks) < 2:
            out["why"] = "a point needs the thing picked in two cameras: " + "; ".join(
                f"{camera}: {row.get('why') or 'no pick'}" for camera, row in rows.items() if not row.get("pick"))
        else:
            got = point_from_picks(arm_name, picks, frames=frames, on="upright")
            out.update({k_: got[k_] for k_ in ("ok", "point_m", "ray_gap_mm", "why") if k_ in got})
            if out.get("one_look", {}).get("point_m"):
                out["second_look_moved_mm"] = round(float(np.linalg.norm(
                    np.subtract(out["point_m"], out["one_look"]["point_m"]))) * 1000, 1)
            if near_m is not None:
                out["from_given_mm"] = round(float(np.linalg.norm(np.subtract(out["point_m"], near_m))) * 1000, 1)
        tag = "" if k == 0 else "_also"
        out["picture"] = _eye_picture(rows, out["model"], folder / f"eye{tag}.jpg") or None
        results.append(out)
    main = results[0]
    if second is not None:
        other = results[1]
        opinion = {k_: other.get(k_) for k_ in ("ok", "model", "point_m", "ray_gap_mm", "why", "picture") if k_ in other}
        if main.get("point_m") and other.get("point_m"):
            opinion["apart_mm"] = round(float(np.linalg.norm(np.subtract(main["point_m"], other["point_m"]))) * 1000, 1)
        main["second_opinion"] = opinion
    stale = withdrawn(names, arm_name)
    if stale:
        main["calibration_withdrawn"] = stale
    try:
        import json as _json
        (folder / "eye.json").write_text(_json.dumps(results, indent=1))
    except OSError:
        pass
    return main


def _settled(job) -> dict:
    try:
        return job.result()
    except Exception as exc:                            # noqa: BLE001 - one camera's question failing leaves the other's
        return {"why": f"{type(exc).__name__}: {str(exc)[:200]}"}


def find_point(arm_name: str, thing: str, near_m=None, cameras: list[str] | None = None,
               sam_words: str | None = None, within_m: float = 0.05, model: str | None = None,
               frames: dict | None = None, save_to=None) -> dict:
    """Where a thing is, in the arm's frame, by the surest way there is now: SAM 3 (point_of) when a rough place is
    known and SAM finds the thing near it in two cameras; otherwise the model's eye (point_by_eye). `by` says which
    ("sam" or "eye") and `sam` why SAM was not used. SAM's point is the one the bench's grips were made on; the eye's
    is usually within the jaws' 5 mm of it and not always (2026-12-09: 0.9-8.3 mm), so look at `picture` first.

    thing: the eye's words ("the blue screw cap of the 50 mL tube standing in the rack"); sam_words: SAM's, short
    ("blue cap"; default: thing)."""
    frames = frames or scene(cameras or cameras_for(arm_name))
    why = "no rough place was given (near_m), so SAM 3 had nothing to choose among its masks by"
    if near_m is not None:
        try:
            sam = point_of(arm_name, sam_words or thing, near_m, frames=frames, within_m=within_m)
        except Exception as exc:                        # noqa: BLE001 - SAM not served: the eye remains
            sam = {"ok": False, "why": f"SAM 3: {type(exc).__name__}: {str(exc)[:160]}"}
        if sam.get("ok"):
            return {**sam, "by": "sam"}
        why = sam.get("why") or "SAM 3 found nothing"
    got = point_by_eye(arm_name, thing, frames=frames, model=model, near_m=near_m, save_to=save_to)
    got["sam"] = why
    return got


def ends_by_eye(arm_name: str, ends, cameras: list[str] | None = None, model: str | None = None,
                frames: dict | None = None, height_m: float | None = None, save_to=None) -> dict:
    """The two ends of a long thing lying on the table, by the model's eye in two cameras (point_by_eye once per
    end, on the same pictures), for a thing SAM 3 cannot mark: the result has marks()' shape, so a body grasp built
    on a mark takes it as it is - point_m (the middle), ends_m, length_m, radius_m.

    Why: on 2026-12-10 SAM 3 found no clear 50 mL tube on either table by any words ("tube", "plastic tube",
    "50 mL tube", "conical tube", ...), only its blue cap. Qwen3.8's eye on the left table put the cap 1 mm from
    SAM's cap and the far end 105 mm from it (a 50 mL tube is about 105 mm from its cap's centre to its far end);
    asked for "the middle" directly it was 15 mm off in the camera that sees the tube end-on, so the middle here
    is the two ends' midpoint, not a third question.

    ends: two descriptions, each of one end in plain words as it looks, naming the whole thing again
    ("the blue screw cap of the clear 50 mL tube lying on its side", "the far end of the clear 50 mL tube lying on
    its side, away from its blue cap"). An end's point is where the eye sees it: the top of a round end, a few cm
    up. height_m: the body's middle above the table (a lying 50 mL tube: 0.014); given, point_m is put at that
    height over the same table spot, as marks() puts its points. Nothing moves; look at `pictures` first.

    One camera (cameras=[name]) with height_m: each end is that camera's two looks met with the plane height_m
    above the table (point_on_table), for a thing only one camera sees well - 2026-12-10 an uncapped clear tube on
    the right table was a faint smear in head and plain in phone5, and head's pick of its tip landed on a flask."""
    import concurrent.futures
    ends = list(ends)
    if len(ends) != 2:
        raise ValueError("ends: two descriptions, one for each end")
    frames = frames or scene(cameras or cameras_for(arm_name))
    folder = _eye_folder(save_to)
    if len(frames) == 1:
        if height_m is None:
            raise ValueError("one camera places a point only on a known plane: give height_m")
        one = lambda i, words: _end_on_table(arm_name, words, frames, model, float(height_m), folder / f"end{i}")
    else:
        one = lambda i, words: point_by_eye(arm_name, words, frames=frames, model=model, save_to=folder / f"end{i}")
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(one, i, words) for i, words in enumerate(ends)]
        got = [_settled(job) for job in jobs]
    out = {"ok": False, "by": "eye", "ends": ends, "model": got[0].get("model") or got[1].get("model"),
           "each": [{k: g.get(k) for k in ("ok", "point_m", "ray_gap_mm", "grazing_deg", "second_look_moved_mm", "why", "picture")
                     if k in g} for g in got],
           "pictures": [g.get("picture") for g in got]}
    if not all(g.get("ok") for g in got):
        out["why"] = "; ".join(f"end {i} ({ends[i]!r}): {g.get('why') or 'no point'}" for i, g in enumerate(got)
                               if not g.get("ok"))
        return out
    a, b = (np.asarray(g["point_m"], float) for g in got)
    middle = (a + b) / 2
    out.update(ok=True, ends_m=[a.round(5).tolist(), b.round(5).tolist()],
               length_m=round(float(np.linalg.norm(b - a)), 4),
               ray_gap_mm=max((float(g["ray_gap_mm"]) for g in got if g.get("ray_gap_mm") is not None), default=None))
    if any(g.get("grazing_deg") is not None for g in got):
        out["grazing_deg"] = min(float(g.get("grazing_deg") or 90) for g in got)
    try:
        _hub()
        from hub.calibrate_tip import TableFrame
        from hub.motion import Arm
        tf = TableFrame(Arm(arm_name))
        f, l, h = (float(v) for v in tf.table(middle))
        if height_m is not None:
            middle, h = np.asarray(tf.robot(f, l, float(height_m)), float), float(height_m)
        out["table_m"] = [round(f, 4), round(l, 4), round(h, 4)]
        out["ends_table_m"] = [[round(float(v), 4) for v in tf.table(p)] for p in (a, b)]
        out["radius_m"] = round(float(np.hypot(f, l)), 4)
    except Exception as exc:                            # noqa: BLE001 - no table frame: the arm-frame points stand
        out["table_frame"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    out["point_m"] = np.asarray(middle, float).round(5).tolist()
    out["mark"] = {"point_m": out["point_m"], "ends_m": out["ends_m"]}
    try:
        import json as _json
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "ends.json").write_text(_json.dumps(out, indent=1))
    except OSError:
        pass
    return out


def point_on_plane_by_eye(arm_name: str, thing: str, camera: str, height_m: float, model: str | None = None,
                          frame=None, save_to=None) -> dict:
    """ONE camera's two looks at a thing whose height above the table is known, met with that plane: point_by_eye's
    answer shape, with `table_m` and `grazing_deg`. For things that look alike - an empty hole among identical holes
    - two cameras pick different ones (2026-12-10, Gemma: an empty microtube-rack hole by eye in front and side
    agreed in 3 of 96 calls, its rays 15-50 mm apart, one or two holes); one camera cannot disagree with itself.
    Measure the plane's height once by point_by_eye on something both cameras tell apart (a corner of the rack).
    The camera that sees the thing most steeply is best: below ~15 deg grazing, 1 cm of height moves it 4 cm."""
    frames = {camera: frame} if frame is not None else scene([camera])
    out = _end_on_table(arm_name, thing, frames, model, height_m, _eye_folder(save_to))
    if out.get("point_m"):
        from hub.calibrate_tip import TableFrame
        from hub.motion import Arm
        out["table_m"] = [round(float(v), 3) for v in TableFrame(Arm(arm_name)).table(out["point_m"])]
    return out


CORNERS = ("top-left", "top-right", "bottom-right", "bottom-left")


def rack_holes(arm_name: str, rack: str, rows: int, cols: int, camera: str, height_m: float,
               model: str | None = None, frame=None, save_to=None) -> dict:
    """Every hole of a rack, from its four corner holes picked in ONE camera, met with the rack's top plane
    (height_m above the table). Holes all look alike: asked for "the empty hole next to the tube", two cameras
    picked the same hole 3 times in 96 and one camera picked the tube itself (2026-12-10, Gemma-4 31B and Qwen3.8 on
    the yellow microtube rack). A corner hole is unlike the others, and in one picture "top-left" means one thing.

    rows x cols: the rack's holes across its short side and along its long side (the yellow microtube rack: 5 x 16).
    height_m: the rack's top face above the table, measured once (point_by_eye of a corner of the rack in two
    cameras: 27-30 mm for the yellow rack after the 12-10 recalibration).

    Returns ok, holes ([row, col, point_m]; row 0 / col 0 is the top-left corner hole as `camera` shows it), the
    corners, pitch_mm along and across (the same for a square grid: if they differ by more than a few mm, a corner
    is off or rows/cols are wrong - `pitch_check` says so), and each corner's picture. Nothing moves."""
    folder = _eye_folder(save_to)
    frame = frame if frame is not None else scene([camera])[camera]
    corners, pictures = {}, {}
    for name in CORNERS:
        thing = (f"the hole at the {name} corner of {rack}, as this picture shows it - the corner hole itself, "
                 f"not the rack's outer edge")
        got = point_on_plane_by_eye(arm_name, thing, camera, height_m, model=model, frame=frame,
                                    save_to=folder / name)
        pictures[name] = got.get("picture")
        if not got.get("point_m"):
            return {"ok": False, "corners": corners, "pictures": pictures,
                    "why": f"the {name} corner hole: {got.get('why') or 'no point'}"}
        corners[name] = np.asarray(got["point_m"], float)
    tl, tr, br, bl = (corners[n] for n in CORNERS)
    across_top, across_left = np.linalg.norm(tr - tl) + np.linalg.norm(br - bl), np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)
    along_top = across_top >= across_left                 # the picture's top edge is the rack's long side
    holes = []
    for i in range(rows):
        for j in range(cols):
            u, v = (j / max(cols - 1, 1), i / max(rows - 1, 1)) if along_top else (i / max(rows - 1, 1), j / max(cols - 1, 1))
            point = (1 - u) * (1 - v) * tl + u * (1 - v) * tr + u * v * br + (1 - u) * v * bl
            holes.append([i, j, [round(float(x), 5) for x in point]])
    long_m, short_m = (across_top, across_left) if along_top else (across_left, across_top)
    pitch = {"along": round(long_m / 2 / max(cols - 1, 1) * 1000, 1), "across": round(short_m / 2 / max(rows - 1, 1) * 1000, 1)}
    out = {"ok": True, "rack": rack, "rows": rows, "cols": cols, "camera": camera, "height_m": height_m,
           "holes": holes, "corners": {n: [round(float(x), 5) for x in corners[n]] for n in CORNERS},
           "pitch_mm": pitch, "long_side": "top and bottom" if along_top else "left and right", "pictures": pictures}
    if abs(pitch["along"] - pitch["across"]) > 0.15 * max(pitch.values()):
        out["pitch_check"] = (f"the pitch along ({pitch['along']} mm) and across ({pitch['across']} mm) differ: a corner "
                              f"is off (open its picture) or the rack is not {rows} x {cols}")
    stale = withdrawn([camera], arm_name)
    if stale:
        out["calibration_withdrawn"] = stale
    return out


def nearest_hole(holes: list, point_m) -> dict:
    """The hole of rack_holes()'s list nearest to a point (only its place on the table counts, not its height):
    the hole a standing tube is in, from its top rim."""
    p = np.asarray(point_m, float)[:2]
    row, col, at = min(holes, key=lambda h: float(np.linalg.norm(np.asarray(h[2], float)[:2] - p)))
    return {"row": row, "col": col, "point_m": at,
            "off_mm": round(float(np.linalg.norm(np.asarray(at, float)[:2] - p)) * 1000, 1)}


def _end_on_table(arm_name: str, thing: str, frames: dict, model, height_m: float, folder: Path) -> dict:
    """One camera's two looks at `thing`, met with the plane height_m above the table: point_by_eye's answer shape."""
    conf = eye_model(model)
    (camera, frame), = frames.items()
    row = _two_looks(conf, camera, frame, thing)
    out = {"ok": False, "by": "eye", "thing": thing, "model": conf.get("label") or conf.get("model"),
           "cameras": {camera: {k: v for k, v in row.items() if not k.startswith("_")}}}
    out["picture"] = _eye_picture({camera: row}, out["model"], folder / "eye.jpg") or None
    if not row.get("pick"):
        out["why"] = f"{camera}: {row.get('why') or 'no pick'}"
        return out
    got = point_on_table(arm_name, camera, row["pick"], height_m, frame=frame, on="upright")
    out.update({k: got[k] for k in ("ok", "point_m", "grazing_deg", "why") if k in got})
    stale = withdrawn([camera], arm_name)
    if stale:
        out["calibration_withdrawn"] = stale
    return out


def draw(seen: dict, now: dict, output: str | Path, half_px: int = 120) -> str:
    """A picture for a person or an agent to check the finding: per camera a crop around the fingers' end, with
    where kinematics puts it (yellow cross) and where it was found (red ring)."""
    import cv2
    tiles = []
    for camera, row in seen["cameras"].items():
        frame = now.get(camera)
        if frame is None or "expected_pixel" not in row:
            continue
        image = cv2.cvtColor(frame.rgb.copy(), cv2.COLOR_RGB2BGR)
        ex, ey = (int(round(v)) for v in row["expected_pixel"])
        cv2.drawMarker(image, (ex, ey), (0, 255, 255), cv2.MARKER_CROSS, 18, 2)
        if "pixel" in row:
            cv2.circle(image, tuple(int(round(v)) for v in row["pixel"]), 7, (0, 0, 255), 2)
        h, w = image.shape[:2]
        x0, y0 = max(0, min(w - 2 * half_px, ex - half_px)), max(0, min(h - 2 * half_px, ey - half_px))
        tile = cv2.resize(image[y0:y0 + 2 * half_px, x0:x0 + 2 * half_px], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        label = f"{camera}: " + (f"{row['from_expected_px']:.0f} px from kinematics" if "pixel" in row else "not seen")
        cv2.putText(tile, label, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4)
        cv2.putText(tile, label, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        tiles.append(tile)
    if not tiles:
        return ""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output), np.hstack(tiles))
    return str(output)
