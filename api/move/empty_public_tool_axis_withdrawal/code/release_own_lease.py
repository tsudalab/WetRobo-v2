"""Release only the current identity's arm lease after reviewed empty parking.

2026-10-22. No robot motion; reads the stored token without printing credentials.
The source is a completed public park receipt, not a remembered joint pose.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--park-report',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub import identity,leases
from hub.motion import Arm
r=json.loads(a.park_report.read_text())
if r.get('error') or not r.get('result'):raise RuntimeError('Completed public park required')
token=identity.load_token(r['after']['arm'])
if not token:raise RuntimeError('Own lease token required')
arm=Arm(r['after']['arm'],token=token);state=arm.state()
if state['gripper_ratio']<.95 or np.max(abs(np.array(state['q_rad'])-r['after']['q_rad']))>.003:
    raise RuntimeError('Empty parked pose changed')
if not leases.check(arm.name,token):raise RuntimeError('Own active lease required')
print(json.dumps({'arm':arm.name,'released':leases.release(arm.name,token=token),'motion_commanded':False}))
