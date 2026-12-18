"""Reopen only after a recorded empty close and measured >=40 mm retreat.

Created 2026-10-12. Uses public Arm.grip, saves fresh images and validates the
current arm still matches the completed retreat. Never opens at the failed grasp.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from finish_grasp import capture


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--close-report',type=Path,required=True)
    p.add_argument('--retreat-report',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    args=p.parse_args()
    sys.path.insert(0,str(args.hub_root))
    from hub.motion import Arm
    obs=json.loads((args.run_dir/'observation.json').read_text())
    close=json.loads(args.close_report.read_text())
    retreat=json.loads(args.retreat_report.read_text())
    arm=Arm(obs['arm'])
    folder=args.run_dir/f'reopen-{time.time_ns()}'
    folder.mkdir()
    report={'action':'reopen_after_verified_empty_retreat','before':arm.state(),
            'dispatch_attempted':False,'close_report':str(args.close_report),
            'retreat_report':str(args.retreat_report)}
    try:
        if close.get('encoder_holding_candidate') is not False or close.get('error'):
            raise RuntimeError('No completed empty closure evidence')
        if retreat.get('error') or not retreat.get('dispatch_attempted') or retreat.get('measured_jaw_retreat',{}).get('vertical_m',0)<.04:
            raise RuntimeError('No completed measured lift of at least 40 mm')
        for state in (close['after'],retreat['before'],retreat['after']):
            if state['arm']!=obs['arm']:
                raise RuntimeError('Evidence belongs to another arm')
        if np.max(abs(np.asarray(close['after']['q_rad'])-retreat['before']['q_rad']))>.0015:
            raise RuntimeError('Retreat does not start at the empty close')
        if np.max(abs(arm.q()-retreat['after']['q_rad']))>.0015:
            raise RuntimeError('Arm moved since the reviewed retreat')
        if arm.gripper()>float(arm.profile['gripper']['empty_closed_ratio'])+.05:
            raise RuntimeError('Gripper no longer matches an empty close')
        report['image_before']=capture(obs['camera'],folder,'reopen-before')
        if report['image_before']['image_quality']['near_black']:
            raise RuntimeError('Current RGB is unusable')
        if args.execute:
            report['dispatch_attempted']=True
            report['gripper_result']=arm.grip(.5)
        report['image_after']=capture(obs['camera'],folder,'reopen-after')
    except Exception as exc:
        report['error']=str(exc)
    finally:
        report['after']=arm.state()
        (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({'report':str(folder/'report.json'),**report},indent=2))
    if report.get('error'):
        raise SystemExit(1)


if __name__=='__main__':
    main()
