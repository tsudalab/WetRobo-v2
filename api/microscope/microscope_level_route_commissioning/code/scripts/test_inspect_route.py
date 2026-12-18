"""No-arm tests of route evidence, including mid-route orientation excursion."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from inspect_route import inspect_route, tilt_deg


def test_tilt_is_line_direction_and_vertical_scale_invariant():
    rotation = Rotation.from_euler('x', 30, degrees=True).as_matrix()
    assert tilt_deg(rotation, [0, 1, 0], [0, 0, 8]) == pytest.approx(30)
    assert tilt_deg(rotation, [0, -1, 0], [0, 0, 1]) == pytest.approx(30)


def test_midpath_excursion_is_reported_even_with_level_endpoints():
    def pose(q):
        return SimpleNamespace(translation=lambda: [q[0], 0, 0],
            rotation=lambda: Rotation.from_euler('x', 40*np.sin(np.pi*q[0]), degrees=True))
    arm = SimpleNamespace(state=lambda: {'q_rad': [0.]}, _fk_pose=pose,
        plan_path=lambda *a, **k: {'stages': [{'q': [1.]}]}, ik=Mock())
    result = inspect_route(arm, [0, 1, 0], [0, 0, 1], waypoints=[[1, 0, 0]],
        duration_s=1, rate_hz=2, sampler=lambda *a, **k: [[0.], [.5], [1.]])
    assert result['final_model_jaw_tilt_deg'] == pytest.approx(0, abs=1e-9)
    assert result['maximum_model_jaw_tilt_deg'] == pytest.approx(40)
    assert result['motion_commanded'] is False
    np.testing.assert_array_equal(arm.ik.update_configuration.call_args.args[0], [0.])
