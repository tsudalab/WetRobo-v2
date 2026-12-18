"""Plan a bounded approach from observed finger surfaces and target camera depth.

First tried 2026-10-18. Midpoint of reviewed opaque finger patches estimates
the jaw; visible-surface/pad-centre bias remains explicit. Does not calibrate
the camera or tool, dispatch motion, or certify grasp depth.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
for name in ('hub-root','left','right','target','output'):
    p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--hover-m',type=float,required=True)
p.add_argument('--max-step-m',type=float,default=.1)
p.add_argument('--target-kind',choices=['depth_cells','support_hypothesis'],required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
if not np.isfinite([a.hover_m,a.max_step_m]).all() or not 0<=a.hover_m<=.15 or not .01<=a.max_step_m<=.12:
    raise ValueError('Finite hover 0--150 mm and step 10--120 mm required')
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import vision
from validate_pose import plan_pose,audit_sweep
l=json.loads(a.left.read_text());r=json.loads(a.right.read_text());t=json.loads(a.target.read_text())
if l['jaw_observation']!=r['jaw_observation'] or l['target_frame_s']!=r['target_frame_s']:
    raise ValueError('Finger patches must share one measured observation')
obs=json.loads((Path(l['jaw_observation'])/'report.json').read_text());arm=Arm(obs['after']['arm'])
if np.max(abs(arm.q()-obs['after']['q_rad']))>.0015:raise RuntimeError('Observed fingers no longer match arm')
left=np.median([s['camera_m'] for s in l['samples']],axis=0)
right=np.median([s['camera_m'] for s in r['samples']],axis=0)
observed=(left+right)/2
target=(np.median([s['camera_m'] for s in t['samples']],axis=0) if a.target_kind=='depth_cells'
        else np.asarray(t['selections']['body_front_hypothesis']['point_camera_m']))
basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]))
rotation=(basis[1:]-basis[0]).T
up=np.asarray(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
delta=rotation@(target-observed)+a.hover_m*up
fraction=min(1.,a.max_step_m/np.linalg.norm(delta));step=delta*fraction
axis=np.asarray(arm.tool_axis());goal=arm.ee()+step
plan=plan_pose(arm,goal,axis)
a.output.mkdir(parents=True,exist_ok=False)
audit=audit_sweep(arm,plan,obs['camera'],False,[],a.output/'sweep') if plan['valid'] else dict(ok=False,reasons=['invalid_pose_plan'])
result=[dict(candidate_index=0,hover_plan=plan,audit=audit,created_s=time.time(),
 left_source=str(a.left),right_source=str(a.right),target_source=str(a.target),
 observed_finger_midpoint_camera_m=observed.tolist(),target_camera_m=target.tolist(),
 full_translation_robot_m=delta.tolist(),step_fraction=fraction,
 predicted_midpoint_camera_m=(observed+step@rotation).tolist(),
 predicted_final_midpoint_camera_m=(observed+delta@rotation).tolist(),
 target_minus_predicted_depth_m=float(target[2]-(observed+step@rotation)[2]),
 full_goal_flange_robot_m=(arm.ee()+delta).tolist(),
 full_goal_inside_workspace=bool(np.all(arm.ee()+delta>=arm.wmin)&np.all(arm.ee()+delta<=arm.wmax)),
 hover_m=a.hover_m,uncertainty='Observed finger outer surfaces estimate pad centre; target depth cell identity and surface-to-centre offset require review. Same pointing does not guarantee identical roll.',
 motion_authorized=False)]
(a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({k:v for k,v in result[0].items() if k not in ('hover_plan','audit')}|
 dict(plan_valid=plan['valid'],plan_reasons=plan['reasons'],audit_ok=audit['ok']),indent=2))
