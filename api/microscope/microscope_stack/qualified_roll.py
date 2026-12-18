"""Guarded empty-hand axial roll after fresh measured qualification, 2026-10-17.

Uses the existing operator-authorized temporary commissioning registration and
public roll_tool (or roll_tool_by with --goal-api, added 2026-10-21; physical
validation is recorded separately in each run receipt). Restores the profile on every outcome; does not change native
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
    p.add_argument('--goal-api',action='store_true',
                   help='Use the measured angle-goal API for the single execution call')
    p.add_argument('--max-angle-deg',type=float,default=60.,
                   help='Explicit empty-hand task bound, at most120deg; native travel/sweep guards still apply')
    p.add_argument('--goal-timeout-s',type=float,default=120.)
    p.add_argument('--review-partial-qualification',help='Explicit review of a signed response with endpoint deadband only; does not waive native motion guards')
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp/roll_api'))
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
    if not 0<a.max_angle_deg<=120 or not 0<abs(a.angle_deg)<=a.max_angle_deg:
        raise ValueError('Angle exceeds explicit empty-hand task bound')
    if not 0<a.goal_timeout_s<=240:raise ValueError('Finite bounded goal timeout required')
    evidence=json.loads(a.commission.read_text())
    delta=np.array(evidence['measured_joint_delta_rad'])
    endpoint_partial=bool(a.review_partial_qualification and
        evidence.get('error')=='Deadband correction did not improve endpoint by at least .001 rad'
        and abs(abs(delta[5])-.05)<np.radians(1.) and max(abs(delta[:5]))<=.003)
    joint_stability=.003 if endpoint_partial else .001
    if ((not evidence.get('response_validated') and not endpoint_partial) or not evidence['profile_restored']
        or not .02<abs(delta[5])<.06 or max(abs(delta[:5]))>joint_stability
        or np.sign(delta[5])!=np.sign(a.angle_deg)
        or not 0<time.time()-evidence['finished_unix_s']<900):
        raise RuntimeError('Fresh isolated response in requested direction required')
    token=identity.load_token(a.arm)
    if not token: raise RuntimeError('Own lease required')
    leases.renew(a.arm,token)
    path=a.hub_root/'arms'/f'{a.arm}.json'; original=path.read_bytes(); profile=json.loads(original)
    proposal=json.loads((Path(__file__).parents[2]/'see/molmo_er_grasp/roll_api/limit_profile_proposal.json').read_text())
    profile['limits'].update(proposal['proposed_limits_fields'])
    profile['driven_joints']=sorted(set(profile['driven_joints']+[5]))
    profile['driven_joints_note']='TEMPORARY operator-authorized qualified roll; restore after call. '+str(a.output)
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(started_s=time.time(),angle_hypothesis_deg=a.angle_deg,
                api='roll_tool_by' if a.goal_api else 'roll_tool',
                commission=str(a.commission),motion_commanded=False)
    if endpoint_partial:report['partial_qualification_review']={
        'review':a.review_partial_qualification,'measured_delta_rad':delta.tolist(),
        'criterion':'Signed20..60mrad isolated response; <=1deg endpoint residual and <=3mrad other-joint settling; native execution unchanged'}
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
                if a.goal_api:
                    report['result']=arm.roll_tool_by(a.angle_deg,a.camera,
                                                     segment_duration_s=3.,timeout_s=a.goal_timeout_s)
                else:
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
