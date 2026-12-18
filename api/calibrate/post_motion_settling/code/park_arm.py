"""Finish an empty-gripper calibration with the public park adapter, 2026-10-16.

Uses the current own lease and runtime robot profile. Saves measured states and
fresh images around native zero parking; no direct joint or gain commands.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from PIL import Image

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    from hub import identity,leases,vision
    token=identity.load_token(a.arm)
    if not token:raise RuntimeError('Own lease required')
    leases.renew(a.arm,token);arm=Arm(a.arm,token=token)
    before=arm.state()
    if before['gripper_ratio']<.9:raise RuntimeError('Review held-object state before parking')
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(before=before,started_s=time.time())
    frame=vision.snapshot(a.camera);Image.fromarray(frame.rgb).save(a.output/'before.png')
    try:report['result']=arm.park()
    finally:
        arm.hold();report['hold_completed_s']=time.time()
        from settling import wait_capture
        frame,report['capture_gate']=wait_capture(arm,a.camera,after_s=report['hold_completed_s'])
        report['after']=arm.state();report['finished_s']=time.time()
        Image.fromarray(frame.rgb).save(a.output/'after.png')
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
