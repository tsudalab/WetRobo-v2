#!/usr/bin/env python3
"""Bring a pipette's working end into an open vessel's mouth and take it back: one script, in stages.

The vessel is given by its MOUTH (centre, rim height, axis), read from pictures when the script runs; nothing here
knows a rack, a hole or a tube. The pipette is given by its WORKING END: where the end of the shaft is from the
gripper once it is held (--end-mm, in the hand's own frame), plus --tip-length-mm for a fitted tip (0 = no tip).

Stages, in order (--to names the last one to do; each ends with pictures in --out, and the next run goes on):

    reach    open hand to the pipette on its stand, fingers either side of the barrel --grip-up-mm above the
             measured lower-barrel point, below the display                                  (look: s50 pictures)
    grip     mark the pose (routes), close slowly, lift --unhook-up-mm, pull back --unhook-back-mm
    hover    carry, stop with the working end --hover-mm above the rim on the mouth's axis; the second arm's
             wrist camera looks at the mouth from the side (--look-arm)                         (look, then:)
    insert   --correct-mm F L applied sideways, then down the mouth's axis to --insert-mm below the rim,
             --hold-s, pictures from every camera
    return   routes.back to the mark (out of the mouth and onto the stand the way it came), open, back out, fold

Run of 2026-12-16 (tube in a rack, no tip): done stage by stage with steps.py, records in run01/s48..s64;
this script strings the same calls together. `--plan` plans every pose and moves nothing.

    python -u over_open_vessel.py --out run02 --to hover  --mouth 0.407 0.365 0.105 --grip-point 0.576 0.052 0.14
    python -u over_open_vessel.py --out run02 --to insert --from insert --correct-mm -11 -12 ...same...
    python -u over_open_vessel.py --out run02 --to return --from return ...same...

Nothing presses a button of the pipette. Nothing here refuses a move.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bench  # noqa: E402

STAGES = ["reach", "grip", "hover", "insert", "return"]
SOFT = [9, 9, 9, 9, 9, 99]          # pressing() rise while the pipette's weight is on the wrist (six joints)


def frame(az_deg: float, pitch_deg: float):
    """The hand's tool axis, closing line and third axis (table frame) for an azimuth and an upward pitch."""
    a, p = np.radians(az_deg), np.radians(pitch_deg)
    axis = np.array([np.cos(a) * np.cos(p), np.sin(a) * np.cos(p), np.sin(p)])
    closing = np.array([-np.sin(a), np.cos(a), 0.0])
    return axis, closing, np.cross(axis, closing)


def working_end(end_mm, tip_length_mm: float, az_deg: float, pitch_deg: float) -> np.ndarray:
    """Jaw -> working end, table frame (m). end_mm = (along tool, along closing, along third axis) of the shaft's
    end from the jaw point; a tip lengthens it along the same line by tip_length_mm."""
    axis, closing, third = frame(az_deg, pitch_deg)
    e = np.asarray(end_mm, float)
    e = e + e / max(np.linalg.norm(e), 1e-9) * tip_length_mm
    return (axis * e[0] + closing * e[1] + third * e[2]) / 1000.0


def reach_beyond_end_mm(a) -> float:
    """How far the working end lies beyond the shaft's end of --end-mm: a fitted tip plus how much higher up the
    pipette the fingers close than in the rehearsal (--grip-up-mm). Both lengthen the jaw->end line."""
    return float(a.tip_length_mm) + float(getattr(a, "grip_up_mm", 0.0))


def jaw_for(end_point, a, pitch_deg: float | None = None) -> np.ndarray:
    pitch = a.pitch if pitch_deg is None else pitch_deg
    return np.asarray(end_point, float) - working_end(a.end_mm, reach_beyond_end_mm(a), a.carry_az, pitch)


