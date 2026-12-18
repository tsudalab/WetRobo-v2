#!/usr/bin/env python3
"""How far an arm's wrist (joint 6) really turns: from home, turn it in small steps each way until it stops.

The planner's model lets joint 6 turn about +-3 rad. On firstbench none of the four Pipers does: arm1 stops
hard at +1.336 rad, arm3 at +2.185, arm4 at -1.708 (cable, gripper, control limit), and a plan that needed
more ended in a stalled wrist mid-task. The measured range goes into the arm's profile as
`reach_rad: {"6": [low, high]}`, and planning keeps inside it (Arm.joint_ranges); `--write` also puts it
into `limits.tool_roll_joint_rad` with its source, which Arm.roll_tool asks for before it turns the wrist.

    python3 hub/cli.py acquire arm2 --purpose "wrist reach"       # your own lease first; the arm goes to zero
    python3 admin/site/measure_wrist_reach.py arm2                # about five minutes; prints the range
    python3 admin/site/measure_wrist_reach.py arm2 --write        # the same, and writes it into site/arms/arm2.json
    python3 hub/cli.py release arm2

The wrist turns at the home pose, gripper as it is: keep 15 cm free around the gripper. A step that meets
resistance ends that direction (torque above 1 N m, less than 40 % of the step moved, or the arm's own
torque stop); the arm then backs off 0.15 rad. Steps, pictures at both ends and the result are kept under
state/analysis/joint6_<arm>_<date>/. This is the script that measured arm1, arm3 and arm4 (2026-12-03/04).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

FAR = 2.95              # as far as the sweep tries each way, rad
BACK_OFF = 0.15


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("arm")
    parser.add_argument("--write", action="store_true", help="write reach_rad into site/arms/<arm>.json")
    args = parser.parse_args(argv)

    import numpy as np
    from hub import multiview
    from hub.motion import Arm

    out = ROOT / "state" / "analysis" / f"joint6_{args.arm}_{time.strftime('%Y%m%d')}"
    out.mkdir(parents=True, exist_ok=True)
    arm = Arm(args.arm)
    log = (out / "steps.jsonl").open("a")

    def sample():
        qs, ts = [], []
        for _ in range(6):
            qs.append(arm.q())
            ts.append(arm.torque())
            time.sleep(0.05)
        return np.mean(qs, 0), np.mean(ts, 0)

    def shot(name):
        try:
            multiview.snapshot_all(arm=args.arm, output=str(out / f"{name}_{time.strftime('%H%M%S')}"))
            return "saved"
        except Exception as exc:                        # noqa: BLE001 - the measurement stands without a picture
            return f"snapshot failed: {exc}"

    def sweep(sign):
        """Turn toward sign * FAR; where it stopped and why, and the farthest angle reached."""
        farthest = None
        while True:
            q, _ = sample()
            farthest = float(q[5])
            if sign * (sign * FAR - q[5]) <= 0.03:
                return None, farthest
            step = sign * min(0.1 if abs(q[5] - home[5]) < 1.0 else 0.04, abs(sign * FAR - q[5]))
            target = q.copy()
            target[5] += step
            moved_by = arm.move_joints_to(target, 1.5)
            q2, t2 = sample()
            moved = q2[5] - q[5]
            row = dict(from_rad=round(float(q[5]), 4), commanded=round(float(step), 3), moved=round(float(moved), 4),
                       torque6=round(float(t2[5]), 3), contact=bool(moved_by.get("contact")))
            log.write(json.dumps(row) + "\n")
            log.flush()
            print(row, flush=True)
            farthest = float(q2[5])
            if moved_by.get("contact") or abs(t2[5]) > 1.0 or (abs(step) >= 0.03 and abs(moved) < 0.4 * abs(step)):
                return dict(at_rad=round(float(q2[5]), 4), torque6=round(float(t2[5]), 3),
                            contact=bool(moved_by.get("contact"))), farthest

    def back(by):
        target = arm.q()
        target[5] += by
        arm.move_joints_to(target, 2.0)

    result = {"arm": args.arm, "measured": time.strftime("%Y-%m-%d %H:%M")}
    print("home", arm.go_home(6.0).get("reached"), flush=True)
    home, _ = sample()
    result["home_q"] = [round(float(v), 4) for v in home]
    result["positive"], high = sweep(+1)
    result["positive_pictures"] = shot("positive_end")
    if result["positive"]:
        back(-BACK_OFF)
    print("home", arm.go_home(6.0).get("reached"), flush=True)
    result["negative"], low = sweep(-1)
    result["negative_pictures"] = shot("negative_end")
    if result["negative"]:
        back(+BACK_OFF)
    print("home", arm.go_home(6.0).get("reached"), flush=True)
    zero = arm.to_zero(5.0)
    result["zero"] = dict(at_zero=zero.get("at_zero"), worst=zero.get("worst_joint_error_rad"))
    result["reach_rad"] = {"6": [round(low, 3), round(high, 3)]}
    stops = {name: ("turns freely as far as tried" if result[name] is None else
                    f"stops at {result[name]['at_rad']} rad ({abs(result[name]['torque6']):.2f} N m"
                    f"{', the arm stopped itself' if result[name]['contact'] else ''})")
             for name in ("negative", "positive")}
    result["reach_note"] = (f"How far a joint really turns, where that is less than the IK model says; planning keeps "
                            f"inside it (Arm.joint_ranges). Joint 6 measured {time.strftime('%Y-%m-%d')} at the home pose "
                            f"with admin/site/measure_wrist_reach.py: going negative it {stops['negative']}, going positive "
                            f"it {stops['positive']}. About {np.degrees(high - low):.0f} deg per grasp. "
                            f"Records: state/analysis/{out.name}/.")
    (out / "report.json").write_text(json.dumps(result, indent=1) + "\n")
    print("RESULT", json.dumps({k: result[k] for k in ("reach_rad", "negative", "positive", "zero")}), flush=True)
    profile = ROOT / "site" / "arms" / f"{args.arm}.json"
    if args.write:
        text = profile.read_text()
        data = json.loads(text)
        data["reach_rad"] = {**(data.get("reach_rad") or {}), **result["reach_rad"]}
        data["reach_note"] = result["reach_note"]
        # the same range for Arm.roll_tool, which turns the wrist only inside limits it is told were measured
        data.setdefault("limits", {})["tool_roll_joint_rad"] = result["reach_rad"]["6"]
        data["limits"]["tool_roll_limit_source"] = result["reach_note"]
        profile.write_text(json.dumps(data, indent=2, ensure_ascii="\\u" in text) + "\n")
        print(f"written into {profile}", flush=True)
    else:
        print(f"put into {profile}:\n" + json.dumps({"reach_rad": result["reach_rad"], "reach_note": result["reach_note"]},
                                                    indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
