"""Behavioral tests without RPC/Arm construction; first checked 2026-10-17.

Test portable verticals, rejection before hardware access, unchanged native
refusals/results, and discoverability of the installed public API.
"""
import importlib.util
import os
from pathlib import Path
import sys
from unittest.mock import Mock

import numpy as np
import pytest

ROOT = Path(os.environ['WETROBO_HUB_ROOT']) if os.environ.get('WETROBO_HUB_ROOT') else next(p for p in Path(__file__).resolve().parents if (p / 'hub' / 'registry.py').is_file())   # the hub, wherever this file sits in it
sys.path.insert(0, str(ROOT))
SOURCE = Path(os.environ.get('WETROBO_DOWN_MOTION', ROOT / 'hub/motion.py'))
spec = importlib.util.spec_from_file_location('down_test_motion', SOURCE)
motion = importlib.util.module_from_spec(spec)
spec.loader.exec_module(motion)


def arm(profile):
    value = object.__new__(motion.Arm)
    value.profile = profile
    value.ee = Mock(return_value=np.array([0.1, 0.2, 0.3]))
    value.move_to = Mock(return_value={'within_tolerance': False, 'tool_axis_error_deg': 3.1})
    return value


@pytest.mark.parametrize('up', [[0, 0, 1], [0, 2, 2], [3, -4, 0], [1e308, 0, 0], [1e-300, 0, 0]])
def test_direction_is_portable_and_does_not_mutate_profile(up):
    original = np.array(up, dtype=float)
    a = arm({'frame': {'vertical_m': original}})
    result = a.down_axis()
    assert np.linalg.norm(result) == pytest.approx(1)
    scaled = original / np.max(np.abs(original))
    np.testing.assert_allclose(result, -scaled / np.linalg.norm(scaled))
    np.testing.assert_array_equal(original, up)
    a.ee.assert_not_called()
    a.move_to.assert_not_called()


@pytest.mark.parametrize('profile', [{}, {'frame': None}, {'frame': {}}, *[
    {'frame': {'vertical_m': bad}} for bad in
    (None, [0, 0, 0], [1, 2], [[1, 2, 3]], [np.nan, 0, 1], [0, np.inf, 0], ['x', 0, 1])]])
def test_invalid_profile_cannot_read_state_or_dispatch(profile):
    a = arm(profile)
    with pytest.raises(ValueError):
        a.point_down()
    with pytest.raises(ValueError):
        a.move_to_down([0, 0, 0])
    a.ee.assert_not_called()
    a.move_to.assert_not_called()


def test_flange_goal_options_and_failed_result_preserved():
    a = arm({'frame': {'vertical_m': [0, 2, 2]}})
    goal = [0.2, 0.3, 0.4]
    result = a.move_to_down(goal, tolerance_m=0.001, passes=2, duration_s=4)
    assert result is a.move_to.return_value
    assert result['within_tolerance'] is False
    assert a.move_to.call_args.args[0] is goal
    kw = a.move_to.call_args.kwargs
    np.testing.assert_allclose(kw.pop('tool_axis'), [0, -2**-0.5, -2**-0.5])
    assert kw == dict(tolerance_m=0.001, passes=2, duration_s=4)


@pytest.mark.parametrize('tolerance', [None, 0.001])
def test_point_down_uses_measured_flange_and_allows_tolerance(tolerance):
    a = arm({'frame': {'vertical_m': [0, 0, 1]}})
    kwargs = {} if tolerance is None else {'tolerance_m': tolerance}
    a.point_down(**kwargs)
    assert a.move_to.call_args.args[0] is a.ee.return_value
    assert a.move_to.call_args.kwargs['tolerance_m'] == (0.004 if tolerance is None else tolerance)


@pytest.mark.parametrize('method', ['point_down', 'move_to_down'])
def test_axis_override_refused_without_dispatch(method):
    a = arm({'frame': {'vertical_m': [0, 0, 1]}})
    args = () if method == 'point_down' else ([0, 0, 0],)
    with pytest.raises(ValueError):
        getattr(a, method)(*args, tool_axis=[1, 0, 0])
    a.move_to.assert_not_called()
    a.ee.assert_not_called()


@pytest.mark.parametrize('reason', ['torque stop', 'tracking stop', 'workspace refused', 'lease lost'])
def test_native_exception_propagates_without_retry(reason):
    a = arm({'frame': {'vertical_m': [0, 0, 1]}})
    error = RuntimeError(reason)
    a.move_to.side_effect = error
    with pytest.raises(RuntimeError) as caught:
        a.move_to_down([0, 0, 0])
    assert caught.value is error
    assert a.move_to.call_count == 1
