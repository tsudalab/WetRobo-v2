"""Offline tests for over_open_vessel.bring_near (no arm, no hub calls).

Written after the 2026-12-16 comment 「ラックが遠いときはラックごと近くに寄せてからやるといいかも」 (when the rack is far,
slide the whole rack near first): bring_near must say the vessel is far when the carrying wrist (joint 5) is at its
end at the mouth, and name the nearest spot toward the carrier's base where it has room.

    python3 -m pytest test_bring_near.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import over_open_vessel as ov  # noqa: E402

RANGES = [(-2.6, 2.6), (0, 3.1), (-2.9, 0), (-1.7, 1.7), (-1.26, 1.26), (-3.1, 3.1)]


def args(pitch=3.0):
    return argparse.Namespace(end_mm=[-20.0, 0.0, -57.0], tip_length_mm=0.0, carry_az=45.0, pitch=pitch,
                              hover_mm=25.0, insert_mm=10.0)


def fake_plan(reach_end_m=0.50, per_m_rad=4.0, pitch_cost_rad_per_deg=0.01):
    """Joint 5 sits at its low end beyond `reach_end_m` from the base and gains room nearer; pitch costs room."""
    def plan(point, axis, closing):
        reach = float(np.hypot(point[0], point[1]))
        pitch = float(np.degrees(np.arcsin(np.clip(axis[2], -1, 1))))
        q5 = -1.26 + max(0.0, reach_end_m - reach) * per_m_rad - pitch * pitch_cost_rad_per_deg
        return {"valid": True, "q": [0, 1, -1, 0, max(q5, -1.3), 0]}
    return plan


def test_far_rack_gets_a_nearer_spot():
    mouth = np.array([0.407, 0.365, 0.105])          # 12-16's mouth: about 0.55 m from arm1's base
    b = ov.bring_near(fake_plan(), RANGES, mouth, np.array([0, 0, 1.0]), args())
    assert b["far"] and b["room_here_deg"] < ov.WANT_ROOM_DEG
    assert b["reaches_want"] and b["room_deg"] >= ov.WANT_ROOM_DEG
    here, there = np.hypot(*mouth[:2]), np.hypot(*b["move_to"][:2])
    assert there < here                                # moved toward the base
    assert b["move_to"][2] == mouth[2]                 # height kept
    d = np.array(b["move_by_mm"], float)               # along the line to the base
    u, m = d / np.linalg.norm(d), mouth[:2] / here
    assert abs(u[0] * m[1] - u[1] * m[0]) < 1e-2 and d @ mouth[:2] < 0


def test_near_vessel_needs_no_move():
    mouth = np.array([0.20, 0.15, 0.105])
    b = ov.bring_near(fake_plan(), RANGES, mouth, np.array([0, 0, 1.0]), args())
    assert not b["far"] and b["move_by_mm"] == [0, 0]
    assert b["pitch_deg"] == ov.UPRIGHT_PITCH_DEG      # with room, the upright pitch is preferred


def test_never_closer_than_min_reach_and_best_effort_when_no_room():
    mouth = np.array([0.407, 0.365, 0.105])
    b = ov.bring_near(fake_plan(reach_end_m=0.05), RANGES, mouth, np.array([0, 0, 1.0]), args())
    assert b["far"] and not b["reaches_want"] and "move_to" in b
    assert all(np.hypot(*c["mouth"][:2]) >= ov.NEAR_MIN_REACH_M - 1e-6 for c in b["candidates"])


def test_wrist_room():
    assert ov.wrist_room_deg([0, 0, 0, 0, -1.26, 0], RANGES) == 0.0
    assert round(ov.wrist_room_deg([0, 0, 0, 0, 0.0, 0], RANGES), 1) == round(np.degrees(1.26), 1)
