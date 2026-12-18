"""Guarded empty-hand axial roll after fresh measured qualification, 2026-10-17.

Uses the existing operator-authorized temporary commissioning registration and
public roll_tool. Restores the profile on every outcome; does not change native
torque, tracking, workspace, lease, or collision guards. Angle is an explicit
reviewed experiment input, never a claim of independently measured jaw alignment.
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
    p.add_argument('--arm',required=True);p.add_argument('--camera',required=True)
    p.add_argument('--commission',type=Path,required=True)
    p.add_argument('--reviewed-views',type=Path,required=True)
    angles=p.add_mutually_exclusive_group(required=True)
    angles.add_argument('--angle-deg',type=float)
    angles.add_argument('--remaining-from',type=Path,
                        help='Reviewed interrupted roll: compute remaining angle from fresh feedback')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[1]/'molmo_er_grasp/roll_api'))
    from commission_once import temporary_profile
    from hub import identity,leases
    from hub.motion import Arm
    remaining_evidence=None
    if a.remaining_from:
        remaining_evidence=json.loads(a.remaining_from.read_text())
        if not remaining_evidence.get('motion_commanded') or not remaining_evidence['profile_restored']:
            raise RuntimeError('Reviewed interrupted dispatch and restored profile required')
        measured=Arm(a.arm,token='').q()
        prior=remaining_evidence['plan']
        if np.max(abs(measured[:5]-np.array(prior['start_q_rad'])[:5]))>.0015:
            raise RuntimeError('Held pose changed; historical target cannot be resumed')
        a.angle_deg=float(np.degrees((prior['target_q_rad'][5]-measured[5])*prior['joint6_roll_sign']))
    if not 0<abs(a.angle_deg)<=60: raise ValueError('Bounded experiment: <=60 degrees')
    evidence=json.loads(a.commission.read_text())
    delta=np.array(evidence['measured_joint_delta_rad'])
    if (not evidence.get('response_validated') or not evidence['profile_restored']
        or not .02<abs(delta[5])<.06 or max(abs(delta[:5]))>.001
        or np.sign(delta[5])!=np.sign(a.angle_deg)
        or not 0<time.time()-evidence['finished_unix_s']<900):
        raise RuntimeError('Fresh isolated response in requested direction required')
    token=identity.load_token(a.arm)
    if not token: raise RuntimeError('Own lease required')
    leases.renew(a.arm,token)
    path=a.hub_root/'arms'/f'{a.arm}.json'; original=path.read_bytes(); profile=json.loads(original)
    proposal=json.loads((Path(__file__).parents[1]/'molmo_er_grasp/roll_api/limit_profile_proposal.json').read_text())
    profile['limits'].update(proposal['proposed_limits_fields'])
    profile['driven_joints']=sorted(set(profile['driven_joints']+[5]))
    profile['driven_joints_note']='TEMPORARY operator-authorized qualified roll; restore after call. '+str(a.output)
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(started_s=time.time(),angle_hypothesis_deg=a.angle_deg,
                commission=str(a.commission),motion_commanded=False)
    if a.remaining_from: report['reviewed_continuation_from']=str(a.remaining_from)
    arm=None
    try:
        with temporary_profile(path,profile,a.output):
            arm=Arm(a.arm,token=token);report['before']=arm.state()
            view=json.loads(a.reviewed_views.read_text())
            frame=next(f for f in view['frames'] if f['camera']==a.camera)
            if not view['stationary'] or not 0<=time.time()-frame['frame_unix_s']<120:
                raise RuntimeError('Fresh reviewed empty-hand image required')
            if np.max(abs(arm.q()-np.array(view['after']['q_rad'])))>.0015 or arm.gripper()<.9:
                raise RuntimeError('Reviewed empty open pose changed')
            report['plan']=arm.plan_tool_roll(a.angle_deg,a.camera)
            if a.execute:
                report['motion_commanded']=True
                report['result']=arm.roll_tool(a.angle_deg,a.camera,duration_s=3.)
    except Exception as exc:
        report['error']=str(exc);report['error_type']=type(exc).__name__
        report['refusal_report']=getattr(exc,'report',{})
    finally:
        report['profile_restored']=path.read_bytes()==original
        if arm is not None:
            if report['motion_commanded']: arm.hold()
            report['after']=arm.state()
        report['finished_s']=time.time()
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report))
    if 'error' in report or not report['profile_restored']: raise SystemExit(1)


if __name__=='__main__': main()
