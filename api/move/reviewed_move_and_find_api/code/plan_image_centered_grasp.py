"""Plan a local image-centred empty-hand approach, first trial 2026-10-22.

Intersect reviewed actual fingertip rays with the nominal tip-height plane.
This is a local alignment hypothesis, not a camera calibration correction.
Depth on black fingers is not used. Camera registration and native guards remain.
Optional execution composes the existing public planner and reviewed executor.
"""
import argparse, json, subprocess, sys, time
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','observation','measurement','output'):
    p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--tips-raw',type=float,nargs=4,required=True)
p.add_argument('--surface-key',default='cap_upper')
p.add_argument('--radius-m',type=float,default=.015)
p.add_argument('--hover-m',type=float,required=True)
p.add_argument('--review',required=True)
p.add_argument('--execute',action='store_true')
p.add_argument('--contact-label',action='append',default=[])
p.add_argument('--tip-plane-tilt-tolerance-deg',type=float,default=5.)
p.add_argument('--approach-tilt-deg',type=float,default=90.)
p.add_argument('--horizontal-axis',type=float,nargs=3)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub.motion import Arm
from hub import vision
arm=Arm(a.arm);obs=json.loads((a.observation/'report.json').read_text())
if time.time()-obs['frame_s']>300:raise RuntimeError('Refresh actual tool image')
if max(abs(arm.q()-obs['after']['q_rad']))>.0015 or arm.gripper()<.9:
    raise RuntimeError('Reviewed open pose changed')
f=np.load(a.observation/'frame.npz');fx,fy,cx,cy=f['intrinsics']
b=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]))
origin=b[0];rot=(b[1:]-origin).T
up=np.asarray(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
axis=np.asarray(arm.tool_axis());ee=arm.ee()
if not 0<a.tip_plane_tilt_tolerance_deg<=10:raise ValueError('Tip-plane hypothesis limited to10deg')
if np.degrees(np.arccos(np.clip(axis@(-up),-1,1)))>a.tip_plane_tilt_tolerance_deg:
    raise RuntimeError('Tip-plane method requires near-vertical tool')
jaw_offset=float(arm.profile['tool']['jaw_point_link6_m'][2])
tip_offset=float(arm.profile['tool']['jaw_tip_link6_m'][2])
model_jaw=ee+jaw_offset*axis;model_tip=ee+tip_offset*axis
tips=[]
for u,v in np.asarray(a.tips_raw).reshape(2,2):
    ray=rot@np.array([(u-cx)/fx,(v-cy)/fy,1.])
    scale=float((model_tip-origin)@up/(ray@up))
    if scale<=0:raise RuntimeError('Tip ray does not intersect visible height plane')
    tips.append(origin+scale*ray)
actual_jaw=np.mean(tips,axis=0)+(jaw_offset-tip_offset)*axis
correction=model_jaw-actual_jaw
if np.linalg.norm(correction)>.06:raise RuntimeError('Local correction exceeds60mm')
meas=json.loads(a.measurement.read_text())
cap=np.asarray(meas['selections'][a.surface_key]['point_robot_m'])-a.radius_m*up
target={'selections':{'cap':{'point_robot_m':(cap+correction).tolist()}}}
a.output.mkdir(parents=True,exist_ok=False)
report=dict(observation=str(a.observation),measurement=str(a.measurement),review=a.review,
    tips_raw=a.tips_raw,tip_height_plane_hypothesis_m=float(model_tip@up),
    actual_tip_hypotheses_robot_m=np.asarray(tips).tolist(),
    observed_gap_hypothesis_m=float(np.linalg.norm(np.diff(tips,axis=0))),
    model_jaw_m=model_jaw.tolist(),actual_jaw_hypothesis_m=actual_jaw.tolist(),
    local_goal_correction_hypothesis_m=correction.tolist(),cap_center_hypothesis_m=cap.tolist(),
    cap_radius_hypothesis_m=a.radius_m,hover_m=a.hover_m,
    tip_plane_tilt_tolerance_deg=a.tip_plane_tilt_tolerance_deg,calibration_unchanged=True)
(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
(a.output/'target.json').write_text(json.dumps(target,indent=2)+'\n')
work=Path(__file__).resolve().parents[2]
heading_args=[] if a.horizontal_axis is None else ['--horizontal-axis',*map(str,a.horizontal_axis)]
subprocess.run([sys.executable,str(work/'experiments/bottle_to_front/plan_grasp.py'),
    '--hub-root',str(a.hub_root),'--arm',a.arm,'--target',str(a.output/'target.json'),
    '--output',str(a.output/'plan'),'--solver','position_axis',
    '--lifts',str(a.hover_m),'--tilts',str(a.approach_tilt_deg),'--yaws','0',*heading_args],check=True)
if a.execute:
    contact_args=[item for label in a.contact_label for item in ('--contact-label',label)]
    subprocess.run([sys.executable,str(work/'experiments/bottle_to_front/move_reviewed.py'),
        '--hub-root',str(a.hub_root),'--arm',a.arm,'--camera',obs['camera'],
        '--candidate',str(a.output/'plan/candidate0.json'),'--output',str(a.output/'move'),
        '--authorization',a.review,'--planning-margin-m','.005',*contact_args,'--execute'],check=True)
print(json.dumps(report,indent=2))
