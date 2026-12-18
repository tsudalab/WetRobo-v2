"""Search public Cartesian cap-grasp poses and modeled closing directions.

Created 2026-10-19. Uses current measured target/arm and runtime geometry.
Candidate standoffs and cap-center correction are explicit hypotheses.
No motion; fresh collision audits and finger review are required before grasp.
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','target','output'): p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--lifts',type=float,nargs='+',default=[.06,.03,0.])
p.add_argument('--yaws',type=float,nargs='+',default=[0.])
p.add_argument('--destination-support',type=Path,help='Preview same observed cap height over this measured destination support')
p.add_argument('--attachment',type=Path,help='Supported source observation for rigid-body upright preview')
p.add_argument('--target-current-jaw',action='store_true')
p.add_argument('--jaw-shift',type=float,nargs=3,default=[0.,0.,0.],help='Explicit measured-frame jaw correction hypothesis in metres')
p.add_argument('--tilts',type=float,nargs='+',default=[0,20,40,60])
p.add_argument('--toward-candidate',type=Path)
p.add_argument('--toward-table-target',type=Path)
p.add_argument('--horizontal-step',type=float,default=0.)
a=p.parse_args()
sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[1]/'molmo_er_grasp'))
from hub.motion import Arm,SITE_IN_LINK6
from validate_pose import plan_pose,_pose
arm=Arm(a.arm)
q=arm.q();opening=arm.gripper();pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')()
origin=np.array(pose.translation());current_axis=np.array(arm.tool_axis())
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class Frozen:
    def __getattr__(self,name):
        if name==f'get_{arm.side}_ee_pose':return lambda:pose
        raise RuntimeError('Read-only planning')
arm.rpc=Frozen();arm.q=lambda:q.copy();arm.gripper=lambda:opening;arm._gain=lambda i,s:gains[i,s]
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
offset=arm.profile['tool']['jaw_point_link6_m'][2]
data=json.loads(a.target.read_text());cap=np.array(data['selections']['cap']['point_robot_m'])
if a.target_current_jaw:cap=origin+offset*current_axis
cap+=np.array(a.jaw_shift)
if a.toward_candidate or a.toward_table_target:
    if a.toward_candidate:
        dest=json.loads(a.toward_candidate.read_text())
        dest_jaw=np.array(dest['plan']['goal'])+offset*np.array(dest['tool_axis'])
    else:
        dest=json.loads(a.toward_table_target.read_text())
        dest_jaw=np.array(dest['base_robot_m'])
    direction=dest_jaw-cap;direction-=up*(direction@up)
    if not 0<a.horizontal_step<=.10:raise ValueError('Reviewed supported segment must be in (0,100] mm')
    cap+=a.horizontal_step*direction/np.linalg.norm(direction)
body_up_local=None
if a.attachment:
    attached=json.loads((a.attachment/'report.json').read_text())
    _,source_rotation=_pose(arm,np.array(attached['after']['q_rad']))
    body_up_local=source_rotation.T@up
if a.destination_support:
    support=json.loads(a.destination_support.read_text())
    destination=np.array(support['selections']['support_surface']['point_robot_m'])
    cap=destination+((cap-destination)@up)*up
rows=[];rejected=[]
for yaw,tilt in [(y,t) for y in a.yaws for t in a.tilts]:
    horizontal=current_axis-up*(current_axis@up);horizontal/=np.linalg.norm(horizontal)
    horizontal=Rotation.from_rotvec(up*np.radians(yaw)).apply(horizontal)
    axis=np.cos(np.radians(tilt))*horizontal-np.sin(np.radians(tilt))*up
    for lift in a.lifts:
        jaw=cap+lift*up;goal=jaw-offset*axis
        plan=plan_pose(arm,goal,axis)
        _,rot=_pose(arm,np.array(plan['nominal_terminal_q']))
        mounted=rot@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T@Rotation.from_euler('z',arm.profile['tool'].get('mount_rotation_deg',0),degrees=True).as_matrix()
        elevation=float(np.degrees(np.arcsin(abs(mounted[:,1]@up))))
        row=dict(yaw_deg=yaw,tilt_deg=tilt,lift_m=lift,closing_elevation_deg=elevation,jaw_goal_m=jaw.tolist(),tool_axis=axis.tolist(),delta_m=(goal-origin).tolist(),plan=plan)
        if body_up_local is not None:row['upright_error_deg']=float(np.degrees(np.arccos(np.clip((rot@body_up_local)@up,-1,1))))
        (rows if plan['valid'] else rejected).append(row)
rows.sort(key=lambda row:row.get('upright_error_deg',row['closing_elevation_deg']))
a.output.mkdir(parents=True,exist_ok=False)
report=dict(target=str(a.target),start_q=q.tolist(),candidates=rows,rejected=rejected,motion_commanded=False)
(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
for i,row in enumerate(rows): (a.output/f'candidate{i}.json').write_text(json.dumps(row,indent=2)+'\n')
print(json.dumps(dict(candidates=[dict(index=i,yaw_deg=r['yaw_deg'],tilt_deg=r['tilt_deg'],lift_m=r['lift_m'],upright_error_deg=r.get('upright_error_deg'),closing_elevation_deg=r['closing_elevation_deg'],delta_m=r['delta_m'],tool_axis=r['tool_axis']) for i,r in enumerate(rows)],rejected_count=len(rejected)),indent=2))
