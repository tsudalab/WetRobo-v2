#!/usr/bin/env python3
"""The height of an arm's table along the arm's own vertical, by touching it: `frame.table_up_m` in its profile.

Everything that reasons about heights above the table (see/rack-holes, move/top-down-reach, the tip
calibration) reads `frame.table_up_m` from the arm's profile and falls back to 0.3895 m, which is firstbench's
tables as one arm once touched them. Another bench, another mount or another arm has another number: arm1
itself read 5.4 mm higher at the spot touched on 2026-12-05. This measures it with contact/touch-height.

    python3 hub/cli.py acquire arm1 --purpose "table height"      # your own lease first
    # bring the gripper over a bare spot of the table, 3-15 cm above it (go_home, or by hand from the monitor)
    python3 admin/site/measure_table_height.py arm1               # points the gripper down where it stands, touches three times
    python3 admin/site/measure_table_height.py arm1 --write       # the same, and writes frame.table_up_m into site/arms/arm1.json
    python3 admin/site/measure_table_height.py arm1 --drill 10    # and ten more touches, counted (python3 api/tasks/drill/drill.py tally)
    python3 hub/cli.py release arm1

The gripper is closed and pointed straight down where the arm stands (the jaws swing an arc: keep 15 cm
free around them), then lowered by touch (4 cm a descent, up to six descents) until the fingertips meet
the table, and twice more from 2 cm above. Nothing but the bare table may be under the fingertips. The
three touches should agree within a millimetre; the median is the table's height. The arm ends at home.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "api" / "contact" / "touch-height"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("arm")
    parser.add_argument("--write", action="store_true", help="write frame.table_up_m into site/arms/<arm>.json")
    parser.add_argument("--drill", type=int, default=0, metavar="N",
                        help="then touch the same spot N more times as the drill touch_table (api/tasks/drill)")
    args = parser.parse_args(argv)

    import numpy as np
    import touch_height
    from hub.motion import Arm

    arm = Arm(args.arm)
    out = ROOT / "state" / "analysis" / f"table_height_{args.arm}_{time.strftime('%Y%m%d')}"
    log = str(out / "touches.jsonl")                    # every descent with its trace, for whoever doubts a touch
    up = touch_height._up(arm)
    tip = float(arm.profile["tool"]["jaw_tip_link6_m"][2])
    arm.grip(0.0)
    lean = float(np.degrees(np.arccos(np.clip(-np.asarray(arm.tool_axis(), float) @ up, -1, 1))))
    if lean > 3.0:
        print(f"pointing the gripper down (it leaned {lean:.0f} deg)", flush=True)
        arm.point_down()
    touches = []
    for descent in range(6):
        result = touch_height.measure(arm, 0.04, log=log)
        print(f"descent {descent + 1}: touched {result['touched']}, went down {result['descended_mm']} mm "
              f"{result.get('stopped', '')}", flush=True)
        if result["touched"]:
            touches.append(result)
            break
        if result.get("stopped"):
            break
    if not touches:
        print("nothing was met: start lower, or see the last line above", flush=True)
        return 1
    for _ in range(2):
        here = arm.ee()
        over = here + up * (touches[-1]["touch"]["flange_up_m"] + 0.02 - float(here @ up))
        arm.move_to(over, tolerance_m=0.002, passes=4, tool_axis=-up, solver="position_axis")
        result = touch_height.measure(arm, 0.04, log=log)
        print(f"again: touched {result['touched']}, went down {result['descended_mm']} mm", flush=True)
        if result["touched"]:
            touches.append(result)
    heights = [t["touch"]["tip_up_m"] for t in touches]
    table_up = round(float(np.median(heights)), 4)
    span_mm = round((max(heights) - min(heights)) * 1000, 2)
    was = float((arm.profile.get("frame") or {}).get("table_up_m", touch_height.DEFAULT_TABLE_UP_M))
    point = touches[-1]["touch"]["tip_m"]
    note = (f"the table's height along frame.vertical_m, by touch ({len(heights)} touches within {span_mm} mm, "
            f"{time.strftime('%Y-%m-%d')}, admin/site/measure_table_height.py, closed fingertips at {point} in the "
            f"robot frame); {was} was used before")
    drilled = None
    if args.drill:
        # This arm's own count: touch-height's rule was settled on firstbench's arm1, and a rate measured there
        # says nothing about another arm's joints.
        drilled = touch_height.practise(arm, point, args.drill, name="touch_table",
                                        note=f"{args.arm}, bare table, after admin/site/measure_table_height.py")
    try:                                                # a little straight up first, so the jaws leave the table cleanly
        arm.move_to(arm.ee() + up * 0.03, tolerance_m=0.004, passes=2, tool_axis=-up, solver="position_axis")
    except Exception as exc:                            # noqa: BLE001 - home is reachable from anywhere
        print(f"no straight way up from here ({type(exc).__name__}); going home", flush=True)
    print("home", arm.go_home(6.0).get("reached"), flush=True)
    print("RESULT", json.dumps({"table_up_m": table_up, "touches_mm_from_it": [round((h - table_up) * 1000, 2) for h in heights],
                                "span_mm": span_mm, "was": was, "changes_by_mm": round((table_up - was) * 1000, 1),
                                "fingertip_m": point, "tip_length_m": tip}), flush=True)
    if drilled:
        print("DRILL", json.dumps({k: drilled.get(k) for k in ("ok", "trials", "interval_95", "why_failed", "tip_up_m")}), flush=True)
    if span_mm > 1.5:
        print("the touches disagree by more than 1.5 mm: something soft or movable under the fingertips? "
              "Look, and measure again before writing.", flush=True)
    profile = ROOT / "site" / "arms" / f"{args.arm}.json"
    if args.write:
        text = profile.read_text()
        data = json.loads(text)
        data.setdefault("frame", {})["table_up_m"] = table_up
        data["frame"]["table_up_note"] = note
        profile.write_text(json.dumps(data, indent=2, ensure_ascii="\\u" in text) + "\n")
        print(f"written into {profile}", flush=True)
    else:
        print(f"put into {profile} under \"frame\":\n" + json.dumps({"table_up_m": table_up, "table_up_note": note}, indent=2),
              flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
