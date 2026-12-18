"""Offline test of grip_landed: the fingertips are landed over the point by move_to, then sent straight down."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import grip_cap  # noqa: E402


class Arm:
    """A stand-in that lands each move_to 2 mm aside the first time and on the goal the second time."""
    name = 'test'
    profile = {'frame': {'vertical_m': [0, 0, 1]}, 'tool': {'jaw_tip_link6_m': [0, 0, .14]},
               'gripper': {'max_opening_m': .07}}

    def __init__(self):
        self.calls, self.flange, self.landings = [], np.array([.3, 0., .5]), 0

    def tool_axis(self):
        return np.array([0, 0, -1.])

    def ee(self):
        return self.flange

    def move_to(self, xyz, **kw):
        self.landings += 1
        self.flange = np.asarray(xyz, float) + (np.array([.002, 0, 0]) if self.landings == 1 else 0)
        self.calls.append(('move_to', np.asarray(xyz, float), kw))
        return {'residual_mm': 0.4}

    def move_path(self, points, **kw):
        self.calls.append(('move_path', np.asarray(points[0], float), kw))
        self.flange = np.asarray(points[0], float)
        return {'status': 'reached', 'residual_mm': 1.0}

    def grip(self, ratio, **kw):
        self.calls.append(('grip', ratio))
        return {'holding_something': ratio == 0, 'jaw_width_mm': 10.3 if ratio == 0 else ratio * 70}


def test_lands_over_the_point_then_goes_straight_down():
    arm = Arm()
    point = np.array([.25, .05, .20])
    got = grip_cap.grip_landed(arm, point, 11, depth_m=.025)
    kinds = [c[0] for c in arm.calls]
    assert kinds == ['move_to', 'move_to', 'grip', 'move_path', 'grip'], kinds
    assert np.allclose(arm.calls[0][1], point + [0, 0, .025 + .14])            # flange over the fingertips' hover
    assert arm.calls[0][2]['tolerance_m'] == .0015 and arm.calls[0][2]['solver'] == 'position_axis'
    assert got['landed'][0]['across_mm'] == 2.0 and got['landed'][1]['miss_mm'] == 0.0
    assert np.isclose(arm.calls[2][1], (11 / 1000 + grip_cap.OPEN_BEYOND_M) / .07)
    down = arm.calls[3]
    assert np.allclose(down[1], point + [0, 0, -.025 + .14]) and down[2]['preserve_rotation'] is True
    assert got['holding_something'] and got['closed_mm'] == 10.3


def test_one_landing_is_enough_when_it_is_on_the_point():
    arm = Arm()
    arm.landings = 1                                    # the next move_to lands on its goal
    got = grip_cap.grip_landed(arm, [.25, .05, .20], 11)
    assert [c[0] for c in arm.calls].count('move_to') == 1 and got['landed'][0]['miss_mm'] == 0.0


def test_land_over_puts_the_fingertips_on_the_point_and_says_the_miss():
    """2026-12-12: a blind move_path carry let a held microtube down past the rack's edge, over the table, and the
    run called it "in the hole's mouth" because nothing stopped the descent."""
    arm = Arm()
    rows = grip_cap.land_over(arm, [.25, .05, .20])
    assert [c[0] for c in arm.calls] == ['move_to', 'move_to']            # first landing 2 mm aside, then on it
    assert rows[0]['across_mm'] == 2.0 and rows[1]['miss_mm'] == 0.0
    assert np.allclose(arm.calls[0][1], [.25, .05, .20 + .14])            # flange above the fingertips' goal
