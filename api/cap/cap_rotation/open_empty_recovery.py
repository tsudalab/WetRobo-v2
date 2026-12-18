"""Open an image-reviewed empty hand after a lost grasp, 2026-10-22.

Requires fresh three-view stationary evidence and measured empty closure.
Uses the public gripper API and an optional reviewed Cartesian retreat.
No raw joint commands; a failed retreat remains visible in its own receipt.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
def recover(*, hub_root, views, output, arm, review, retreat_m=None, camera='head'):
    """Open then optionally call reviewed_vertical_move; find_api checked recovery APIs."""
    sys.path.insert(0,str(hub_root))
    from hub.motion import Arm
    from hub import identity,leases
    from hub.multiview import snapshot_all
    robot=Arm(arm);v=json.loads(Path(views).read_text())
    if not v['stationary'] or time.time()-max(x['frame_unix_s'] for x in v['frames'])>300:
        raise RuntimeError('Fresh stationary empty-hand review required')
    if max(abs(robot.q()-v['after']['q_rad']))>.003 or robot.gripper()>robot.profile['gripper']['empty_closed_ratio']+.02:
        raise RuntimeError('Expected unchanged empty-closed hand')
    leases.renew(arm,identity.load_token(arm));output=Path(output);output.mkdir(parents=True,exist_ok=False)
    r={'before':robot.state(),'review':review,'motion_commanded':True}
    def save():(output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
    save()
    try:
        r['result']=robot.grip(1,duration_s=1.)
        robot.hold();r['after_open']=robot.state();save()
        if retreat_m is not None:
            from reviewed_vertical_move import reviewed_vertical_move
            r['retreat']=reviewed_vertical_move(hub_root=hub_root,arm=arm,camera=camera,
                distance_m=retreat_m,motion_phase='empty_free',scene_review=review,
                output=output/'retreat',execute=True)
        else:r['views']=snapshot_all(arm=arm,output=output/'views')
    finally:
        robot.hold();r['after']=robot.state();save()
    return r


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('hub-root','views','output','arm','review'):p.add_argument('--'+k,required=True)
    p.add_argument('--retreat-m',type=float)
    p.add_argument('--camera',default='head')
    print(json.dumps(recover(**vars(p.parse_args()))))
