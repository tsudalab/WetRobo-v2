"""Open or close a cap by turning it in place, stroke by stroke (operator, 2026-12-11; hub knowledge 432, 428).

Opening, while the other arm holds the body and this arm (the turner) holds the cap from above:

    1. turn the cap a little, in place (the turner's wrist; counter-clockwise seen from above opens);
    2. still gripping, lift a little (Arm.test_lift): the cap is off if the hand rose freely;
    3. look while it is up, then go back down to where it was - whether it came up or not;
    4. open the fingers just wider than the cap and turn the wrist back right there, without rising;
    5. grip again, and the next stroke.

Every lift ends on the table: a lift that came up is lowered again straight away, because what came up is as
often the whole container hanging from its cap as a freed cap (2026-12-11). Nothing is left in the air for a
person or a later step to put down.

Closing: the same strokes the other way, without lifting; when a stroke stops short (the cap is tight), the holder
lets go and the turner lifts once by the cap: closed if the body comes up with it.

Every stroke looks: each arm's wrist camera (with the pads' closing line, see/wrist-views) and the table's fixed
cameras, before and after, saved in `out`, with the stroke's times so the wrist microphones' recording (hub/recorder.py)
can be laid beside them. A view that did not come is named in the look ("none: <why>") instead of quietly leaving it
one picture short, and which wrist cameras are sending at all is written before the first move (`wrist_views`): on
2026-12-11 the holder's wrist camera came off during the flask test, every later look was blind on that side, and a
lift was read as "the holder does not hold the body" where the body was in fact held (the operator, watching the
video at 24:58: 「持ててたみたい。wristカメラ取れちゃったから分からなかったんだね」). A lift whose pictures are
incomplete now says so and says `held = None`, rather than passing the hand's height off as a verdict.

Whether the cap moved against the body is for the pictures to show: a ribbed cap looks the same turned, so no
picture score here claims it (12-11: Codex lifted a flask's cap after one 59 deg stroke, and the cap stayed on).
Nothing here refuses a move.

    import sys; sys.path.insert(0, "<hub>/api/cap/turn-in-place")     # or your workspace's cap/turn-in-place
    import turn_in_place as tip
    got = tip.open_in_place(turner, holder, cap_diameter_mm=34, camera="side", out="state/analysis/caps/run1")
    got = tip.close_in_place(turner, holder, cap_diameter_mm=34, camera="side", out=...)
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
# the hub this copy belongs to: the common tree (<hub>/api/cap/turn-in-place) or a member's working copy of it
ROOT = Path(os.environ.get("WETROBO_HUB") or next(
    (p for p in HERE.parents if (p / "hub" / "vision.py").is_file()), HERE.parents[2]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STROKE_DEG = 60.0          # one turn of the wrist (12-11 flask: -60 requested, 59.1 reached)
LIFT_MM = 12.0             # the lift that tells an opened cap from one still on its thread: above the ~10 mm that
                           # arm3 does not move at all (12-11 in the air: a 4 mm lift rose 0.0 mm)
CAME_UP_SHARE = 0.6        # risen this share of LIFT_MM: it came up
TURN_S = 4.0               # one stroke's smooth turn (12-11 flask: -60 deg in 4 s; the step-by-step roll took ~70 s)
OPEN_MARGIN_MM = 8.0       # the fingers open this much wider than the cap between strokes
MAX_STROKES = 12           # 720 deg: a 50 mL tube's cap and a culture flask's come off in under two turns
SHORT_DEG = 12.0           # closing: a stroke that ends this far short of its angle met a tight cap
EFFORT_MNM = 4000          # both arms squeeze this hard while a cap is turned: at the default 1000 a tube turned in
                           # the holder's fingers (2026-12-02), and a flask rose through them (2026-12-11)
WRIST_SILENT_S = 30.0      # wrist frames arrive about every 6 s here: nothing for this long means that camera is
                           # not sending at all - knocked off the wrist, unplugged, or its publisher stopped


def _up(arm) -> np.ndarray:
    up = np.asarray((arm.profile.get("frame") or {}).get("vertical_m", [0.0, 0.0, 1.0]), float)
    return up / np.linalg.norm(up)


def _jsonable(value):
    return json.loads(json.dumps(value, default=lambda v: v.tolist() if hasattr(v, "tolist") else str(v)))


def _grip_cap():
    sys.path.insert(0, str(ROOT / "api" / "cap" / "grip-cap-from-above"))
    import grip_cap
    return grip_cap


def _wrist_picture(arm, tag: str):
    """(path, why) for this arm's own wrist picture: the path and None, or None and the reason there is none."""
    try:
        path = _grip_cap().wrist_picture(arm, tag)
    except Exception as exc:                                        # noqa: BLE001 - a picture is never in the way
        return None, f"{type(exc).__name__}: {str(exc)[:120]}"
    return (path, None) if path else (None, _why_no_wrist_picture(arm))


