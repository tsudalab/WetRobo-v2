"""Plan an empty hover correction from actual opposing fingertip pixels.

2026-10-22 experimental local alignment. Intersect each ray with its distinct
runtime-model tip height, allowing an oblique tool. Width/direction consistency
limits the hypothesis. Never changes calibration, moves, or certifies contact.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','observation','target','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--tips-raw',nargs=4,type=float,required=True)
p.add_argument('--review',required=True)
p.add_argument('--minimum-hover-m',type=float,default=.035,
               help='Reviewed empty jaw-height requirement; a task criterion, not a native guard')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm,SITE_IN_LINK6
from hub import vision
from validate_pose import plan_pose,_pose
obs=json.loads((a.observation/'report.json').read_text());arm=Arm(obs['after']['arm'])
if time.time()-obs['frame_s']>300 or arm.gripper()<.95 or np.max(abs(arm.q()-obs['after']['q_rad']))>.0015:
    raise RuntimeError('Fresh unchanged open hover required')
f=np.load(a.observation/'frame.npz');fx,fy,cx,cy=f['intrinsics']
b=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]));origin=b[0];rot=(b[1:]-origin).T
up=-arm.down_axis();axis=arm.tool_axis();ee,R=_pose(arm,arm.q())
mounted=R@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T@Rotation.from_euler('z',arm.profile['tool'].get('mount_rotation_deg',0),degrees=True).as_matrix()
closing=mounted[:,1]
tool=arm.profile['tool'];tip=ee+tool['jaw_tip_link6_m'][2]*axis;jaw=ee+tool['jaw_point_link6_m'][2]*axis
width=float(arm.profile['gripper']['max_opening_m'])*arm.gripper()
xy=np.asarray(a.tips_raw).reshape(2,2);rays=np.c_[(xy[:,0]-cx)/fx,(xy[:,1]-cy)/fy,np.ones(2)]@rot.T
rows=[]
for sign in (1,-1):
    model=np.array([tip-sign*width/2*closing,tip+sign*width/2*closing])
    scales=((model-origin)@up)/(rays@up)
    points=origin+scales[:,None]*rays
    line=points[1]-points[0];length=np.linalg.norm(line)
    error=float(np.degrees(np.arccos(np.clip(abs(line@closing)/length,-1,1))))
    rows.append((error,abs(length-width),points,scales))
error,width_error,points,scales=min(rows,key=lambda r:r[:2])
if min(scales)<=0 or error>15 or width_error>.02:raise RuntimeError(f'Tip identity/model-height inconsistency: direction{error:.1f}deg width_error{width_error:.4f}m')
actual_jaw=points.mean(axis=0)+(tool['jaw_point_link6_m'][2]-tool['jaw_tip_link6_m'][2])*axis
target=json.loads(a.target.read_text());cap=np.asarray(target['selections']['cap']['point_robot_m'])
hover=float((actual_jaw-cap)@up)
if not .01<=a.minimum_hover_m<=.08 or not a.review.strip():raise ValueError('Reviewed10..80mm hover criterion required')
if hover<a.minimum_hover_m:raise RuntimeError(f'Jaw hover{hover*1000:.1f}mm is below reviewed{a.minimum_hover_m*1000:.1f}mm')
delta=cap-actual_jaw;delta-=up*(delta@up)
if not .01<=np.linalg.norm(delta)<=.04:raise RuntimeError('Lateral hypothesis outside10..40mm')
plan=plan_pose(arm,ee+delta,axis,solver='position_axis')
r=dict(plan=plan,tool_axis=axis.tolist(),review=a.review,delta_m=delta.tolist(),
       actual_jaw_hypothesis_m=actual_jaw.tolist(),model_jaw_m=jaw.tolist(),
       tip_hypotheses_m=points.tolist(),direction_error_deg=error,width_error_m=width_error,
       current_hover_hypothesis_m=hover,source_observation=str(a.observation),
       minimum_hover_m=a.minimum_hover_m,
       limitation='Model height and manual pad-edge correspondence hypothesis, not exact positioning or contact proof',motion_commanded=False)
with a.output.open('x') as out:json.dump(r,out,indent=2)
print(json.dumps({k:r[k] for k in ('delta_m','direction_error_deg','width_error_m','current_hover_hypothesis_m')}))
