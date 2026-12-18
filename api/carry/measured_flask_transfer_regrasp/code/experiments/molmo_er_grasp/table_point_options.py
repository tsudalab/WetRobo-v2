"""Validate optional measured-support selection without camera or arm access.

Last checked 2026-10-12. Explicit input requires the proposed public Hub API;
missing capability is an error, never a fallback to automatic plane selection.
"""
import inspect
import numpy as np


def table_point_options(clearance, table_point, required=('obstacles', 'check_path')):
    if table_point is None:
        return {}
    point = validate_table_point(table_point)
    missing = [name for name in required if 'table_point' not in inspect.signature(getattr(clearance, name)).parameters]
    if missing:
        raise RuntimeError('Optional public Hub table_point capability is not installed: '+', '.join(missing))
    return {'table_point': point.tolist()}


def validate_table_point(table_point):
    """Return a finite raw normalized support point; no camera reads."""
    point = np.asarray(table_point, dtype=float)
    if point.shape != (2,) or not np.isfinite(point).all() or np.any(point < 0) or np.any(point > 1):
        raise ValueError('table_point must be two finite raw-analysis fractions in [0, 1]')
    return point
