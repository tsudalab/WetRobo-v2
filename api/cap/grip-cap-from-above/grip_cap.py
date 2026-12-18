"""Grip a cap from straight above, as one fixed step whose result is measured: where the fingertips met the
cap's top, whether they came down past it, and where the jaws stopped.

    grip(arm, cap_top_m, cap_diameter_mm)       touch the top, open, come down around the cap, close; the verdict
    release(arm)                                open and back up: the scene is as it was
    practise(arm, cap_top_m, cap_diameter_mm)   the drill (tasks/drill): grip and release n times, counted

The cap's place sideways comes from the cameras (two views triangulated: about a centimetre). Its height
does not: closed fingertips are lowered onto it (contact/touch-height) and the grip depth is counted from
that touch, so the 2026-12-01 failure (pinched at the edge of the cap, the height a camera's) cannot recur
from height. What the cameras' centimetre does to the sideways aim shows as a fingertip landing on the cap:
the descent around it is watched the same way and reported as `blocked`, not forced.

Straight down is not always possible above the cap: a Piper's fingertips point straight down only up to
about 11-12 cm above the table, so the hover over a standing 50 mL tube (cap top at 11 cm) has no pose
(2026-12-07, arm2: "Position-axis goal unreachable" before anything moved). The step then leans the gripper
outward by the smallest angle move/top-down-reach says reaches from the grip depth to 2 cm above the hover,
keeps that lean from the hover to the close, and says so in `lean_deg` (10 degrees for that tube). A leaning
grip holds and lifts; it does not unscrew.

Sideways the cameras are not good enough by themselves: a point from two cameras, sent to the arm, was a cap
radius beside the cap on the first run with the lean (2026-12-07: the closed fingertips pressed on the rim,
the free-standing tube fell, the jaws closed on nothing), and 2-4 cm beside it in the agents' own attempts
(12-06, 12-07). So at the hover the step looks where the same cameras see the closed fingertips
(see/tip-in-cameras) and moves until they see them over the cap's point, before anything is touched: the
cameras' error is the same for the fingers and for the cap, and cancels. `aim` in the result says what it
found and how far it moved.

Written 2026-12-05 with no capped tube in any arm's reach (move/top-down-reach).
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DEPTH_M = 0.012            # fingertips this far below the cap's top when they close (a 50 mL tube's cap is 15 mm tall)
OPEN_BEYOND_M = 0.014      # jaws this much wider than the cap on the way down
HOVER_M = 0.025            # closed fingertips this far above the cap's expected top before the touch
APPROACH_CORRECT_MM = 3.0   # grip_camera_height: an approach that ended farther than this from its goal is corrected (move_to)
SIZE_TOLERANCE_M = 0.005   # the jaws stopping within this of the cap's diameter (as the jaws read it) = on the cap
JAWS_READ_WIDER_M = 0.0045 # a Piper's jaw width on a 34 mm 50 mL cap reads 37.9-39.8 mm (2026-12-06 four grips that
                           # turned the cap, 12-07 the grip this step let go of as "+6 mm from the cap's diameter")
HEADROOM_M = 0.02          # a lean is chosen to reach this far above the hover too: the cameras' centimetre in
                           # height, and room to lift what was gripped (at the hover's edge joint 5 is on its stop)


def _hub() -> Path:
    root = next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file())
    for path in (root, root / "api" / "contact" / "touch-height", root / "api" / "move" / "top-down-reach",
                 root / "api" / "tasks" / "drill", root / "api" / "see" / "tip-in-cameras",
                 root / "api" / "see" / "wrist-views"):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    return root


def _up(arm) -> np.ndarray:
    up = np.asarray((arm.profile.get("frame") or {}).get("vertical_m", [0.0, 0.0, 1.0]), float)
    return up / np.linalg.norm(up)


def _to(arm, flange_m, tolerance_m=0.002, pointing=None):
    pointing = -_up(arm) if pointing is None else np.asarray(pointing, float)
    return arm.move_to(np.asarray(flange_m, float), tolerance_m=tolerance_m, passes=4, tool_axis=pointing,
                       solver="position_axis")


def wrist_camera(arm) -> str | None:
    """The name of the camera on this arm's hand (devices.json "wrist_of"), or None when it has none."""
    try:
        _hub()
        from hub import registry
        return next((c["name"] for c in registry.devices()["cameras"].values()
                     if c.get("wrist_of") == getattr(arm, "name", arm)), None)
    except Exception:                                   # noqa: BLE001 - no registry here: no camera to name
        return None


