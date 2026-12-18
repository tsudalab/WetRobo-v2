"""Read-only public axial-roll capability check, last checked 2026-10-17.

The operator proposed rotating the pictured right finger toward the arm base.
The +/-10 degree inputs only probe availability; they are not measured grasp
angles. No lease acquisition, actuator commands, or profile changes occur.
"""
import argparse
import json
from pathlib import Path
import sys
import time


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--camera', required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    sys.path.insert(0, str(args.hub_root))
    from hub.motion import Arm
    from hub.tool_roll import ToolRollRefused
    arm = Arm(args.arm, token='')
    report = dict(time_s=time.time(), arm=args.arm, camera=args.camera,
                  hardware_motion=False, profile_changed=False,
                  driven_joints=arm.profile.get('driven_joints'),
                  profile_note=arm.profile.get('driven_joints_note'),
                  interpretation='Software exclusion is not proof of physical lock.',
                  before=arm.state(), plans=[])
    for angle in (-10, 10):
        entry = dict(diagnostic_angle_deg=angle,
                     angle_is_grasp_measurement=False)
        try:
            entry['plan'] = arm.plan_tool_roll(angle, args.camera)
            entry['accepted'] = True
        except ToolRollRefused as exc:
            entry.update(accepted=False, reason=str(exc), report=exc.report)
        report['plans'].append(entry)
    report['after'] = arm.state()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
