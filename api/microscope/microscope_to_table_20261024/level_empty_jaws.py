"""Level empty jaw closing axis through public roll; trial 2026-10-24.

Runtime geometry supplies an angular hypothesis. Fresh all-camera review binds
the empty clear sweep; actual final images must verify alignment before grasp.
No profile changes, joint commands, or altered native guards.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','views','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--camera',required=True)
p.add_argument('--review',required=True);p.add_argument('--execute',action='store_true')
p.add_argument('--max-turn-deg',type=float,default=180.)
a=p.parse_args()
sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
from derive_tool_roll import closing_roll_candidates
from hub import clearance,identity,leases
from hub.motion import Arm
from hub.multiview import snapshot_all
v=json.loads(a.views.read_text()); arm=Arm(a.arm)
if not a.review.strip() or not v['stationary'] or arm.gripper()<.95:
    raise RuntimeError('Reviewed stationary empty open tool required')
if max(abs(arm.q()-v['after']['q_rad']))>.0015 or any(not 0<=time.time()-f['frame_unix_s']<120 for f in v['frames']):
    raise RuntimeError('Fresh unchanged all-camera review required')
leases.renew(a.arm,identity.load_token(a.arm))
mounted,_=clearance.link6_pose(arm)
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
desired=np.cross(up,mounted[:,2]);desired/=np.linalg.norm(desired)
derived=closing_roll_candidates(mounted[:,1],mounted[:,2],desired)
a.output.mkdir(parents=True,exist_ok=False)
r=dict(before=arm.state(),review=a.review,views=str(a.views),derived=derived,motion_commanded=False)
def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:
    candidates=[]
    for full_angle in derived['angle_candidates_deg']:
        angle=float(np.sign(full_angle)*min(abs(full_angle),a.max_turn_deg))
        if abs(angle)>180:continue
        try:
            plan=arm.plan_tool_roll(angle,a.camera)
            candidates.append(dict(angle=angle,plan=plan))
        except Exception as e:
            r.setdefault('rejected',[]).append(dict(angle=angle,error=str(e)))
    r['candidates']=candidates;save()
    if not candidates:raise RuntimeError('No native roll candidate accepted')
    r['selected_angle_deg']=candidates[0]['angle'];save()
    if a.execute:
        r['motion_commanded']=True;save()
        r['result']=arm.roll_tool_by(r['selected_angle_deg'],camera=a.camera,timeout_s=120,segment_duration_s=1.)
except Exception as e:
    r.update(error=str(e),error_report=getattr(e,'report',None))
finally:
    if r['motion_commanded']:arm.hold()
    r['after']=arm.state()
    r['multiview']=snapshot_all(arm=a.arm,output=a.output/'views')
    save()
print(json.dumps({k:r.get(k) for k in ('selected_angle_deg','motion_commanded','error','after')}))
