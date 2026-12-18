"""Compare axis-only bounded IK with a saved pointing preview, 2026-10-22.

Read-only diagnostic, no motion and no model/guard changes. Non-driven joints
are fixed during optimization, rather than overwritten after a full-pose solve.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root', type=Path, required=True)
p.add_argument('--arm', required=True)
p.add_argument('--preview', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
sys.path.insert(0, str(a.hub_root))
from hub.motion import Arm, SITE_IN_LINK6
arm = Arm(a.arm)
plan = json.loads(a.preview.read_text())['plan']
start = np.array(plan['start_q'])
goal = np.array(plan['goal'])
axis = np.array(plan['tool_axis'])
driven = np.array(arm.profile['driven_joints'])
ranges = arm.joint_ranges()[driven]
fixed = Rotation.from_euler('xyz', SITE_IN_LINK6).as_matrix().T[:, 2]
def measure(x):
    q = start.copy()
    q[driven] = x
    arm.ik.update_configuration(q)
    pose = arm.ik.forward_kinematics()
    return q, np.asarray(pose.translation()), np.asarray(pose.rotation().as_matrix()) @ fixed
def residual(x):
    q, xyz, direction = measure(x)
    return np.r_[(xyz-goal)/.0015, (direction-axis)/np.radians(2), (q-start)[driven]*.001]
seeds = [np.clip(start[driven], ranges[:,0], ranges[:,1])]
rng = np.random.default_rng(0)
seeds.extend(rng.uniform(ranges[:,0], ranges[:,1]) for _ in range(5))
rows = []
for seed in seeds:
    fit = least_squares(residual, seed, bounds=(ranges[:,0], ranges[:,1]), max_nfev=300,
                        ftol=1e-10, xtol=1e-10, gtol=1e-10)
    q, xyz, direction = measure(fit.x)
    position = float(np.linalg.norm(xyz-goal))
    angle = float(np.degrees(np.arccos(np.clip(direction @ axis, -1, 1))))
    rows.append(dict(q=q.tolist(), position_m=position, axis_error_deg=angle,
                     valid=position<.0015 and angle<2, delta_norm_rad=float(np.linalg.norm(q-start)),
                     evaluations=fit.nfev))
rows.sort(key=lambda r: (not r['valid'], r['delta_norm_rad'] if r['valid'] else r['position_m']/.0015+r['axis_error_deg']/2))
result = dict(source=str(a.preview), goal_m=goal.tolist(), axis=axis.tolist(), results=rows,
              motion_commanded=False, method='position+tool axis, non-driven joints fixed, native model ranges unchanged')
with a.output.open('x') as f: json.dump(result, f, indent=2)
print(json.dumps(result))
