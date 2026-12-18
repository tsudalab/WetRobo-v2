"""Read-only timed-gripper log metrics; first validated offline 2026-10-12.

Uses only recorded encoder ratios and host timestamps. Does not connect to the
robot, infer finger pressure, or establish that an object was grasped.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def analyze(rows: list[dict]) -> dict:
    """Measure the command span and bracket 90% of observed encoder travel."""
    commands = [r for r in rows if r.get("phase") == "gripper_command"]
    feedback = [r for r in rows if r.get("phase") == "gripper_feedback"]
    completed = [r for r in rows if r.get("phase") == "gripper_complete"]
    if not commands or not feedback:
        raise ValueError("Log must contain gripper commands and feedback")
    stamps = [float(r["unix_s"]) for r in rows]
    if not all(math.isfinite(t) for t in stamps) or any(b < a for a, b in zip(stamps, stamps[1:])):
        raise ValueError("Host timestamps are not finite and nondecreasing")
    for items, key in ((commands, "ratio"), (feedback, "gripper_ratio")):
        if any(not math.isfinite(float(r[key])) or not 0 <= float(r[key]) <= 1 for r in items):
            raise ValueError("Aperture ratios must be finite and in [0,1]")
    t0 = float(commands[0]["unix_s"])
    before = [r for r in feedback if float(r["unix_s"]) <= t0]
    after = [r for r in feedback if float(r["unix_s"]) > t0]
    if not before or not after:
        raise ValueError("Need feedback bracketing the first command")
    initial, final = before[-1], after[-1]
    start = float(initial["gripper_ratio"])
    end = float(final["gripper_ratio"])
    travel = end - start
    requested = float(commands[-1]["ratio"]) - start
    crossings = None
    if abs(travel) > 1e-6 and requested * travel > 0:
        threshold = start + .9 * travel
        prev = initial
        for row in after:
            value = float(row["gripper_ratio"])
            if (value - threshold) * travel >= 0:
                low = max(0., float(prev["unix_s"]) - t0)
                high = float(row["unix_s"]) - t0
                crossings = {
                    "threshold_ratio": threshold,
                    "first_observed_s_after_first_command": high,
                    "crossing_bracket_s_after_first_command": [low, high],
                    "sampling_bracket_width_s": high - low,
                }
                break
            prev = row
    result = completed[-1].get("result", {}) if completed else {}
    sequence = [initial, *after]
    return {
        "kind": "read_only_timed_gripper_analysis",
        "command_count": len(commands),
        "feedback_count": len(feedback),
        "first_to_last_command_elapsed_s": float(commands[-1]["unix_s"]) - t0,
        "reported_command_ramp_elapsed_s": result.get("command_ramp_elapsed_s"),
        "requested_duration_s": result.get("requested_duration_s"),
        "max_command_gap_s": max((float(b["unix_s"]) - float(a["unix_s"]) for a, b in zip(commands, commands[1:])), default=0.),
        "start_measured_ratio": start,
        "end_measured_ratio": end,
        "signed_encoder_change_ratio": travel,
        "absolute_encoder_travel_ratio": abs(travel),
        "measured_direction": "close" if travel < -1e-6 else "open" if travel > 1e-6 else "stationary",
        "time_to_90_percent_of_measured_travel": crossings,
        "max_feedback_gap_s_during_motion": max(float(b["unix_s"]) - float(a["unix_s"]) for a, b in zip(sequence, sequence[1:])),
        "completed": bool(completed),
        "gripper_settled": result.get("gripper_settled"),
        "faults": [r.get("error") for r in rows if r.get("phase") == "fault"],
        "limitations": [
            "Command span uses host log times; reported ramp elapsed uses the runtime monotonic clock and includes first observation delay.",
            "90% refers to observed start-to-final encoder travel, not full commanded travel or physical contact time.",
            "Crossing bracket reflects sampling only; feedback age and RPC/logging latency add unknown timing uncertainty.",
            "Encoder travel and arm torque do not measure finger pressure or prove object grasp.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.log.read_text().splitlines() if line.strip()]
    report = analyze(rows)
    report["log"] = str(args.log.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report[key] for key in (
        "first_to_last_command_elapsed_s", "reported_command_ramp_elapsed_s",
        "start_measured_ratio", "end_measured_ratio",
        "time_to_90_percent_of_measured_travel", "completed", "faults",
    )}, indent=2))


if __name__ == "__main__":
    main()
