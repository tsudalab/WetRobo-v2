"""Widen an already open gripper after a measured retreat, 2026-10-12.

Uses public Arm.grip only. Requires matching completed >=40 mm retreat and fresh
images; caller reviews that the flask remains on the table. Never opens from the
low approach pose or from a closed/possibly holding state. No arm translation.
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
    p.add_argument('--retreat-report',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    args=p.parse_args()
    sys.path.insert(0,str(args.hub_root))
    from hub.motion import Arm
    from hub import clearance
    obs=json.loads((args.run_dir/'observation.json').read_text())
    prior=json.loads(args.retreat_report.read_text())
    arm=Arm(obs['arm'])
    folder=args.run_dir/f'widen-{time.time_ns()}'
    folder.mkdir()
    report={'action':'widen_after_retreat','before':arm.state(),'dispatch_attempted':False,
            'retreat_report':str(args.retreat_report),'requested_ratio':1.}
    try:
        if prior.get('error') or not prior.get('dispatch_attempted') or prior.get('measured_jaw_retreat',{}).get('vertical_m',0)<.04:
            raise RuntimeError('Completed >=40 mm retreat required')
        state=prior['after']
        q=np.asarray(state['q_rad'],float)
        report['settled_joint_delta_rad']=float(np.max(abs(arm.q()-q)))
        jaw=np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
        report['settled_jaw_delta_m']=float(np.linalg.norm(jaw-np.asarray(prior['jaw_after']['jaw_point_m'])))
        if state['arm']!=obs['arm'] or q.shape!=(6,) or not np.isfinite(q).all() or report['settled_joint_delta_rad']>.005 or report['settled_jaw_delta_m']>.003:
            raise RuntimeError('Arm differs from reviewed retreat')
        if arm.gripper()<.4:
            raise RuntimeError('Requires already open gripper and visual empty review')
        report['image_before']=capture(obs['camera'],folder,'widen-before')
        if report['image_before']['image_quality']['near_black']:
            raise RuntimeError('Current RGB unusable')
        if args.execute:
            report['dispatch_attempted']=True
            report['gripper_result']=arm.grip(1.)
        report['image_after']=capture(obs['camera'],folder,'widen-after')
    except Exception as exc:
        report['error']=str(exc)
    finally:
        report['after']=arm.state()
        (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({'report':str(folder/'report.json'),**report},indent=2))
    if report.get('error'): raise SystemExit(1)

if __name__=='__main__': main()
