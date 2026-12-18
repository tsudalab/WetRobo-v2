#!/usr/bin/env python3
"""How much of the model's gravity torque each joint of an arm reports: the scale the firm-contact stop uses.

The early stop on a firm contact (hub/rt/firm_contact.py) looks at how far the joint torques rise within two
seconds. On a long move the arm's own weight shifts between the joints, so the stop first takes off what the
weight explains: the model's gravity torque at that pose times a scale per joint. The scale is measured, not
assumed: on firstbench joints 2 and 3 report 0.23-0.43 of the model's torque and joints 4 and 5 0.41-0.91, and the
four arms differ. Without a scale in the profile the stop still works, on the raw torque: fine for the ordinary
short segments, wider on long single moves.

    python3 admin/site/fit_torque_model.py arm2                 # prints the scale and how well it fits
    python3 admin/site/fit_torque_model.py arm2 --write         # ... and writes torque_model into site/arms/arm2.json

It moves nothing: it reads the arm's own motion logs (state/motion/<arm>-*, the rows of every guarded segment)
and fits torque = scale * model_gravity + offset per joint. A new arm needs a few hundred segments first: a
calibration run (hub/calibrate_tip.py) gives about 150.
"""
from __future__ import annotations

import argparse
import glob
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

JOINTS = (1, 2, 3, 4)            # joints 2-5 carry the arm's weight; joint 1 (upright) and joint 6 (the wrist's turn) do not
MIN_ROWS = 3000


def fit(arm_name: str, most: int = 400, seed: int = 0) -> dict:
    import numpy as np
    from hub.motion import Arm
    arm = Arm(arm_name)
    arm.profile = {**arm.profile, "torque_model": {"gravity_scale": [1.0] * 6}}     # the model's own, unscaled
    arm._gravity = None
    gravity = arm._expected_torque()
    files = [f for f in sorted(glob.glob(str(ROOT / "state" / "motion" / f"{arm_name}-1*"))) if "grip" not in f]
    random.Random(seed).shuffle(files)
    model, measured = [], []
    for path in files[:most]:
        try:
            for line in open(path):
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("phase") in ("step", "final_settle") and "q" in row and "torque_Nm" in row:
                    model.append(gravity(row["q"]))
                    measured.append(row["torque_Nm"])
        except OSError:
            continue
    if len(model) < MIN_ROWS:
        return {"arm": arm_name, "fitted": False, "rows": len(model),
                "reason": f"{len(model)} rows in {min(most, len(files))} segments; {MIN_ROWS} needed: move the arm "
                          f"about first (a calibration run gives enough)"}
    model, measured = np.asarray(model), np.asarray(measured)
    scale, offset, spread, corr = [0.0] * 6, [0.0] * 6, [None] * 6, [None] * 6
    for j in JOINTS:
        a, b = np.linalg.lstsq(np.c_[model[:, j], np.ones(len(model))], measured[:, j], rcond=None)[0]
        scale[j], offset[j] = round(float(a), 3), round(float(b), 3)
        spread[j] = round(float(np.std(measured[:, j] - a * model[:, j] - b)), 3)
        corr[j] = round(float(np.corrcoef(model[:, j], measured[:, j])[0, 1]), 3)
    return {"arm": arm_name, "fitted": True, "gravity_scale": scale, "offset_Nm": offset, "residual_sd_Nm": spread,
            "correlation": corr, "rows": int(len(model)), "segments": min(most, len(files)),
            "measured": time.strftime("%Y-%m-%d"),
            "note": "share of the model's gravity torque each joint reports (joints 2-5; 0 where the arm's weight "
                    "does not act), fitted on this arm's own motion logs by admin/site/fit_torque_model.py; "
                    "hub/rt/firm_contact.py takes it off before looking for a rise"}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("arm")
    parser.add_argument("--write", action="store_true", help="write torque_model into site/arms/<arm>.json")
    parser.add_argument("--segments", type=int, default=400, help="how many logged segments to read (a random sample)")
    args = parser.parse_args(argv)
    result = fit(args.arm, most=args.segments)
    print(json.dumps(result, indent=1))
    if not result["fitted"]:
        return 1
    if args.write:
        profile = ROOT / "site" / "arms" / f"{args.arm}.json"
        text = profile.read_text()
        data = json.loads(text)
        data["torque_model"] = {**(data.get("torque_model") or {}),
                                **{k: result[k] for k in ("gravity_scale", "residual_sd_Nm", "rows", "measured", "note")}}
        profile.write_text(json.dumps(data, indent=2, ensure_ascii="\\u" in text) + "\n")
        print(f"written into {profile}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
