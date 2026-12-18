"""Audit an operator-selected pose against unchanged fixture imagery, 2026-10-17.

Bounded same-scene reference, not portable pose replay. Match two visible fixture
patches and camera intrinsics, then freshly solve Cartesian/tool-axis IK and the
ordinary articulated sweep. No joint commands or physical motion.
"""
import argparse,json,sys
from pathlib import Path
import cv2
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','reference','current','output'):p.add_argument('--'+key,type=Path,required=True)
p.add_argument('--fixture-box',type=float,nargs=4,action='append',required=True,help='Normalized upright box in both unchanged-camera images')
p.add_argument('--delta',type=float,nargs=3,default=[0,0,0])
p.add_argument('--workspace-root',type=Path,default=Path.cwd(),help='Workspace containing experiments/molmo_er_grasp')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(a.workspace_root/'experiments/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import plan_pose,audit_sweep
old=json.loads((a.reference/'report.json').read_text());now=json.loads((a.current/'report.json').read_text())
first=np.load(a.reference/'frame.npz');second=np.load(a.current/'frame.npz')
a.output.mkdir(parents=True,exist_ok=False)
raw_h,raw_w=first['rgb'].shape[:2]
corners=np.array([[0,0],[raw_w-1,0],[0,raw_h-1],[raw_w-1,raw_h-1]],float)
f0=np.array(first['intrinsics']);f1=np.array(second['intrinsics'])
intrinsic_shift=float(np.max(np.linalg.norm((corners-f0[2:])*f1[:2]/f0[:2]+f1[2:]-corners,axis=1)))
(a.output/'camera_comparison.json').write_text(json.dumps(dict(reference_camera=old['camera'],current_camera=now['camera'],
    reference_intrinsics=first['intrinsics'].tolist(),current_intrinsics=second['intrinsics'].tolist(),
    difference=(second['intrinsics']-first['intrinsics']).tolist(),maximum_corner_ray_shift_px=intrinsic_shift,
    policy='Same resolution and camera, intrinsic change projects below0.5px; actual fixture matches still required. No calibration update.'),indent=2)+'\n')
if old['camera']!=now['camera'] or first['rgb'].shape!=second['rgb'].shape or intrinsic_shift>.5:raise RuntimeError('Camera/intrinsics changed materially')
if len(a.fixture_box)<2:raise ValueError('Two distinct fixture patches required')
im0=cv2.imread(str(a.reference/'upright.png'));im1=cv2.imread(str(a.current/'upright.png'))
if im0.shape!=im1.shape:raise RuntimeError('Image dimensions changed')
matches=[]
for box in a.fixture_box:
    h,w=im0.shape[:2];x0,y0,x1,y1=np.round(np.array(box)*[w,h,w,h]).astype(int)
    if not 0<=x0<x1<=w or not 0<=y0<y1<=h:raise ValueError('Invalid image box')
    sx=max(0,x0-15);sy=max(0,y0-15)
    scores=cv2.matchTemplate(im1[sy:min(h,y1+15),sx:min(w,x1+15)],im0[y0:y1,x0:x1],cv2.TM_CCOEFF_NORMED)
    _,score,_,xy=cv2.minMaxLoc(scores);shift=np.array(xy)+[sx-x0,sy-y0]
    matches.append(dict(box=box,score=score,shift_px=shift.tolist()))
(a.output/'matches.json').write_text(json.dumps(matches,indent=2)+'\n')
if any(v['score']<.9 or np.linalg.norm(v['shift_px'])>3 for v in matches):raise RuntimeError('Fixture correspondence not verified')
arm=Arm(now['after']['arm'],token='')
if np.max(abs(arm.q()-now['after']['q_rad']))>.0015:raise RuntimeError('Current arm pose changed')
goal=np.array(old['after']['ee_xyz_m'])+a.delta
plan=plan_pose(arm,goal,old['tool_axis'])
audit=audit_sweep(arm,plan,now['camera'],False,[],a.output/'sweep') if plan['valid'] else dict(ok=False,reasons=['invalid_pose'])
report=[dict(candidate_index=0,hover_plan=plan,audit=audit,reference=str(a.reference),current=str(a.current),
             fixture_matches=matches,hardware_motion=False,limitation='Operator-selected same-scene pose hypothesis; no payload or support certification.')]
(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(dict(matches=matches,plan_valid=plan['valid'],plan_reasons=plan['reasons'],audit=audit),indent=2))