def wrist_frame_age_s(arm) -> float | None:
    """How long ago the last picture from this arm's wrist camera arrived (state/frames/<camera>.json); None when
    the arm has no wrist camera, or none has ever arrived.

    A camera knocked off the wrist keeps its entry in devices.json and goes on being asked for pictures: only the
    age of its last frame says that it stopped. 2026-12-11, the flask test: arm1 lost its finger pads and its wrist
    camera during the run, every later look was quietly short of that view, and the hold could not be read from
    pictures at all (the operator, watching the video, saw the body held where the run read "not held")."""
    import json as _json
    camera = wrist_camera(arm)
    if camera is None:
        return None
    try:
        meta = _json.loads((_hub() / "state" / "frames" / f"{camera}.json").read_text())
        return max(0.0, time.time() - float(meta["unix_s"]))
    except Exception:                                   # noqa: BLE001 - no frame file, no hub, no time in it
        return None


def wrist_picture(arm, tag: str, wait_s: float = 12.0) -> str | None:
    """A fresh picture from this arm's own wrist camera (taken after this call), with the line the pads close on,
    the fingertips' marks for the present opening and the 10 mm scale drawn on it (see/wrist-views); its path,
    or None when the arm has no wrist camera or no new frame came. For whoever runs the step to look at: the
    wrist camera sees how the fingers stand to the cap where the fixed cameras cannot (operator, 2026-12-08:
    「Wristカメラちゃんと使ってる？」). None is not nothing to say: a caller that decides from pictures should say
    which view was missing and why (`wrist_frame_age_s`), not go on with a look one view short."""
    import json as _json
    import shutil
    root = _hub()
    try:
        import wristview
        camera = wrist_camera(arm)
        if camera is None:
            return None
        since, meta = time.time(), root / "state" / "frames" / f"{camera}.json"
        while time.time() - since < wait_s:
            try:
                if _json.loads(meta.read_text()).get("unix_s", 0) > since + 0.3:
                    break
            except (OSError, ValueError):
                pass
            time.sleep(0.3)
        else:
            return None
        out_dir = root / "state" / "analysis" / "grip_cap" / time.strftime("%Y%m%d")
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{time.strftime('%H%M%S')}-{arm.name}-{tag}.jpg"
        shutil.copy(root / "state" / "frames" / f"{camera}.jpg", path)
        wristview.draw(path, camera, arm.name)
        return str(path)
    except Exception:                                   # noqa: BLE001 - a picture is never in the way of the step
        return None


def lean_that_reaches(arm_name: str, tip_points_m) -> float | None:
    """The smallest lean (degrees outward from straight down) at which move/top-down-reach has the fingertips
    reach every one of these points; 0.0 when straight down does. None when no tabulated lean does, or the
    arm has no reach table: the caller then goes straight down and the planner says what it finds."""
    _hub()
    try:
        import top_down_reach
        for lean in top_down_reach.LEANS_DEG:
            if all(top_down_reach.where(arm_name, p, lean).get("inside") for p in tip_points_m):
                return float(lean)
    except Exception:                                   # noqa: BLE001 - no table: no answer
        return None
    return None


def pointing(arm, over_m, lean_deg: float) -> np.ndarray:
    """Where the gripper points for a lean over this point: straight down turned outward (away from the
    arm's base axis) by lean_deg - the direction move/top-down-reach tabulated."""
    up = _up(arm)
    if not lean_deg:
        return -up
    _hub()
    import top_down_reach
    flat = np.asarray(over_m, float) - np.asarray(top_down_reach.frame(arm.name)["axis_on_table_m"], float)
    flat = flat - up * float(flat @ up)
    outward = flat / np.linalg.norm(flat)
    return -up * np.cos(np.radians(lean_deg)) + outward * np.sin(np.radians(lean_deg))


