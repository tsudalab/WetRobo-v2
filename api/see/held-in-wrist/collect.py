"""Make examples on the bench: the arm puts a lying tube down where it then knows it to be, and closes on it
again and again - on purpose well and on purpose badly - keeping the wrist picture taken before each close with
what the jaws then said.

    python3 collect.py ARM CAMERA "WORDS" N --spot F,L [--height-m 0.014] [--ends X1,Y1,X2,Y2] [--side +1|-1]

Once: the lying thing is found (SAM 3 by WORDS in CAMERA, "a|b" tries a then b: hub marks, the long thing 8-18 cm
long nearest the arm - look at the mark's picture first and give --body-mm: a lying flask is long and clear too;
or --ends, its
two ends as points on a 0-1000 scale of CAMERA's upright picture, when SAM 3 does not find it), gripped by its
body from above (the carry unit's approach) and carried to SPOT (forward, left of the arm's base, metres).
Then N times, with no camera but the wrist's:
  it is put down within 3 cm of SPOT and let go: it lies where the hand was;
  the open hand comes down again, one of
    between   where it lies (up to 12 mm to a side, up to 25 mm along it): the close holds;
    beside    55-80 mm to one side: the thing wholly outside the open jaws, the close meets nothing;
    beyond    80-110 mm past one end, along it: nothing between the pads;
  (18-50 mm to a side, where a finger would come down on it, is not tried)
  with --rise-mm R the hand stops 0-R mm higher than where it held the thing before the close, each round
  anew: the thing sits elsewhere in the picture and a close high on it may slip (the jaws say which);
  a wrist picture over the place before coming down ("hover"), one more with the hand down before the close
  ("close"), the close, what the jaws say (held = still stopped on it after a 15 mm lift): two examples, one for
  each moment's classifier;
  after a miss the hand goes back over where the thing lies and closes on it: one more example ("back"), and the
  thing is in the hand again for the next round.
It ends after N rounds, or when a close that should have held met nothing twice in a row (the thing is no longer
where the hand left it). Each example is written with held_in_wrist.add (run = this sitting); at the end the
classifier is trained and its score printed. `--side` keeps the misses on one side when something stands on the
other. Nothing is refused.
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

OPEN, UP_M, LIFT_M = 0.65, 0.08, 0.015


def offset(rng, kind: str, side: int | None) -> tuple[float, float]:
    """(across_m, along_m): where the open hand comes down, from where the thing lies."""
    sign = side or int(rng.choice([-1, 1]))
    if kind == "between":
        return float(rng.uniform(-0.012, 0.012)), float(rng.uniform(-0.025, 0.025))
    if kind == "beside":
        return sign * float(rng.uniform(0.055, 0.080)), float(rng.uniform(-0.025, 0.025))
    return float(rng.uniform(-0.010, 0.010)), sign * float(rng.uniform(0.080, 0.110))


def kind_of(i: int, rng) -> str:
    """Round i's try: the first three one of each, then two in five between, the rest misses."""
    return ("between", "beside", "beyond")[i] if i < 3 else str(rng.choice(["between", "between", "beside", "beside", "beyond"]))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("arm"); p.add_argument("camera"); p.add_argument("words"); p.add_argument("n", type=int)
    p.add_argument("--spot", required=True, help="F,L: where on the table the rounds are made")
    p.add_argument("--height-m", type=float, default=0.014, help="the thing's middle above the table")
    p.add_argument("--near", default=None, help="F,L: where the thing lies roughly, when SAM 3 is to find it (default: SPOT)")
    p.add_argument("--cameras", default=None, help="cameras to find the thing in when it is lost (default: CAMERA, head)")
    p.add_argument("--ends", default=None, help="X1,Y1,X2,Y2 on a 0-1000 scale of the camera's upright picture")
    p.add_argument("--within-m", type=float, default=0.36, help="the thing lies at most this far from the arm's base")
    p.add_argument("--side", type=int, choices=(-1, 1), default=None)
    p.add_argument("--carry-unit", default=None, help="the folder of right_capped_tube.py")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--rise-mm", type=float, default=0.0, help="each round the close is made up to this much higher")
    p.add_argument("--body-mm", default=None, help="LO,HI: the jaws' width on the thing asked for (a 50 mL tube's body: 31,35)")
    a = p.parse_args(argv)
    a.cameras = a.cameras or f"{a.camera},head"
    root = hiw._hub()
    unit = a.carry_unit or str(root / "workspaces" / "labowner" / "work" / "carry" / "right-bottle-from-reviewed-cap")
    sys.path[:0] = [str(root / "api" / "see" / "tip-in-cameras"), unit]
    import right_capped_tube as rct
    import tip_in_cameras as tic
    from hub import leases, mcp_server
    from hub.calibrate_tip import TableFrame
    from hub.motion import Arm

    def on_term(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_term)
    rng = np.random.default_rng(a.seed)
    spot = np.array([float(v) for v in a.spot.split(",")])
    run = time.strftime("collect-%Y%m%d-%H%M%S")
    out = hiw.store(a.arm) / "sittings" / run
    out.mkdir(parents=True, exist_ok=True)
    wrist = hiw.wrist_camera(a.arm)

    def say(**row):
        print(json.dumps(row, default=str), flush=True)

    lease = leases.acquire(a.arm, "claude", f"examples for the wrist classifier: {a.n} rounds of closing on the lying "
                           f"{a.words}, some on purpose beside it", 3600.0, wait=False)
    token = lease["token"]
    arm = Arm(a.arm, token=token)
    tf = TableFrame(arm)
    up = -arm.down_axis()
    examples, holding = 0, False

    def go(point, seconds=3.0):
        arm.move_path([np.asarray(point, float).tolist()], duration_s=seconds, preserve_rotation=True)

    def close_here(kind: str, hover=None, **more) -> bool | None:
        """A wrist picture, the close, and whether it held after a lift. The example is kept, and with it the
        picture taken over the place before the hand came down (`hover`), under the same result."""
        nonlocal examples
        before = hiw.fresh(wrist, time.time())
        grip = arm.grip(0.0)
        held = bool(grip.get("holding_something"))
        if held:
            at = arm.ee()
            go(at + up * LIFT_M, 2.0)
            time.sleep(0.8)
            held = bool(arm.gripper() > 0.06)           # still stopped on it after the lift
            go(at, 2.0)
        if before is None:
            say(kind=kind, held=held, skipped="no wrist picture before the close", **more)
            return held
        kept = hiw.add(a.arm, before[0], held, run, source="collect", kind=kind, closed_mm=grip.get("jaw_width_mm"),
                       what=a.words, **more)
        if hover is not None:
            hiw.add(a.arm, hover[0], held, run, when="hover", source="collect", kind=kind, what=a.words,
                    close_picture=kept["picture"], **more)
        examples += 1
        say(n=examples, kind=kind, held=held, closed_mm=grip.get("jaw_width_mm"), picture=kept["picture"], **more)
        return held

    def find(near_table):
        """The lying thing, the arm up out of the pictures: (middle, ends) in the arm's frame, or None. Every word in
        every camera given (SAM 3 finds a clear tube in about one picture in three), three times; the long thing
        nearest where it was last (within 15 cm: at 18:31 the head camera's "clear tube" nearest the base was
        the purple rack's end, 25 cm from the tube)."""
        arm.go_zero()
        time.sleep(1.5)
        for _ in range(3):
            for camera in a.cameras.split(","):
                for words in a.words.split("|"):
                    try:
                        marks = mcp_server.tool_marks({"camera": camera, "text": words, "arm": a.arm, "height_m": a.height_m})["marks"]
                    except Exception:                   # noqa: BLE001 - a camera that does not answer: the next one
                        continue
                    far = lambda m: float(np.hypot(m["table_m"][0] - near_table[0], m["table_m"][1] - near_table[1]))  # noqa: E731
                    marks = [m for m in marks if m.get("ends_m") and m.get("elongation", 0) > 2.0
                             and 0.08 <= (m.get("length_m") or 0) <= 0.18 and m["radius_m"] <= a.within_m and far(m) <= 0.15]
                    if marks:
                        mark = min(marks, key=far)
                        say(found=words, camera=camera, table=[round(float(v), 3) for v in mark["table_m"]])
                        return np.asarray(mark["point_m"], float), np.asarray(mark["ends_m"], float)
        return None

    try:
        arm.go_zero()
        if a.ends:
            x1, y1, x2, y2 = (float(v) for v in a.ends.split(","))
            ends = np.array([tic.point_on_table(a.arm, a.camera, (x, y), a.height_m)["point_m"] for x, y in ((x1, y1), (x2, y2))])
            middle = ends.mean(0)
        else:
            got = find(spot if a.near is None else [float(v) for v in a.near.split(",")])
            if got is None:
                say(stopped="the thing was not found; give its ends with --ends")
                return 1
            middle, ends = got
        tries = 0

        def take(middle, ends):
            """Grip the thing by its middle from above; the axes of the rounds come from its ends."""
            nonlocal tries
            tries += 1
            heading = ends[1] - ends[0]
            heading -= up * float(heading @ up)
            heading /= np.linalg.norm(heading)
            config = {"hub_root": str(root), "arm": a.arm, "token": token, "cameras": [a.camera], "cap_m": middle.tolist(),
                      "body_direction": heading.tolist(), "cap_inset_m": 0, "hover_m": 0.08, "open_ratio": OPEN,
                      "retreat_m": UP_M, "duration_s": 7}
            got = rct.run(config, "approach", out / f"take-{tries:02d}")
            moved = next((s for s in got.get("steps", []) if "residual_mm" in s), {})
            say(take=tries, table=[round(float(v), 3) for v in tf.table(middle)], residual_mm=moved.get("residual_mm"))
            if moved.get("residual_mm") is None or moved["residual_mm"] > 8:
                arm.move_by(*(up * UP_M))
                return None
            grip = arm.grip(0.0)
            if not grip.get("holding_something"):
                arm.grip(OPEN)
                arm.move_by(*(up * UP_M))
                return None
            # is it the thing asked for? (2026-12-08: SAM 3 gave a lying culture flask for "clear tube"; two
            # sittings closed on the flask, 27-29 mm, where the tube's body reads 32-33)
            width = grip.get("jaw_width_mm")
            if a.body_mm and width is not None:
                low, high = (float(v) for v in a.body_mm.split(","))
                if not low <= width <= high:
                    say(not_the_thing=f"the jaws stopped at {width} mm, the thing asked for reads {low:g}-{high:g}: put back")
                    arm.grip(OPEN)
                    arm.move_by(*(up * UP_M))
                    return None
            return heading, np.cross(heading, up)

        axes = take(middle, ends)
        if axes is None:
            say(stopped="the first grip did not hold")
            return 1
        heading, across = axes
        holding = True
        held_at = arm.ee()                              # the hand's place while it holds the thing on the table
        level = float(held_at @ up)                     # ... and its height there
        go(held_at + up * 0.03, 2.0)
        spot_hand = held_at + tf.robot(spot[0], spot[1], a.height_m) - middle     # the same, with the thing at SPOT
        spot_hand += up * (level - float(spot_hand @ up))
        go(spot_hand + up * 0.03, 5.0)
        misses = 0
        held_rise = 0.0                                 # how far above `level` the hand was when it closed on the thing

        def rise_now() -> float:
            return max(0.0, float(arm.ee() @ up) - level)

        for i in range(a.n):
            leases.renew(a.arm, token)
            # put it down within 3 cm of the spot, each round elsewhere: the table in the picture changes a little
            base = spot_hand + across * float(rng.uniform(-0.03, 0.03)) + heading * float(rng.uniform(-0.03, 0.03))
            here = arm.ee()
            if abs(level + 0.03 + held_rise - float(here @ up)) > 0.012:
                go(here + up * (level + 0.03 + held_rise - float(here @ up)), 2.0)
            go(base + up * (0.03 + held_rise), 3.0)
            # a hand that closed higher holds the thing that much lower in the jaws: it is on the table that much
            # sooner (2026-12-08 21:35: put down at `level` after a close 13 mm up, the thing was pressed and sprang away)
            go(base + up * held_rise, 2.0)
            arm.grip(OPEN)
            holding = False
            lies = base
            kind = kind_of(i, rng)
            off_across, off_along = offset(rng, kind, a.side)
            aim = lies + across * off_across + heading * off_along
            go(aim + up * UP_M, 3.5)                    # up and over in one move: a short sideways move alone does not move the arm
            hover = hiw.fresh(wrist, time.time())       # over the place, before coming down
            rise = float(rng.uniform(0.0, a.rise_mm)) / 1000.0
            go(aim + up * rise, 3.0)
            held = close_here(kind, hover, round=i, across_mm=round(off_across * 1000, 1), along_mm=round(off_along * 1000, 1),
                              rise_mm=round(rise * 1000, 1))
            if held:
                holding = True
                lies = arm.ee()                         # it came to the jaws' middle: the hand's place is its place
                held_rise = rise_now()
                lies = lies + up * (level - float(lies @ up))     # ... at the height it is held at on the table
                misses = 0
                continue
            arm.grip(OPEN)
            go(arm.ee() + up * UP_M, 3.0)
            go(lies + up * UP_M, 3.0)
            hover = hiw.fresh(wrist, time.time())
            go(lies, 3.0)
            back = close_here("back", hover, round=i, across_mm=0.0, along_mm=0.0)
            if back:
                holding, misses = True, 0
                lies = arm.ee()
                held_rise = rise_now()
                continue
            misses += 1
            arm.grip(OPEN)
            go(lies + up * UP_M, 3.0)
            go(lies, 3.0)                               # once more at the same place, for the next round's put-down
            if arm.grip(0.0).get("holding_something"):
                holding = True
                held_rise = rise_now()
                continue
            arm.grip(OPEN)
            go(lies + up * UP_M, 3.0)
            # it is no longer where the hand left it (pushed, or dragged by the wrist cable): find it and take it again
            got = find(tf.table(lies)[:2])
            axes = take(*got) if got is not None and tries < a.n // 4 + 3 else None
            if axes is None:
                say(stopped="the thing was lost and not taken again")
                break
            heading, across = axes
            holding = True
            held_rise = rise_now()
            spot_hand = arm.ee() + up * (level - float(arm.ee() @ up))
            spot_hand = spot_hand + (tf.robot(spot[0], spot[1], 0.0) - tf.robot(*tf.table(spot_hand)[:2], 0.0))
    finally:
        try:
            if holding:                                 # put it down before folding
                arm.grip(OPEN)
            arm.move_by(*(up * UP_M))
            arm.go_zero()
            arm.park()
        finally:
            leases.release(a.arm, token)
    say(run=run, examples=examples, trained={when: hiw.train(a.arm, when) for when in hiw.WHENS})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
