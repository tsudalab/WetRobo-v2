"""One own-lease guarded calibration translation with native path preflight.

First checked 2026-10-16. Displacements are run inputs from inspected free space.
Uses public Arm.move_by only, one predicted pass, unchanged native guards, and
saves measured states and fresh images before/after final hold cleanup.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--delta',type=float,nargs=3,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'molmo_er_grasp'))
    from hub.motion import Arm
    from hub import identity,leases,vision,clearance
    from validate_pose import plan_pose,audit_sweep
    token=identity.load_token(a.arm)
    if not token:
        raise RuntimeError('Own lease required')
    leases.renew(a.arm,token)
    arm=Arm(a.arm,token=token)
    a.output.mkdir(parents=True,exist_ok=False)
    before=arm.state();goal=arm.ee()+np.array(a.delta)
    plan=plan_pose(arm,goal)
    check=clearance.check_path(arm,[goal],camera=a.camera)
    audit=audit_sweep(arm,plan,a.camera,False,[],a.output/'sweep')
    report=dict(before=before,delta_m=a.delta,plan=plan,path=check,audit=audit,
        started_s=time.time(),motion_commanded=False)
    def save():
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    save()
    f=vision.snapshot(a.camera)
    if f.age_s>1:
        raise RuntimeError('Stale camera')
    Image.fromarray(f.rgb).save(a.output/'before.png')
    if not(plan['valid'] and check['ok'] and audit['ok']):
        print(json.dumps(report,indent=2));return
    if a.execute:
        try:
            report['motion_commanded']=True;save()
            report['result']=arm.move_by(dx=a.delta[0],dy=a.delta[1],dz=a.delta[2],passes=1)
        finally:
            arm.hold()
            report['after']=arm.state()
            f=vision.snapshot(a.camera)
            Image.fromarray(f.rgb).save(a.output/'after.png')
            report['after_frame_s']=f.unix_s;report['completed_s']=time.time();save()
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
