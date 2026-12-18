"""The zero is the arm lying on its stops, and it stops a little short of the recorded pose.

arm3 parks within 0.049 rad of its zero_q_rad every time - the same reading to a few thousandths at
each park (2026-12-13) - because the shoulder and elbow come to rest on the mechanical stops. The
hub reads an arm as parked at 0.08 rad elsewhere and _to_zero already calls a stall within STOPS_RAD
arriving, but a drive that ended there quietly still answered `reached: False`, so every park of
arm3 looked like a failure to whoever asked. Home is in the air: nothing to rest on there.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import motion  # noqa: E402

PROFILE = {"driven_joints": [0, 1, 2, 3, 4]}
ZERO = [0.0, 0.0, 0.0, 0.0, 0.0, -0.9599]                 # arm3's: joint 6 is not driven to zero
PARKED = [0.00654, 0.04901, -0.04716, 0.0, 0.02447, -0.95206]       # what arm3 reads after a park


class _Arm:
    _pose_driven_joints = motion.Arm._pose_driven_joints
    _drive_to = motion.Arm._drive_to

    def __init__(self, rests_at, profile=None):
        self._q = np.asarray([0.0, 1.5, -0.6, 0.0, 0.0, 0.2], float)
        self.rests_at, self.profile, self.sent = np.asarray(rests_at, float), profile or PROFILE, []

    def q(self):
        return self._q.copy()

    def move_joints_to(self, target, duration_s=4.0):
        self.sent.append([round(float(v), 3) for v in target])
        self._q = self.rests_at.copy()                     # the joints stop where the stops are, not on the number
        return {"moved": True}


def test_a_park_that_ends_on_the_stops_is_the_arm_arriving():
    out = _Arm(PARKED)._drive_to(ZERO, 4.0, "zero")
    assert out["reached"] is True
    assert out["resting_on_stops"] is True
    assert out["worst_joint_error_rad"] == 0.049


def test_a_park_that_ends_on_the_number_says_nothing_about_stops():
    out = _Arm(ZERO)._drive_to(ZERO, 4.0, "zero")
    assert out["reached"] is True and "resting_on_stops" not in out


def test_a_fold_that_ends_far_short_is_still_a_failure():
    short = list(PARKED)
    short[1] = 0.15                                        # past STOPS_RAD: the arm did not get there
    out = _Arm(short)._drive_to(ZERO, 4.0, "zero")
    assert out["reached"] is False and "resting_on_stops" not in out


def test_home_is_in_the_air_and_forgives_nothing():
    home = [0.0, 1.58, -0.58, 0.0, -0.9, 2.4]
    short = list(home)
    short[1] = 1.53                                        # 0.05 rad short, the same as a park
    out = _Arm(short)._drive_to(home, 6.0, "home")
    assert out["reached"] is False and "resting_on_stops" not in out


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
