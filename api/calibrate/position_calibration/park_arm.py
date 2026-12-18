"""Finish an empty-gripper calibration with the public park adapter, 2026-10-16.

Uses the current own lease and runtime robot profile. Saves measured states and
fresh images around native zero parking; no direct joint or gain commands.

Reuse audit2026-11-10: find_api searched go_home/capture and park_arm/snapshot;
no existing composition returned home alone with images. Extend this adapter
with --home and --capture-all, calling Arm.go_home and snapshot_all unchanged.
The subsequent reuse hook also named empty-jaw-relief (fixed-jaw boundary
recovery), reviewed_vertical_move (Cartesian motion/capture), calibrate_camera
(calibration movement) and hub.cli (lease acquisition/reset). Those interfaces
were inspected: none returns an already-leased empty arm home alone. This file
does not replace their recovery, Cartesian, calibration or lease operations.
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
    p.add_argument('--home',action='store_true',help='Return to runtime home instead of parking at zero')
    p.add_argument('--capture-all',action='store_true')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    from hub import identity,leases,vision
    token=identity.load_token(a.arm)
    if not token:raise RuntimeError('Own lease required')
    leases.renew(a.arm,token);arm=Arm(a.arm,token=token)
    before=arm.state()
    if before['gripper_ratio']<.9:raise RuntimeError('Review held-object state before parking')
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(before=before,started_s=time.time(),destination='home' if a.home else 'zero')
    frame=vision.snapshot(a.camera);Image.fromarray(frame.rgb).save(a.output/'before.png')
    try:report['result']=arm.go_home() if a.home else arm.park()
    except Exception as exc:report['error']=repr(exc)
    finally:
        arm.hold();report['hold_completed_s']=time.time()
        from settling import wait_capture
        frame,report['capture_gate']=wait_capture(arm,a.camera,after_s=report['hold_completed_s'])
        report['after']=arm.state();report['finished_s']=time.time()
        Image.fromarray(frame.rgb).save(a.output/'after.png')
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        if a.capture_all:
            from hub.multiview import snapshot_all
            report['multiview']=snapshot_all(arm=arm.name,output=a.output/'views')
            (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