def aim_by_cameras(arm, before: dict, over_m, aim, rounds: int = 2, close_enough_m: float = 0.003) -> dict:
    """At the hover: move sideways until the cameras of `before` (see/tip-in-cameras scene(), taken when the
    hand was elsewhere) see the closed fingers' end over `over_m`. Returns what was seen each round and the
    total sideways move; `corrected` False with `why` when the fingers' end was not found in two cameras (the
    hover is then left as kinematics put it)."""
    import tip_in_cameras
    out = {"cameras": sorted(before), "rounds": [], "moved_mm": 0.0, "corrected": False}
    for _ in range(rounds):
        seen = tip_in_cameras.toward(arm, before, over_m, up=_up(arm))
        row = {k: seen.get(k) for k in ("ok", "why", "sideways_mm", "ray_gap_mm", "off_mm") if seen.get(k) is not None}
        row["found_in"] = sorted(c for c, r in seen["cameras"].items() if "pixel" in r)
        out["rounds"].append(row)
        if not seen["ok"]:
            out["why"] = seen.get("why")
            break
        out["corrected"] = True
        out["left_mm"] = seen["sideways_mm"]
        if seen["sideways_mm"] <= close_enough_m * 1000:
            break
        _to(arm, np.asarray(arm.ee(), float) + np.asarray(seen["step_m"], float), pointing=aim)
        out["moved_mm"] = round(out["moved_mm"] + seen["sideways_mm"], 1)
    return out


