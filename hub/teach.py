"""Teach a path by hand and play it back: the arm is moved by a person while its joints are
recorded; later the same joints are commanded again, segment by segment.

Written for the SO-101 on partnerlab (2026-11-04, operator: "I want to record the route from rest
to the microscope"), on the hub's Arm interface so it works for any driver that reads q and moves joints.

    python3 hub/teach.py record --arm arm1 --name rest_to_microscope [--hz 10] [--max-s 300]
        samples q, the tool point and the gripper until stopped (Ctrl-C, or a file
        state/paths/<name>.stop appears); writes state/paths/<name>.json
    python3 hub/teach.py replay --arm arm1 --name rest_to_microscope [--step-deg 12] [--dry-run]
        plays the recorded joints back as segments of at most --step-deg per joint, with
        the lowest recorded tool height (minus a margin) as the reviewed floor on an SO-101
    python3 hub/teach.py show --name rest_to_microscope

The recording is thinned to the points where some joint moved by more than --min-deg from
the last kept point, so a pause while teaching does not become a stop while playing.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PATHS = ROOT / "state" / "paths"


def record(arm_name: str, name: str, hz: float, max_s: float, min_deg: float) -> dict:
    from hub import motion
    arm = motion.Arm(arm_name)
    PATHS.mkdir(parents=True, exist_ok=True)
    stop = PATHS / f"{name}.stop"
    stop.unlink(missing_ok=True)
    samples, last_kept = [], None
    t0 = time.time()
    print(json.dumps({"recording": name, "arm": arm_name, "stop_file": str(stop)}), flush=True)
    try:
        while time.time() - t0 < max_s and not stop.exists():
            s = arm.state()
            q = np.degrees(np.asarray(s["q_rad"], float))
            row = {"t": round(time.time() - t0, 3), "q_deg": [round(float(v), 2) for v in q],
                   "ee_m": [round(float(v), 4) for v in (s.get("ee_xyz_m") or [])],
                   "gripper": round(float(s.get("gripper_ratio", 0.0)), 3)}
            if last_kept is None or np.max(np.abs(q - last_kept)) >= min_deg:
                samples.append(row)
                last_kept = q
            time.sleep(1.0 / hz)
    except KeyboardInterrupt:
        pass
    stop.unlink(missing_ok=True)
    out = {"name": name, "arm": arm_name, "recorded": time.strftime("%Y-%m-%d %H:%M"), "hz": hz, "min_deg": min_deg,
           "points": samples, "duration_s": round(time.time() - t0, 1),
           "z_min_m": min((p["ee_m"][2] for p in samples if len(p["ee_m"]) == 3), default=None)}
    (PATHS / f"{name}.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({"saved": str(PATHS / f"{name}.json"), "points": len(samples),
                      "duration_s": out["duration_s"], "z_min_m": out["z_min_m"]}), flush=True)
    return out


def segments(points: list[dict], step_deg: float) -> list[list[float]]:
    """The joint targets to command: every kept point, with a long jump split so that no
    joint moves more than step_deg in one segment."""
    out: list[list[float]] = []
    prev = None
    for p in points:
        q = np.asarray(p["q_deg"], float)
        if prev is not None:
            n = int(math.ceil(float(np.max(np.abs(q - prev))) / step_deg))
            for i in range(1, n):
                out.append([float(v) for v in (prev + (q - prev) * i / n)])
        out.append([float(v) for v in q])
        prev = q
    return out


def replay(arm_name: str, name: str, step_deg: float, floor_margin_m: float, dry_run: bool,
           start_tolerance_deg: float, from_nearest: bool = False, simultaneous: bool = False,
           reverse: bool = False) -> dict:
    from hub import motion
    path = json.loads((PATHS / f"{name}.json").read_text())
    pts = path["points"][::-1] if reverse else path["points"]     # reverse: back the way it came
    if not pts:
        raise SystemExit("empty path")
    arm = motion.Arm(arm_name)
    here = np.degrees(np.asarray(arm.state()["q_rad"], float))
    dists = [float(np.max(np.abs(here - np.asarray(p["q_deg"])))) for p in pts]
    start = int(np.argmin(dists)) if from_nearest else 0
    if dists[start] > start_tolerance_deg:
        raise SystemExit(f"the arm is {dists[start]:.1f} deg from the path's {'nearest' if from_nearest else 'first'} "
                         f"point; move it there (or go to rest) first")
    if start:
        print(json.dumps({"resuming_from_point": start, "of": len(pts), "off_deg": round(dists[start], 1)}), flush=True)
    segs = segments(pts[start:], step_deg)
    floor = (path["z_min_m"] - floor_margin_m) if path.get("z_min_m") is not None else None
    plan = {"name": name, "segments": len(segs), "step_deg": step_deg, "tip_floor_z_m": floor, "dry_run": dry_run}
    print(json.dumps(plan), flush=True)
    if dry_run:
        return plan
    done = []
    for i, q in enumerate(segs):
        kwargs = {"tip_floor_z_m": floor} if floor is not None else {}
        if simultaneous:
            kwargs["simultaneous"] = True
        try:
            r = arm.move_joints_to(np.radians(q), **kwargs)
        except TypeError:                                  # a driver without these arguments
            r = arm.move_joints_to(np.radians(q))
        done.append({"i": i, "q_deg": [round(v, 1) for v in q], "result": str(r)[:120]})
        print(json.dumps(done[-1]), flush=True)
    return {**plan, "done": len(done)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--arm", default="arm1")
    r.add_argument("--name", required=True)
    r.add_argument("--hz", type=float, default=10.0)
    r.add_argument("--max-s", type=float, default=300.0)
    r.add_argument("--min-deg", type=float, default=1.0)
    p = sub.add_parser("replay")
    p.add_argument("--arm", default="arm1")
    p.add_argument("--name", required=True)
    p.add_argument("--step-deg", type=float, default=12.0)
    p.add_argument("--floor-margin-m", type=float, default=0.01)
    p.add_argument("--start-tolerance-deg", type=float, default=15.0)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--from-nearest", action="store_true", help="continue from the recorded point nearest the arm")
    p.add_argument("--simultaneous", action="store_true", help="SO-101: move shoulder and elbow together in a segment")
    p.add_argument("--reverse", action="store_true", help="play the path backwards (with --from-nearest: back to its start)")
    s = sub.add_parser("show")
    s.add_argument("--name", required=True)
    a = ap.parse_args()
    if a.cmd == "record":
        record(a.arm, a.name, a.hz, a.max_s, a.min_deg)
    elif a.cmd == "replay":
        replay(a.arm, a.name, a.step_deg, a.floor_margin_m, a.dry_run, a.start_tolerance_deg, a.from_nearest,
               a.simultaneous, a.reverse)
    else:
        path = json.loads((PATHS / f"{a.name}.json").read_text())
        print(json.dumps({k: v for k, v in path.items() if k != "points"}, indent=1))
        for p in path["points"][:: max(1, len(path["points"]) // 12)]:
            print(p["t"], p["q_deg"], p["ee_m"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
