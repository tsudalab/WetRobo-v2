"""Preview fixed-jaw pointing alternatives with room inside measured joint limits.

Created2026-10-22 for an empty gripper settling just beyond a model boundary.
Uses runtime geometry, no joint commands or limit changes; each selected plan
still requires fresh public path checking and actual image review.

2026-10-28 reuse audit: this is an extension of empty-jaw-relief's existing
plan.py, not a second planner. grasp_from_above combines approach/closure and
review-grasp-contact evaluates contact; neither is the read-only fixed-jaw
candidate generator used here. align-grasp-direction and rank_closing_alignment already
measure levelness; import that metric to rank this existing fixed-jaw search
when axial roll stalls. Angles are explicit hypotheses, not new motion limits.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.spatial.transform import Rotation

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--angles-deg',nargs='+',type=float,default=[-5.,-3.,3.,5.])
p.add_argument('--rank-level',action='store_true')
a=p.parse_args()
sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub.clearance import link6_pose
from validate_pose import plan_pose
from rank_closing_alignment import alignment
arm=Arm(a.arm)
if arm.gripper()<.95:raise ValueError('Empty open tool required')
axis=arm.tool_axis();up=-arm.down_axis()
offset=arm.profile['tool']['jaw_point_link6_m'][2]
jaw=arm.ee()+offset*axis
start=arm.q()
mounted,_=link6_pose(arm)
site_to_mounted=np.asarray(arm._fk_pose(start).rotation().as_matrix()).T@mounted
basis=np.cross(axis,up)
if np.linalg.norm(basis)<1e-8:raise ValueError('Current tool is vertical; no unique relief basis')
basis/=np.linalg.norm(basis)
other=np.cross(axis,basis);other/=np.linalg.norm(other)
limits=np.asarray(arm.ik.model.jnt_range)[arm.ik.dof_ids]
limited=np.asarray(arm.ik.model.jnt_limited)[arm.ik.dof_ids].astype(bool)
driven=np.zeros(6,dtype=bool);driven[arm.profile['driven_joints']]=True
check=limited & driven
a.output.mkdir(parents=True,exist_ok=False)
rows=[]
choices=[(d,v) for d in (basis,other) for v in a.angles_deg]
choices += [(d/np.linalg.norm(d),v) for d in (basis+other,basis-other) for v in a.angles_deg]
for i,(direction,angle) in enumerate(choices):
    desired=Rotation.from_rotvec(direction*np.radians(angle)).apply(axis)
    goal=jaw-offset*desired
    plan=plan_pose(arm,goal,desired,solver='position_axis')
    terminal=np.asarray(plan['nominal_terminal_q'])
    predicted=np.asarray(arm._fk_pose(terminal).rotation().as_matrix())@site_to_mounted
    level=alignment(predicted[:,1],basis,up)
    arm.ik.update_configuration(start)
    room=np.minimum(terminal-limits[:,0],limits[:,1]-terminal)
    down_error=float(np.degrees(np.arccos(np.clip(desired@(-up),-1.,1.))))
    row=dict(tool_axis=desired.tolist(),pointing_change_deg=angle,plan=plan,
             requested_down_error_deg=down_error,
             alignment=level,
             minimum_driven_joint_room_rad=float(np.min(room[check])))
    (a.output/f'candidate{i}.json').write_text(json.dumps(row,indent=2)+'\n')
    rows.append(dict(index=i,valid=plan['valid'],reasons=plan['reasons'],
                     room_rad=row['minimum_driven_joint_room_rad'],down_deg=down_error,
                     jaw_tilt_deg=level['closing_axis_tilt_from_support_deg']))
if a.rank_level:rows.sort(key=lambda row:(not row['valid'],row['jaw_tilt_deg']))
(a.output/'report.json').write_text(json.dumps(rows,indent=2)+'\n')
print(json.dumps(rows))