def grip(arm, cap_top_m, cap_diameter_mm: float, *, depth_m: float = DEPTH_M, effort_mNm: float | None = None,
         lean_deg: float | None = None, cameras=False, review=None) -> dict:
    """Touch the cap's top with closed fingertips, open, come down around the cap, close; say what was measured.

    cap_top_m: the centre of the cap's top in the robot frame, from the cameras (its height may be a
    centimetre off; the touch replaces it). The wrist's roll is left as it is: turn it first if the jaws
    must close in a particular direction. Returns `ok` (the hub says the jaws hold something, at the depth
    asked; `width_note` when the width is not a cap's) and each measurement; when not ok, `why`, with the arm backed up above the cap, gripper open.
    The step refuses nothing beforehand: `reach` is move/top-down-reach's answer for this point, kept for
    the reader when the planner then finds no way down.

    lean_deg: None lets the step choose - straight down when the grip depth and 2 cm above the hover are
    both reached so, else the smallest lean that reaches both (`lean_deg` in the result; 0 with no reach
    table). Give 0 to insist on straight down (unscrewing), or a lean to use.

    cameras: off by default. Given (a list, or True for every camera that can place for this arm), the step
    moves at the hover until those cameras see the closed fingertips over the point (`aim` in the result).
    Not yet to be trusted: on 2026-12-07 over the rack tube it moved 13.5 mm and a fingertip then landed on
    the cap, where without it, from SAM 3's point, the jaws had closed around the cap (39.8 mm) - the fingers'
    end it finds is 16-20 mm from kinematics every time, more than the cameras' calibration allows. The fingers are found against pictures of the place without the hand: taken where the arm
    is when grip() is called, or - when the hand there is in the way in a camera, as at the working pose in
    front of the arm - with the arm folded first (`aim["folded_for_pictures"]`; a park and a go_zero, about two
    minutes). cameras=False leaves the hover as kinematics put it.
    """
    _hub()
    import touch_height
    up, tip = _up(arm), float(arm.profile["tool"]["jaw_tip_link6_m"][2])
    top = np.asarray(cap_top_m, float)
    widest = float(arm.profile.get("gripper", {}).get("max_opening_m", 0.07))
    out = {"ok": False, "arm": arm.name, "cap_diameter_mm": cap_diameter_mm, "depth_mm": depth_m * 1000}
    try:
        import top_down_reach
        out["reach"] = {k: v for k, v in top_down_reach.where(arm.name, top - up * depth_m).items()
                        if k in ("inside", "radius_m", "r_min_m", "r_max_m", "move", "height_above_table_m")}
    except Exception as exc:                            # noqa: BLE001 - an arm without a reach table still grips
        out["reach"] = {"unknown": f"{type(exc).__name__}: {str(exc)[:120]}"}
    if lean_deg is None:
        lean_deg = lean_that_reaches(arm.name, [top + up * (HOVER_M + HEADROOM_M), top - up * depth_m]) or 0.0
    aim = pointing(arm, top, lean_deg)
    out["lean_deg"] = float(lean_deg)
    if lean_deg:
        out["lean_note"] = "the gripper leans outward by this much from the hover to the close: it holds and lifts, it does not unscrew"
    before, folded_for_pictures = None, False
    if cameras:
        try:
            import tip_in_cameras
            names = list(cameras) if cameras is not True else tip_in_cameras.cameras_for(arm.name)
            before = tip_in_cameras.scene(names, arm=arm) if len(names) >= 2 else None
            if before is None:
                out["aim"] = {"corrected": False, "why": f"{len(names)} camera(s) can place for {arm.name}; two are needed"}
            elif any(tip_in_cameras.in_the_way(before, arm.name, top + up * HOVER_M, aim).values()):
                # the hand here covers, in a camera, the place the fingers' end will be looked for: the pictures
                # without the hand are taken with it folded at the base (2026-12-07: from the working pose's
                # pictures the end was found 17 cm away in phone5)
                arm.park()
                try:
                    # where the hand is in the way in both, a merged picture uses each where the other had the hand
                    # (12-07: over a tube nearer the base the folded hand was in the way too, in both cameras)
                    before = tip_in_cameras.background(before, tip_in_cameras.scene(names, arm=arm))
                    folded_for_pictures = True
                finally:
                    arm.go_zero()                       # back to the working pose whatever the pictures gave
        except Exception as exc:                        # noqa: BLE001 - no cameras: the hover is kinematics' alone
            out["aim"] = {"corrected": False, "why": f"{type(exc).__name__}: {str(exc)[:160]}"}
    if effort_mNm is not None:
        arm.grip_effort(effort_mNm)
    arm.grip(0.0)
    _to(arm, top + up * HOVER_M - aim * tip, pointing=aim)
    if before is not None:
        try:
            out["aim"] = {**aim_by_cameras(arm, before, top + up * HOVER_M, aim), "folded_for_pictures": folded_for_pictures}
        except Exception as exc:                        # noqa: BLE001 - the reason is part of the result
            out["aim"] = {"corrected": False, "why": f"{type(exc).__name__}: {str(exc)[:160]}"}
    out["wrist_at_hover"] = wrist_picture(arm, "hover")  # where the cap is under the closed fingertips before the touch
    if review is not None:
        review("hover", arm, out)
    touch = touch_height.measure(arm, HOVER_M + 0.02)
    out["touch"] = {k: touch.get(k) for k in ("touched", "descended_mm", "stopped", "note")}
    if not touch["touched"]:
        out["why"] = "the closed fingertips met nothing where the cap's top should be"
        return out
    touched_flange_up = touch["touch"]["flange_up_m"]
    out["wrist_at_touch"] = wrist_picture(arm, "touch")   # closed fingertips just above the cap's top: their marks
    out["cap_top_tip_up_m"] = touch["touch"]["tip_up_m"]  # should sit on the cap's top disc, near its middle
    out["cap_top_off_camera_mm"] = round((touch["touch"]["tip_up_m"] - float(top @ up)) * 1000, 1)
    here = arm.ee()
    above = here + up * (touched_flange_up + 0.02 - float(here @ up))
    _to(arm, above, pointing=aim)
    opened = arm.grip(min(1.0, (cap_diameter_mm / 1000 + OPEN_BEYOND_M) / widest))
    out["opened_mm"] = opened.get("jaw_width_mm")
    # Down around the cap, watched: a fingertip landing on the cap (the sideways aim off by more than the
    # clearance) shows as the fingertips no longer following, and the descent ends there.
    goal = above + up * (touched_flange_up - depth_m - float(above @ up))
    watch = touch_height.Follow(lambda q: float(np.asarray(arm.fk(q), float) @ up))
    with arm.watching(watch):
        arm.move_path([goal.tolist()], duration_s=max(2.0, (0.02 + depth_m) / touch_height.SPEED_M_S),
                      tool_axes=[aim.tolist()])
    time.sleep(0.3)
    reached_below_top = touched_flange_up - float(arm.ee() @ up)
    out["fingertips_below_top_mm"] = round(reached_below_top * 1000, 1)
    if watch.touch is not None or reached_below_top < depth_m - 0.004:
        out["why"] = (f"blocked {reached_below_top * 1000:.0f} mm below the cap's top (asked {depth_m * 1000:.0f}): a fingertip "
                      f"came down on the cap or on what stands beside it - the sideways aim, or the jaws' direction")
        release(arm)
        return out
    out["wrist_before_close"] = wrist_picture(arm, "before-close")   # the open fingertips' marks either side of the cap
    if review is not None:
        review("before_close", arm, out)
    closed = arm.grip(0.0)
    out["closed_mm"], out["jaws_say"] = closed.get("jaw_width_mm"), closed.get("grasp")
    out["holding_something"] = bool(closed.get("holding_something"))
    # The verdict is the hub's own (hub/motion.py grip: the jaws stopped well short of closed), as every agent's
    # grip that held was judged (Codex 12-06/07 turned caps it held at 37.9-39.8 mm). The width is reported, not
    # judged: this step's own comparison with the cap's diameter let go of a cap it held (12-07, 39.8 mm against
    # 34 +- 5). A width far from what a cap that wide reads is a note for the caller to look at.
    if out["holding_something"]:
        out["ok"] = True
        expected = cap_diameter_mm + JAWS_READ_WIDER_M * 1000
        off = (closed.get("jaw_width_mm") or 0.0) - expected
        if abs(off) > SIZE_TOLERANCE_M * 1000:
            out["width_note"] = (f"held at {closed.get('jaw_width_mm')} mm, {off:+.0f} mm from what a {cap_diameter_mm:.0f} mm "
                                 f"cap reads (about {expected:.0f} mm): look before lifting - it may be the rack's rim "
                                 f"or the tube below the cap")
        return out
    out["why"] = "the jaws closed on nothing"
    release(arm)
    return out


