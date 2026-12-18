"""Contact-aware approach decisions and public guarded execution, 2026-10-19.

Review inputs describe current evidence; this module does not identify objects,
calibrate cameras, or infer contact from RGB. Importing it never moves hardware.
"""
import math


def decide_contact_motion(review):
    """Classify a current approach as proceed, reobserve, or stop; no hardware.

    Blockers have object_id, kind (large_fixed_fixture or grasp_target), and
    reviewed=True. Reuse standing policy as authorization_source, without asking
    again. Current image, pose, IK/workspace and native guards remain required.
    """
    if review.get('stop_requested') or review.get('load_event') or review.get('guard_fault'):
        return dict(action='stop', reason='stop_or_guard_event')
    if review.get('target_displaced'):
        return dict(action='reobserve', reason='target_changed')
    if not all(review.get(k) is True for k in
               ('fresh_evidence', 'pose_matches', 'valid_pose', 'inside_workspace', 'guards_available')):
        return dict(action='reobserve', reason='missing_current_motion_evidence')
    distance, bound = review.get('distance_m'), review.get('max_distance_m')
    if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in (distance, bound)) or not 0 < distance <= bound:
        return dict(action='stop', reason='unbounded_motion')
    reasons = review.get('geometry_reasons', [])
    if set(reasons) - {'proximity', 'tool_obstacle_clearance'}:
        return dict(action='stop', reason='non_contact_geometry_failure')
    blockers = review.get('blockers', [])
    if reasons and not blockers:
        return dict(action='reobserve', reason='unidentified_blocker')
    if blockers and not review.get('authorization_source'):
        return dict(action='reobserve', reason='contact_scope_missing')
    for blocker in blockers:
        if (not blocker.get('object_id') or blocker.get('reviewed') is not True
                or blocker.get('kind') not in ('large_fixed_fixture', 'grasp_target')):
            return dict(action='reobserve', reason='unreviewed_or_unrelated_obstacle')
    return dict(action='proceed_with_load_monitor', reason='reviewed_contact_scope',
                grasp_confirmed=False, support_confirmed=False)


def move_with_contact_monitor(arm, *, delta_m, tool_axis, review, phase='approach', duration_s=None):
    """Run one reviewed public move, hold even on failure, and never retry.

    Caller owns the lease and saves settled real imagery afterward. No thresholds,
    gains, calibration or guards are changed. Completion is not grasp/support proof.
    """
    if phase not in ('approach', 'align', 'retreat'):
        raise ValueError('Use the separate contact/placement review for other phases')
    if len(delta_m) != 3 or not all(math.isfinite(x) for x in delta_m):
        raise ValueError('Finite Cartesian displacement required')
    if not math.isclose(math.sqrt(sum(x*x for x in delta_m)), review['distance_m'], abs_tol=1e-6):
        raise ValueError('Displacement differs from reviewed plan')
    decision = decide_contact_motion(review)
    if decision['action'] != 'proceed_with_load_monitor':
        raise ValueError('Motion refused: ' + decision['reason'])
    receipt = dict(decision=decision, motion_commanded=False, runtime_guards_unchanged=True)
    try:
        with arm.tabletop_contact(phase) as guard:
            try:
                receipt['motion_commanded'] = True
                timing={} if duration_s is None else {'duration_s':duration_s}
                receipt['result'] = arm.move_by(dx=delta_m[0], dy=delta_m[1], dz=delta_m[2],
                                               passes=1, tool_axis=tool_axis, **timing)
            finally:
                receipt['contact_load'] = guard.report()
    except Exception as exc:
        receipt['error'] = str(exc)
    finally:
        arm.hold()
    receipt['next_action'] = 'inspect_stop' if receipt.get('error') or receipt.get('contact_load', {}).get('fault') else 'capture_and_review'
    return receipt
