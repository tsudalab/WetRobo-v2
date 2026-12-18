#!/usr/bin/env python3
"""How far an arm's joint torques rise in its own free motion: the numbers its firm-contact stop waits for.

The early stop on a firm contact (hub/rt/firm_contact.py) ends a move when the joint torques rise by more than
free motion makes them. What free motion makes differs from arm to arm: on firstbench arm3's wrist (joint 5) rises
1.4 N m by itself every time it comes back from pointing straight down - a cable loop at the wrist - and the stop
took that for a contact (2026-12-06). So each arm measures its own: the ordinary transitions, in free air, with the
stop standing aside, and the largest rise it kept up goes into its profile with a margin.

    python3 hub/cli.py acquire arm3 --purpose "free rise"              # your own lease first; the arm goes to zero
    python3 admin/site/measure_free_rise.py arm3 --spot 0.17 0.09      # about twenty minutes; prints what it found
    python3 admin/site/measure_free_rise.py arm3 --spot 0.17 0.09 --write   # ... and writes torque_model.firm_rise_Nm
    python3 hub/cli.py release arm3

--spot is a clear patch of table in front of the arm (metres forward and to the left of its base axis; give
several for several): the closed fingers go there pointing straight down, 10 cm and 5 cm above the table, never
lower. The air above the spot and the way between home and zero must be free. Each cycle is zero -> home ->
over each spot -> home; nothing is touched. Only the moves over the spots are counted: the way to home and to
zero is not watched by the stop at all (hub.motion: the arm's own cables load the joints on it). A joint whose
number comes out well above the default is worth a look at the arm (a cable, a rubbing cover): the stop is that
much less sensitive there.
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MARGIN = 1.15           # the written number is this many times the largest rise seen
STEP_NM = 0.05


def _keep_lease(arm_name: str) -> None:
    """Renew the caller's lease after each cycle: on firstbench a cycle takes 6-7 minutes, and a 20-minute lease ran out
    under arm1 and arm2 in their third cycle (2026-12-08); the run then stopped with nothing written."""
    try:
        from hub import identity, leases
        token = identity.token_path(arm_name).read_text().strip()
        leases.renew(arm_name, token)
    except Exception as exc:                            # noqa: BLE001 - a lease held another way is the caller's to keep
        print(json.dumps({"lease_not_renewed": f"{type(exc).__name__}: {str(exc)[:120]}"}), flush=True)


def measure(arm_name: str, spots: list, cycles: int = 3) -> dict:
    import numpy as np
    from hub.calibrate_tip import TIP_M, TableFrame
    from hub.motion import Arm
    from hub.rt.firm_contact import RISE_NM, peak_rise
    arm = Arm(arm_name)
    frame = TableFrame(arm)
    counted = []                                       # (from, to): the moves over the spots
    with arm.pressing():                               # measuring free motion: the stop stands aside
        arm.grip(0.0, settle_s=0.8)
        for cycle in range(cycles):
            arm.go_home(6.0)
            for forward, left in spots:
                began = time.time()
                for height in (0.10, 0.05, 0.10):
                    arm.move_to(frame.robot(forward, left, height) - TIP_M * frame.down, tool_axis=frame.down)
                counted.append((began, time.time()))
                arm.go_home(6.0)
            arm.park(6.0)
            _keep_lease(arm_name)
            print(json.dumps({"cycle": cycle + 1, "of": cycles}), flush=True)
    expected = arm._expected_torque()
    peaks, worst = [], {}
    for path in sorted(glob.glob(str(ROOT / "state" / "motion" / f"{arm_name}-1*"))):
        name = Path(path).name
        try:
            started = float(name.split("-")[-1])
        except ValueError:
            continue
        if not any(a - 1 <= started <= b for a, b in counted):
            continue
        rows = []
        for line in open(path):
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
        peak = peak_rise(rows, expected)
        peaks.append(peak)
        for j in range(5):
            if peak[j] > worst.get(j, (0, None))[0]:
                worst[j] = (float(peak[j]), name)
    if not peaks:
        return {"arm": arm_name, "measured": False, "reason": "no motion logs from this run"}
    top = np.max(peaks, axis=0)
    numbers = [float(max(RISE_NM[j], np.ceil(MARGIN * top[j] / STEP_NM) * STEP_NM)) for j in range(5)]
    return {"arm": arm_name, "measured": True, "segments": len(peaks), "cycles": cycles, "spots": spots,
            "largest_rise_Nm": [round(float(v), 3) for v in top[:5]],
            "at": {str(j + 1): worst[j][1] for j in sorted(worst)},
            "default_Nm": [float(v) for v in RISE_NM[:5]],
            "firm_rise_Nm": [round(v, 2) for v in numbers] + [None],
            "raised": [j + 1 for j in range(5) if numbers[j] > RISE_NM[j] + 1e-9],
            "date": time.strftime("%Y-%m-%d")}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("arm")
    parser.add_argument("--spot", nargs=2, type=float, action="append", required=True, metavar=("FORWARD", "LEFT"))
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--write", action="store_true", help="write torque_model.firm_rise_Nm into site/arms/<arm>.json")
    args = parser.parse_args(argv)
    result = measure(args.arm, [tuple(s) for s in args.spot], args.cycles)
    print("RESULT", json.dumps(result), flush=True)
    if not result["measured"]:
        return 1
    if args.write:
        profile = ROOT / "site" / "arms" / f"{args.arm}.json"
        text = profile.read_text()
        data = json.loads(text)
        model = dict(data.get("torque_model") or {})
        model["firm_rise_Nm"] = result["firm_rise_Nm"]             # null for joint 6: left out
        model["firm_rise_note"] = (
            f"what the early stop on a firm contact waits for on this arm (hub/rt/firm_contact.py; joint 6 is left "
            f"out): the larger of the default {result['default_Nm']} and {MARGIN} times the largest rise of its own "
            f"free motion, {result['largest_rise_Nm']} N m over {result['segments']} segments (closed fingers "
            f"straight down over {result['spots']}; admin/site/measure_free_rise.py, {result['date']})."
            + (f" Joints {result['raised']} rise more than the default allows by themselves: look at the arm "
               f"(a cable at the wrist?); the stop is less sensitive there until that is put right."
               if result["raised"] else ""))
        data["torque_model"] = model
        profile.write_text(json.dumps(data, indent=2, ensure_ascii="\\u" in text) + "\n")
        print(f"written into {profile}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
