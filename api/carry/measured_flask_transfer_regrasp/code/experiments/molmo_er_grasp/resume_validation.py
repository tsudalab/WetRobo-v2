"""Pure identity/state checks for a failed same-waypoint public API continuation.

Last checked 2026-10-12. Does not authorize motion: fresh target observation,
pose planning, geometry, and measured state checks remain executor requirements.
Legacy reports can bind observation through their referenced candidate; this
cannot establish that candidate-file metadata stayed unchanged since dispatch.
"""
import numpy as np


def canonical_axis(value):
    if value is None:
        return None
    axis=np.asarray(value,float)
    if axis.shape!=(3,) or not np.isfinite(axis).all() or np.linalg.norm(axis)<1e-12:
        raise ValueError('Tool axis must contain three finite values and have nonzero norm')
    return axis/np.linalg.norm(axis)


def validate_resume(prior, *, step, arm, current_q, waypoint, axis,
                    observation_sha256, legacy_candidate=None):
    if prior.get('dispatch_attempted') is not True or not prior.get('error') or prior.get('step')!=step:
        raise ValueError('Resume requires a failed, dispatched attempt of this same step')
    previous_hash=prior.get('observation_sha256')
    legacy=previous_hash is None
    if legacy:
        previous_hash=(legacy_candidate or {}).get('observation_sha256')
    if previous_hash!=observation_sha256:
        raise ValueError('Resume observation differs from the failed attempt')
    after=prior.get('after',{})
    now=np.asarray(current_q,float)
    previous=np.asarray(after.get('q_rad',[]),float)
    if (after.get('arm')!=arm or now.ndim!=1 or not len(now) or previous.shape!=now.shape
            or not np.isfinite(now).all() or not np.isfinite(previous).all()
            or np.max(abs(now-previous))>.0015):
        raise ValueError('Measured pose changed or is invalid since partial execution')
    prior_waypoint=prior.get('metric_waypoint',{})
    if prior_waypoint.get('model_waypoint')!=waypoint.get('model_waypoint'):
        raise ValueError('Resume waypoint phase/model identity changed')
    old=np.asarray(prior_waypoint.get('robot_jaw_xyz_m',[]),float)
    target=np.asarray(waypoint.get('robot_jaw_xyz_m',[]),float)
    if (old.shape!=(3,) or target.shape!=(3,) or not np.isfinite(old).all()
            or not np.isfinite(target).all() or not np.allclose(old,target,atol=1e-9,rtol=0)):
        raise ValueError('Resume target is different from the partially executed waypoint')
    if 'tool_axis' not in prior:
        raise ValueError('Prior requested tool axis is not recorded')
    old_axis,new_axis=canonical_axis(prior['tool_axis']),canonical_axis(axis)
    if (old_axis is None)!=(new_axis is None) or (old_axis is not None and not np.allclose(old_axis,new_axis,atol=1e-8,rtol=0)):
        raise ValueError('Resume requested tool axis differs from the failed attempt')
    return {'observation_sha256':observation_sha256,'same_observation':True,'same_waypoint':True,
            'same_requested_axis':True,'legacy_candidate_binding':legacy,
            'legacy_limitation':('Observation hash read from referenced candidate now; past candidate-file metadata immutability is unverified.' if legacy else None),
            'new_pose_and_sweep_required':True}
