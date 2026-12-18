"""Narrow an observed empty gripper at a reviewed hover, 2026-10-17.

Own lease and matching fresh observation required. This is preparation only,
not a grasp: ratio must remain 0.5--0.9 and must start open above 0.9.
An explicitly reviewed empty close can instead be reopened after a clear lift;
the caller must inspect the current image and confirm the object remains below.
Uses guarded public grip, then saves/publishes settled actual camera evidence.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--review',type=Path,required=True)
    p.add_argument('--ratio',type=float,required=True)
    p.add_argument('--open-reviewed-empty',action='store_true')
    p.add_argument('--empty-adjustment-review',help='Explicit current empty-hover review for aperture diagnostics/reopening; not payload release')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'calibrate/position_calibration'))
    from hub import identity,leases
    from hub.motion import Arm
    from empirical_motion import save_observation
    from settling import wait_capture
    token=identity.load_token(a.arm)
    if not token:raise RuntimeError('Own lease required')
    leases.renew(a.arm,token);arm=Arm(a.arm,token=token)
    review=json.loads(a.review.read_text());before=arm.state()
    if a.empty_adjustment_review:
        if not a.empty_adjustment_review.strip() or not 0<=a.ratio<=1:
            raise ValueError('Empty aperture adjustment requires review and physical ratio')
    elif a.open_reviewed_empty:
        baseline=float(arm.profile['gripper']['empty_closed_ratio'])
        if not .9<=a.ratio<=1 or arm.gripper()>baseline+.01:
            raise RuntimeError('Reviewed empty closure and open target required')
    elif not .5<=a.ratio<=.9 or arm.gripper()<.9:raise RuntimeError('Empty open-hand preparation only')
    if not 0<=time.time()-review['frame_s']<120:raise RuntimeError('Fresh reviewed empty-hover image required')
    if np.max(abs(arm.q()-review['after']['q_rad']))>.0015:raise RuntimeError('Pose changed')
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(before=before,review=str(a.review),ratio=a.ratio,motion_commanded=True)
    report['reviewed_empty_reopening']=a.open_reviewed_empty
    report['empty_adjustment_review']=a.empty_adjustment_review
    path=a.output/'report.json';path.write_text(json.dumps(report,indent=2)+'\n')
    try:
        report['result']=arm.grip(a.ratio,duration_s=1.0)
    except Exception as e:
        report['error']=str(e);raise
    finally:
        arm.hold();f,gate=wait_capture(arm,a.camera,after_s=time.time());report['after']=arm.state()
        save_observation(arm,a.camera,a.output/'observation',a.hub_root,f,gate,before,report['after'])
        path.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':main()
