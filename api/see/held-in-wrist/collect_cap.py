"""Make examples of the ordinary grasp: a capped tube standing in a rack, gripped by its cap from above -
on purpose well and on purpose badly, keeping the wrist pictures taken before each close with what the jaws
then said (operator, 2026-12-08: 「普通にキャップの上から掴むときもほしい」).

    python3 collect_cap.py ARM "WORDS" N --near F,L,H --cameras A,B [--cap-mm 34] [--side +1|-1] [--pull-in-m D]

Once: the cap is measured by two cameras (tip-in-cameras point_of, SAM 3 by WORDS near the table point F,L,H),
the closed hand goes 6 cm over it with the lean the reach table gives (cap/grip-cap-from-above), and the
fingertips are looked for in the same cameras (tip_seen) and what they are off by is said (not used: for a leaning
hand it was wrong by more than the cameras). With --pull-in-m the cap is then gripped and drawn that far towards the arm's base, rack and all (a rack
pushed out to where only a steep lean reaches), and measured again.
Then N times, the tube staying in its rack:
    on       the open hand comes down around the cap (within 4 mm), fingertips 12 mm below its top: the close holds;
    edge     12-24 mm to one side of the line the pads close on: they meet the cap off its middle - held or
             slipped, the jaws say;
    shallow  around the cap, fingertips only 0-6 mm below its top: held or slipped;
    high     around the cap's place, fingertips 15-30 mm above its top: nothing between the pads;
    off      38-55 mm to one side of the closing line: the fingers pass the cap, nothing between the pads;
  a wrist picture 6 cm over the place ("hover"), one with the hand down before the close ("close"), the close,
  what the jaws say (held = still stopped on it after a 15 mm lift), the tube set back, the hand opened and
  backed up: two examples, one for each moment's classifier.
The cap is measured again every 4 rounds, after every "edge" and "shallow" round (those shove the tube, and the
light rack with it) and after an "on" close that did not hold; with --keep-m it is drawn back in when it has gone
5 cm farther out than that. It ends after N rounds or when two "on" closes in a row met nothing. Each example is written with
held_in_wrist.add (run = this sitting, source "collect_cap"); at the end the classifiers are trained and their
scores printed. `--side` keeps the sideways tries on one side when something stands on the other. Nothing is
refused.
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import held_in_wrist as hiw  # noqa: E402

UP_M, LIFT_M = 0.06, 0.015
KINDS = ("on", "edge", "shallow", "high", "off")
LATER = ("on", "on", "on", "edge", "edge", "shallow", "shallow", "high", "off", "off")


def place(rng, kind: str, side: int | None, depth_m: float) -> tuple[float, float]:
    """(sideways_m from the cap across the closing line, fingertips_below_top_m) for a try of this kind."""
    sign = side or int(rng.choice([-1, 1]))
    near = float(rng.uniform(-0.004, 0.004))
    if kind == "edge":
        return sign * float(rng.uniform(0.012, 0.024)), depth_m
    if kind == "shallow":
        return near, float(rng.uniform(0.0, 0.006))
    if kind == "high":
        return near, -float(rng.uniform(0.015, 0.030))
    if kind == "off":
        return sign * float(rng.uniform(0.038, 0.055)), depth_m
    return near, depth_m


def kind_of(i: int, rng) -> str:
    """Round i's try: the first five one of each, then about half that should hold."""
    return KINDS[i] if i < len(KINDS) else str(rng.choice(LATER))


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("arm"); p.add_argument("words"); p.add_argument("n", type=int)
    p.add_argument("--near", required=True, help="F,L,H: roughly where the cap is (the arm's table frame, metres)")
    p.add_argument("--cameras", required=True, help="two cameras calibrated for the arm, e.g. head,phone5")
    p.add_argument("--cap-mm", type=float, default=34.0)
    p.add_argument("--side", type=int, choices=(-1, 1), default=None)
    p.add_argument("--pull-in-m", type=float, default=0.0, help="first draw the gripped cap this far towards the base")
    p.add_argument("--keep-m", type=float, default=None,
                   help="draw the cap back to this far from the base whenever it is found 5 cm farther out")
    p.add_argument("--first-lean-deg", type=float, default=None,
                   help="lean at least this much where the reach table asks for more than 15 degrees (2026-12-08, arm2 "
                        "at 46 cm: the table's 20 degrees ran the wrist into its limit, 30 reached)")
    p.add_argument("--seed", type=int, default=None)
    a = p.parse_args(argv)
    root = hiw._hub()
    sys.path[:0] = [str(root / "api" / "see" / "tip-in-cameras"), str(root / "api" / "cap" / "grip-cap-from-above")]
    import grip_cap
    grip_cap._hub()                                     # puts move/top-down-reach on the path
    import tip_in_cameras as tic
    import top_down_reach
    from hub import clearance, leases
    from hub.calibrate_tip import TableFrame
    from hub.motion import Arm

    def on_term(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_term)
    rng = np.random.default_rng(a.seed)
    cameras = a.cameras.split(",")
    near = [float(v) for v in a.near.split(",")]
    run = time.strftime("collect-cap-%Y%m%d-%H%M%S")
    wrist = hiw.wrist_camera(a.arm)

    def say(**row):
        print(json.dumps(row, default=str), flush=True)

    lease = leases.acquire(a.arm, "claude", f"examples for the wrist classifier: {a.n} rounds of closing on the "
                           f"standing tube's cap from above, some on purpose beside or over it", 3600.0, wait=False)
    token = lease["token"]
    arm = Arm(a.arm, token=token)
    tf = TableFrame(arm)
    up = grip_cap._up(arm)
    tip = float(arm.profile["tool"]["jaw_tip_link6_m"][2])
    widest = float(arm.profile.get("gripper", {}).get("max_opening_m", 0.07))
    open_ratio = min(1.0, (a.cap_mm / 1000 + grip_cap.OPEN_BEYOND_M) / widest)
    examples, holding, off = 0, False, np.zeros(3)

    def go(flange, seconds=3.0):
        return arm.move_path([np.asarray(flange, float).tolist()], duration_s=seconds, preserve_rotation=True)

    def measure(near_table):
        """The cap's point by the two cameras, the arm folded out of their pictures; None when they do not agree."""
        arm.go_zero()
        time.sleep(1.5)
        for _ in range(2):
            cap = tic.point_of(a.arm, a.words, near_m=tf.robot(*near_table), cameras=cameras, within_m=0.10)
            say(cap={k: cap.get(k) for k in ("ok", "ray_gap_mm", "why")},
                table=None if not cap.get("ok") else [round(float(v), 3) for v in tf.table(cap["point_m"])])
            if cap.get("ok") and cap["ray_gap_mm"] < 8:
                return np.asarray(cap["point_m"], float)
        return None

    def over(top, at_least_deg=None):
        """The closed hand 6 cm over the cap with the lean that reaches it: (tool axis, sideways axis, lean)."""
        arm.grip(0.0)
        lean = grip_cap.lean_that_reaches(a.arm, [top + up * UP_M, top + up * (grip_cap.HOVER_M + grip_cap.HEADROOM_M),
                                                  top - up * grip_cap.DEPTH_M])
        if at_least_deg is not None and (lean is None or lean > 15):
            lean = max(lean or 0.0, at_least_deg)    # a far reach: the steeper lean that was seen to arrive
        axis = grip_cap.pointing(arm, top, lean or 0.0)
        moved = grip_cap._to(arm, top + up * UP_M - axis * tip, pointing=axis)
        r6, _ = clearance.link6_pose(arm)               # the pads travel along this frame's y: sideways is its x
        sideways = r6[:, 0] - up * float(r6[:, 0] @ up)
        say(over=True, lean_deg=lean, residual_mm=moved.get("residual_mm"))
        return axis, sideways / np.linalg.norm(sideways), lean

    def close_here(kind: str, hover, **more) -> bool:
        """A wrist picture, the close, and whether it held after a lift; both moments' examples are kept."""
        nonlocal examples, holding
        before = hiw.fresh(wrist, time.time())
        grip = arm.grip(0.0)
        held = holding = bool(grip.get("holding_something"))
        if held:
            at = arm.ee()
            go(at + up * LIFT_M, 2.0)
            time.sleep(0.8)
            held = holding = bool(arm.gripper() > 0.2)  # still stopped on the cap after the lift
            go(at, 2.0)
        if before is None:
            say(kind=kind, held=held, skipped="no wrist picture before the close", **more)
            return held
        kept = hiw.add(a.arm, before[0], held, run, source="collect_cap", kind=kind, closed_mm=grip.get("jaw_width_mm"),
                       what=a.words, **more)
        if hover is not None:
            hiw.add(a.arm, hover[0], held, run, when="hover", source="collect_cap", kind=kind, what=a.words,
                    close_picture=kept["picture"], **more)
        examples += 1
        say(n=examples, kind=kind, held=held, closed_mm=grip.get("jaw_width_mm"), picture=kept["picture"], **more)
        return held

    def let_go():
        nonlocal holding
        got = grip_cap.release(arm)
        holding = False
        return got

    try:
        before = tic.scene(cameras)                     # the hand elsewhere: for finding the fingertips later
        top = measure(near)
        if top is None:
            say(stopped="the two cameras did not agree on the cap")
            return 1
        axis, sideways, lean = over(top, a.first_lean_deg)
        # where the cameras put the fingertips, against kinematics: said, not used. 2026-12-08, with the cameras
        # calibrated an hour before, it said 6-9 mm for the leaning hand; taken out of the cap's point, every close
        # then pushed the tube about a centimetre outward (the rack went 5-6 cm in 5 and in 8 rounds)
        seen = tic.tip_seen(arm, before)
        say(tip_seen=seen.get("ok"), off_mm=None if not seen.get("off_m") else [round(float(v) * 1000, 1) for v in seen["off_m"]],
            why=seen.get("why"))
        base_axis = np.asarray(top_down_reach.frame(a.arm)["axis_on_table_m"], float)

        def out_of(top):
            """(how far the cap is from the arm's base axis along the table, the unit vector that way)."""
            flat = top - base_axis
            flat = flat - up * float(flat @ up)
            return float(np.linalg.norm(flat)), flat / np.linalg.norm(flat)

        def pull(top, distance_m):
            """Grip the cap where it stands and draw it, rack and all, this far towards the base; the cap's new
            point by the cameras, or None when it was not held or not found again. The hand is over it after."""
            nonlocal holding, axis, sideways, lean
            _, outward = out_of(top)
            go(top + up * UP_M - axis * tip)
            arm.grip(open_ratio)
            go(top - up * grip_cap.DEPTH_M - axis * tip)
            grip = arm.grip(0.0)
            holding = bool(grip.get("holding_something"))
            say(pull_grip=holding, closed_mm=grip.get("jaw_width_mm"))
            if not holding:
                let_go()
                return None
            pulled = go(arm.ee() - outward * distance_m, max(4.0, distance_m / 0.02))
            say(pulled_m=round(distance_m, 3), residual_mm=pulled.get("residual_mm"), still_held=bool(arm.gripper() > 0.2))
            let_go()
            at = tf.table(top - outward * distance_m)
            again = measure([float(at[0]), float(at[1]), float(at[2])])
            if again is not None:
                axis, sideways, lean = over(again, a.first_lean_deg)
            return again

        if a.pull_in_m > 0:
            top = pull(top, a.pull_in_m)
            if top is None:
                say(stopped="the cap was not held for the pull, or not found again after it")
                return 1
        misses = 0
        for i in range(a.n):
            leases.renew(a.arm, token)
            kind = kind_of(i, rng)
            side_m, depth_m = place(rng, kind, a.side, grip_cap.DEPTH_M)
            aim = top - off + sideways * side_m
            go(aim + up * UP_M - axis * tip, 3.0)
            arm.grip(open_ratio)
            hover = hiw.fresh(wrist, time.time())       # over the place, before coming down
            go(aim - up * depth_m - axis * tip, 3.0)
            held = close_here(kind, hover, round=i, side_mm=round(side_m * 1000, 1), depth_mm=round(depth_m * 1000, 1),
                              lean_deg=lean)
            let_go()
            if kind == "on" and not held:
                misses += 1
            elif kind == "on":
                misses = 0
            if misses >= 2:
                say(stopped="two closes around the cap met nothing: it is no longer where the cameras put it")
                break
            # a close on the cap's edge or its rim shoves the tube, and the light rack with it (2026-12-08: 3-5 cm
            # outward in four rounds): after those, and every fourth round, the cap is measured again, and drawn
            # back in when it has gone farther out than --keep-m allows
            if (i + 1) % 4 == 0 or kind in ("edge", "shallow") or (kind == "on" and not held):
                at = tf.table(top)
                again = measure([float(at[0]), float(at[1]), float(at[2])])
                if again is None:
                    say(stopped="the cap was not found again")
                    break
                top = again
                axis, sideways, lean = over(top, a.first_lean_deg)
                far, _ = out_of(top)
                if a.keep_m and far > a.keep_m + 0.05:
                    top = pull(top, far - a.keep_m)
                    if top is None:
                        say(stopped="the cap was not held for the pull back, or not found again after it")
                        break
    finally:
        try:
            if holding:                                 # let the tube go before folding
                let_go()
            arm.go_zero()
            arm.park()
        finally:
            leases.release(a.arm, token)
    say(run=run, examples=examples, trained={when: hiw.train(a.arm, when) for when in hiw.WHENS})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
