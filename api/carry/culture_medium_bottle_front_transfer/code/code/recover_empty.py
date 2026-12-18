"""Recover settling outside joint bounds using only the public guarded API.

2026-10-19: require open gripper and fresh visual review of the bounded inward
recovery sweep. No joint target, torque threshold, or tracking guard is changed.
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
if not 0<=time.time()-obs['frame_s']<120:raise RuntimeError('Fresh review required')
if arm.gripper()<.95:raise RuntimeError('Empty open gripper required')
if np.max(abs(arm.q()-obs['after']['q_rad']))>.0015:raise RuntimeError('Pose changed')
a.output.mkdir(parents=True,exist_ok=False)
r=dict(before=arm.state(),review=a.review,motion_commanded=False,guards_unchanged=True)
def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:
    with arm.tabletop_contact('retreat') as guard:
        try:r['motion_commanded']=True;save();r['result']=arm.recover_joint_bounds()
        finally:r['contact_load']=guard.report()
except Exception as exc:r['error']=str(exc)
finally:
    arm.hold();boundary=time.time();pre=arm.state()
    frame,gate=wait_capture(arm,obs['camera'],after_s=boundary);r['after']=arm.state()
    r['observation']=save_observation(arm,obs['camera'],a.output/'observation',a.hub_root,frame,gate,pre,r['after']);save()
print(json.dumps(r,indent=2))
