"""Use public inward bounds recovery with a freshly reviewed held bottle.

2026-10-19. Unlike empty recovery, payload recovery retains normal payload
guards and requires explicit whole-object sweep review. Never sets joint goals.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','observation','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--review',required=True)
p.add_argument('--margin-rad',type=float,default=.03,help='Public recovery inward margin; review the full resulting sweep')
p.add_argument('--capture-all',action='store_true',help='Return shared all-camera snapshot with recovery receipt')
p.add_argument('--workspace',action='store_true',help='Use public back_inside only; retain payload and do not go zero/home')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
from hub.motion import Arm
from hub import identity,leases
from empirical_motion import save_observation
from settling import wait_capture
obs=json.loads((a.observation/'report.json').read_text());arm=Arm(obs['after']['arm'])
leases.renew(arm.name,identity.load_token(arm.name))
if not 0<=time.time()-obs['frame_s']<120:raise RuntimeError('Fresh review required')
if not .05<arm.gripper()<.9:raise RuntimeError('Reviewed nonempty grip required')
if np.max(abs(arm.q()-obs['after']['q_rad']))>.0015:raise RuntimeError('Pose changed')
a.output.mkdir(parents=True,exist_ok=False)
r=dict(before=arm.state(),review=a.review,motion_commanded=False,standard_public_guards_unchanged=True,
       recovery_mode='workspace' if a.workspace else 'joint_bounds')
def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:
    r['motion_commanded']=True;save()
    r['result']=arm.back_inside() if a.workspace else arm.recover_joint_bounds(margin_rad=a.margin_rad)
except Exception as exc:r['error']=str(exc)
finally:
    arm.hold();boundary=time.time();pre=arm.state()
    frame,gate=wait_capture(arm,obs['camera'],after_s=boundary);r['after']=arm.state()
    r['observation']=save_observation(arm,obs['camera'],a.output/'observation',a.hub_root,frame,gate,pre,r['after']);save()
    if a.capture_all:
        from hub.multiview import snapshot_all
        r['multiview']=snapshot_all(arm=arm.name,output=a.output/'views');save()
print(json.dumps(r,indent=2))
