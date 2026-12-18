"""Validate independent landmark-height support evidence; exercised 2026-10-22.

This validates explicit image interpretations and geometry, not automatic contact
detection. A load event, stable pose, or height agreement alone is insufficient.
"""
import numpy as np


def verify_broad_face_support(contact, observation, review, *, pose_tolerance_rad=.0015,
                              aperture_tolerance=.002):
    """Combine a bounded load event with direct broad-face support interpretation.

    For a large clear tabletop with visible object contact, not a narrow fixture
    or a hidden footprint. No numerical height agreement is inferred from depth
    through transparent plastic. The caller must review the actual current image.
    """
    result = contact.get('result', {})
    if not result.get('dispatch_attempted') or not result.get('detector', {}).get('event'):
        raise ValueError('Measured contact-search event required')
    if contact.get('observation', {}).get('frame_s') != observation['frame_s']:
        old, new = contact.get('after', {}), observation.get('after', {})
        a,b=np.asarray(old.get('q_rad',[])),np.asarray(new.get('q_rad',[]))
        if (a.shape!=(6,) or b.shape!=(6,) or not np.isfinite([a,b]).all()
                or old.get('arm')!=new.get('arm') or np.max(abs(a-b))>pose_tolerance_rad
                or abs(old['gripper_ratio']-new['gripper_ratio'])>aperture_tolerance
                or observation['frame_s'] < contact.get('observation',{}).get('frame_s',float('inf'))):
            raise ValueError('Fresh support view must match settled contact pose and aperture')
    descent = result.get('measured_at_stop', {}).get('descent_m')
    bound = contact.get('max_descent_m')
    if descent is None or bound is None or not np.isfinite([descent, bound]).all() or not 0 <= descent <= bound <= .04:
        raise ValueError('Bounded downward progress required')
    for key in ('resting_face_on_table', 'face_contact_visible', 'support_footprint_clear',
                'no_other_support', 'tool_clear_of_other_objects', 'stable', 'opening_sweep_clear'):
        if review.get(key) is not True:
            raise ValueError('Direct broad-face support review required: '+key)
    for key in ('evidence', 'limitations'):
        if not isinstance(review.get(key), str) or not review[key].strip():
            raise ValueError('Support interpretation and limitations required')
    return dict(measured_descent_m=float(descent), support_basis='direct_visual_broad_face_and_load_event',
        limitation='Manual image interpretation, not automatic contact identity or metric height certification; verify retention after opening.')


def verify_landmark_support(baseline, current, review, vertical, now_s):
    for item in (baseline, current):
        if item.get('kind') != 'reviewed_multiview_point_hypothesis' or item.get('usable_candidate') is not True:
            raise ValueError('Consistent multiview landmark measurement required')
        point = np.asarray(item['point_robot_m'], float)
        errors = np.asarray(item['ray_distance_m'], float)
        if point.shape != (3,) or not np.isfinite(point).all() or len(item['views']) < 2:
            raise ValueError('Finite point and at least two views required')
        if errors.shape != (len(item['views']),) or not np.isfinite(errors).all() or np.any(errors < 0) or np.max(errors) >= .005:
            raise ValueError('Multiview ray residuals must be below5mm')
    if not all(0 <= now_s-v['frame_s'] < 120 for v in current['views']):
        raise ValueError('Current landmark measurement aged out')
    for key in ('same_landmark', 'baseline_visually_supported', 'current_base_contact_visible',
                'no_other_support', 'upright_height_comparable'):
        if review.get(key) is not True:
            raise ValueError('Independent support interpretation required: '+key)
    up = np.asarray(vertical, float)
    if up.shape != (3,) or not np.isfinite(up).all() or np.linalg.norm(up) < 1e-8:
        raise ValueError('Valid runtime vertical required')
    up /= np.linalg.norm(up)
    delta = float((np.asarray(current['point_robot_m'])-baseline['point_robot_m']) @ up)
    if abs(delta) > .005:
        raise ValueError('Landmark differs from supported height by more than5mm')
    return {'height_delta_m': delta,
        'limitation': 'Height agreement alone is not support; current visible base contact and clear footprint are independently required'}