def _wrist_status(arm) -> dict:
    """Is this arm's wrist camera sending at all? {"camera", "age_s", "sending"} (cap/grip-cap-from-above)."""
    got = {"camera": None, "age_s": None, "sending": False}
    try:
        grip_cap = _grip_cap()
        got["camera"] = grip_cap.wrist_camera(arm)
        if got["camera"] is None:
            return got
        age = grip_cap.wrist_frame_age_s(arm)
        got["age_s"] = None if age is None else round(float(age), 1)
        got["sending"] = age is not None and age <= WRIST_SILENT_S
    except Exception as exc:                                        # noqa: BLE001 - unknown is said, not raised
        got["why"] = f"{type(exc).__name__}: {str(exc)[:120]}"
    return got


def _why_no_wrist_picture(arm) -> str:
    status = _wrist_status(arm)
    if status.get("camera") is None:
        return f"{arm.name} has no wrist camera (devices.json 'wrist_of')"
    if status["age_s"] is None:
        return f"no frame has ever come from {status['camera']} - is the camera on {arm.name}'s wrist plugged in?"
    if not status["sending"]:
        return (f"{status['camera']} has sent nothing for {status['age_s']} s - is it still on {arm.name}'s wrist? "
                f"(2026-12-11: a wrist camera came off mid-run)")
    return f"no new frame from {status['camera']} while the picture was waited for"


def missing_views(pictures: dict) -> list:
    """The names in a look()'s pictures that came back without one ("none: ..."). A view that could not be taken
    is named here rather than left out of the look: on 2026-12-11 the holder's wrist camera came off during the
    run, its pictures were silently absent from every later look, and the lift was read as "the holder does not
    hold the body" when (the operator, watching the video at 24:58) the body was held."""
    return sorted(k for k, v in (pictures or {}).items() if isinstance(v, str) and v.startswith("none"))


def wrist_views(arms) -> dict:
    """Which of these arms' wrist cameras are sending pictures at all, before a run decides anything from them:
    {arm.name: {"camera", "age_s", "sending"}}. A camera off the wrist keeps its registry entry and simply stops
    sending, so only the age of its last frame tells."""
    return {arm.name: _wrist_status(arm) for arm in arms if arm is not None}


def look(arms, cameras, out: Path | None, tag: str) -> dict:
    """Fresh pictures: each arm's own wrist camera (taken after this call, the pads' line drawn on it) and the
    named fixed cameras, saved in `out`. {name: path}, with "none: <why>" for a view that did not come - every
    arm and camera asked for is in the answer, so a look that is a view short says so (`missing_views`)."""
    if out is None:
        return {}
    out.mkdir(parents=True, exist_ok=True)
    got = {}
    for arm in arms:
        if arm is None:
            continue
        path, why = _wrist_picture(arm, tag)
        if path:
            try:
                target = out / f"{tag}-{arm.name}-wrist.jpg"
                target.write_bytes(Path(path).read_bytes())
                got[f"{arm.name}_wrist"] = str(target)
            except Exception as exc:                                # noqa: BLE001 - a picture missing is said
                got[f"{arm.name}_wrist"] = f"none: {type(exc).__name__}: {str(exc)[:120]}"
        else:
            got[f"{arm.name}_wrist"] = f"none: {why}"
    for cam in cameras or []:
        try:
            import cv2
            from hub import vision
            frame = vision.snapshot(cam)
            target = out / f"{tag}-{cam}.jpg"
            cv2.imwrite(str(target), cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR))
            got[cam] = str(target)
        except Exception as exc:                                    # noqa: BLE001
            got[cam] = f"none: {exc}"
    return got


