"""No-arm level-path objective tests on non-Piper and mounted-tool examples."""
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from hub.motion import Arm
from hub.pointing import solve_position_axis


def make_arm(n=6):
    def pose(q):
        return SimpleNamespace(translation=lambda: np.asarray(q[:3]),
            rotation=lambda: Rotation.from_euler('x', q[3]+q[0]))
    arm = object.__new__(Arm)
    arm.profile = {'driven_joints': list(range(n)), 'home_q_rad': [0.]*n}
    arm._fk_pose = pose
    arm.joint_ranges = lambda: [[-2., 2.]]*n
    arm.q = lambda: np.zeros(n)
    arm.tool_axis = lambda: np.array([1., 0., 0.])
    arm.ik = Mock()
    return arm


def config(n):
    return dict(tool_axis_site=[1.,0.,0.], closing_axis_site=[0.,1.,0.],
                normal_robot=[0.,0.,1.], held_joints=[n-1], spacing_m=.02)


@pytest.mark.parametrize('n', [5,6])
def test_level_objective_uses_configured_axes_and_measured_held_joint(n):
    arm = make_arm(n)
    start = np.zeros(n)
    start[-1] = -.8
    plan = solve_position_axis(arm, start, [.1, .2, .3], [1,0,0], level_closing=config(n))
    assert plan['valid']
    assert plan['q'][-1] == start[-1]
    assert plan['closing_tilt_deg'] < 1e-4
    assert plan['q'][3] == pytest.approx(-.1, abs=1e-5)
    np.testing.assert_array_equal(arm.ik.update_configuration.call_args.args[0], start)


def test_path_samples_cartesian_route_and_preserves_requested_endpoint():
    arm = make_arm()
    result = arm.plan_path([[.1, 0, 0]], level_closing=config(6))
    assert len(result['stages']) == 5
    assert result['requested_waypoints_m'] == [[.1,0,0]]
    assert all(s['closing_tilt_deg'] < 1e-4 for s in result['stages'])
    assert all(s['q'][-1] == 0 for s in result['stages'])
    np.testing.assert_allclose(result['waypoints_m'][-1], [.1,0,0])


def test_level_path_forwards_explicit_pointing_objective(monkeypatch):
    import hub.pointing
    original = hub.pointing.solve_position_axis
    received = []
    def solve(arm, start, goal, axis, **kwargs):
        received.append(np.asarray(axis).tolist())
        assert kwargs['level_closing']['normal_robot'] == [0., 0., 1.]
        return original(arm, start, goal, axis, **kwargs)
    monkeypatch.setattr(hub.pointing, 'solve_position_axis', solve)
    arm = make_arm()
    result = arm.plan_path([[.1, 0, 0]], tool_axes=[0., 0., -1.],
                           level_closing=config(6))
    assert len(received) == 18
    np.testing.assert_allclose(received[-1], [0., 0., -1.], atol=1e-12)
    assert received[0][0] > .99
    assert received[0][2] < 0
    np.testing.assert_allclose(np.linalg.norm(received, axis=1), 1.)
    assert all(s['closing_tilt_deg'] < 1e-4 for s in result['stages'])


def test_public_move_uses_existing_stream_once_and_reports_actual_tilt():
    arm = make_arm()
    arm._stream = Mock(return_value={})
    arm.state = lambda: {'q_rad': [.1,0,0,-.08,0,0], 'ee_xyz_m': [.1,0,0]}
    result = arm.move_path([[.1,0,0]], duration_s=2, level_closing=config(6))
    assert arm._stream.call_count == 1
    assert result['closing_tilt_deg'] == pytest.approx(np.degrees(.02))
    assert len(arm._stream.call_args.kwargs['waypoints']) == 4


def test_tool_point_goal_accounts_for_changed_rotation():
    arm = make_arm()
    cfg = dict(config(6), point_offset_site_m=[0., .1, 0.])
    result = arm.plan_path([[.1, .2, .3]], level_closing=cfg)
    last = result['stages'][-1]
    pose = arm._fk_pose(np.asarray(last['q']))
    point = np.asarray(pose.translation())+pose.rotation().as_matrix()@np.array([0., .1, 0.])
    np.testing.assert_allclose(point, [.1,.2,.3], atol=.0015)
    np.testing.assert_allclose(last['flange_m'], [.1,.1,.3], atol=.0015)


def test_trace_uses_measured_joints_instead_of_commands(tmp_path):
    import json
    from hub.pointing import level_trace
    log = tmp_path/'motion.jsonl'
    log.write_text(json.dumps(dict(unix_s=1.,phase='step',q=[0,0,0,.2,0,0],command=[0]*6))+'\n')
    result = level_trace(make_arm(), log, config(6))
    assert result['maximum_closing_tilt_deg'] == pytest.approx(np.degrees(.2))