def release(arm, up_m: float = 0.03) -> dict:
    """Open and back straight up, the gripper pointing as it points now (a leaning grip backs up leaning:
    straight down may have no pose at that height): after it the scene is as it was before grip()."""
    up = _up(arm)
    widest = float(arm.profile.get("gripper", {}).get("max_opening_m", 0.07))
    before = arm.gripper()
    opened = arm.grip(min(1.0, before + 0.02 / widest + 0.1))
    moved = _to(arm, arm.ee() + up * up_m, tolerance_m=0.004, pointing=arm.tool_axis())
    return {"opened_mm": opened.get("jaw_width_mm"), "residual_mm": moved.get("residual_mm")}


def grip_camera_height(arm, cap_point_m, cap_diameter_mm, *, depth_m=0.012, review=None):
    """Open approach to a fresh stereo cap point when touch tilts a loose tube.

    Retains measured orientation through public Cartesian paths; the supplied
    point is a cap centroid, not a claimed touched top. Review both pads before
    closing. Added after arm4's 2026-12-08 touch tilted a rack tube undetected.
    """
    up, axis = _up(arm), np.asarray(arm.tool_axis(), float)
    tip = float(arm.profile['tool']['jaw_tip_link6_m'][2])
    cap = np.asarray(cap_point_m, float)
    hover = cap + up * HOVER_M - axis * tip
    goal = cap - up * depth_m - axis * tip
    out = {'arm': arm.name, 'height_source': 'stereo cap centroid', 'axis': axis.tolist(), 'ok': False}
    out['hover'] = arm.move_path([hover.tolist()], duration_s=3.0, preserve_rotation=True)
    widest = float(arm.profile.get('gripper', {}).get('max_opening_m', 0.07))
    out['opened'] = arm.grip(min(1.0, (cap_diameter_mm / 1000 + OPEN_BEYOND_M) / widest))
    if review:
        review('open_hover', arm, out)
    out['approach'] = arm.move_path([goal.tolist()], duration_s=3.0, preserve_rotation=True)
    # move_path streams once and does not correct where it ended. Low and far out the hand stops short: 2026-12-11
    # on the green rack (arm3, 36-40 cm out) every approach ended 7-8.5 mm above its goal with no contact, and the
    # jaws closed over the microtube's top, 7 times in a Qwen run and 4 in a Codex run (arm1, purple rack).
    # move_to's correcting passes end 2-3 mm from the same goals. A contact is left as it is.
    if out['approach'].get('residual_mm', 0) > APPROACH_CORRECT_MM and out['approach'].get('status') != 'contact':
        out['approach_corrected'] = _to(arm, goal, pointing=axis)
        out['approach']['residual_mm_after_correction'] = out['approach_corrected'].get('residual_mm')
    if review:
        review('before_close', arm, out)
    out.update(close_reviewed(arm))
    return out


