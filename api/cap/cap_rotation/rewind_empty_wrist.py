"""Reviewed empty-wrist reset using public angle feedback, created 2026-10-22.

For supported-bottle regrasping after a qualified cap-turn trial. The reset is
excluded from bottle travel. Actual all-camera inspection is supplied by caller;
native rotation sweep and actuator guards stay enabled. Uses existing temporary
operator-authorized commissioning registration and restores it on every outcome.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np


def reviewed_self_labels(labels, review):
    """Require actual per-label robot-part mask review; never infer identity."""
    labels=list(dict.fromkeys(labels))
    for label in labels:
        part=review.get('self_parts',{}).get(label,{})
        if (not isinstance(label,str) or not label.strip()
                or part.get('robot_part') is not True
                or part.get('mask_reviewed') is not True
                or not str(part.get('evidence','')).strip()):
            raise ValueError('Actual robot-part mask review required: '+str(label))
    return labels


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','views','review','release','output'):
        p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    goal=p.add_mutually_exclusive_group(required=True)
    goal.add_argument('--angle-deg',type=float)
    goal.add_argument('--maximum-direction',type=int,choices=(-1,1))
    p.add_argument('--segment-duration-s',type=float,default=3.)
    p.add_argument('--endpoint-tolerance-deg',type=float,default=.5)
    p.add_argument('--endpoint-review',default='')
    p.add_argument('--max-corrections',type=int,default=3)
    p.add_argument('--planning-margin-m',type=float,default=.02)
    p.add_argument('--margin-review',default='')
    p.add_argument('--self-label',action='append',default=[],
                   help='Native robot-part label whose current actual mask was reviewed; never bottle/cap')
    p.add_argument('--execute',action='store_true')
    a=p.parse_args()
    if not a.execute or (a.angle_deg is not None and (not np.isfinite(a.angle_deg) or not 0<abs(a.angle_deg)<=60)):
        raise ValueError('Authorized bounded empty reset required')
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp/roll_api'))
    from commission_once import temporary_profile
    from hub.motion import Arm
    from hub import identity,leases
    from hub.multiview import snapshot_all
    views=json.loads(a.views.read_text()); review=json.loads(a.review.read_text())
    self_labels=reviewed_self_labels(a.self_label,review)
    release=json.loads(a.release.read_text())
    if release.get('error') or not release.get('motion_commanded') or release['after']['gripper_ratio']<.9:
        raise ValueError('Completed supported release required')
    for key in ('bottle_supported','empty_gripper','opening_clear','entire_reset_sweep_clear'):
        if review.get(key) is not True:raise ValueError('Review required: '+key)
    for frame in views['frames']:
        if not review.get('camera_reviews',{}).get(frame['camera']) or not 0<=time.time()-frame['frame_unix_s']<120:
            raise ValueError('Fresh actual review of every camera required')
        review['camera_reviews'][frame['camera']]={'evidence':review['camera_reviews'][frame['camera']],
            'sha256':hashlib.sha256(Path(frame['raw']).read_bytes()).hexdigest()}
    token=identity.load_token(a.arm);leases.renew(a.arm,token)
    arm=Arm(a.arm,token=token)
    if not views['stationary'] or np.max(abs(arm.q()-views['after']['q_rad']))>.0015 or arm.gripper()<.9:
        raise ValueError('Reviewed open pose changed')
    path=a.hub_root/'arms'/f'{a.arm}.json'; original=path.read_bytes(); profile=json.loads(original)
    proposal=json.loads((Path(__file__).parents[2]/'see/molmo_er_grasp/roll_api/limit_profile_proposal.json').read_text())
    profile['limits'].update(proposal['proposed_limits_fields'])
    profile['driven_joints']=sorted(set(profile['driven_joints']+[5]))
    profile['driven_joints_note']='TEMPORARY authorized empty reset for cap regrasp; restored after call.'
    a.output.mkdir(parents=True,exist_ok=False)
    r=dict(started_s=time.time(),before=arm.state(),review=review,release=str(a.release),motion_commanded=False,
           counts_as_bottle_rotation=False,requested_angle_deg=a.angle_deg,
           reviewed_self_labels=self_labels)
    def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
    save()
    try:
        with temporary_profile(path,profile,a.output):
            arm=Arm(a.arm,token=token)
            r['motion_commanded']=True;save()
            options=dict(camera=a.camera,
                ignore=self_labels or None,
                segment_duration_s=a.segment_duration_s,timeout_s=150.,margin_m=a.planning_margin_m,
                tolerance_deg=a.endpoint_tolerance_deg,endpoint_review=a.endpoint_review,
                max_corrections=a.max_corrections,
                margin_review=a.margin_review,
                precision_policy={'held_joint_rad':float(np.radians(1)),
                    'jaw_position_m':.004,'full_orientation_deg':1.,
                    'review':'Empty reset inside visually clear open-jaw envelope; small settling allowed, fresh path checks retained.'})
            if a.maximum_direction is not None:
                r['result']=arm.roll_tool_max(a.maximum_direction,angle_limit_deg=60,**options)
                r['requested_angle_deg']=r['result']['maximum_selection']['angle_deg']
            else:
                r['result']=arm.roll_tool_by(a.angle_deg,**options)
    except Exception as exc:
        r.update(error=str(exc),refusal_report=getattr(exc,'report',{}))
        if r['refusal_report'].get('maximum_selection'):
            r['requested_angle_deg']=r['refusal_report']['maximum_selection']['angle_deg']
    finally:
        r['profile_restored']=path.read_bytes()==original
        arm.hold()
        r['settled_before_snapshot']=arm._wait_still(tolerance_rad=.0008,timeout_s=6.)
        r['after']=arm.state();save()
        r['finished_s']=time.time()
        r['multiview']=snapshot_all(member='labowner',arm=a.arm,
            cameras=[f['camera'] for f in views['frames']],output=a.output/'views')
        save()
    print(json.dumps({'receipt':str(a.output/'report.json'),'error':r.get('error'),
        'result':r.get('result',{}).get('achieved_angle_deg'),'after':r['after'],
        'snapshot':r.get('multiview',{}).get('snapshot')}))


if __name__=='__main__':main()
