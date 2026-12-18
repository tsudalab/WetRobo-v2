"""Small operator-authorized supported-cap turn via public angle API, 2026-10-21.

Requires completed top-grasp checks and fresh post-close visual evidence. This
is a limited physical trial, not qualification of full travel or cap attachment.
The existing temporary q6 commissioning profile is restored on every outcome.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np


def aperture_matches(current, reference):
    """Apply the existing0.01ratio limit without binary-float boundary rejection."""
    return bool(np.isfinite(current) and np.isfinite(reference) and
                abs(current-reference) <= .01 + 1e-12)


def reviewed_closure_matches(current, closed, previous, review):
    """Accept bounded inward settling only after fresh retained-contact review.

    Original closure stays the cumulative reference. This does not change the
    public roll API's aperture freshness check or attached-payload guard.
    """
    if aperture_matches(current, closed):
        return True
    return bool(previous and np.isfinite(current) and np.isfinite(closed)
                and 0 <= current <= closed and closed-current <= .02 + 1e-12
                and aperture_matches(current, previous['after']['gripper_ratio'])
                and review.get('both_pads_on_cap') is True
                and review.get('bottle_supported') is True
                and review.get('aperture_settling_review', '').strip())


def review_interruption(previous, review):
    """Require a diagnosis for task-level stops; native faults remain blocking."""
    if previous.get('result', {}).get('reached'):
        return
    report = previous.get('refusal_report', {})
    failed = set(report.get('failed_criteria', []))
    endpoint = {'correction_no_bounded_progress', 'no_trackable_backoff_in_original_interval'}
    allowed = {'insufficient_joint6_progress', 'held_joint_drift', 'jaw_position_residual',
               'full_orientation_inconsistent_with_measured_q6', 'final_full_orientation_residual',
               'final_jaw_position_residual', 'preflight_or_execution_refused',
               'fresh_rotational_sweep_refused'} | endpoint
    endpoint_resolved = (not failed & endpoint or
                         (report.get('hold_completed') is True and
                          report.get('error_type') == 'ToolRollRefused' and
                          not previous.get('attachment_guard', {}).get('fault')))
    if (not failed or failed - allowed or not endpoint_resolved or
            not review.get('previous_interruption_review', '').strip()):
        raise RuntimeError('Interrupted turn requires explicit diagnosis and fresh review; native guard faults cannot auto-resume')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root', 'grasp', 'views', 'review', 'output'):
        p.add_argument('--'+key, type=Path, required=True)
    goal = p.add_mutually_exclusive_group(required=True)
    goal.add_argument('--angle-deg', type=float)
    goal.add_argument('--maximum-direction', type=int, choices=(-1, 1))
    p.add_argument('--segment-duration-s', type=float, default=3.)
    p.add_argument('--endpoint-tolerance-deg', type=float, default=.5)
    p.add_argument('--endpoint-review', default='')
    p.add_argument('--max-corrections', type=int, default=3)
    p.add_argument('--max-angle-deg',type=float,default=30.,
                   help='Explicit reviewed trial range up to60degrees; actuator travel unchanged')
    p.add_argument('--range-review',default='')
    p.add_argument('--bind-reviewed-interpretation',action='store_true',
                   help='Bind supplied actual per-camera interpretation to the selected snapshot in this call')
    p.add_argument('--precision-policy',type=Path,
                   help='Reviewed small pose tolerances forwarded to public roll API')
    p.add_argument('--attachment-motion',type=Path,
                   help='Completed checked carry receipt, separately verified in current images')
    p.add_argument('--previous-turn',type=Path,
                   help='Previous reached turn of the same grasp, freshly reviewed before continuation')
    p.add_argument('--pointing-tolerance-deg',type=float)
    p.add_argument('--pointing-review',default='')
    p.add_argument('--planning-margin-m',type=float,default=.02)
    p.add_argument('--margin-review',default='')
    p.add_argument('--closure-settle-tolerance-rad',type=float,default=.0015)
    p.add_argument('--closure-settle-review',default='')
    p.add_argument('--contact-label', action='append', default=[],
                   help='Post-close reviewed cap/bottle identities for the supported turn; other obstacles remain')
    p.add_argument('--execute-authorized-trial', action='store_true')
    a = p.parse_args()
    if (not a.execute_authorized_trial
            or not 0<a.max_angle_deg<=60
            or (a.angle_deg is not None and (not np.isfinite(a.angle_deg) or not 0<abs(a.angle_deg)<=a.max_angle_deg))
            or (a.max_angle_deg>30 and not a.range_review.strip())):
        raise ValueError('Explicit reviewed trial range required, at most60degrees')
    sys.path.insert(0, str(a.hub_root))
    work = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(work/'experiments/molmo_er_grasp/roll_api'))
    sys.path.insert(0, str(work/'skills/grasp-from-above/scripts'))
    from grasp_from_above import downward_check
    from commission_once import temporary_profile
    from hub.motion import Arm
    from hub import identity, leases

    grasp = json.loads(a.grasp.read_text())
    views = json.loads(a.views.read_text())
    review = json.loads(a.review.read_text())
    if a.bind_reviewed_interpretation:
        from bind_multiview_review import bind
        review=bind(views,review,key='camera_reviews')
    precision = json.loads(a.precision_policy.read_text()) if a.precision_policy else None
    if (grasp.get('status') != 'closed_unverified' or not grasp['pointing']['passed']
            or not grasp['contact'].get('closure_candidate') or 'error' in grasp['close']):
        raise RuntimeError('Completed checked top closure required')
    for key in ('directly_above_target', 'both_pads_on_cap', 'whole_bottle_rotation_envelope_clear',
                'no_tool_contact_with_table', 'small_in_place_turn_justified'):
        if review.get(key) is not True:
            raise RuntimeError('Missing independent post-close review: '+key)
    if review.get('bottle_supported') is not True and review.get('bottle_lifted') is not True:
        raise RuntimeError('Reviewed supported or visibly lifted bottle required')
    if review.get('bottle_lifted') is True and review.get('bottom_rotation_clear_of_table') is not True:
        raise RuntimeError('Lifted bottle requires bottom clearance throughout the turn')
    if a.attachment_motion and a.previous_turn:
        raise ValueError('One immediate attachment history reference only')
    if review.get('views') != str(a.views) or not review.get('evidence', '').strip():
        raise RuntimeError('Review must identify the current views and actual visible geometry')
    name, camera = grasp['arm'], grasp['camera']
    expected_cameras = set(grasp['review_cameras'])
    if {f['camera'] for f in views['frames']} != expected_cameras:
        raise RuntimeError('Every top-grasp camera must have a current post-close view')
    for item in views['frames']:
        entry = review.get('camera_reviews', {}).get(item['camera'], {})
        if (entry.get('image_sha256') != hashlib.sha256(Path(item['raw']).read_bytes()).hexdigest()
                or not entry.get('evidence', '').strip()
                or entry.get('consistent_with_cap_grasp') is not True
                or not 0 <= time.time()-item['frame_unix_s'] < 120):
            raise RuntimeError('Fresh independently reviewed post-close image required: '+item['camera'])
    frame = next(f for f in views['frames'] if f['camera'] == camera)
    if not views['stationary'] or not 0 <= time.time()-frame['frame_unix_s'] < 120:
        raise RuntimeError('Fresh settled reviewed post-close images required')
    token = identity.load_token(name)
    leases.renew(name, token)
    arm = Arm(name, token=token)
    q = arm.q()
    if np.max(abs(q-np.asarray(views['after']['q_rad']))) > .0015:
        raise RuntimeError('Pose changed from reviewed views')
    closed = grasp['close']['after']['gripper_ratio']
    current_aperture = arm.gripper()
    previous = None
    settle_tolerance=a.closure_settle_tolerance_rad
    if (not 0<settle_tolerance<=.005 or
            (settle_tolerance!=.0015 and not a.closure_settle_review.strip())):
        raise ValueError('Reviewed small closure settling bound required')
    reference=grasp['close']['after']
    if a.attachment_motion:
        carried=json.loads(a.attachment_motion.read_text())
        if not carried.get('motion_commanded') or carried.get('error'):
            raise RuntimeError('Attachment move must have a completed, reviewed receipt')
        if not aperture_matches(carried['before']['gripper_ratio'], closed):
            raise RuntimeError('Attachment move aperture differs from this grasp')
        reference=carried['after']
    if a.previous_turn:
        previous=json.loads(a.previous_turn.read_text())
        if (Path(previous['grasp']).resolve()!=a.grasp.resolve() or not previous.get('profile_restored')):
            raise RuntimeError('Continuation requires restored previous turn of the same grasp')
        review_interruption(previous, review)
        reference=previous['after']
    if (not reviewed_closure_matches(current_aperture, closed, previous, review)
            or current_aperture <= arm.profile['gripper']['empty_closed_ratio']+.02):
        raise RuntimeError('Closure changed or empty; no cap attachment claim')
    close_delta=float(np.max(abs(q-np.asarray(reference['q_rad']))))
    close_position_delta=float(np.linalg.norm(arm.ee()-reference['ee_xyz_m']))
    if close_delta > settle_tolerance or (settle_tolerance>.0015 and close_position_delta>.001):
        raise RuntimeError('Top-grasp pose changed')
    down = arm.down_axis()
    tolerance=grasp.get('pointing_tolerance_deg',2.) if a.pointing_tolerance_deg is None else a.pointing_tolerance_deg
    if a.pointing_tolerance_deg is not None and (not 0<tolerance<=21 or not a.pointing_review.strip()):
        raise ValueError('Explicit supported-body trial tolerance up to21degrees needs a recorded review')
    pointing = downward_check(arm.tool_axis(), down, tolerance)
    if not pointing['passed']:
        raise RuntimeError(f"Measured tool pointing{pointing['error_deg']:.3f}degrees exceeds reviewed{tolerance:.3f}degrees")
    path = a.hub_root/'arms'/f'{name}.json'
    original = path.read_bytes()
    profile = json.loads(original)
    proposal = json.loads((work/'experiments/molmo_er_grasp/roll_api/limit_profile_proposal.json').read_text())
    profile['limits'].update(proposal['proposed_limits_fields'])
    profile['driven_joints'] = sorted(set(profile['driven_joints']+[5]))
    profile['driven_joints_note'] = 'TEMPORARY user-authorized small supported-cap turn; restore after trial.'
    a.output.mkdir(parents=True, exist_ok=False)
    receipt = dict(kind='supported_cap_rotation_trial', requested_angle_deg=a.angle_deg,
                   grasp=str(a.grasp), views=str(a.views), review=review,
                   started_s=time.time(), motion_attempted=False, object_rotation_verified=False,
                   before=arm.state(), native_guards_unchanged=True,
                   pointing=pointing, approach_policy='directly_above_target_only')
    receipt['pointing_review']=a.pointing_review
    receipt['range_review']=a.range_review
    receipt['precision_policy']=precision
    receipt['attachment_motion']=str(a.attachment_motion) if a.attachment_motion else None
    receipt['previous_turn']=str(a.previous_turn) if a.previous_turn else None
    receipt['aperture_settling'] = dict(original_ratio=closed, current_ratio=current_aperture,
        inward_change=closed-current_aperture, review=review.get('aperture_settling_review'))
    receipt['planning_margin_m']=a.planning_margin_m
    receipt['margin_review']=a.margin_review
    receipt['original_grasp_tolerance_deg']=grasp.get('pointing_tolerance_deg',2.)
    receipt['closure_settling_review']=dict(tolerance_rad=settle_tolerance,measured_joint_change_rad=close_delta,
        measured_flange_change_m=close_position_delta,review=a.closure_settle_review)
    receipt['contact_labels']=list(dict.fromkeys(grasp['contact_labels']+a.contact_label))
    def save():
        (a.output/'report.json').write_text(json.dumps(receipt, indent=2)+'\n')
    save()
    try:
        with temporary_profile(path, profile, a.output):
            arm = Arm(name, token=token)
            # Contact labels were visually reviewed for the approach. A supported
            # bottle may turn about its own upright cap axis as explicitly asked;
            # the robot tool itself has no table contact. Other obstacles stay.
            receipt['motion_attempted'] = True
            save()
            with arm.attached_payload(aperture_tolerance=.03) as attachment_guard:
                try:
                    options = dict(camera=camera, ignore=receipt['contact_labels'],
                        segment_duration_s=a.segment_duration_s, timeout_s=120.,
                        tolerance_deg=a.endpoint_tolerance_deg, endpoint_review=a.endpoint_review,
                        max_corrections=a.max_corrections, precision_policy=precision,
                        margin_m=a.planning_margin_m, margin_review=a.margin_review)
                    if a.maximum_direction is not None:
                        selection = arm.maximum_tool_roll(a.maximum_direction, angle_limit_deg=a.max_angle_deg)
                        receipt['maximum_selection'] = selection
                        receipt['requested_angle_deg'] = selection['angle_deg']
                        save()
                        receipt['result'] = arm.roll_tool_max(a.maximum_direction,
                            angle_limit_deg=a.max_angle_deg, **options)
                        receipt['maximum_selection'] = receipt['result']['maximum_selection']
                        receipt['requested_angle_deg'] = receipt['maximum_selection']['angle_deg']
                    else:
                        receipt['result'] = arm.roll_tool_by(a.angle_deg, **options)
                finally:receipt['attachment_guard']=attachment_guard.report()
    except Exception as exc:
        receipt.update(error=str(exc), error_type=type(exc).__name__,
                       refusal_report=getattr(exc, 'report', {}))
        if receipt['refusal_report'].get('maximum_selection'):
            receipt['maximum_selection'] = receipt['refusal_report']['maximum_selection']
            receipt['requested_angle_deg'] = receipt['maximum_selection']['angle_deg']
    finally:
        receipt['profile_restored'] = path.read_bytes() == original
        arm.hold()
        receipt['settled_before_snapshot']=arm._wait_still(tolerance_rad=.0008,timeout_s=6.)
        receipt['after'] = arm.state()
        receipt['finished_s'] = time.time()
        save()
        from hub.multiview import snapshot_all
        try:
            receipt['multiview']=snapshot_all(arm=name,cameras=list(grasp['review_cameras']),output=a.output/'views')
        except Exception as exc:receipt['multiview_error']=str(exc)
        save()
    result=receipt.get('result') or receipt.get('refusal_report') or {}
    print(json.dumps({'receipt':str(a.output/'report.json'),'error':receipt.get('error'),
        'achieved_angle_deg':result.get('achieved_angle_deg'),'reached':result.get('reached'),
        'after':receipt.get('after'),'snapshot':receipt.get('multiview',{}).get('snapshot')}))


if __name__ == '__main__':
    main()
