"""One operator-authorized bounded table-contact search, 2026-10-17.

Public native descent preserves every actuator guard. A signed load event is
only a contact candidate: image review must distinguish support from obstruction
or stalled kinematics before any close. No autonomous retry or release occurs.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from contextlib import ExitStack
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--reviewed-observation',type=Path,required=True)
    p.add_argument('--max-descent-m',type=float,required=True)
    p.add_argument('--table-point',type=float,nargs=2,required=True)
    p.add_argument('--target-label',required=True)
    p.add_argument('--target-part-label',action='append',default=[],help='Freshly reviewed attached target parts, not fixtures')
    p.add_argument('--self-review',type=Path,help='Fresh pose-bound robot part classification')
    p.add_argument('--payload-review',type=Path,help='Fresh pose-bound opaque carried parts; retain fixture depth behind transparent payload')
    p.add_argument('--reviewed-scene',type=Path,
                   help='Native exact-pixel frozen-scene review; requires fresh views, matching state/hash')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
    from hub.motion import Arm
    from hub import identity,leases
    from settling import wait_capture
    from empirical_motion import save_observation
    token=identity.load_token(a.arm)
    if not token:raise RuntimeError('Own lease required')
    leases.renew(a.arm,token)
    arm=Arm(a.arm,token=token)
    reviewed=json.loads(a.reviewed_observation.read_text())
    if time.time()-reviewed['frame_s']>180:raise RuntimeError('Fresh reviewed observation required')
    if np.max(abs(arm.q()-np.array(reviewed['after']['q_rad'])))>.0015:raise RuntimeError('Pose changed since review')
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(before=arm.state(),reviewed_observation=str(a.reviewed_observation),
                descent_bound_m=a.max_descent_m,table_contact_confirmed=False,
                native_action_requested=a.execute,error=None,
                clock_reference=dict(unix_s=time.time(),monotonic_s=time.monotonic()))
    # Persist pre-action provenance before native planning or any actuator call.
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    try:
        action=arm.descend_until_contact if a.execute else arm.plan_contact_descent
        from reviewed_self import reviewed_self
        from reviewed_payload_parts import reviewed_payload_parts
        with ExitStack() as contexts:
            if a.payload_review:contexts.enter_context(reviewed_payload_parts(arm,a.camera,a.payload_review,a.output/'payload_parts'))
            if a.self_review:contexts.enter_context(reviewed_self(arm,a.camera,a.self_review,a.output/'self_review'))
            report['operation']=action(a.max_descent_m,a.camera,duration_s=5.,
                ignore=[a.target_label]+a.target_part_label,table_point=a.table_point,
                **({'reviewed_scene':str(a.reviewed_scene)} if a.reviewed_scene else {}),
                **({'motion_gain_baseline':True} if a.execute else {}))
    except BaseException as exc:
        report['error']=repr(exc)
        report['error_report']=getattr(exc,'report',{})
    finally:
        if a.execute:arm.hold()
        boundary=time.time()
        before=arm.state()
        frame,gate=wait_capture(arm,a.camera,after_s=boundary)
        report['after']=arm.state()
        report['observation']=save_observation(arm,a.camera,a.output/'observation',a.hub_root,
            frame,gate,before,report['after'])
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        op=report.get('operation',report.get('error_report',{}))
        print(json.dumps(dict(error=report['error'],status=op.get('status'),
            dispatched=op.get('dispatch_attempted'),plan_ok=op.get('ok'),after=report['after']),indent=2))
    if report['error']:raise SystemExit(1)


if __name__=='__main__':main()
