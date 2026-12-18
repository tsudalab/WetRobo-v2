"""Seek bottle support with the public signed-load descent, without releasing.

2026-10-19. Uses motion-gain baseline to distinguish holding/motion preload;
load onset alone is not support. Compare actual descent with image/tag height.
"""
import argparse,json,sys,time
from pathlib import Path
from contextlib import nullcontext
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','observation','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--self-review',type=Path)
p.add_argument('--max-descent-m',type=float,required=True)
p.add_argument('--planning-margin-m',type=float,help='Explicit reviewed positive task planning buffer')
p.add_argument('--review',required=True)
p.add_argument('--ignore',action='append',default=[])
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
from hub.motion import Arm
from hub import identity,leases,clearance
from empirical_motion import save_observation
from settling import wait_capture
from reviewed_self import reviewed_self
obs=json.loads((a.observation/'report.json').read_text());arm=Arm(obs['after']['arm']);leases.renew(arm.name,identity.load_token(arm.name))
if not 0<=time.time()-obs['frame_s']<120:raise RuntimeError('Fresh review required')
if not .05<arm.gripper()<.9:raise RuntimeError('Closed nonempty grip required')
if np.max(abs(arm.q()-obs['after']['q_rad']))>.0015:raise RuntimeError('Pose changed')
a.output.mkdir(parents=True,exist_ok=False)
r=dict(before=arm.state(),review=a.review,max_descent_m=a.max_descent_m,release_authorized=False,standard_guards_unchanged=True)
def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:
    with reviewed_self(arm,obs['camera'],a.self_review,a.output/'self_review') if a.self_review and clearance.path_check_enabled() else nullcontext():
        r['result']=arm.descend_until_contact(a.max_descent_m,obs['camera'],duration_s=6.,ignore=a.ignore,
            motion_gain_baseline=True,planning_margin_m=a.planning_margin_m)
except Exception as exc:
    r['error']=str(exc)
    r['error_report']=getattr(exc,'report',None)
finally:
    arm.hold();boundary=time.time();pre=arm.state();frame,gate=wait_capture(arm,obs['camera'],after_s=boundary)
    r['after']=arm.state();r['observation']=save_observation(arm,obs['camera'],a.output/'observation',a.hub_root,frame,gate,pre,r['after']);save()
    from hub.multiview import snapshot_all
    try:r['multiview']=snapshot_all(arm=arm.name,output=a.output/'views')
    except Exception as exc:r['multiview_error']=str(exc)
    save()
print(json.dumps(r,indent=2))
