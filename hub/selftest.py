"""Measure what `move_by` actually does, in every direction, before trusting it.

Run this after a mount changes, after a reboot, or whenever an arm starts
behaving oddly. It commands small displacements in free space, measures what the
arm achieved, and reports the three things that decide whether an agent can rely
on displacement commands: accuracy along the commanded axis, how much unintended
motion comes with it, and whether repeating the same request lands in the same
place.

    python3 hub/selftest.py --arm arm1 --distance-mm 30

Nothing here relaxes a guard, and every move returns to where it started.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub.motion import Arm, MotionRefused  # noqa: E402


def one_move(arm: Arm, axis: int, distance_m: float) -> dict:
    delta = np.zeros(3)
    delta[axis] = distance_m
    before = arm.ee()
    started = time.monotonic()
    result = arm.move_by(*delta)
    seconds = time.monotonic() - started
    after = arm.ee()
    moved = after - before
    along = float(moved[axis])
    cross = float(np.linalg.norm(np.delete(moved, axis)))
    return {"axis": "xyz"[axis], "commanded_mm": round(distance_m * 1000, 1),
            "achieved_mm": round(along * 1000, 2),
            "fraction": round(along / distance_m, 3),
            "cross_axis_mm": round(cross * 1000, 2),
            "residual_mm": result["residual_mm"],
            "within_tolerance": result["within_tolerance"],
            "passes": len(result["passes"]), "seconds": round(seconds, 1)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arm", default="arm1")
    parser.add_argument("--distance-mm", type=float, default=30.0)
    parser.add_argument("--repeats", type=int, default=3,
                        help="repetitions of the +z move, for the repeatability figure")
    parser.add_argument("--out", type=Path,
                        default=ROOT / "state" / "selftest_move_by.json")
    args = parser.parse_args()

    arm = Arm(args.arm)
    distance = args.distance_mm / 1000.0
    report: dict = {"arm": args.arm, "unix_s": time.time(),
                    "distance_mm": args.distance_mm,
                    "start_ee_m": [round(v, 4) for v in arm.ee().tolist()],
                    "directions": [], "repeatability": {}, "refusals": {}}

    for axis in (0, 1, 2):
        for sign in (+1, -1):
            try:
                out = one_move(arm, axis, sign * distance)
                out["direction"] = f"{'+-'[sign < 0]}{'xyz'[axis]}"
                report["directions"].append(out)
                print(json.dumps(out), flush=True)
                back = one_move(arm, axis, -sign * distance)   # put it back
                print(json.dumps({"return": back["achieved_mm"],
                                  "residual_mm": back["residual_mm"]}), flush=True)
            except MotionRefused as exc:
                report["directions"].append({"direction": f"{'+-'[sign < 0]}{'xyz'[axis]}",
                                             "refused": str(exc)})
                print(f"refused {'xyz'[axis]}{sign}: {exc}", flush=True)

    landings = []
    for _ in range(args.repeats):
        start = arm.ee().copy()
        one_move(arm, 2, distance)
        landings.append((arm.ee() - start).tolist())
        one_move(arm, 2, -distance)
    if len(landings) > 1:
        arr = np.asarray(landings)
        report["repeatability"] = {
            "n": len(landings),
            "mean_mm": [round(v * 1000, 2) for v in arr.mean(axis=0).tolist()],
            "spread_mm": [round(v * 1000, 2) for v in (arr.max(axis=0) - arr.min(axis=0)).tolist()],
            "stdev_mm": [round(float(statistics.pstdev(arr[:, i])) * 1000, 2) for i in range(3)]}

    report["end_ee_m"] = [round(v, 4) for v in arm.ee().tolist()]
    report["returned_within_mm"] = round(float(np.linalg.norm(
        np.asarray(report["end_ee_m"]) - np.asarray(report["start_ee_m"]))) * 1000, 2)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))

    good = [d for d in report["directions"] if "fraction" in d]
    if good:
        print("\n--- summary ---")
        print(f"axis accuracy (achieved/commanded): "
              f"min {min(d['fraction'] for d in good):.2f} "
              f"median {statistics.median(d['fraction'] for d in good):.2f} "
              f"max {max(d['fraction'] for d in good):.2f}")
        print(f"residual after correction: "
              f"max {max(d['residual_mm'] for d in good):.2f} mm, "
              f"within tolerance {sum(d['within_tolerance'] for d in good)}/{len(good)}")
        print(f"cross-axis motion: max {max(d['cross_axis_mm'] for d in good):.2f} mm")
        print(f"time per move: median {statistics.median(d['seconds'] for d in good):.1f} s")
    print(f"repeatability: {report['repeatability']}")
    print(f"returned to start within {report['returned_within_mm']} mm")
    print(f"refusals: {json.dumps(report['refusals'])[:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
