"""Robot-free endpoint-fit and error-evidence tests, first run 2026-10-24."""
import sys
from types import SimpleNamespace
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from level_destination import plan_level_destination


def setup(monkeypatch, *, valid=True, axis_bias=0., crash=False):
    q = np.zeros(6)
    ik = SimpleNamespace(q=q.copy())
    ik.update_configuration = lambda value: setattr(ik, 'q', np.array(value))
    arm = SimpleNamespace(ik=ik, q=lambda:q.copy(), wmin=np.full(3, -2.), wmax=np.full(3, 2.),
        profile={'frame':{'vertical_m':[0, 0, 1]}, 'tool':{'jaw_point_link6_m':[0, 0, .1]}})
    def plan(arm, goal, axis, **kwargs):
        assert kwargs['solver'] == 'position_axis'
        if crash:
            arm.ik.update_configuration(np.ones(6))
            raise RuntimeError('failed fit')
        az = np.arctan2(axis[1], axis[0]); el = np.arcsin(axis[2])
        return dict(valid=valid, reasons=[] if valid else ['unreachable'],
            nominal_terminal_q=[*goal, az, el, 0.],
            residuals={'nominal_terminal':{'tool_axis_deg':abs(axis_bias)}})
    def pose(arm, q):
        arm.ik.update_configuration(q)
        rot = Rotation.from_euler('z', q[3]).as_matrix() @ Rotation.from_euler(
            'y', np.pi/2-q[4]+np.radians(axis_bias)).as_matrix()
        return np.array(q[:3]), rot
    monkeypatch.setitem(sys.modules, 'validate_pose', SimpleNamespace(plan_pose=plan, _pose=pose))
    monkeypatch.setitem(sys.modules, 'hub.motion', SimpleNamespace(SITE_IN_LINK6=[0, 0, 0]))
    return arm, pose


def test_fit_preserves_normal_and_places_offset_body(monkeypatch):
    arm, pose = setup(monkeypatch)
    goal = np.array([.3, .2, .5]); rel = np.array([.04, 0, 0])
    result = plan_level_destination(arm, source_rotation=np.eye(3), body_goal=goal,
        initial_axis=[.3, .2, .9], jaw_offset_from_body=rel)
    assert result['plan']['valid'] and result['body_error_m'] < 1e-5
    assert result['tilt_deg'] < .1 and not result['motion_commanded']
    assert np.array_equal(arm.ik.q, np.zeros(6))
    origin, rotation = pose(arm, result['plan']['nominal_terminal_q'])
    assert np.linalg.norm(origin+.1*rotation[:, 2]-rotation@rel-goal) < 1e-5


def test_error_uses_actual_axis_and_keeps_invalid_plan(monkeypatch):
    arm, pose = setup(monkeypatch, valid=False, axis_bias=12.)
    goal = np.array([.3, .2, .5])
    result = plan_level_destination(arm, source_rotation=np.eye(3), body_goal=goal,
        initial_axis=[.3, .2, .9], max_nfev=2)
    assert not result['plan']['valid']
    origin, rot = pose(arm, result['plan']['nominal_terminal_q'])
    actual_error = np.linalg.norm(origin+.1*rot[:, 2]-goal)
    requested_error = np.linalg.norm(origin+.1*np.array(result['axis'])-goal)
    assert result['body_error_m'] == pytest.approx(actual_error)
    assert abs(actual_error-requested_error) > .001


def test_fit_error_restores_model(monkeypatch):
    arm, _ = setup(monkeypatch, crash=True)
    with pytest.raises(RuntimeError, match='failed fit'):
        plan_level_destination(arm, source_rotation=np.eye(3), body_goal=[0, 0, 1],
            initial_axis=[0, 0, 1])
    assert np.array_equal(arm.ik.q, np.zeros(6))


@pytest.mark.parametrize('kwargs', [dict(source_normal=[0, 0, 0]), dict(max_nfev=0),
    dict(position_scale_m=0.), dict(source_rotation=np.zeros((3, 3)))])
def test_invalid_fit_inputs(monkeypatch, kwargs):
    arm, _ = setup(monkeypatch)
    args = dict(source_rotation=np.eye(3), body_goal=[0, 0, 1], initial_axis=[0, 0, 1])
    args.update(kwargs)
    with pytest.raises(ValueError):
        plan_level_destination(arm, **args)
