"""Predict cap-safe upward carry waypoints from measured state; 2026-10-18.

Read-only native IK and full nominal rotation check. Geometry must separately
pass native, articulated, and complete-payload sweeps before any execution.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','source','cap-reference','placements','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
from validate_pose import plan_pose,_pose,nominal_commands
arm=Arm(a.arm);q=arm.q();ratio=arm.gripper();axis=np.array(arm.tool_axis());up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
source=json.loads((a.source/'report.json').read_text());cap=json.loads(a.cap_reference.read_text());sr=_pose(arm,np.array(source['after']['q_rad']))[1]
ca=np.array(cap['cap_axis_source_robot']);ca/=np.linalg.norm(ca);local=sr.T@ca
placement=json.loads(a.placements.read_text())['candidates'][0];destaxis=np.array(placement['axis'])
pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();origin=np.array(pose.translation());gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class FrozenRPC:
 def __getattr__(self,name):
  if name==f'get_{arm.side}_ee_pose':return lambda:pose
  raise RuntimeError('Read-only prediction')
arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
rows=[];axes=[(1-frac)*axis+frac*destaxis for frac in (0,.1,.2,.3,.4)]
for vector in (np.array([1.,0,0]),np.cross(up,[1.,0,0])):
 for deg in (-40,-20,-10,10,20,40):axes.append(Rotation.from_rotvec(vector*np.radians(deg)).apply(axis))
for rise in (.04,.07,.1):
 for lateral in (-.03,0,.03,.06):
  for candidate in axes:
   candidate=candidate/np.linalg.norm(candidate)
   delta=rise*up+np.array([lateral,0,0]);goal=origin+delta
   plan=plan_pose(arm,goal,candidate)
   if not plan['valid']:continue
   qs,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
   elevation=[float(np.degrees(np.arcsin(np.clip((_pose(arm,v)[1]@local)@up,-1,1)))) for v in qs]
   if min(elevation)<cap['minimum_elevation_deg']:continue
   jawrise=float((delta+arm.profile['tool']['jaw_point_link6_m'][2]*(candidate-axis))@up)
   if jawrise<.03:continue
   rows.append(dict(delta_m=delta.tolist(),tool_axis=candidate.tolist(),plan=plan,cap_minimum_elevation_deg=min(elevation),jaw_rise_m=jawrise))
rows.sort(key=lambda r:(-r['jaw_rise_m'],r['plan']['branch_jump_rad']))
a.output.write_text(json.dumps(rows,indent=2)+'\n');print(json.dumps([{k:v for k,v in r.items() if k!='plan'} for r in rows],indent=2))
