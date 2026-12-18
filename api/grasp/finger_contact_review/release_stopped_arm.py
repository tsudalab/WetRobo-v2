"""Release own lease after reviewed empty-arm parking, checked 2026-10-17.

No motion or force-release. Token stays in process memory. Preserve the native
park reached flag rather than equating a stopped folded pose with exact zero.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','park-report','review','output'):p.add_argument('--'+key,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub import identity,leases
from hub.motion import Arm
park=json.loads(a.park_report.read_text());review=json.loads(a.review.read_text())
name=park['after']['arm'];token=identity.load_token(name)
if not token or not leases.check(name,token):raise RuntimeError('Own active lease required')
arm=Arm(name,token=token);before=arm.state()
if park.get('result',{}).get('pose')!='zero':raise RuntimeError('Native parking receipt required')
if before['gripper_ratio']<.9:raise RuntimeError('Review held-object state first')
if not 0<=time.time()-review['frame_s']<120:raise RuntimeError('Fresh stationary review required')
for state in (park['after'],review['after']):
    if state['arm']!=name or np.max(abs(np.array(state['q_rad'])-before['q_rad']))>.0015:
        raise RuntimeError('Pose changed since park or visual review')
report=dict(before=before,park_report=str(a.park_report),review=str(a.review),
            native_zero_reached=park['result'].get('reached'),
            worst_joint_error_rad=park['result'].get('worst_joint_error_rad'),
            hardware_motion=False,released=leases.release(name,token=token))
a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
