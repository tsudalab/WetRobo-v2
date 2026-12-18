"""Release only after a fresh explicit visual support review; 2026-10-17.

Uses public guarded gripper opening, then captures the stationary scene. A load
event or opening encoder is not support proof. Post-release object retention on
the support must be reviewed before any retract or success claim.
"""
import argparse,hashlib,json,sys,time
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','views','review','output'):p.add_argument('--'+key,type=Path,required=True)
p.add_argument('--execute',action='store_true')
p.add_argument('--workspace-root',type=Path,default=Path.cwd())
p.add_argument('--metric-support',type=Path,required=True,
               help='Independent current 3D footprint/projection audit required after run09 failure')
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
root=a.workspace_root
sys.path.insert(0,str(root/'microscope/stage_support_review'))
from contact_timing import evaluate_contact_timing
for name in ('see/molmo_er_grasp','calibrate/position_calibration'):sys.path.insert(0,str(root/name))
from hub import identity,leases
from hub.motion import Arm
from finish_grasp import validate_review
from settling import wait_capture
from empirical_motion import save_observation

views=json.loads(a.views.read_text());review=json.loads(a.review.read_text())
name=views['after']['arm'];token=identity.load_token(name)
if not token:raise RuntimeError('Own lease required')
leases.renew(name,token);arm=Arm(name,token=token)
camera=review['camera'];now=time.time();state=arm.state()
validation=validate_review(views,arm.q(),name,now,camera)
metric=json.loads(a.metric_support.read_text())
if metric.get('release_candidate') is not True:
    raise RuntimeError('Metric support audit does not permit release')
if metric.get('camera')!=camera or not 0<=now-float(metric.get('frame_s',0))<120:
    raise RuntimeError('Fresh matching metric support evidence required')
metric_q=np.asarray(metric.get('q_rad',[]),float)
if metric_q.shape!=(6,) or not np.isfinite(metric_q).all() or np.max(abs(metric_q-arm.q()))>.0015:
    raise RuntimeError('Metric support pose changed')
if not metric.get('projection_review_passed') or not metric.get('uncertainty_contained'):
    raise RuntimeError('Metric containment and actual image agreement both required')
frame=next(f for f in views['frames'] if f['camera']==camera)
image=Path(review['image_path'])
if image.resolve()!=Path(frame['image']).resolve():raise RuntimeError('Review image does not match views')
if hashlib.sha256(image.read_bytes()).hexdigest()!=review['image_sha256']:raise RuntimeError('Review image changed')
if not 0<=now-review['frame_s']<120 or abs(review['frame_s']-frame['frame_unix_s'])>.001:raise RuntimeError('Review timestamp mismatch')
for key in ('object_supported','footprint_inside_support','support_is_object_not_finger','no_unresolved_obstruction'):
    if review.get(key) is not True:raise RuntimeError('Support review incomplete: '+key)
for key in ('support_evidence','limitations'):
    if not isinstance(review.get(key),str) or not review[key].strip():raise RuntimeError('Missing support review evidence')
timing=evaluate_contact_timing(review.get('contact_timing',{}))
if timing['matched'] is not True:
    raise RuntimeError('Support arrival and load onset do not match: '+timing['reason'])
if state['gripper_ratio']<=arm.profile['gripper']['empty_closed_ratio']+.05:raise RuntimeError('No held-object candidate')
if abs(state['gripper_ratio']-views['after']['gripper_ratio'])>.01:raise RuntimeError('Opening changed since review')
a.output.mkdir(parents=True,exist_ok=False)
report=dict(before=state,review=review,review_validation=validation,metric_support=metric,contact_timing=timing,motion_commanded=False,placement_confirmed=False)
def save(): (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
guard=None
try:
    if a.execute:
        report['motion_commanded']=True;save()
        with arm.tabletop_contact('open') as guard:
            report['opening_result']=arm.grip(1,duration_s=1.)
except BaseException as exc:
    report['error']=repr(exc)
finally:
    if guard is not None:report['contact_load']=guard.report()
    if a.execute:arm.hold()
    before=arm.state();frame,gate=wait_capture(arm,camera,after_s=time.time())
    report['after']=arm.state()
    report['observation']=save_observation(arm,camera,a.output/'observation',a.hub_root,frame,gate,before,report['after'])
    save();print(json.dumps({k:report.get(k) for k in ('motion_commanded','error','after','placement_confirmed')},indent=2))
if report.get('error'):raise SystemExit(1)
