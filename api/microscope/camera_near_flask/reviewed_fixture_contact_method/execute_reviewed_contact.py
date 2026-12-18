"""Execute a reviewed fixture-proximity trial with unchanged public load guards.

2026-10-19: operator permits microscope proximity until load rises. This adapter
accepts recent geometric proximity refusals only for a visually identified
fixture region, with explicit review of all below-margin articulated samples
when needed. It never changes actuator limits. Arm
torque is the contact proxy, not measured fingertip pressure. No automatic retry.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
from PIL import Image

p=argparse.ArgumentParser(description=__doc__)
for name in ('hub-root','report','output'):p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--camera',required=True)
p.add_argument('--fixture-box',type=float,nargs=4,required=True,help='Reviewed upright CW90 box containing native closest fixture point')
p.add_argument('--authorization',required=True)
p.add_argument('--review-articulated-contact',action='store_true',help='Explicit operator-authorized contact with the fixture box; all below-margin sweep points must project inside it')
p.add_argument('--execute',action='store_true')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[1]/'position_calibration'))
from hub.motion import Arm
from hub import vision
from settling import wait_capture
from empirical_motion import save_observation
r=json.loads(a.report.read_text());arm=Arm(a.arm)
if not r['plan']['valid']:raise RuntimeError('Valid pose required')
if not r['audit']['ok']:
 if not a.review_articulated_contact or r['audit']['reasons']!=['tool_obstacle_clearance']:
  raise RuntimeError('Unreviewed articulated refusal')
 d=np.load(r['audit']['evidence']['arrays_path']);t=d['transform'];fx,fy,cx,cy=d['intrinsics']
 points=d['closest_obstacles'][d['distances']<.02]
 if not len(points):raise RuntimeError('Missing contact sweep evidence')
 camera=(points-t[:3,3])@np.linalg.inv(t[:3,:3]).T
 uv=camera[:,:2]/camera[:,2,None]*[fx,fy]+[cx,cy]
 xy=np.column_stack((d['rgb'].shape[0]-1-uv[:,1],uv[:,0]));x0,y0,x1,y1=a.fixture_box
 if not np.all((xy[:,0]>=x0)&(xy[:,0]<=x1)&(xy[:,1]>=y0)&(xy[:,1]<=y1)):
  raise RuntimeError('Articulated blockers extend beyond reviewed contact fixture')
if r.get('motion_commanded'):raise RuntimeError('Already dispatched report')
if not 0 <= time.time()-r['path']['frame_unix_s'] < 300:raise RuntimeError('Refresh the preflight')
if not all(s['inside_workspace'] for s in r['path']['segments']):raise RuntimeError('Workspace refused')
if np.linalg.norm(r['delta_m'])>.15:raise RuntimeError('Trial exceeds bounded displacement')
if np.max(abs(arm.q()-np.array(r['plan']['start_q'])))>.0015:raise RuntimeError('Pose changed')
if abs(arm.gripper()-r['plan']['opening_ratio'])>.002:raise RuntimeError('Opening changed')
if not r['path']['ok']:
 e=Path(r['path']['refusal_evidence']['arrays_path']);d=np.load(e);t=d['transform']
 meta=json.loads(e.with_suffix('.json').read_text());fx,fy,cx,cy=meta['intrinsics']
 for s in r['path']['segments']:
  if s['ok']:continue
  camera=(np.array(s['closest_obstacle_m'])-t[:3,3])@np.linalg.inv(t[:3,:3]).T
  u,v=camera[:2]/camera[2]*[fx,fy]+[cx,cy];x,y=d['rgb'].shape[0]-1-v,u
  x0,y0,x1,y1=a.fixture_box
  if not (x0<=x<=x1 and y0<=y<=y1):raise RuntimeError('Native blocker outside reviewed fixture region')
f=vision.snapshot(a.camera)
if f.age_s>1:raise RuntimeError('Stale camera')
a.output.mkdir(parents=True,exist_ok=False)
out=dict(source=str(a.report),authorization=a.authorization,fixture_box=a.fixture_box,
         interpretation='Reviewed fixture proximity accepted for operator-authorized load-monitored contact trial',
         articulated_contact_reviewed=a.review_articulated_contact,
         before=arm.state(),motion_commanded=False,runtime_guards_unchanged=True)
def save():(a.output/'report.json').write_text(json.dumps(out,indent=2)+'\n')
save();Image.fromarray(f.rgb).save(a.output/'before.png')
if a.execute:
 try:
  out['motion_commanded']=True;out['started_s']=time.time();save()
  with arm.tabletop_contact('align') as guard:
   try:
    dx,dy,dz=r['delta_m']
    out['result']=arm.move_by(dx=dx,dy=dy,dz=dz,passes=1,tool_axis=r['plan']['tool_axis'])
   finally:out['contact_load']=guard.report()
 except Exception as exc:out['error']=str(exc)
 finally:
  arm.hold();out['hold_completed_s']=time.time();save()
  before=arm.state();f,gate=wait_capture(arm,a.camera,after_s=out['hold_completed_s'])
  out['after']=arm.state();out['capture_gate']=gate
  observed=save_observation(arm,a.camera,a.output/'observation',a.hub_root,f,gate,before,out['after'])
  out['observation']=str(a.output/'observation');out['completed_s']=time.time();save()
print(json.dumps(out,indent=2))
