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
p.add_argument('--vertical-offset-m',type=float,default=0.)
p.add_argument('--defer-path-to-executor',action='store_true',help='Only reference/IK preview; guarded executor must check the actual path before motion')
p.add_argument('--solver',choices=['legacy','position_axis'],default='legacy')
p.add_argument('--intrinsic-tolerance-px',type=float,default=.5)
p.add_argument('--intrinsic-review',default='')
p.add_argument('--fixture-shift-tolerance-px',type=float,default=3.)
p.add_argument('--workspace-root',type=Path,default=Path.cwd(),help='Workspace containing experiments/molmo_er_grasp')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(a.workspace_root/'experiments/molmo_er_grasp'))
if not 0<a.intrinsic_tolerance_px<=1 or (a.intrinsic_tolerance_px>.5 and not a.intrinsic_review.strip()):
    raise ValueError('Explicit reviewed subpixel reference tolerance required; maximum1px')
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
    tolerance_px=a.intrinsic_tolerance_px,review=a.intrinsic_review,
    policy='Same resolution/camera; bounded intrinsic ray drift plus actual fixture matches required. No calibration update.'),indent=2)+'\n')
if old['camera']!=now['camera'] or first['rgb'].shape!=second['rgb'].shape or intrinsic_shift>a.intrinsic_tolerance_px:raise RuntimeError('Camera/intrinsics changed materially')
if len(a.fixture_box)<2:raise ValueError('Two distinct fixture patches required')
def upright(directory, metadata):
    """Accept native multiview observations without duplicating their raw image."""
    image=cv2.imread(str(directory/'upright.png')) if (directory/'upright.png').exists() else None
    if image is None:
        image=cv2.imread(str(directory/'raw.png'))
        if image is None:raise ValueError('Missing observation image: '+str(directory))
        rotation=metadata.get('rotation_cw_deg',0)
        if rotation not in (0,90,180,270):raise ValueError('Unsupported camera rotation')
        image=np.rot90(image,-rotation//90).copy()
    return image
im0=upright(a.reference,old);im1=upright(a.current,now)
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
if not 0<a.fixture_shift_tolerance_px<=5 or (a.fixture_shift_tolerance_px>3 and not a.intrinsic_review.strip()):raise ValueError('Bounded fixture shift needs explicit reference review')
if any(v['score']<.9 or np.linalg.norm(v['shift_px'])>a.fixture_shift_tolerance_px for v in matches):raise RuntimeError('Fixture correspondence not verified')
arm=Arm(now['after']['arm'],token='')
if np.max(abs(arm.q()-now['after']['q_rad']))>.0015:raise RuntimeError('Current arm pose changed')
up=np.asarray(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
if not np.isfinite(a.vertical_offset_m) or abs(a.vertical_offset_m)>.08:raise ValueError('Vertical reference offset bounded to80mm')
goal=np.array(old['after']['ee_xyz_m'])+a.delta+a.vertical_offset_m*up
plan=plan_pose(arm,goal,old['tool_axis'],solver=a.solver)
audit=(dict(ok=None,status='deferred_to_guarded_executor') if a.defer_path_to_executor else
       audit_sweep(arm,plan,now['camera'],False,[],a.output/'sweep')) if plan['valid'] else dict(ok=False,reasons=['invalid_pose'])
report=[dict(candidate_index=0,hover_plan=plan,audit=audit,reference=str(a.reference),current=str(a.current),
             fixture_matches=matches,hardware_motion=False,limitation='Operator-selected same-scene pose hypothesis; no payload or support certification.')]
(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
(a.output/'candidate.json').write_text(json.dumps(dict(plan=plan,tool_axis=old['tool_axis'],
    reference=str(a.reference),current=str(a.current),fixture_matches=matches,
    intrinsic_review=a.intrinsic_review,hardware_motion=False),indent=2)+'\n')
print(json.dumps(dict(matches=matches,plan_valid=plan['valid'],plan_reasons=plan['reasons'],audit=audit),indent=2))
