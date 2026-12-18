"""Run a bounded public payload move after explicit localized geometry review.

2026-10-19: operator accepts expected lifting load and reviews the cable bundle
as distant. This adapter preserves public torque/tracking/workspace/lease guards.
It accepts only fresh, pose-matched proximity evidence inside reviewed regions,
with a separate whole-bottle sweep review. It never certifies attachment/support.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','report','candidate','review','output'):
    p.add_argument('--'+key,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
from hub.motion import Arm
from hub import identity,leases
from empirical_motion import save_observation
from settling import wait_capture
r=json.loads(a.report.read_text());c=json.loads(a.candidate.read_text());review=json.loads(a.review.read_text())
arm=Arm(r['plan']['arm']);leases.renew(arm.name,identity.load_token(arm.name))
if r.get('motion_commanded') or not r['plan']['valid']:raise RuntimeError('Fresh undispatched valid plan required')
if not review.get('whole_payload_sweep_clear') or not review.get('evidence') or not review.get('operator_authorization'):
    raise RuntimeError('Whole payload and authorization review required')
if np.linalg.norm(np.array(r['plan']['goal'])-r['plan']['start_m'])>.12:raise RuntimeError('Bounded 120 mm move required')
if not 0<=c.get('upright_error_deg',float('inf'))<=15:raise RuntimeError('Reviewed orientation bound required')
if not .05<arm.gripper()<.9:raise RuntimeError('Nonempty closed grasp candidate required')
if np.max(abs(arm.q()-r['plan']['start_q']))>.0015 or abs(arm.gripper()-r['plan']['opening_ratio'])>.002:
    raise RuntimeError('Pose/aperture changed')
if not all(s['inside_workspace'] for s in r['path']['segments']):raise RuntimeError('Workspace refused')
if set(r['audit'].get('reasons',[]))-{'tool_obstacle_clearance'}:raise RuntimeError('Non-proximity refusal')
for part in ('path','audit'):
    if not 0<=time.time()-r[part]['frame_unix_s']<300:raise RuntimeError('Stale geometry evidence')
regions=review.get('regions',[])
for region in regions:
    if region['kind'] not in ('carried_bottle','operator_reviewed_distant_cable','authorized_adjacent_box'):
        raise RuntimeError('Unsupported geometry interpretation')
    if not region.get('evidence'):raise RuntimeError('Region evidence required')
def check_points(points,arrays,intrinsics):
    t=arrays['transform'];fx,fy,cx,cy=intrinsics
    camera=(np.asarray(points)-t[:3,3])@np.linalg.inv(t[:3,:3]).T
    uv=camera[:,:2]/camera[:,2,None]*[fx,fy]+[cx,cy]
    xy=np.c_[arrays['rgb'].shape[0]-1-uv[:,1],uv[:,0]]
    covered=np.zeros(len(xy),bool)
    for region in regions:
        x0,y0,x1,y1=region['box']
        covered|=(xy[:,0]>=x0)&(xy[:,0]<=x1)&(xy[:,1]>=y0)&(xy[:,1]<=y1)
    if not covered.all():raise RuntimeError('Proximity extends outside reviewed regions')
    return xy.tolist()
points={}
if not r['path']['ok']:
    path=Path(r['path']['refusal_evidence']['arrays_path']);arrays=np.load(path)
    meta=json.loads(path.with_suffix('.json').read_text())
    points['native']=check_points([s['obstacle_m'] for s in meta['samples'] if s['clearance_m']<r['path']['margin_m']],arrays,meta['intrinsics'])
if not r['audit']['ok']:
    arrays=np.load(r['audit']['evidence']['arrays_path'])
    points['articulated']=check_points(arrays['closest_obstacles'][arrays['distances']<r['audit']['margin_m']+r['audit']['sampling_allowance_m']],arrays,arrays['intrinsics'])
a.output.mkdir(parents=True,exist_ok=False)
out=dict(source=str(a.report),review=review,reviewed_points=points,before=arm.state(),motion_commanded=False,
         motion_phase='payload',standard_public_guards_unchanged=True,lift_verified=False)
def save():(a.output/'report.json').write_text(json.dumps(out,indent=2)+'\n')
save()
try:
    out['motion_commanded']=True;save()
    out['result']=arm.move_to(r['plan']['goal'],tool_axis=r['plan']['tool_axis'],passes=1,duration_s=r['plan'].get('requested_duration_s'))
except Exception as exc:out['error']=str(exc)
finally:
    arm.hold();boundary=time.time();before=arm.state()
    frame,gate=wait_capture(arm,r['path']['camera'],after_s=boundary);out['after']=arm.state()
    out['observation']=save_observation(arm,r['path']['camera'],a.output/'observation',a.hub_root,frame,gate,before,out['after']);save()
print(json.dumps(out,indent=2))