def turn(turner, angle_deg: float, camera: str, duration_s: float = TURN_S) -> dict:
    """Turn the held cap by angle_deg about the turner's pointing, in place (negative opens), as one smooth wrist
    trajectory (Arm.roll_tool_continuous; the step-by-step roll_tool_by if that is not there). The wrist's measured
    angle comes back; a refused or stopped turn comes back as its receipt, with the angle it did reach."""
    t0 = time.time()
    how = "continuous"
    try:
        got = turner.roll_tool_continuous(angle_deg, camera, duration_s=duration_s)
    except Exception as exc:                                        # noqa: BLE001 - try the step-by-step roll
        how = f"by steps ({type(exc).__name__}: {str(exc)[:120]})"
        try:
            got = turner.roll_tool_by(angle_deg, camera=camera, timeout_s=90)
        except Exception as exc2:                                   # noqa: BLE001 - the receipt is the answer
            report = getattr(exc2, "report", None)
            got = {"reached": False, "error": f"{type(exc2).__name__}: {exc2}", "report": report,
                   "achieved_angle_deg": report.get("achieved_angle_deg") if isinstance(report, dict) else None}
    out = {"asked_deg": angle_deg, "achieved_deg": got.get("achieved_angle_deg"), "reached": got.get("reached"),
           "how": how, "began_s": round(t0, 3), "ended_s": round(time.time(), 3)}
    if got.get("error"):
        out.update(error=got["error"], report=_jsonable(got.get("report")))
    return out


def lift_check(turner, lift_mm: float = LIFT_MM, camera: str | None = None, look_up=None) -> dict:
    """Still gripping, lift a little; look while it is up (`look_up()`, its pictures come back under "pictures");
    then go back down to where the hand was - every time, came up or not.

    A lift that came up is lowered too: what rose is a freed cap just as often as the whole container hanging from
    its cap (2026-12-11, the first test on the flask: every lift raised the flask itself, and the run had to set the
    flask down by hand before the holder could be aimed again). The pictures taken while it was up, not the hand's
    height, say which of the two it was; by then the thing is back on the table either way."""
    start = np.asarray(turner.ee(), float)
    t0 = time.time()
    lifted = turner.test_lift(lift_mm / 1000.0, camera=camera)
    rose = float(lifted.get("rose_mm") or 0.0)
    came_up = rose >= CAME_UP_SHARE * lift_mm
    out = {"lift_mm": lift_mm, "rose_mm": rose, "came_up": came_up, "torque_change_Nm": lifted.get("torque_change_Nm"),
           "gripper_before": lifted.get("gripper_before"), "gripper_after": lifted.get("gripper_after"),
           "began_s": round(t0, 3)}
    if look_up is not None:
        out["pictures"] = look_up()
        out["views_missing"] = missing_views(out["pictures"])     # the look that decides, and what it is short of
    back = turner.move_to(start, tolerance_m=0.0015)
    out["back_down_residual_mm"] = back.get("residual_mm")
    out["ended_s"] = round(time.time(), 3)
    return out


