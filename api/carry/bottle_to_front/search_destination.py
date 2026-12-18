"""Search reviewed clear-table pixels for a nearly upright cap-held placement.

Created 2026-10-19. Uses source measured orientation and accepted calibration.
Rigid attachment is a hypothesis and this is pose-only preview, not clearance.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','source','support','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--u-values',type=float,nargs='+',default=[.75,.79,.83])
p.add_argument('--v-values',type=float,nargs='+',default=[.30,.36,.42])
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import vision
from validate_pose import plan_pose,_pose
s=json.loads((a.source/'report.json').read_text());support=json.loads(a.support.read_text());f=np.load(a.source/'frame.npz')
arm=Arm(s['after']['arm']);q=np.array(s['after']['q_rad']);so,sr=_pose(arm,q)
axis=np.array(s['tool_axis']);up=np.array(s['vertical']);up/=np.linalg.norm(up)
d=arm.profile['tool']['jaw_point_link6_m'][2];jaw=so+d*axis
dest0=np.array(support['selections']['support_surface']['point_robot_m']);height=(jaw-dest0)@up
body_up_local=sr.T@up;pose=arm.ik.forward_kinematics();opening=s['after']['gripper_ratio']
gains={(i,b):arm._gain(i,b) for i in range(3) for b in (True,False)}
class Frozen:
    def __getattr__(self,name):
        if name==f'get_{arm.side}_ee_pose':return lambda:pose
        raise RuntimeError('Read-only')
arm.rpc=Frozen();arm.q=lambda:q.copy();arm.gripper=lambda:opening;arm._gain=lambda i,b:gains[i,b]
n=np.array(support['camera_normal_from_registered_vertical']);off=support['pooled_offset_median_m']
h,w=f['rgb'].shape[:2];fx,fy,cx,cy=f['intrinsics'];horizontal=axis-up*(axis@up);horizontal/=np.linalg.norm(horizontal)
rows=[];rejected=0;table_points=[]
for u in a.u_values:
 for v in a.v_values:
  ray=np.array([(u*(w-1)-cx)/fx,(v*(h-1)-cy)/fy,1.]);base=vision.to_robot(s['camera'],(ray*off/(ray@n))[None])[0]
  table_points.append(dict(uv=[u,v],base_robot_m=base.tolist(),motion_ready=False,
                           evidence='Ray intersection with measured table plane; visible footprint needs review'))
  for yaw in (-30,0,30,60):
   for tilt in (0,20,40,60):
    ax=Rotation.from_rotvec(up*np.radians(yaw)).apply(horizontal)*np.cos(np.radians(tilt))-up*np.sin(np.radians(tilt))
    goal=base+height*up-d*ax;plan=plan_pose(arm,goal,ax)
    if not plan['valid']:rejected+=1;continue
    _,rr=_pose(arm,np.array(plan['nominal_terminal_q']));body_up=rr@body_up_local
    angle=float(np.degrees(np.arccos(np.clip(body_up@up,-1,1))))
    rows.append(dict(uv=[u,v],base_robot_m=base.tolist(),tool_axis=ax.tolist(),upright_error_deg=angle,plan=plan))
rows.sort(key=lambda x:x['upright_error_deg']);a.output.mkdir(parents=True,exist_ok=False)
for i,point in enumerate(table_points):(a.output/f'table_target{i}.json').write_text(json.dumps(point,indent=2)+'\n')
(a.output/'report.json').write_text(json.dumps(dict(source=str(a.source),source_height_m=float(height),candidates=rows,rejected=rejected,motion_ready=False),indent=2)+'\n')
for i,r in enumerate(rows[:10]):(a.output/f'candidate{i}.json').write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps([dict(index=i,uv=r['uv'],base_robot_m=r['base_robot_m'],upright_error_deg=r['upright_error_deg'],tool_axis=r['tool_axis']) for i,r in enumerate(rows[:10])],indent=2))
