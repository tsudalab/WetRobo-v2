"""Search empty cap approach standoffs through public Cartesian IK, 2026-10-19.

Read-only: actual clearances, target identity and final opposing contact require
fresh review. Keeps the source cap-grasp direction as a ranked preference.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','target','paired','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--key',default='cap')
p.add_argument('--distances',type=float,nargs='+',default=[.04,.06])
p.add_argument('--lifts',type=float,nargs='+',default=[0,.02,.04])
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
from validate_pose import plan_pose,nominal_commands
arm=Arm(a.arm);q=arm.q();ratio=arm.gripper();pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')()
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class Frozen:
 def __getattr__(self,name):
  if name==f'get_{arm.side}_ee_pose':return lambda:pose
  raise RuntimeError('Read-only')
arm.rpc=Frozen();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
cap=np.array(json.loads(a.target.read_text())['selections'][a.key]['point_robot_m'])
seed=np.array(json.loads(a.paired.read_text())['candidates'][0]['axis'])
back=-seed+up*(seed@up);back/=np.linalg.norm(back)
turn=np.cross(seed,up);turn/=np.linalg.norm(turn)
rows=[];rejected=0
for distance in a.distances:
 for lift in a.lifts:
  horizontal=distance*back;jaw=cap+horizontal+lift*up
  for tilt in (0,-10,10,-20,20):
   for yaw in (0,-10,10):
    axis=Rotation.from_rotvec(up*np.radians(yaw)).apply(Rotation.from_rotvec(turn*np.radians(tilt)).apply(seed))
    goal=jaw-arm.profile['tool']['jaw_point_link6_m'][2]*axis
    plan=plan_pose(arm,goal,axis)
    if not plan['valid']:rejected+=1;continue
    commands,_,_=nominal_commands(q,plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
    positions=[]
    for sample in commands:
     arm.ik.update_configuration(sample);positions.append(np.array(arm.ik.forward_kinematics().translation()))
    if np.any(np.array(positions)<arm.wmin) or np.any(np.array(positions)>arm.wmax):rejected+=1;continue
    rows.append(dict(axis=axis.tolist(),horizontal_offset=horizontal.tolist(),lift_m=lift,distance_m=distance,tilt_deg=tilt,yaw_deg=yaw,plan=plan))
rows.sort(key=lambda r:(abs(r['tilt_deg'])+abs(r['yaw_deg']),abs(r['lift_m']-.02),r['distance_m']))
a.output.write_text(json.dumps(dict(start_q=q.tolist(),motion_commanded=False,candidates=rows,rejected=rejected),indent=2)+'\n')
print(json.dumps([{k:v for k,v in r.items() if k!='plan'} for r in rows[:8]],indent=2))
