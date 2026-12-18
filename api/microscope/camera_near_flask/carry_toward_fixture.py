"""Read-only bounded Cartesian/axis candidates toward a measured fixture, 2026-10-18.

Fixture endpoint is an explicit hypothesis from fresh measurement; this search
only establishes public IK and sampled cap elevation, never path clearance.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','source','cap-reference','placements','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--hover',type=float,default=.07)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
from validate_pose import plan_pose,_pose,nominal_commands
arm=Arm(a.arm);q=arm.q();ratio=arm.gripper();axis=np.array(arm.tool_axis());up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
source=json.loads((a.source/'report.json').read_text());cap=json.loads(a.cap_reference.read_text());sr=_pose(arm,np.array(source['after']['q_rad']))[1]
local=sr.T@np.array(cap['cap_axis_source_robot']);local/=np.linalg.norm(local)
placement=json.loads(a.placements.read_text())['candidates'][0];destaxis=np.array(placement['axis']);target=np.array(placement['plan']['goal'])+a.hover*up
pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();origin=np.array(pose.translation());gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class FrozenRPC:
 def __getattr__(self,name):
  if name==f'get_{arm.side}_ee_pose':return lambda:pose
  raise RuntimeError('Read-only prediction')
arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
rows=[];axes=[(1-f)*axis+f*destaxis for f in (0,.1,.2,.3,.4,.6,.8,1)]
for vector in (np.array([1.,0,0]),np.cross(up,[1.,0,0]),up):
 for deg in (-40,-20,20,40):axes.append(Rotation.from_rotvec(vector*np.radians(deg)).apply(axis))
direction=target-origin;direction/=np.linalg.norm(direction)
for distance in (.1,.07):
 for rise in (0,.035,.06):
  delta=direction*distance+rise*up
  if np.linalg.norm(delta)>.12:continue
  for candidate in axes:
   candidate=candidate/np.linalg.norm(candidate);plan=plan_pose(arm,origin+delta,candidate)
   if not plan['valid']:continue
   qs,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
   elevation=[float(np.degrees(np.arcsin(np.clip((_pose(arm,v)[1]@local)@up,-1,1)))) for v in qs]
   if min(elevation)<cap['minimum_elevation_deg']:continue
   rows.append(dict(delta_m=delta.tolist(),tool_axis=candidate.tolist(),plan=plan,cap_minimum_elevation_deg=min(elevation),remaining_distance_m=float(np.linalg.norm(target-origin-delta)),axis_change_deg=float(np.degrees(np.arccos(np.clip(axis@candidate,-1,1))))))
rows.sort(key=lambda r:(r['remaining_distance_m']+r['axis_change_deg']*.0002,r['plan']['branch_jump_rad']))
result=dict(current_q=q.tolist(),fixture_reference=str(a.placements),hover_hypothesis_m=a.hover,target_flange_hypothesis_m=target.tolist(),candidates=rows)
a.output.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps([dict(index=i,**{k:v for k,v in r.items() if k!='plan'}) for i,r in enumerate(rows[:12])],indent=2))