# --- Where on the pipette to hold it ------------------------------------------------------------------------------
# Operator, Slack under the 12-16 video: 「ピペットのもうちょっと上の方持っても良いと思う」 (you could hold the pipette a
# bit higher). On 12-16 the fingers closed on the lower white barrel, low on the pipette: the heavy body sat far
# above the fingers and swung on every start and stop. --grip-up-mm moves the grip up the pipette's own shaft line
# from the measured --grip-point (still the lower barrel, the landmark that is easy to find in the pictures), and
# the working end moves the same distance further from the jaw.
GRIP_UP_MM = 15.0   # hypothesis: not measured; the room up to the display was not measured on 12-16. 0 = rehearsal grip


def shaft_up_at_stand(end_mm, grip_az_deg: float) -> np.ndarray:
    """Unit vector up the pipette's shaft (away from its end), table frame, with the level hand at the stand.
    It is the jaw->end line of --end-mm reversed, so it carries the pipette's measured lean (not assumed vertical)."""
    axis, closing, third = frame(grip_az_deg, 0.0)
    e = np.asarray(end_mm, float)
    down = axis * e[0] + closing * e[1] + third * e[2]
    return -down / max(np.linalg.norm(down), 1e-9)


def grip_on_stand(grip_point, end_mm, grip_az_deg: float, up_mm: float) -> np.ndarray:
    """Jaw point where the fingers close: `up_mm` up the shaft from the measured lower-barrel point (table frame, m)."""
    return np.asarray(grip_point, float) + shaft_up_at_stand(end_mm, grip_az_deg) * up_mm / 1000.0


# --- Bring the vessel near first --------------------------------------------------------------------------------
# Operator, Slack under the 12-16 video: 「ラックが遠いときはラックごと近くに寄せてからやるといいかも」
# (when the rack is far, slide the whole rack near first). On 12-16 the rack was far from arm1: at hover and insert
# joint 5 sat at its end (-1.26 rad), the pitch fell from 14 to 3 deg on the way down, the loaded hand sagged and
# swayed. bring_near() says, before anything moves, how much wrist room the carrying arm has at the mouth as
# measured, and where along the line to the carrier's base the vessel should stand to give the wrist room. It is
# advice for the first step of the run (slide the rack / set the bottle there, then measure the mouth again);
# it refuses nothing.

WRIST_JOINT = 4                 # joint 5 (0-based): the one at its end on 12-16
WANT_ROOM_DEG = 20.0            # wrist room from either end of its range that counts as "mid-range enough"
NEAR_STEP_M = 0.02              # candidate spacing toward the carrier's base
NEAR_MAX_M = 0.20               # how far toward the base to look
NEAR_MIN_REACH_M = 0.18         # do not suggest a spot closer than this to the carrier's base (forearm room)
UPRIGHT_PITCH_DEG = 15.0        # pitch that makes the pipette hang upright (it leans 15 deg on its stand)


def wrist_room_deg(q, ranges, joint: int = WRIST_JOINT) -> float:
    """Degrees from `joint`'s angle to the nearer end of its range (negative = beyond the end)."""
    low, high = ranges[joint]
    return float(np.degrees(min(q[joint] - low, high - q[joint])))


def mouth_poses(mouth, up, a, pitch_deg: float) -> dict:
    """The poses that carry the pipette's end at a mouth: {name: (jaw point, axis, closing)} (table frame)."""
    axis, closing, _ = frame(a.carry_az, pitch_deg)
    return {"hover": (jaw_for(mouth + up * a.hover_mm / 1000.0, a, pitch_deg), axis, closing),
            "inside": (jaw_for(mouth - up * a.insert_mm / 1000.0, a, pitch_deg), axis, closing)}


def room_at(plan, ranges, mouth, up, a, pitch_deg: float) -> dict:
    """Least wrist room over hover and inside for a mouth at `mouth`. plan(point, axis, closing) -> Hand.plan dict."""
    rooms, valid = [], True
    for p, ax, cl in mouth_poses(mouth, up, a, pitch_deg).values():
        r = plan(p, ax, cl)
        valid = valid and bool(r.get("valid")) and len(r.get("q") or []) > WRIST_JOINT
        rooms.append(wrist_room_deg(r["q"], ranges) if r.get("q") else float("-inf"))
    return {"valid": valid, "room_deg": round(min(rooms), 1)}


