"""Bounded closure at a reached cap pose, 2026-10-10; success unproven.

For a light contact-permitted target hidden by the open fingers, a reached,
unchanged measured pose permits one stationary closure attempt. This does not
assert target stability or authorize a lift: displacement remains unknown until
visual verification. Public gripper API retains arm-load monitoring.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image
sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, gripperfb, registry, vision
from hub.motion import Arm


def main():
    p=argparse.ArgumentParser(); p.add_argument('approach',type=Path); p.add_argument('--execute',action='store_true'); args=p.parse_args()
    plan=json.loads(args.approach.read_text()); arm=Arm('arm1')
    if not plan['motion']['within_tolerance'] or plan.get('error'):
        raise RuntimeError('Approach was not reached')
    if np.max(np.abs(arm.q()-plan['after']['q_rad']))>.003:
        raise RuntimeError('Pose changed since approach')
    jaw=np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
    error=float(np.linalg.norm(jaw-np.asarray(plan['jaw_goal_m'])))
    if error>.004: raise RuntimeError(f'Measured jaw misses goal by {error} m')
    prefix=Path(__file__).with_name(f'verified-close-{time.time_ns()}')
    report={'approach':str(args.approach),'actual_jaw_error_m':error,
            'target_displacement_m':None,'target_visibility':'occluded; stationary closure trial only',
            'before':arm.state(),'finger_before':gripperfb.read('arm1'),'images':[]}
    def capture(phase):
        for camera in ('side','overhead'):
            frame=vision.snapshot(camera)
            if frame.age_s>2: raise RuntimeError('Camera stale')
            name=prefix.name+f'-{phase}-{camera}.jpg'
            im=Image.fromarray(frame.rgb); im.save(prefix.parent/name); im.save(registry.ROOT/'state/analysis/labowner'/name)
            report['images'].append({'camera':camera,'phase':phase,'unix_s':frame.unix_s,'url':f'{registry.MONITOR_URL}/analysis/labowner/{name}'})
    guard=None
    try:
        capture('before')
        if args.execute:
            with arm.tabletop_contact('close') as guard: report['grip']=arm.grip(0.)
            report['finger_after']=[gripperfb.read('arm1') for _ in range(5)]
            capture('after')
    finally:
        if guard is not None: report['contact_load']=guard.report()
        report['after']=arm.state(); prefix.with_suffix('.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2))


if __name__=='__main__': main()