def regrip(turner, turned_deg: float, cap_diameter_mm: float, camera: str, effort_mNm: float | None = None) -> dict:
    """Open just wider than the cap, turn the wrist back by what it turned, right there, and grip again."""
    widest_mm = float(turner.profile.get("gripper", {}).get("max_opening_m", 0.07)) * 1000.0
    t0 = time.time()
    height = float(np.asarray(turner.ee(), float) @ _up(turner))
    opened = turner.grip(min(1.0, (cap_diameter_mm + OPEN_MARGIN_MM) / widest_mm))
    back = turn(turner, -turned_deg, camera)
    closed = turner.grip(0.0, effort_mNm=effort_mNm) if effort_mNm is not None else turner.grip(0.0)
    risen_mm = (float(np.asarray(turner.ee(), float) @ _up(turner)) - height) * 1000.0
    return {"opened_mm": opened.get("jaw_width_mm"), "turned_back": back, "closed_mm": closed.get("jaw_width_mm"),
            "holding": closed.get("holding_something", closed.get("holding")), "hand_rose_mm": round(risen_mm, 1),
            "began_s": round(t0, 3), "ended_s": round(time.time(), 3)}


def squeeze(arms, effort_mNm: float = EFFORT_MNM) -> dict:
    """Set each arm's grip effort; returns what each had, for restore()."""
    before = {}
    for arm in arms:
        if arm is not None:
            before[arm.name] = arm.grip_effort()
            arm.grip_effort(effort_mNm)
    return before


def restore(arms, before: dict) -> None:
    for arm in arms:
        if arm is not None and before.get(arm.name) is not None:
            arm.grip_effort(before[arm.name])


def hold_check(turner, holder, lift_mm: float = LIFT_MM, camera: str | None = None, look_up=None) -> dict:
    """Before the first turn, with both arms gripping: lift the cap a little (and down again: lift_check). A screwed
    cap on a held body does not come up; if it does, the holder is not holding the body (or the cap was not screwed
    on, or the body slid up through its pads). 2026-12-11: the holder had lost its finger pads and closed beside the
    flask or on it without hold; every lift then raised the whole flask by the cap and was read as an opened cap.

    `held` is True when nothing rose, False when something rose and the pictures of it are all there, and **None
    when something rose and the holder's own wrist view is missing** - then the lift alone cannot tell a holder
    that lost the body from one that holds a body sliding through its pads, and `why` says which view is gone.
    2026-12-11, the operator watching the video: at 24:58 the body *was* held; arm1's wrist camera had come off,
    so no picture could say so and the run read the lift as no hold."""
    got = lift_check(turner, lift_mm, camera, look_up=look_up)
    got["held"] = not got["came_up"]
    gone = [v for v in (got.get("views_missing") or []) if holder is not None and v.startswith(f"{holder.name}_")]
    if got["came_up"] and gone:
        got["held"] = None
        got["why"] = (f"something rose, and {', '.join(gone)} is missing from the look that would say what: a "
                      f"holder with no hold and a body sliding up through its pads lift the same. Put that camera "
                      f"back on the wrist, or read the fixed cameras' pictures of this lift before deciding")
    return got


def let_go(arm, back_m: float = 0.06, along_axis: bool = False) -> dict:
    """Open and move the hand away: straight up (a turner over a cap) or back along its pointing (a holder at a
    body), keeping the pointing if it can and by position alone if that pose is out of reach (2026-12-11: arm2
    over the flask had joint 5 at its limit, and a pointing-kept rise was refused twice)."""
    widest = float(arm.profile.get("gripper", {}).get("max_opening_m", 0.07))
    out = {"opened_mm": arm.grip(min(1.0, arm.gripper() + 0.02 / widest + 0.1)).get("jaw_width_mm")}
    axis = np.asarray(arm.tool_axis(), float)
    goal = np.asarray(arm.ee(), float) + (-axis if along_axis else _up(arm)) * back_m
    try:
        out["moved"] = arm.move_to(goal, tolerance_m=0.004, tool_axis=axis).get("residual_mm")
    except Exception as exc:                                        # noqa: BLE001 - the same goal, pointing free
        out["pointing_kept_refused"] = f"{type(exc).__name__}: {str(exc)[:160]}"
        out["moved"] = arm.move_to(goal, tolerance_m=0.006).get("residual_mm")
    return out


def _write(out: Path | None, name: str, data: dict) -> None:
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / name).write_text(json.dumps(_jsonable(data), indent=1, ensure_ascii=False) + "\n")