def land_over(arm, tip_point_m, tries: int = 2, tolerance_m: float = 0.0015) -> list:
    """Put the FINGERTIPS on a point (not the flange), keeping the hand's current tool axis: move_to, measure where
    the tips ended, and go again from there. Returns one row per try: the miss by the arm's own numbers.

    move_path streams a path once and does not correct where it ends: far out over the left table it lands 4-8 mm
    from its goal (arm3, 2026-12-12), which is more than a microtube's clearance in an 11 mm hole and more than the
    distance from a row-0 hole to the rack's edge. Everything that has to arrive over a small thing - a tube to
    grip, a hole to lower into - is landed with this first."""
    up = _up(arm)
    tip = float(arm.profile['tool']['jaw_tip_link6_m'][2])
    goal = np.asarray(tip_point_m, float)
    rows = []
    for _ in range(max(1, int(tries))):
        axis = np.asarray(arm.tool_axis(), float)
        moved = _to(arm, goal - axis * tip, tolerance_m=tolerance_m, pointing=axis)
        miss = np.asarray(arm.ee(), float) + np.asarray(arm.tool_axis(), float) * tip - goal
        rows.append({'miss_mm': round(float(np.linalg.norm(miss)) * 1000, 1),
                     'across_mm': round(float(np.linalg.norm(miss - (miss @ up) * up)) * 1000, 1),
                     'residual_mm': moved.get('residual_mm')})
        if np.linalg.norm(miss) < tolerance_m:
            break
    return rows


def grip_landed(arm, tip_point_m, width_mm, *, depth_m=0.025, hover_m=HOVER_M, lands=2, review=None):
    """Grip from straight above with the fingertips put right over the point first: land the closed fingertips
    `hover_m` over it by move_to (which corrects where it ends; move_path does not), open, go straight down, close.

    2026-12-12, arm3, the microtube standing at the green rack's edge: grip_camera_height's open approach (move_path
    from its own hover) stopped on the tube's top 4 times in 4, 23-27 mm above its goal, with the hand as it was and
    turned 90 degrees; open jaws sent the same way to 8 mm over the tube's top had landed 4.9 mm aside, and 24 mm open
    jaws leave a 12 mm rim and its open lid about 6 mm a side. Landed by move_to first (2.6-3.0 mm by the arm's
    numbers) and then sent straight down (0.2 mm drift sideways), the jaws closed on the tube's rim at 10.1 mm.

    tip_point_m: where the fingertips go, in the arm's frame (tip-in-cameras' aim_m). depth_m: how far below it they
    close. width_mm: the object's width; the jaws open OPEN_BEYOND_M wider. Returns ok, holding_something,
    closed_mm, landed (each move_to's miss of the hover by the arm's own numbers), descent."""
    up = _up(arm)
    tip = float(arm.profile['tool']['jaw_tip_link6_m'][2])
    point = np.asarray(tip_point_m, float)
    out = {'arm': arm.name, 'ok': False}
    out['landed'] = land_over(arm, point + up * hover_m, tries=lands)
    widest = float(arm.profile.get('gripper', {}).get('max_opening_m', 0.07))
    out['opened'] = arm.grip(min(1.0, (width_mm / 1000 + OPEN_BEYOND_M) / widest))
    if review:
        review('open_hover', arm, out)
    axis = np.asarray(arm.tool_axis(), float)
    out['descent'] = arm.move_path([(point - up * depth_m - axis * tip).tolist()], duration_s=3.0,
                                   preserve_rotation=True)
    if review:
        review('before_close', arm, out)
    out.update(close_reviewed(arm))
    return out


def close_reviewed(arm):
    """Close at an already image-reviewed cap pose and retain the hub's verdict."""
    out = {'closed': arm.grip(0.0)}
    out['holding_something'] = bool(out['closed'].get('holding_something'))
    out['closed_mm'] = out['closed'].get('jaw_width_mm')
    out['ok'] = out['holding_something']
    return out


def practise(arm, cap_top_m, cap_diameter_mm: float, n: int = 10, *, name: str = "grip_cap_from_above",
             note: str | None = None, **options) -> dict:
    """The drill: grip the cap and let it go n times; a trial is ok when grip() is. The tube must not move
    between trials: after each release the cap is touched again by the next trial, and a cap top that
    has moved more than 3 mm in height ends the run (the scene is no longer the drill's)."""
    _hub()
    import drill
    tops: list[float] = []

    def trial(i):
        result = grip(arm, cap_top_m, cap_diameter_mm, **options)
        if "cap_top_tip_up_m" in result:
            tops.append(result["cap_top_tip_up_m"])
        return result

    def reset(i, result):
        if result.get("ok"):
            release(arm)
        if len(tops) > 1 and abs(tops[-1] - tops[0]) > 0.003:
            raise RuntimeError(f"the cap's top moved {(tops[-1] - tops[0]) * 1000:+.1f} mm since the first trial")

    return drill.run(name, trial, n, unit=HERE, arm=arm.name, reset=reset, note=note)
