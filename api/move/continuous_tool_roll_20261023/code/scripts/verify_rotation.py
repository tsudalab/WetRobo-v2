"""Register an authorized wrist and verify public angular motion; 2026-10-23.

Own lease required. Registration preserves native guards, records measured home
wrist position, and retains a backup. Angles and times are experiment inputs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['enable','roll','park'])
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--audit',type=Path)
    p.add_argument('--reviewed-views',type=Path)
    p.add_argument('--camera',default='head')
    p.add_argument('--angle-deg',type=float)
    p.add_argument('--duration-s',type=float,default=5.)
    p.add_argument('--continuous',action='store_true')
    p.add_argument('--tolerance-deg',type=float,default=.5)
    p.add_argument('--endpoint-review',default='')
    a=p.parse_args()
    # Load the version under test explicitly; Arm uses the same native executor.
    workspace=next(p for p in Path(__file__).resolve().parents if (p/'rollout/right_joint_motion.py').is_file())
    sys.path.insert(0,str(workspace))
    sys.path.insert(0,str(a.hub_root))
    import rollout.right_joint_motion
    from hub import identity,leases
    from hub.motion import Arm
    from hub.multiview import snapshot_all
    token=identity.load_token(a.arm)
    if not token or not leases.check(a.arm,token):raise RuntimeError('Own lease required')
    leases.renew(a.arm,token)
    a.output.mkdir(parents=True,exist_ok=False)
    arm=Arm(a.arm,token=token)
    report=dict(started_s=time.time(),action=a.action,before=arm.state(),hardware_motion=False,
                executor_source=rollout.right_joint_motion.__file__)
    try:
        if a.action=='enable':
            if not a.audit:raise ValueError('Audited command bounds required')
            audit=json.loads(a.audit.read_text())
            for key in ('driver_urdf','hub_ik_mjcf'):
                source=audit[key]
                if hashlib.sha256(Path(source['path']).read_bytes()).hexdigest()!=source['sha256']:
                    raise RuntimeError('Limit source changed; re-audit '+key)
            bounds=audit['conservative_joint6_intersection_rad']
            q=arm.q()
            if not bounds[0]<q[5]<bounds[1] or arm.gripper()<.9:
                raise RuntimeError('Expected open gripper and wrist within audited range')
            path=a.hub_root/'arms'/f'{a.arm}.json'
            original=path.read_bytes();profile=json.loads(original)
            (a.output/'original_profile.json').write_bytes(original)
            profile['driven_joints']=sorted(set(profile['driven_joints']+[5]))
            profile['limits']['tool_roll_joint_rad']=bounds
            profile['limits']['tool_roll_limit_source']=str(a.audit.resolve())+'; conservative command intersection, not measured mechanical stops'
            profile['home_q_rad'][5]=float(q[5])
            profile['home_note']+=' Wrist updated from measured empty home pose on 2026-10-23; former wrist target exceeded registered roll command interval. Evidence: '+str(a.output.resolve())
            profile['pose_preserve_joints']=sorted(set(profile.get('pose_preserve_joints',[])+[5]))
            profile['zero_note']='Wrist roll enabled; fixed-pose moves preserve measured wrist until its homing travel is independently qualified. Other joints use recorded zero. Native guards remain active.'
            profile['driven_joints_note']='Joint 6 enabled at explicit operator request on 2026-10-23. Historical isolated and 30-degree response succeeded; current continuous verification evidence: '+str(a.output.resolve().parent)+'. Command limits are not measured physical hard stops.'
            changed=(json.dumps(profile,indent=2)+'\n').encode()
            if path.read_bytes()!=original:raise RuntimeError('Concurrent profile update')
            tmp=path.with_suffix('.authorized.tmp');tmp.write_bytes(changed);tmp.replace(path)
            report.update(enabled=True,command_interval_rad=bounds,home_wrist_rad=float(q[5]),
                          authorization='第6関節の回転有効にして実機の連続回転を検証',
                          profile_sha256=hashlib.sha256(changed).hexdigest())
            arm=Arm(a.arm,token=token)
            report['available_roll']=arm.maximum_tool_roll(1)
        elif a.action=='roll':
            view=json.loads(a.reviewed_views.read_text())
            if not view['stationary'] or not all(0<=time.time()-f['frame_unix_s']<300 for f in view['frames']):
                raise RuntimeError('Fresh reviewed all-view evidence required')
            if len(view['frames'])<3 or np.max(abs(arm.q()-view['after']['q_rad']))>.003 or arm.gripper()<.9:
                raise RuntimeError('Reviewed empty pose changed')
            report['reviewed_views']=str(a.reviewed_views)
            report['angle_deg']=a.angle_deg;report['duration_s']=a.duration_s
            report['hardware_motion']=True
            if a.continuous:
                report['result']=arm.roll_tool_continuous(a.angle_deg,a.camera,duration_s=a.duration_s,
                    tolerance_deg=a.tolerance_deg,endpoint_review=a.endpoint_review)
            else:
                report['result']=arm.roll_tool_by(a.angle_deg,a.camera,segment_duration_s=a.duration_s,timeout_s=180.)
        else:
            report['hardware_motion']=True;report['result']=arm.park()
    except BaseException as exc:
        report.update(error=str(exc),error_type=type(exc).__name__,refusal=getattr(exc,'report',{}))
    finally:
        report['after']=arm.state();report['finished_s']=time.time()
        report['dispatch_attempted']=report['hardware_motion']
        report['hardware_motion']=bool(np.max(abs(np.array(report['after']['q_rad'])-report['before']['q_rad']))>1e-5)
        receipt=report.get('result') or report.get('refusal',{})
        log=receipt.get('stream',{}).get('log')
        if log and Path(log).is_file():
            archived=a.output/'native-motion.jsonl';archived.write_bytes(Path(log).read_bytes())
            report['native_motion_log']=str(archived.resolve())
        save(a.output/'report.json',report)
        try:
            report['views']=snapshot_all(arm=a.arm,output=a.output/'views')
        except Exception as exc:report['capture_error']=str(exc)
        save(a.output/'report.json',report)
        result=report.get('result') or report.get('refusal',{})
        print(json.dumps(dict(report=str(a.output/'report.json'),error=report.get('error'),
                              enabled=report.get('enabled'),reached=result.get('reached'),
                              achieved_angle_deg=result.get('achieved_angle_deg'),
                              timings=result.get('timings_s'),stream=result.get('stream'),
                              after=report['after'],snapshot=report.get('views',{}).get('snapshot',{}))))
    if 'error' in report or (a.action=='roll' and not receipt.get('reached')):raise SystemExit(1)


if __name__=='__main__':main()
