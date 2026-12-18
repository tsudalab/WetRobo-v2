"""Return joint 6 (the mounted-tool roll) to a recorded angle, with the operator's say-so.

Joint 6 is outside normal control (site/arms/arm1.json driven_joints), so go_zero/go_home
leave it wherever an experiment put it — and a rolled gripper looks different to the
cameras, which spoils the gripper-as-marker calibration. This follows the operator-
authorised procedure of 2026-10-17 (methods/operator_qualified_flask_gripper_roll_*):

  1. own lease; joint 6 registered TEMPORARILY (driven_joints + the proposed
     ±2.0944 rad limits), the original profile saved and restored on every outcome
  2. plan with the public roll API (fixed jaw point, depth-checked sweep) — nothing moves
  3. with --execute: a fresh isolated response (~0.05 rad, the other joints must not
     move), then roll_tool_by to the target with its measured receipt
  4. hold, restore the profile, give the arm back

    python3 hub/restore_tool_roll.py --target-rad -1.761 --camera side            # plan only
    python3 hub/restore_tool_roll.py --target-rad -1.761 --camera side --execute  # operator said so

No guard is relaxed: torque, tracking, workspace, clearance and lease checks are the
public API's own. Every run writes state/tool_roll_restore/<time>/report.json.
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

LIMIT_RAD = 2.0944
OUT = ROOT / "state" / "tool_roll_restore"


def run(arm_name: str, target_rad: float, camera: str, execute: bool) -> dict:
    from hub import leases
    from hub.calibrate import _give_back, _take_arm
    from hub.motion import Arm
    if not -LIMIT_RAD < target_rad < LIMIT_RAD:
        raise ValueError(f"target outside the proposed joint-6 interval ±{LIMIT_RAD} rad")
    out = OUT / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    path = ROOT / "site" / "arms" / f"{arm_name}.json"
    original = path.read_bytes()
    (out / "original_profile.json").write_bytes(original)
    report: dict = {"target_rad": target_rad, "camera": camera, "execute": execute, "started_s": time.time(),
                    "motion_commanded": False}
    token, ours = _take_arm(arm_name, "return joint 6 to a recorded angle (operator-authorised)", 900)
    arm = None
    temp = path.with_name(path.name + ".tool_roll.tmp")
    try:
        profile = json.loads(original)
        profile["driven_joints"] = sorted(set(profile["driven_joints"]) | {5})
        profile.setdefault("limits", {}).update({
            "tool_roll_joint_rad": [-LIMIT_RAD, LIMIT_RAD],
            "tool_roll_limit_source": "Conservative intersection (the run09 joint6 limit audit, as in "
                                      "experiments/molmo_er_grasp/roll_api/limit_profile_proposal.json): driver URDF "
                                      "±2.0944, hub MJCF ±3, native factory ±2.95 rad; temporary, operator-authorised"})
        profile["driven_joints_note"] = "TEMPORARY operator-authorised joint-6 restore; restored after the call. " + str(out)
        changed = (json.dumps(profile, indent=2, ensure_ascii=False) + "\n").encode()
        temp.write_bytes(changed)
        temp.replace(path)
        arm = Arm(arm_name, token=token)
        q = arm.q()
        report["before_q_rad"] = [round(float(v), 4) for v in q]
        probe = arm.plan_tool_roll(5.0, camera)              # sign of joint 6 per tool degree
        sign = float(probe["joint6_roll_sign"])
        total_deg = math.degrees((target_rad - q[5]) * sign)
        report["joint6_roll_sign"] = sign
        report["total_deg"] = round(total_deg, 2)
        plan = arm.plan_tool_roll(total_deg, camera)
        report["plan_ok"] = bool(plan["ok"])
        report["plan_min_clearance_m"] = min(s["min_clearance_m"] for s in plan["sweep"]["segments"])
        if not plan["ok"]:
            report["refused"] = "the clearance sweep failed; nothing moved"
            return report
        if not execute:
            report["note"] = "plan only; run again with --execute to move"
            return report
        report["motion_commanded"] = True
        step = math.copysign(math.degrees(0.05), total_deg)  # fresh isolated response first
        from hub.tool_roll import ToolRollRefused
        q0 = arm.q()
        try:
            first = arm.roll_tool_by(step, camera, timeout_s=60)
        except ToolRollRefused as exc:      # the endpoint deadband, not the response, is judged below
            first = exc.report or {}
        q1 = arm.q()
        report["response"] = {"receipt_reached": first.get("reached"), "dq6": float(q1[5] - q0[5]),
                              "other_joints_max_drift": float(np.max(np.abs(q1[:5] - q0[:5])))}
        if not (0.02 < abs(q1[5] - q0[5]) < 0.08 and np.max(np.abs(q1[:5] - q0[:5])) < 0.003):
            report["refused"] = "joint 6 did not respond cleanly to the small test; stopped there"
            return report
        rest = math.degrees((target_rad - arm.q()[5]) * sign)
        try:
            result = arm.roll_tool_by(rest, camera, timeout_s=180)
        except ToolRollRefused as exc:
            result = exc.report or {}
        report["result"] = {k: result.get(k) for k in ("reached", "requested_angle_deg", "achieved_angle_deg",
                                                      "remaining_angle_deg", "failed_criteria", "elapsed_s")}
        # Close enough is what this restore needs: the API's 0.5-degree endpoint can
        # stall in the joint's deadband (2026-10-21) after the bulk has been travelled.
        report["off_target_deg"] = round(math.degrees(abs(arm.q()[5] - target_rad)), 2)
        report["reached_within_3_deg"] = report["off_target_deg"] <= 3.0
    except Exception as exc:                            # noqa: BLE001 - recorded, profile restored below
        report["error"] = f"{type(exc).__name__}: {exc}"[:600]
        report["refusal_report"] = {k: v for k, v in (getattr(exc, "report", {}) or {}).items()
                                    if k in ("reached", "achieved_angle_deg", "remaining_angle_deg",
                                             "failed_criteria", "error")}
    finally:
        temp.write_bytes(original)
        temp.replace(path)
        report["profile_restored"] = path.read_bytes() == original
        if arm is not None:
            try:
                if report["motion_commanded"]:
                    arm.hold()
                report["after_q_rad"] = [round(float(v), 4) for v in arm.q()]
            except Exception as exc:                    # noqa: BLE001
                report["after_error"] = str(exc)[:200]
        _give_back(arm_name, token, ours)
        report["finished_s"] = time.time()
        (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        report["report"] = str(out / "report.json")
    return report


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--arm", default="arm1")
    p.add_argument("--target-rad", type=float, required=True)
    p.add_argument("--camera", default="side")
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    print(json.dumps(run(a.arm, a.target_rad, a.camera, a.execute), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
