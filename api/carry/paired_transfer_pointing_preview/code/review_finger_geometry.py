"""Report measured-pose model fingertip height asymmetry, 2026-10-17.

Read-only diagnostic, not an observed contact or grasp certificate. Runtime
mount, opening, travel and vertical determine the model; actual finger outlines
must still be reviewed on the captured image. No calibration/profile writes.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub.motion import Arm
    from hub import clearance
    arm = Arm(a.arm, token='')
    before = arm.state()
    rotation, origin = clearance.link6_pose(arm)
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    gap = 2 * clearance.FINGER_TRAVEL_M * before['gripper_ratio']
    after = arm.state()
    if np.max(abs(np.array(after['q_rad'])-before['q_rad'])) > .0015:
        raise RuntimeError('Arm moved during diagnostic')
    report = dict(before=before, after=after, hardware_motion=False,
        closing_axis_robot=rotation[:, 1].tolist(),
        closing_axis_tilt_from_level_deg=float(np.degrees(np.arcsin(np.clip(rotation[:, 1] @ up, -1, 1)))),
        model_gap_m=gap,
        model_tip_height_difference_m=float(gap * (rotation[:, 1] @ up)),
        limitation='Encoder/CAD model diagnostic; not actual fingertip metrology, depth overlap or contact location.')
    a.output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
