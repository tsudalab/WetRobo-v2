"""Read-only cap-up jaw transport candidates toward measured support, 2026-10-18.

Distances/rises are run hypotheses; public pose and full payload clearance must
pass separately. Uses runtime jaw offset, vertical and actual attachment pose.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','source','cap-reference','destination','axis-reference','output'):
 p.add_argument('--'+key,type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--distances',type=float,nargs='+',default=[.06,.09,.12])
p.add_argument('--rises',type=float,nargs='+',default=[.035,.06,.08])
p.add_argument('--axis-samples',type=int,default=0,help='Additional read-only pointing hypotheses on unit sphere')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[1]/'molmo_er_grasp'))
from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
from validate_pose import plan_pose,_pose,nominal_commands
arm=Arm(a.arm);q=arm.q();ratio=arm.gripper();axis=np.array(arm.tool_axis());up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
offset=np.array(arm.profile['tool']['jaw_point_link6_m']);assert np.linalg.norm(offset[:2])<1e-9
source=json.loads((a.source/'report.json').read_text());cap=json.loads(a.cap_reference.read_text())
sr=_pose(arm,np.array(source['after']['q_rad']))[1];local=sr.T@np.array(cap['cap_axis_source_robot']);local/=np.linalg.norm(local)
pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();origin=np.array(pose.translation());jaw=origin+offset[2]*axis
dest=json.loads(a.destination.read_text());target=np.array(dest['selections']['support_surface']['point_robot_m'])
direction=target-jaw;direction-=up*(direction@up);direction/=np.linalg.norm(direction)
targetaxis=np.array(json.loads(a.axis_reference.read_text())['tool_axis']);targetaxis/=np.linalg.norm(targetaxis)
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class FrozenRPC:
 def __getattr__(self,name):
  if name==f'get_{arm.side}_ee_pose':return lambda:pose
  raise RuntimeError('No physical commands')
arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
rows=[]
axes=[((1-f)*axis+f*targetaxis,f) for f in (0,.2,.4,.6,.8,1)]
for i in range(a.axis_samples):
 z=1-2*(i+.5)/a.axis_samples;theta=i*np.pi*(3-np.sqrt(5))
 axes.append((np.array([np.sqrt(1-z*z)*np.cos(theta),np.sqrt(1-z*z)*np.sin(theta),z]),None))
for distance in a.distances:
 for rise in a.rises:
  jd=distance*direction+rise*up
  for candidate,fraction in axes:
   candidate=candidate/np.linalg.norm(candidate)
   delta=jd+offset[2]*(axis-candidate)
   if not .01<=np.linalg.norm(delta)<=.12:continue
   plan=plan_pose(arm,origin+delta,candidate)
   if not plan['valid']:continue
   qs,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
   elevation=[float(np.degrees(np.arcsin(np.clip((_pose(arm,v)[1]@local)@up,-1,1)))) for v in qs]
   if min(elevation)<cap['minimum_elevation_deg']:continue
   rows.append(dict(delta_m=delta.tolist(),tool_axis=candidate.tolist(),jaw_delta_m=jd.tolist(),plan=plan,cap_minimum_elevation_deg=min(elevation),cap_terminal_elevation_deg=elevation[-1],inward_distance_m=distance,rise_m=rise,axis_fraction=fraction))
rows.sort(key=lambda r:(abs(r['cap_terminal_elevation_deg']-15)*.001-r['inward_distance_m'],abs(r['rise_m']-.06)))
a.output.write_text(json.dumps(dict(current_q=q.tolist(),target=target.tolist(),direction=direction.tolist(),hypotheses='Inward jaw motion and upward clearance, not placement or rigid support proof',candidates=rows),indent=2)+'\n')
print(json.dumps([dict(index=i,**{k:v for k,v in row.items() if k!='plan'}) for i,row in enumerate(rows[:24])],indent=2))
