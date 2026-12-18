"""Execute a reviewed supported-bottle lift that clears an occupied margin.

2026-10-19 extension of the empty-retreat geometric criterion: a closed grip is
allowed only for an explicitly reviewed vertical bottle envelope, a <=10-degree
orientation hypothesis, and independently increasing native/articulated clearance.
This is not lift verification and does not authorize cable contact or change guards.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','report','candidate','observation','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--payload-review',required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
from hub.motion import Arm
from hub import identity,leases
from clearance_retreat import clears_occupied_margin
from empirical_motion import save_observation
from settling import wait_capture
r=json.loads(a.report.read_text());c=json.loads(a.candidate.read_text());obs=json.loads((a.observation/'report.json').read_text())
arm=Arm(obs['after']['arm']);leases.renew(arm.name,identity.load_token(arm.name))
if r.get('motion_commanded') or not r['plan']['valid']:raise RuntimeError('Undispatched valid plan required')
if not 0<=time.time()-min(r['path']['frame_unix_s'],r['audit']['frame_unix_s'],obs['frame_s'])<300:raise RuntimeError('Refresh evidence')
if np.max(abs(arm.q()-r['plan']['start_q']))>.0015 or abs(arm.gripper()-r['plan']['opening_ratio'])>.002:raise RuntimeError('State changed')
if not .1<arm.gripper()<.9:raise RuntimeError('Expected reviewed bottle grip')
if not 0<=c.get('upright_error_deg',float('inf'))<=10:raise RuntimeError('Unbounded payload orientation')
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
delta=np.array(r['plan']['goal'])-r['plan']['start_m']
jaw_delta=delta+arm.profile['tool']['jaw_point_link6_m'][2]*(np.array(r['plan']['tool_axis'])-obs['tool_axis'])
if not .025<=jaw_delta@up<=.06 or np.linalg.norm(jaw_delta-up*(jaw_delta@up))>.005:raise RuntimeError('Vertical lift only')
if np.linalg.norm(delta)>.08:raise RuntimeError('Bounded lift required')
if not all(s['inside_workspace'] for s in r['path']['segments']):raise RuntimeError('Workspace refused')
if set(r['audit'].get('reasons',[]))-{'tool_obstacle_clearance'}:raise RuntimeError('Non-proximity refusal')
if not r['path']['ok']:
    meta=json.loads(Path(r['path']['refusal_evidence']['arrays_path']).with_suffix('.json').read_text())
    if not clears_occupied_margin([s['clearance_m'] for s in meta['samples']],r['path']['margin_m']):raise RuntimeError('Native clearance does not increase')
d=np.load(r['audit']['evidence']['arrays_path'])
if not r['audit']['ok'] and not clears_occupied_margin(d['distances'],r['audit']['margin_m']+r['audit']['sampling_allowance_m']):raise RuntimeError('Articulated clearance does not increase')
a.output.mkdir(parents=True,exist_ok=False)
out=dict(before=arm.state(),source=str(a.report),payload_review=a.payload_review,jaw_delta_m=jaw_delta.tolist(),
    geometry_exception='Supported vertical payload lift with reviewed body envelope and increasing positive clearance; no intended unrelated contact',
    motion_commanded=False,guards_unchanged=True,lift_verified=False)
def save():(a.output/'report.json').write_text(json.dumps(out,indent=2)+'\n')
save()
try:
    out['motion_commanded']=True
    out['motion_phase']='payload lift; operator reviewed expected lifting load 2026-10-19'
    save()
    out['result']=arm.move_to(r['plan']['goal'],passes=1,tool_axis=r['plan']['tool_axis'],duration_s=r['plan'].get('requested_duration_s'))
except Exception as exc:out['error']=str(exc)
finally:
    arm.hold();boundary=time.time();pre=arm.state()
    f,gate=wait_capture(arm,obs['camera'],after_s=boundary);out['after']=arm.state()
    out['observation']=save_observation(arm,obs['camera'],a.output/'observation',a.hub_root,f,gate,pre,out['after']);save()
print(json.dumps(out,indent=2))