def bring_near(plan, ranges, mouth, up, a, base=(0.0, 0.0), want_deg: float = WANT_ROOM_DEG,
               step_m: float = NEAR_STEP_M, max_m: float = NEAR_MAX_M, min_reach_m: float = NEAR_MIN_REACH_M,
               pitches=(None, UPRIGHT_PITCH_DEG)) -> dict:
    """Where the vessel should stand so the carrying wrist works mid-range. Moves nothing.

    Walks the mouth from where it was measured toward the carrier's base (table frame F, L; the base is the table
    frame's origin) in `step_m` steps, keeping its height and axis, and plans hover and inside at each, at the run's
    pitch and at the pitch that holds the pipette upright. Returns the measured spot's room, every candidate, and
    `move_to` / `move_by_mm`: the nearest spot whose room is at least `want_deg` (upright pitch preferred), or the
    one with the most room if none reaches it. `far` is True when the measured spot has less than `want_deg`.
    """
    mouth = np.asarray(mouth, float)
    toward = np.array([base[0] - mouth[0], base[1] - mouth[1], 0.0])
    dist = float(np.linalg.norm(toward))
    toward = toward / max(dist, 1e-9)
    pitch_list = [a.pitch if p is None else p for p in pitches]
    rows = []
    n = int(round(max_m / step_m))
    for k in range(n + 1):
        d = k * step_m
        if k and dist - d < min_reach_m:
            break
        spot = mouth + toward * d
        for pitch in pitch_list:
            r = room_at(plan, ranges, spot, up, a, pitch)
            rows.append({"shift_m": round(d, 3), "mouth": [round(float(v), 4) for v in spot], "pitch_deg": pitch, **r})
    here = [r for r in rows if r["shift_m"] == 0]
    here_room = max((r["room_deg"] for r in here if r["valid"]), default=float("-inf"))
    good = [r for r in rows if r["valid"] and r["room_deg"] >= want_deg]
    if good:   # nearest spot first, then the more upright pitch
        best = min(good, key=lambda r: (r["shift_m"], -r["pitch_deg"]))
    else:
        best = max((r for r in rows if r["valid"]), key=lambda r: r["room_deg"], default=None)
    out = {"far": bool(here_room < want_deg), "room_here_deg": here_room, "want_deg": want_deg, "candidates": rows}
    if best is not None:
        out.update(move_to=best["mouth"], move_by_mm=[round((best["mouth"][i] - mouth[i]) * 1000) for i in (0, 1)],
                   pitch_deg=best["pitch_deg"], room_deg=best["room_deg"], reaches_want=bool(good))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--arm", default="arm1", help="the arm that carries the pipette")
    ap.add_argument("--look-arm", default="arm2", help="the arm whose wrist camera looks at the mouth ('' = none)")
    ap.add_argument("--from", dest="first", default="reach", choices=STAGES)
    ap.add_argument("--to", dest="last", default="hover", choices=STAGES)
    ap.add_argument("--plan", action="store_true", help="plan every pose, move nothing")
    # the vessel: its mouth, measured from pictures at run time (carrier arm's table frame, m)
    ap.add_argument("--mouth", nargs=3, type=float, required=True, metavar=("F", "L", "H"), help="rim centre")
    ap.add_argument("--mouth-axis", nargs=3, type=float, default=[0, 0, 1], help="out of the mouth (unit, table frame)")
    ap.add_argument("--mouth-inner-mm", type=float, default=27.0)
    # the pipette on its stand
    ap.add_argument("--grip-point", nargs=3, type=float, required=True, metavar=("F", "L", "H"), help="jaw point on the lower barrel, from pictures (the fingers close --grip-up-mm higher)")
    ap.add_argument("--grip-up-mm", type=float, default=GRIP_UP_MM,
                    help="close this far up the shaft from --grip-point (operator 12-16: hold it a bit higher); "
                         "15 is a hypothesis, keep the fingers below the display; 0 = the rehearsal's grip")
    ap.add_argument("--grip-az", type=float, default=10.0, help="azimuth of the level tool axis at the stand")
    ap.add_argument("--barrel-mm", type=float, default=36.5, help="what the fingers stopped at on the barrel")
    ap.add_argument("--effort", type=float, default=3500)
    ap.add_argument("--unhook-up-mm", type=float, default=35.0)
    ap.add_argument("--unhook-back-mm", type=float, default=55.0)
    # the working end
    ap.add_argument("--end-mm", nargs=3, type=float, default=[-20.0, 0.0, -57.0],
                    help="shaft end from the jaw in the hand's frame: along tool, along closing, along third axis")
    ap.add_argument("--tip-length-mm", type=float, default=0.0)
    ap.add_argument("--insert-mm", type=float, default=10.0)
    ap.add_argument("--hover-mm", type=float, default=25.0)
    ap.add_argument("--hold-s", type=float, default=3.0)
    ap.add_argument("--carry-az", type=float, default=45.0)
    ap.add_argument("--pitch", type=float, default=3.0, help="tool pitched up; 12-16: only ~3 deg holds at insert height (joint 5 at its end)")
    ap.add_argument("--correct-mm", nargs=2, type=float, default=[0.0, 0.0], metavar=("F", "L"), help="sideways, after looking")
    ap.add_argument("--look-from", nargs=3, type=float, default=[-0.12, 0.14, 0.17], help="look arm's flange from the mouth (m)")
    ap.add_argument("--look-base", nargs=2, type=float, default=[0.021, 0.582], metavar=("F", "L"),
                    help="the look arm's base in the carrier's table frame (cm-true only)")
    ap.add_argument("--want-wrist-room-deg", type=float, default=WANT_ROOM_DEG,
                    help="wrist (joint 5) room from its range ends that bring_near aims for; advice only")
    a = ap.parse_args(argv)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = (out / "over_open_vessel.jsonl").open("a")
    mouth, up = np.asarray(a.mouth, float), bench.unit(a.mouth_axis)
    todo = STAGES[STAGES.index(a.first): STAGES.index(a.last) + 1]

    def say(what, **kw):
        row = {"unix_s": round(time.time(), 2), "what": what, **bench.jsonable(kw)}
        log.write(json.dumps(row) + "\n"); log.flush()
        print(json.dumps(row), flush=True)

    g_axis, g_closing, _ = frame(a.grip_az, 0.0)
    c_axis, c_closing, _ = frame(a.carry_az, a.pitch)
    grip = grip_on_stand(a.grip_point, a.end_mm, a.grip_az, a.grip_up_mm)
    correct = np.array([a.correct_mm[0], a.correct_mm[1], 0.0]) / 1000.0
    reach = a.insert_mm / 1000.0 + 0.0                                       # end below the rim plane
    poses = {                                                                # name -> (jaw point, axis, closing)
        "before": (grip - g_axis * 0.08, g_axis, g_closing),
        "around": (grip, g_axis, g_closing),
        "lifted": (grip + [0, 0, a.unhook_up_mm / 1000.0], g_axis, g_closing),
        "pulled": (grip + [0, 0, a.unhook_up_mm / 1000.0] - g_axis * a.unhook_back_mm / 1000.0, g_axis, g_closing),
        "high": (jaw_for(mouth + up * 0.09, a), c_axis, c_closing),
        "hover": (jaw_for(mouth + up * a.hover_mm / 1000.0, a), c_axis, c_closing),
        "hover_corrected": (jaw_for(mouth + up * a.hover_mm / 1000.0, a) + correct, c_axis, c_closing),
        "inside": (jaw_for(mouth - up * reach, a) + correct, c_axis, c_closing),
    }
    say("asked", stages=todo, mouth=mouth, mouth_axis=up, end_mm=a.end_mm, tip_length_mm=a.tip_length_mm,
        grip_point_measured=a.grip_point, grip_up_mm=a.grip_up_mm, grip_jaw=grip,
        insert_mm=a.insert_mm, correct_mm=a.correct_mm, poses={k: v[0] for k, v in poses.items()})

    def advise_bring_near(h):
        """First step of a run: is the vessel far for this wrist, and where to slide it (operator, 12-16)."""
        b = bring_near(lambda p, ax, cl: h.plan(p, ax, cl, at="jaw"), h.arm.joint_ranges(), mouth, up, a,
                       want_deg=a.want_wrist_room_deg)
        say("bring_near", **{k: v for k, v in b.items() if k != "candidates"}, candidates=len(b["candidates"]))
        if b["far"] and b.get("move_by_mm"):
            say("advice", text=f"vessel is far for {a.arm}'s wrist ({b['room_here_deg']} deg of room): slide the rack "
                f"(or set the bottle) by F {b['move_by_mm'][0]} mm, L {b['move_by_mm'][1]} mm, measure the mouth "
                f"again and rerun with --pitch {b['pitch_deg']}")
        return b

    if a.plan:
        from hub.motion import Arm
        hand = bench.Hand(Arm(a.arm))
        advise_bring_near(hand)
        for name, (p, ax, cl) in poses.items():
            say("plan", pose=name, **hand.plan(p, ax, cl, at="jaw"))
        return 0

    hand = bench.Hand(bench.lease(a.arm, "pipette over an open vessel"))
    if "reach" in todo:
        advise_bring_near(hand)                         # logged only; the run goes on as asked
    looker = bench.Hand(bench.lease(a.look_arm, "look at the mouth")) if a.look_arm else None
    hands = [h for h in (hand, looker) if h]
    import routes
    routes.MARKS = out / "marks"

    def go(name, tries=3, close_mm=2.0, soft=True):
        p, ax, cl = poses[name]
        r = hand.go(p, ax, cl, at="jaw", duration_s=3.0, tries=tries, close_enough_mm=close_mm, rise_Nm=SOFT if soft else None)
        say("went", pose=name, miss_mm=r.get("miss_mm"), axis_error_deg=r.get("axis_error_deg"), now=hand.pose()["jaw"])
        return r

    def look(tag):
        say("pictures", tag=tag, got=bench.pictures(out, tag, hands, bench.FIXED))

    for stage in todo:
        if stage == "reach":
            hand.grip_mm(61, 1.0)
            go("before", soft=False)
            go("around", soft=False)                    # fingers either side of the barrel, below the display
            look("1-around")
        elif stage == "grip":
            say("mark", **routes.mark(a.arm, "pipette_hung", hand.arm))
            g = hand.grip_mm(0, 1.8, a.effort)          # slow; it stops on the barrel
            say("closed", width_mm=g.get("width_mm"), holding=g.get("holding"), expected_mm=a.barrel_mm)
            go("lifted", tries=5)                       # the weight: the first move goes a third of the way
            go("pulled")
            look("2-unhooked")
        elif stage == "hover":
            go("high")
            go("hover")
            if looker is not None:                      # the second arm's wrist camera, from the side and above
                eye = mouth + np.asarray(a.look_from, float)
                there = eye - np.array([a.look_base[0], a.look_base[1], 0.0])      # into the look arm's own frame
                aim = bench.unit(-np.asarray(a.look_from, float))
                side = bench.unit(np.cross(aim, [0, 0, 1]))
                r = looker.go(there, aim, side, at="flange", duration_s=5.0, tries=2, close_enough_mm=8.0)
                say("looking", miss_mm=r.get("miss_mm"))
            look("3-hover")                             # read the end against the mouth here, then --correct-mm
        elif stage == "insert":
            go("hover_corrected", close_mm=1.5)
            look("4-hover-corrected")
            go("inside", close_mm=1.5)
            time.sleep(a.hold_s)
            look("5-inside")
        elif stage == "return":
            back = routes.back(hand.arm, "pipette_hung", 3.0)       # out of the mouth and onto the hook, as it came
            say("back", points=back.get("points"), back_at_mark=back.get("back_at_mark"),
                contact=[s for s in back.get("steps", []) if s.get("contact")])
            look("6-hung")
            if back.get("back_at_mark"):
                hand.grip_mm(61, 1.5)
                go("before", soft=False)
                look("7-let-go")
                for h in hands:
                    h.arm.park()
                look("8-folded")
                for h in hands:
                    bench.release(h.name)
    say("stopped after", stage=todo[-1], holding_mm=hand.width_mm())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
