"""Open an image-reviewed empty hand after a lost grasp, 2026-10-22.

Requires fresh three-view stationary evidence and measured empty closure.
Uses the public gripper API; no arm translation or joint commands.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','views','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--review',required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub.motion import Arm
from hub import identity,leases
from hub.multiview import snapshot_all
arm=Arm(a.arm);v=json.loads(a.views.read_text())
if not v['stationary'] or time.time()-max(x['frame_unix_s'] for x in v['frames'])>300:
    raise RuntimeError('Fresh stationary empty-hand review required')
if max(abs(arm.q()-v['after']['q_rad']))>.003 or arm.gripper()>arm.profile['gripper']['empty_closed_ratio']+.02:
    raise RuntimeError('Expected unchanged empty-closed hand')
leases.renew(a.arm,identity.load_token(a.arm));a.output.mkdir(parents=True,exist_ok=False)
r={'before':arm.state(),'review':a.review,'motion_commanded':True}
(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
try:r['result']=arm.grip(1,duration_s=1.)
finally:
    arm.hold();r['after']=arm.state();(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps(r,indent=2))