def open_in_place(turner, holder, cap_diameter_mm: float, *, camera: str, stroke_deg: float = STROKE_DEG,
                  lift_mm: float = LIFT_MM, max_strokes: int = MAX_STROKES, cameras=None, out=None,
                  effort_mNm: float = EFFORT_MNM) -> dict:
    """Open a cap the turner holds from above while `holder` holds the body: turn in place, lift a little, look while
    it is up, back down to where it was, open, turn back in place, grip again; until it comes up or max_strokes.
    Both arms squeeze at effort_mNm meanwhile; a hold check comes first (hold_check): a cap that comes up before
    any turn stops the loop, for the pictures to say why. Every lift ends with the hand back where it was, so a body
    that came up by its cap is standing again before anything else is decided - no one has to set it down after.

    Which wrist cameras are sending is read and written before the first move (`wrist_views`), so a camera that is
    off the wrist is in `result.json` in the first seconds, not found out from an unreadable run afterwards."""
    out = Path(out) if out else None
    cameras = list(cameras or [camera])
    strokes = []
    before = squeeze([turner, holder], effort_mNm)
    for arm in (turner, holder):
        if arm is not None:
            arm.grip(0.0, effort_mNm=effort_mNm)
    result = {"opened": False, "strokes": strokes, "stroke_deg": stroke_deg, "lift_mm": lift_mm,
              "wrist_views": wrist_views([turner, holder])}
    silent = [a for a, v in result["wrist_views"].items() if not v.get("sending")]
    if silent:
        result["wrist_cameras_silent"] = silent
        result["views_note"] = (
            f"no wrist pictures are coming from {', '.join(silent)}: that view is missing from every look this run "
            f"makes, and only the fixed cameras ({', '.join(cameras)}) are left to say how the pads stand to the "
            f"thing. Put the camera back on the wrist before the strokes if you can (2026-12-11: arm1's came off "
            f"mid-run and a body that was held read as no hold)")
    result["pictures"] = {"start": look([turner, holder], cameras, out, "s00-start")}
    _write(out, "result.json", result)                      # the silent camera is on disk before anything moves
    if holder is not None:
        result["hold_check"] = hold_check(turner, holder, lift_mm, camera,
                                          look_up=lambda: look([turner, holder], cameras, out, "s00-lifted"))
        if result["hold_check"]["held"] is not True:
            if result["hold_check"]["held"] is None:
                result["note"] = ("something came up before any turn and the look cannot say what: "
                                  + result["hold_check"]["why"] + ". Nothing was turned, and the hand is back down "
                                  "where it was - this is not a verdict that the holder has no hold")
            else:
                result["note"] = ("the cap came up before any turn: the holder does not hold the body, or the cap was "
                                  "not screwed on, or the body slid up through the pads - look at the s00-lifted "
                                  "pictures; nothing was turned, and the hand is back down where it was")
            restore([turner, holder], before)
            _write(out, "result.json", result)
            return result
    for k in range(1, max_strokes + 1):
        s = {"n": k, "turn": turn(turner, -abs(stroke_deg), camera)}
        s["lift"] = lift_check(turner, lift_mm, camera,
                               look_up=lambda n=k: look([turner, holder], cameras, out, f"s{n:02d}-lifted"))
        s["pictures"] = s["lift"].pop("pictures", {})
        strokes.append(s)
        _write(out, "result.json", result)
        if s["lift"]["came_up"]:
            note = (f"the cap rose with the hand after this stroke, and the hand is back down where it was: the "
                    f"s{k:02d}-lifted pictures say which it was - a freed cap, or the whole body hanging from its "
                    f"cap because the holder lost it (2026-12-11). Standing again either way; take the cap away "
                    f"only once the pictures show the body stayed in the holder")
            if s["lift"].get("views_missing"):
                note += (f". {', '.join(s['lift']['views_missing'])} is missing from that look, so read the ones "
                         f"that came before taking anything away, and put that camera back on the wrist")
            result.update(opened=True, note=note)
            break
        turned = s["turn"].get("achieved_deg")
        s["regrip"] = regrip(turner, turned if turned is not None else -abs(stroke_deg), cap_diameter_mm, camera,
                             effort_mNm)
        if not s["regrip"].get("holding", True):
            result["note"] = f"stroke {k}: the fingers closed on nothing after turning back - look before going on"
            break
    result["turned_deg"] = round(sum(abs(s["turn"].get("achieved_deg") or 0.0) for s in strokes), 1)
    restore([turner, holder], before)
    _write(out, "result.json", result)
    return result


