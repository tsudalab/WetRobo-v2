"""Preview top regrasp below a held jaw at the measured support height, 2026-10-22.

Equal tabletop height, upright bottle and unchanged pad seating are hypotheses.
This is not a placement, localization or clearance certificate; no motion.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root', type=Path, required=True)
p.add_argument('--arm', required=True)
p.add_argument('--supported-target', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
sys.path.insert(0, str(a.hub_root))
sys.path.insert(0, str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import plan_pose
arm = Arm(a.arm)
up = -arm.down_axis()
offset = arm.profile['tool']['jaw_point_link6_m'][2]
reference = np.asarray(json.loads(a.supported_target.read_text())['selections']['cap']['point_robot_m'])
jaw = arm.ee()+offset*arm.tool_axis()
supported_jaw = jaw+up*((reference-jaw)@up)
measured_q = arm.q().copy()
q = measured_q.copy()
driven = arm.profile['driven_joints']
q[driven] = np.asarray(arm.profile['home_q_rad'])[driven]
arm.ik.init(q)
pose = arm.ik.forward_kinematics()
opening = arm.gripper()
gains = {(i,s): arm._gain(i,s) for i in range(3) for s in (True,False)}
class Frozen:
    def __getattr__(self, name):
        if name == f'get_{arm.side}_ee_pose': return lambda: pose
        raise RuntimeError('Read-only preview')
arm.rpc = Frozen()
arm.q = lambda: q.copy()
arm.gripper = lambda: opening
arm._gain = lambda i,s: gains[i,s]
plan = plan_pose(arm, supported_jaw+offset*up, -up)
result = dict(plan=plan, supported_jaw_hypothesis_m=supported_jaw.tolist(),
              measured_q=measured_q.tolist(), from_home_hypothesis=True,
              reference=str(a.supported_target), motion_commanded=False)
with a.output.open('x') as f: json.dump(result, f, indent=2)
print(json.dumps(dict(valid=plan['valid'], reasons=plan['reasons'],
                     residuals=plan['residuals'], supported_jaw_m=supported_jaw.tolist())))
