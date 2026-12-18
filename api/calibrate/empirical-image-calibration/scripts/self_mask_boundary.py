"""Bound a reviewed robot-self silhouette edge correction; checked 2026-10-23.

Only use where actual imagery identifies an unobstructed robot-part boundary.
This does not infer identity and never changes physical motion guards.
"""
import cv2
import numpy as np


def reviewed_boundary(mask, inside, pixels=0, review=''):
    if type(pixels) is not int or not 0 <= pixels <= 3:
        raise ValueError('Reviewed silhouette padding must be 0..3 pixels')
    if pixels and not str(review).strip():
        raise ValueError('Actual boundary review required')
    mask = np.asarray(mask, dtype=bool)
    inside = np.asarray(inside, dtype=bool)
    if mask.shape != inside.shape or mask.ndim != 2:
        raise ValueError('Matching 2D mask and reviewed box required')
    clipped = (mask & inside).astype('uint8')
    if pixels:
        clipped = cv2.dilate(clipped, np.ones((2*pixels+1, 2*pixels+1), 'uint8'))
    return clipped.astype(bool) & inside
