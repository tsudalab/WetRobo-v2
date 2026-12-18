"""Preview directly-above cap poses over measured support, 2026-10-21.

Read-only search: pixels are hypotheses selected in a reviewed image. A valid
pose is not a clear footprint, payload route, support certificate, or motion.
Uses current arm configuration, accepted camera transform, and measured height.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np

p = argparse.ArgumentParser(description=__doc__)
for name in ('hub-root', 'target', 'support', 'output'):
    p.add_argument('--'+name, type=Path, required=True)
p.add_argument('--arm', required=True)
p.add_argument('--u-values', type=float, nargs='+', required=True)
p.add_argument('--v-values', type=float, nargs='+', required=True)
p.add_argument('--from-home-hypothesis', action='store_true',
               help='Read-only model preview after public home; does not command home')
a = p.parse_args()
sys.path.insert(0, str(a.hub_root))
sys.path.insert(0, str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import vision
from validate_pose import plan_pose

support = json.loads(a.support.read_text())
source = Path(support['observation'])
observation = json.loads((source/'report.json').read_text())
frame = np.load(source/'frame.npz')
target = json.loads(a.target.read_text())
arm = Arm(a.arm)
q = arm.q().copy()
measured_q = q.copy()
opening = arm.gripper()
pose = getattr(arm.rpc, f'get_{arm.side}_ee_pose')()
gains = {(i,s): arm._gain(i,s) for i in range(3) for s in (True,False)}
if a.from_home_hypothesis:
    home = np.asarray(arm.profile['home_q_rad'], float)
    driven = arm.profile['driven_joints']
    q[driven] = home[driven]
    # A new public Arm at home initializes both configuration and posture
    # regularization there. Updating configuration alone would retain today's
    # measured posture target and make this hypothetical preview inconsistent.
    arm.ik.init(q)
    pose = arm.ik.forward_kinematics()
class Frozen:
    def __getattr__(self, name):
        if name == f'get_{arm.side}_ee_pose': return lambda: pose
        raise RuntimeError('Read-only planning')
arm.rpc = Frozen()
arm.q = lambda: q.copy()
arm.gripper = lambda: opening
arm._gain = lambda i,s: gains[i,s]
up = np.array(arm.profile['frame']['vertical_m'], float)
up /= np.linalg.norm(up)
axis = -up
jaw_offset = arm.profile['tool']['jaw_point_link6_m'][2]
cap = np.array(target['selections']['cap']['point_robot_m'])
reference = np.array(support['selections']['support_surface']['point_robot_m'])
height = float((cap-reference)@up)
if not 0 < height < .5: raise ValueError('Invalid measured cap height')
normal = np.array(support['camera_normal_from_registered_vertical'])
offset = support['pooled_offset_median_m']
h,w = frame['rgb'].shape[:2]
fx,fy,cx,cy = frame['intrinsics']
accepted = np.array(support['calibration']['T_robot_camera'])
basis = vision.to_robot(observation['camera'], np.vstack([np.zeros(3), np.eye(3)]))
if not np.allclose(basis[0], accepted[:3,3]) or not np.allclose((basis[1:]-basis[0]).T, accepted[:3,:3]):
    raise RuntimeError('Support calibration changed')
rows = []
for u in a.u_values:
    for v in a.v_values:
        if not 0<=u<=1 or not 0<=v<=1: raise ValueError('Normalized pixels required')
        ray = np.array([(u*(w-1)-cx)/fx, (v*(h-1)-cy)/fy, 1.])
        scale = offset/(normal@ray)
        if scale <= 0: continue
        base = vision.to_robot(observation['camera'], (ray*scale)[None])[0]
        goal = base+(height+jaw_offset)*up
        plan = plan_pose(arm, goal, axis)
        rows.append(dict(uv=[u,v], base_robot_m=base.tolist(), tool_axis=axis.tolist(),
                         jaw_height_m=height, plan=plan, motion_ready=False))
a.output.mkdir(parents=True, exist_ok=False)
valid = [r for r in rows if r['plan']['valid']]
for i,row in enumerate(valid):
    (a.output/f'candidate{i}.json').write_text(json.dumps(row, indent=2)+'\n')
(a.output/'report.json').write_text(json.dumps(dict(source=str(source), target=str(a.target),
    support=str(a.support), start_q=q.tolist(), measured_q=measured_q.tolist(),
    from_home_hypothesis=a.from_home_hypothesis, candidates=valid,
    rejected=[r for r in rows if not r['plan']['valid']], motion_commanded=False), indent=2)+'\n')
print(json.dumps(dict(candidates=[dict(index=i, uv=r['uv'], base_robot_m=r['base_robot_m'])
    for i,r in enumerate(valid)], rejected=len(rows)-len(valid)), indent=2))
