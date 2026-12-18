"""Offline candidate for enforcing IK evidence before dispatch.

Created 2026-10-09; last checked by offline_probe.py. Pure validation only: no
hardware API, no alternative planner, no relaxation of the existing hub guards.
Not installed in hub. Position/orientation residuals, calibration, actual swept
geometry and the freshness of observations still need executor-side validation.
"""
import numpy as np


def validate_ik(measured_q, target_q, solved, driven_joints, frozen_tolerance_rad):
    measured, target = np.asarray(measured_q, float), np.asarray(target_q, float)
    if not bool(solved):
        raise ValueError('IK did not converge')
    if measured.ndim != 1 or target.shape != measured.shape:
        raise ValueError('Joint vector shape mismatch')
    if not np.isfinite(measured).all() or not np.isfinite(target).all():
        raise ValueError('Nonfinite joint state or IK result')
    if not np.isfinite(frozen_tolerance_rad) or frozen_tolerance_rad < 0:
        raise ValueError('Invalid frozen-joint tolerance')
    driven = set(driven_joints)
    if any(not isinstance(i, (int, np.integer)) or i < 0 or i >= len(measured) for i in driven):
        raise ValueError('Invalid driven-joint indices')
    frozen = [i for i in range(len(measured)) if i not in driven]
    if frozen and np.max(np.abs(target[frozen] - measured[frozen])) > frozen_tolerance_rad:
        raise ValueError('IK changes a frozen joint')
    return target


def require_reached(result):
    if result.get('within_tolerance') is not True:
        raise ValueError('Motion returned without reaching its requested tolerance')
