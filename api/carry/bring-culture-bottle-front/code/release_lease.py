"""Release only this session's owned arm lease without exposing its token.

2026-10-19. No motion; caller must first leave the arm empty and withdrawn.
"""
import argparse,json,sys,time
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--arm',required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub import identity,leases
from hub.motion import Arm
token=identity.load_token(a.arm)
if not token or not leases.check(a.arm,token):raise RuntimeError('Own current lease required')
arm=Arm(a.arm,token=token)
if arm.gripper()<.95:raise RuntimeError('Expected empty open hand')
r=dict(arm=a.arm,unix_s=time.time(),state=arm.state(),released=leases.release(a.arm,token),motion_commanded=False)
a.output.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
