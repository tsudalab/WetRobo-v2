"""Validate independent landmark-height support evidence; exercised 2026-10-22.

This validates explicit image interpretations and geometry, not automatic contact
detection. A load event, stable pose, or height agreement alone is insufficient.
"""
import numpy as np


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