def close_in_place(turner, holder, cap_diameter_mm: float, *, camera: str, stroke_deg: float = STROKE_DEG,
                   max_strokes: int = MAX_STROKES, lift_mm: float = LIFT_MM, cameras=None, out=None,
                   effort_mNm: float | None = None) -> dict:
    """Close a cap the turner holds on the body's neck: turn in place (clockwise seen from above) without lifting,
    open, turn back, grip again, until a stroke stops short; then the holder lets go and the turner lifts once by the
    cap: closed if the body came up with it. The body is put down again and the holder grips it again.

    Which wrist cameras are sending is read before the first move (`wrist_views`): the one picture that decides
    here is the c99-lifted look, and a camera off the wrist is worth knowing about before the strokes."""
    out = Path(out) if out else None
    cameras = list(cameras or [camera])
    strokes = []
    result = {"closed": False, "strokes": strokes, "stroke_deg": stroke_deg,
              "wrist_views": wrist_views([turner, holder])}
    silent = [a for a, v in result["wrist_views"].items() if not v.get("sending")]
    if silent:
        result["wrist_cameras_silent"] = silent
        result["views_note"] = (f"no wrist pictures are coming from {', '.join(silent)}: the c99-lifted look will be "
                                f"short of that view, and only the fixed cameras ({', '.join(cameras)}) will say "
                                f"whether the body came up with the cap")
    result["pictures"] = {"start": look([turner, holder], cameras, out, "c00-start")}
    _write(out, "result.json", result)
    for k in range(1, max_strokes + 1):
        s = {"n": k, "turn": turn(turner, abs(stroke_deg), camera)}
        s["pictures"] = look([turner, holder], cameras, out, f"c{k:02d}-after")
        strokes.append(s)
        achieved = abs(s["turn"].get("achieved_deg") or 0.0)
        if achieved < abs(stroke_deg) - SHORT_DEG:
            s["tight"] = True
            break
        s["regrip"] = regrip(turner, s["turn"].get("achieved_deg") or abs(stroke_deg), cap_diameter_mm, camera,
                             effort_mNm)
        _write(out, "result.json", result)
    check = {}
    if holder is not None:
        widest = float(holder.profile.get("gripper", {}).get("max_opening_m", 0.07))
        check["holder_before"] = holder.gripper()
        check["holder_opened"] = holder.grip(min(1.0, holder.gripper() + 0.015 / widest)).get("jaw_width_mm")
    lifted = lift_check(turner, lift_mm, camera,                      # looks while up, then sets the body down again
                        look_up=lambda: look([turner, holder], cameras, out, "c99-lifted"))
    check["pictures"] = lifted.pop("pictures", {})
    check["views_missing"] = lifted.get("views_missing") or []
    check["lift"] = {k: lifted.get(k) for k in ("rose_mm", "torque_change_Nm", "gripper_before", "gripper_after",
                                                "back_down_residual_mm")}
    tau = lifted.get("torque_change_Nm") or [0.0, 0.0]
    check["body_came_up"] = bool(lifted["came_up"] and max(abs(float(v)) for v in tau) > 0.05)
    if holder is not None:
        check["holder_regripped_mm"] = holder.grip(0.0).get("jaw_width_mm")
    note = "closed if the body came up with the cap: the c99-lifted pictures decide"
    if check["views_missing"]:
        note += (f" - and {', '.join(check['views_missing'])} is missing from them, so this answer rests on the "
                 f"views that did come")
    result.update(check=check, closed=check["body_came_up"], note=note)
    _write(out, "result.json", result)
    return result
