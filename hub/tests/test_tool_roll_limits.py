"""The roll API plans with the best wrist range the arm's profile has, and refuses none for want of one."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import tool_roll  # noqa: E402

MODEL = np.array([[-3.0, 3.0]] * 6)


class _Arm:
    def __init__(self, profile):
        self.profile = profile


def _wrist(profile):
    limits, source = tool_roll._roll_limits(_Arm(profile), MODEL)
    return limits[5].tolist(), source


def test_the_measured_range_is_used_in_this_order():
    assert _wrist({"limits": {"tool_roll_joint_rad": [-2.94, 2.185]}, "reach_rad": {"6": [0.0, 1.0]}}) == (
        [-2.94, 2.185], "limits.tool_roll_joint_rad")                 # no source text is asked for any more
    assert _wrist({"limits": {}, "reach_rad": {"6": [0.4, 2.945]}}) == ([0.4, 2.945], 'reach_rad["6"]')
    assert _wrist({"limits": {"tool_roll_joint_rad": [-5.0, 5.0]}})[0] == [-3.0, 3.0]      # never wider than the model


def test_an_arm_without_a_measured_range_rolls_with_the_models():
    # refused from 2026-10-13: arm2's roll on 2026-12-02, and arm3's cap stroke on 2026-12-07 (cap never turned)
    for profile in ({}, {"limits": {}}, {"limits": {"tool_roll_joint_rad": "not a pair"}},
                    {"limits": {"tool_roll_joint_rad": [1.0, 1.0]}}):
        limits, source = _wrist(profile)
        assert limits == [-3.0, 3.0] and "model" in source and "measure_wrist_reach" in source
