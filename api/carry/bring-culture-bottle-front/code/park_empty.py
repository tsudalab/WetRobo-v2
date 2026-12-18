"""Park a visually verified empty, withdrawn arm using its public recorded pose.

2026-10-19. Requires fresh matching empty-hand observation and own lease.
The hub's normal zero-pose torque/tracking/workspace/lease guards remain active.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','observation','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--review',required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[1]/'position_calibration'))
from hub.motion import Arm
from hub import identity,leases
from empirical_motion import save_observation
from settling import wait_capture
obs=json.loads((a.observation/'report.json').read_text());arm=Arm(obs['after']['arm'])
leases.renew(arm.name,identity.load_token(arm.name))
if not 0<=time.time()-obs['frame_s']<120 or arm.gripper()<.95:raise RuntimeError('Fresh empty hand review required')
if np.max(abs(arm.q()-obs['after']['q_rad']))>.003:raise RuntimeError('Pose changed')
a.output.mkdir(parents=True,exist_ok=False)
r=dict(before=arm.state(),review=a.review,motion_commanded=False)
def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:r['motion_commanded']=True;save();r['result']=arm.park(duration_s=6.)
except Exception as exc:r['error']=str(exc);arm.hold()
finally:
    boundary=time.time();pre=arm.state();f,gate=wait_capture(arm,obs['camera'],after_s=boundary)
    r['after']=arm.state();r['observation']=save_observation(arm,obs['camera'],a.output/'observation',a.hub_root,f,gate,pre,r['after']);save()
print(json.dumps(r,indent=2))
