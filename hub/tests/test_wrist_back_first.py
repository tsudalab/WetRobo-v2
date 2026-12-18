"""Going to a recorded pose, a wrist that is turned away goes back first, alone (hub/motion.Arm._drive_to)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import motion  # noqa: E402


class _Arm:
    _pose_driven_joints = motion.Arm._pose_driven_joints
    _drive_to = motion.Arm._drive_to

    def __init__(self, q, profile):
        self._q, self.profile, self.sent = np.asarray(q, float), profile, []

    def q(self):
        return self._q.copy()

    def move_joints_to(self, target, duration_s=4.0):
        self.sent.append([round(float(v), 3) for v in target])
        self._q = np.asarray(target, float)
        return {"moved": True}


def test_a_turned_wrist_goes_back_before_the_arm_folds():
    # arm3, 2026-12-07: wrist 61 degrees from its zero roll, cable wound; the fold stalled on joint 5
    arm = _Arm([0.0, 1.5, -0.6, 0.27, 0.25, 0.124], {"driven_joints": [0, 1, 2, 3, 4, 5]})
    out = arm._drive_to([0, 0, 0, 0, 0, -0.96], 4.0, "zero")
    assert arm.sent == [[0.0, 1.5, -0.6, 0.27, 0.25, -0.96], [0.0, 0.0, 0.0, 0.0, 0.0, -0.96]]
    assert out["wrist_turned_back_first_rad"] == -1.084 and out["reached"]


def test_a_wrist_near_its_roll_or_kept_as_it_is_adds_no_move():
    near = _Arm([0.0, 1.5, -0.6, 0.0, 0.0, -0.9], {"driven_joints": [0, 1, 2, 3, 4, 5]})
    near._drive_to([0, 0, 0, 0, 0, -0.96], 4.0, "zero")
    assert len(near.sent) == 1
    up = _Arm([0.0, 0.0, 0.0, 0.0, 0.0, 0.0], {"driven_joints": [0, 1, 2, 3, 4, 5]})
    up._drive_to([0, 1.58, -0.58, 0, -0.9, 2.4], 6.0, "home")              # on the way up the wrist turns with the rest
    assert len(up.sent) == 1
    kept = _Arm([0.0, 1.5, -0.6, 0.0, 0.0, 1.2], {"driven_joints": [0, 1, 2, 3, 4, 5], "pose_preserve_joints": [5]})
    out = kept._drive_to([0, 0, 0, 0, 0, 0], 4.0, "zero")
    assert kept.sent == [[0.0, 0.0, 0.0, 0.0, 0.0, 1.2]] and "wrist_turned_back_first_rad" not in out
