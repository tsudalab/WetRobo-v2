"""No-arm tests of the existing path solver's full-rotation option, 2026-10-25."""
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, __import__('os').environ.get('WETROBO_HUB_ROOT') or str(next(p for p in Path(__file__).resolve().parents if (p/'hub'/'__init__.py').is_file())))
from hub.motion import Arm, SITE_IN_LINK6
from hub.pointing import solve_position_axis


def fake_pose(q):
    rotation = Rotation.from_rotvec([q[3], q[4], q[5]+q[0]])
    return SimpleNamespace(translation=lambda: q[:3], rotation=lambda: rotation)


@pytest.mark.parametrize('driven', [list(range(5)), list(range(6))])
def test_full_rotation_uses_only_driven_joints_and_restores_model(driven):
    arm = SimpleNamespace(profile={'driven_joints': driven, 'home_q_rad': [0.]*6},
        joint_ranges=lambda: [[-2., 2.]]*6, _fk_pose=fake_pose, ik=Mock())
    axis = Rotation.from_euler('xyz', SITE_IN_LINK6).as_matrix().T[:, 2]
    plan = solve_position_axis(arm, np.zeros(6), [.1, 0., 0.], axis,
                               rotation=np.eye(3))
    np.testing.assert_array_equal(arm.ik.update_configuration.call_args.args[0], np.zeros(6))
    assert plan['axial_wrist_fixed'] == (5 not in driven)
    if 5 in driven:
        assert plan['valid'] and plan['rotation_error_deg'] < .01
        assert plan['q'][5] == pytest.approx(-.1, abs=1e-5)
    else:
        assert plan['q'][5] == 0.
        assert plan['rotation_error_deg'] > 1.


def test_path_retains_initial_full_rotation_at_all_knots():
    arm = object.__new__(Arm)
    arm.profile = {'driven_joints': list(range(6)), 'home_q_rad': [0.]*6}
    arm.joint_ranges = lambda: [[-2., 2.]]*6
    arm._fk_pose = fake_pose
    arm.ik = Mock()
    arm.q = lambda: np.zeros(6)
    arm.tool_axis = lambda: Rotation.from_euler('xyz', SITE_IN_LINK6).as_matrix().T[:, 2]
    result = arm.plan_path([[.1, 0., 0.], [.2, .1, 0.]], preserve_rotation=True)
    assert result['valid'] and not result['motion_commanded']
    assert all(stage['rotation_error_deg'] < .01 for stage in result['stages'])
    np.testing.assert_allclose(result['stages'][-1]['q'][5], -.2, atol=1e-5)


def test_move_reports_measured_rotation_and_uses_one_native_stream():
    arm = object.__new__(Arm)
    arm.plan_path = Mock(return_value={'valid': True, 'target_rotation': np.eye(3).tolist(),
        'stages': [{'q': [.1]*6}, {'q': [.2]*6}]})
    arm._stream = Mock(return_value={})
    arm.state = Mock(return_value={'ee_xyz_m': [.1, 0., 0.], 'q_rad': [0, 0, 0, 0, 0, .1]})
    arm._fk_pose = fake_pose
    result = arm.move_path([[.1, 0., 0.]], duration_s=1., preserve_rotation=True)
    assert arm.plan_path.call_args.kwargs['preserve_rotation']
    assert arm._stream.call_count == 1
    assert result['rotation_error_deg'] == pytest.approx(np.degrees(.1))


def test_small_rotation_residual_does_not_select_distant_wrist_flip(monkeypatch):
    # Regression717: a local position-valid candidate missed pointing by5.49deg;
    # an exact remote branch swung the wrist and stopped at native contact.
    site = Rotation.from_euler('xyz', SITE_IN_LINK6)
    def pose(q):
        residual = .1 if q[3] < 1 else 0.
        return SimpleNamespace(translation=lambda: q[:3],
            rotation=lambda: Rotation.from_rotvec([residual, 0., 0.])*site)
    arm = SimpleNamespace(profile={'driven_joints': list(range(6)), 'home_q_rad': [0.]*6},
        joint_ranges=lambda: [[-4., 4.]]*6, _fk_pose=pose, ik=Mock())
    local = np.array([.1006, 0., 0., .1, 0., 0.])
    far = np.array([.1, 0., 0., 3.1, 0., 0.])
    candidates = iter([local, far, far, far, far, far])
    monkeypatch.setattr('hub.pointing.least_squares',
        lambda *a, **kw: SimpleNamespace(x=next(candidates), nfev=1))
    plan = solve_position_axis(arm, np.zeros(6), [.1, 0., 0.], [0., 0., 1.],
                               rotation=site.as_matrix())
    np.testing.assert_allclose(plan['q'], local)
    assert plan['valid']
    assert plan['position_residual_m'] == pytest.approx(.0006)
    assert plan['rotation_error_deg'] == pytest.approx(np.degrees(.1))
    assert plan['axis_error_deg'] > 2.
