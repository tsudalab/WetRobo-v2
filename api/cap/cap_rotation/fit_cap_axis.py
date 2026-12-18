"""Fit a vertical cylindrical cap-axis hypothesis to reviewed opaque face cells.

First diagnostic 2026-10-20. Manual silhouette width constrains the radius;
depth noise, cylinder assumptions and camera calibration limit the result.
This is read-only measurement evidence, never grasp or motion authorization.
"""
import argparse, json, sys
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares

p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','face-audit','observation','output'):
    p.add_argument('--'+key,type=Path,required=True)
p.add_argument('--silhouette-width-px',type=float,required=True)
p.add_argument('--review',required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub import vision
obs=json.loads((a.observation/'report.json').read_text())
audit=json.loads(a.face_audit.read_text())
if audit['target_frame_s'] != obs['frame_s']:
    raise ValueError('Depth review and frozen image must match')
if obs['rotation_cw_deg'] != 90:
    raise ValueError('Width selection currently requires CW90 display')
data=np.load(a.observation/'frame.npz')
camera=np.array([s['camera_m'] for s in audit['samples']])
if len(camera)<10: raise ValueError('Insufficient reviewed cap cells')
xyz=vision.to_robot(obs['camera'],camera)
profile=json.loads((a.hub_root/'arms'/f"{obs['after']['arm']}.json").read_text())
up=np.asarray(profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
origin=vision.to_robot(obs['camera'],np.zeros((1,3)))[0]
away=np.mean(xyz,axis=0)-origin;away-=up*np.dot(up,away);away/=np.linalg.norm(away)
across=np.cross(up,away);basis=np.column_stack([away,across])
xy=xyz@basis;mean=xy.mean(axis=0)
radius_prior=a.silhouette_width_px*np.median(camera[:,2])/data['intrinsics'][1]/2
if not np.isfinite(radius_prior) or radius_prior<=0:raise ValueError('Invalid width')
initial=np.r_[mean+[radius_prior,0],radius_prior]
def residual(v):return np.linalg.norm(xy-v[:2],axis=1)-v[2]
fit=least_squares(residual,initial,bounds=(np.r_[mean-2*radius_prior,.5*radius_prior],
    np.r_[mean+2*radius_prior,1.5*radius_prior]),loss='soft_l1',f_scale=.003)
centre=basis@fit.x[:2]+up*np.median(xyz@up)
result=dict(source=str(a.face_audit),frame_s=obs['frame_s'],review=a.review,
    radius_from_silhouette_hypothesis_m=float(radius_prior),fit_radius_m=float(fit.x[2]),
    axis_point_at_median_face_height_robot_m=centre.tolist(),
    residual_rms_m=float(np.sqrt(np.mean(residual(fit.x)**2))),
    radius_at_search_bound=bool(min(fit.x[2]-.5*radius_prior,1.5*radius_prior-fit.x[2])<.0001),
    sample_count=len(xyz),motion_commanded=False,
    limitation='Constrained cylindrical hypothesis; not independently measured centre or confidence interval. Do not use without image/kinematic review.')
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
