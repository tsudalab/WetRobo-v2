"""Offline tests for holding the pipette higher (no arm, no hub calls).

Written after the 2026-12-16 comment 「ピペットのもうちょっと上の方持っても良いと思う」 (you could hold the pipette a
bit higher): the fingers close --grip-up-mm up the pipette's shaft from the measured lower-barrel point, and the
working end is then that much further from the jaw, so every carry pose rises by the same amount along the shaft.

    python3 -m pytest test_grip_higher.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import over_open_vessel as ov  # noqa: E402

END_MM = [-20.0, 0.0, -57.0]


def args(grip_up_mm=0.0, tip_length_mm=0.0):
    return argparse.Namespace(end_mm=END_MM, tip_length_mm=tip_length_mm, grip_up_mm=grip_up_mm,
                              carry_az=45.0, pitch=3.0)


def test_shaft_up_points_up_and_carries_the_lean():
    u = ov.shaft_up_at_stand(END_MM, 10.0)
    assert abs(np.linalg.norm(u) - 1.0) < 1e-9
    assert u[2] > 0.9                                          # mostly up
    lean = np.degrees(np.arccos(u[2]))
    assert 15.0 < lean < 25.0                                  # the lean read from --end-mm (~19 deg), not vertical


def test_grip_moves_up_the_shaft_by_the_asked_amount():
    p = np.array([0.576, 0.052, 0.14])
    g = ov.grip_on_stand(p, END_MM, 10.0, 15.0)
    assert abs(np.linalg.norm(g - p) * 1000 - 15.0) < 1e-6
    assert g[2] > p[2]
    assert np.allclose(ov.grip_on_stand(p, END_MM, 10.0, 0.0), p)   # 0 = the rehearsal's grip


def test_higher_grip_raises_the_hand_over_the_mouth_by_the_same_amount():
    end_point = np.array([0.4, 0.36, 0.13])
    low = ov.jaw_for(end_point, args(0.0))
    high = ov.jaw_for(end_point, args(15.0))
    assert abs(np.linalg.norm(high - low) * 1000 - 15.0) < 1e-6
    assert high[2] > low[2]


def test_grip_up_adds_to_a_tip_like_length():
    end_point = np.array([0.4, 0.36, 0.13])
    both = ov.jaw_for(end_point, args(15.0, 60.0))
    tip_only = ov.jaw_for(end_point, args(0.0, 75.0))
    assert np.allclose(both, tip_only)


def test_old_namespaces_without_grip_up_still_work():
    a = argparse.Namespace(end_mm=END_MM, tip_length_mm=0.0, carry_az=45.0, pitch=3.0)
    assert ov.reach_beyond_end_mm(a) == 0.0
