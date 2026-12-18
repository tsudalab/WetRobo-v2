"""Read-only empty return waypoint search near a reviewed direction, 2026-10-19.

Old Cartesian point is an operator-requested waypoint hypothesis, not a current
fixture location. Every resulting candidate requires fresh obstacle checks and
actual image review. No historical joint vectors are replayed or dispatched.
"""
import argparse,json,sys
from itertools import product
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','reference','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--heights',type=float,nargs='+',default=[0,-.02,-.04])
p.add_argument('--retreats',type=float,nargs='+',default=[0,.03,.05])
p.add_argument('--tilts',type=float,nargs='+',default=[0,-10,10])
p.add_argument('--yaws',type=float,nargs='+',default=[0,-10,10])
p.add_argument('--fractions',type=float,nargs='+',default=[1.])
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
from validate_pose import plan_pose,nominal_commands
arm=Arm(a.arm);q=arm.q();ratio=arm.gripper();pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();origin=np.array(pose.translation())
if ratio<.9:raise ValueError('Reviewed empty open tool required')
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class Frozen:
 def __getattr__(self,name):
  if name==f'get_{arm.side}_ee_pose':return lambda:pose
  raise RuntimeError('Read-only prediction')
arm.rpc=Frozen();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
ref=json.loads(a.reference.read_text());base=np.array(ref['after']['ee_xyz_m']);axis=np.array(ref['tool_axis'])
current_axis=np.array(arm.tool_axis())
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
back=-axis+up*(axis@up);back/=np.linalg.norm(back);turn=np.cross(axis,up);turn/=np.linalg.norm(turn)
limits=arm.joint_ranges();driven=arm.profile['driven_joints'];rows=[];reject=[]
for height,retreat,fraction in product(a.heights,a.retreats,a.fractions):
 for tilt in a.tilts:
  for yaw in a.yaws:
   direction=Rotation.from_rotvec(up*np.radians(yaw)).apply(Rotation.from_rotvec(turn*np.radians(tilt)).apply(axis))
   direction=(1-fraction)*current_axis+fraction*direction;direction/=np.linalg.norm(direction)
   goal=origin+fraction*(base+retreat*back+height*up-origin);plan=plan_pose(arm,goal,direction);reasons=plan['reasons'].copy()
   terminal=np.array(plan['nominal_terminal_q']);margin=float(np.min(np.minimum(terminal-limits[:,0],limits[:,1]-terminal)[driven]))
   if margin<.025:reasons.append('endpoint_near_joint_bound')
   if not reasons:
    samples,_,_=nominal_commands(q,plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
    positions=[]
    for sample in samples:
     arm.ik.update_configuration(sample);positions.append(np.array(arm.ik.forward_kinematics().translation()))
    if np.any(np.array(positions)<arm.wmin) or np.any(np.array(positions)>arm.wmax):reasons.append('intermediate_workspace')
   if reasons:reject.append(dict(fraction=fraction,height_offset_m=height,retreat_m=retreat,tilt=tilt,yaw=yaw,reasons=reasons));continue
   rows.append(dict(fraction=fraction,delta_m=(goal-origin).tolist(),tool_axis=direction.tolist(),goal_m=goal.tolist(),height_offset_m=height,retreat_m=retreat,tilt_deg=tilt,yaw_deg=yaw,endpoint_joint_margin_rad=margin,plan=plan))
rows.sort(key=lambda r:(abs(r['tilt_deg'])+abs(r['yaw_deg']),r['retreat_m'],-r['endpoint_joint_margin_rad']))
a.output.mkdir(parents=True,exist_ok=False)
(a.output/'report.json').write_text(json.dumps(dict(reference=str(a.reference),before_q=q.tolist(),motion_commanded=False,candidates=rows,rejected=reject),indent=2)+'\n')
for i,row in enumerate(rows[:4]):(a.output/f'candidate{i}.json').write_text(json.dumps(row,indent=2)+'\n')
print(json.dumps([{k:v for k,v in r.items() if k!='plan'} for r in rows[:4]],indent=2))
