"""Fresh native grasp-hover audit from an observed target, 2026-10-18.

Does not send motion. Axis and standoff are explicitly selected hypotheses;
normal native collision, workspace and public pose checks remain unchanged.
"""
import argparse,json,sys
from contextlib import nullcontext
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','target','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--camera',required=True)
p.add_argument('--key',default='target_cap');p.add_argument('--axis',type=float,nargs=3,required=True)
p.add_argument('--lift-m',type=float,required=True)
p.add_argument('--horizontal-offset',type=float,nargs=3,default=[0.,0.,0.])
p.add_argument('--self-review',type=Path,help='Pose-bound reviewed robot mask; preserves all target and fixture obstacles')
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
from hub.motion import Arm
from hub import clearance
from validate_pose import plan_pose,audit_sweep
arm=Arm(a.arm);target=json.loads(a.target.read_text())
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
axis=np.array(a.axis);axis/=np.linalg.norm(axis)
horizontal=np.array(a.horizontal_offset)
if abs(horizontal@up)>1e-6:raise ValueError('Offset must be horizontal')
goal=np.array(target['selections'][a.key]['point_robot_m'])+a.lift_m*up+horizontal-arm.profile['tool']['jaw_point_link6_m'][2]*axis
a.output.mkdir(parents=True,exist_ok=False)
plan=plan_pose(arm,goal,axis)
from reviewed_self import reviewed_self
with reviewed_self(arm,a.camera,a.self_review,a.output/'self_review') if a.self_review else nullcontext():
    path=clearance.check_path(arm,[goal],camera=a.camera) if plan['valid'] else {'ok':False,'reason':'invalid pose'}
    audit=audit_sweep(arm,plan,a.camera,False,[],a.output/'sweep') if plan['valid'] else {'ok':False,'reason':'invalid pose'}
row=dict(candidate_index=0,hover_plan=plan,path=path,audit=audit,target=str(a.target),lift_m=a.lift_m,motion_commanded=False)
(a.output/'report.json').write_text(json.dumps([row],indent=2)+'\n')
print(json.dumps(dict(goal=goal.tolist(),valid=plan['valid'],reasons=plan['reasons'],path=path,audit=audit),indent=2))
