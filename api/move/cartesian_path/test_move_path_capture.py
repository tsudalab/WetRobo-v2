"""Robot-free orchestration failure tests; no live arm import, 2026-10-24."""
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'carry/bottle_to_front'))
import move_reviewed as api


@pytest.mark.parametrize('failure', [None, 'motion', 'capture'])
@pytest.mark.parametrize('tool_axis', [None, [0., -.8, -.6]])
def test_relative_current_state_and_failure_receipts(monkeypatch, tmp_path, failure, tool_axis):
    robot = Mock()
    robot.state.return_value = {'ee_xyz_m':[.4,.5,.6], 'gripper_ratio':.52}
    robot.tool_axis.return_value = np.array([0.,0.,-1.])
    robot.plan_path.return_value = {'valid':True}
    robot.attached_payload.side_effect = lambda:nullcontext()
    robot.move_path.return_value = {'status':'needs_image_review'}
    if failure == 'motion': robot.move_path.side_effect = RuntimeError('lease lost')
    capture = Mock(return_value={'snapshot':{'image':'actual.png'}})
    if failure == 'capture': capture.side_effect = RuntimeError('camera unavailable')
    check = Mock(return_value={'ok':True,'skipped':True})
    monkeypatch.setattr(api, '_path_apis', lambda *args:(robot,check,capture))
    output=tmp_path/'run'
    result=api.move_path_and_capture(hub_root=tmp_path,output=output,arm='test_arm',
        camera='test_cam',authorization='reviewed physical route',
        waypoint_deltas=[[0,0,.02],[.04,0,.02]],duration_s=3.,execute=True,tool_axis=tool_axis)
    np.testing.assert_allclose(result['waypoints_m'],[[.4,.5,.62],[.44,.5,.62]])
    assert robot.move_path.call_count == robot.hold.call_count == capture.call_count == 1
    expected_axis = [0.,0.,-1.] if tool_axis is None else tool_axis
    np.testing.assert_allclose(robot.plan_path.call_args.kwargs['tool_axes'], expected_axis)
    np.testing.assert_allclose(robot.move_path.call_args.kwargs['tool_axes'], expected_axis)
    assert result['motion_commanded']
    assert (output/'report.json').is_file()
    if failure == 'motion':
        assert result['status']=='motion_error'
        assert result['stages']['capture']['report']['snapshot']['image']=='actual.png'
    elif failure == 'capture':
        assert 'camera unavailable' in result['stages']['capture']['error']


def test_dry_run_never_dispatches_or_captures(monkeypatch,tmp_path):
    robot=Mock()
    robot.state.return_value={'ee_xyz_m':[0,0,0]}
    robot.tool_axis.return_value=np.array([0.,0.,-1.])
    robot.plan_path.return_value={'valid':True}
    capture=Mock()
    monkeypatch.setattr(api,'_path_apis',lambda *args:(robot,Mock(return_value={'ok':True}),capture))
    report=api.move_path_and_capture(hub_root=tmp_path,output=tmp_path/'dry',arm='test',
        camera='test',authorization='preview',waypoint_deltas=[[.02,0,0]],duration_s=2.)
    assert report['status']=='planned' and not report['motion_commanded']
    robot.move_path.assert_not_called();capture.assert_not_called()


def test_registered_cartesian_route_keeps_absolute_goal_and_rotation(monkeypatch,tmp_path):
    robot=Mock()
    robot.state.return_value={'ee_xyz_m':[99,99,99]}
    robot.tool_axis.return_value=np.array([0.,0.,-1.])
    robot.plan_path.return_value={'valid':True}
    robot.move_path.return_value={'status':'needs_image_review'}
    capture=Mock(return_value={})
    monkeypatch.setattr(api,'_path_apis',lambda *args:(robot,Mock(return_value={'ok':True}),capture))
    rotations=[np.eye(3).tolist(),np.diag([-1,-1,1]).tolist()]
    report=api.move_path_and_capture(hub_root=tmp_path,output=tmp_path/'registered',
        arm='test',camera='local',authorization='current registered-reference comparison',
        waypoint_targets=[[.1,.2,.3],[.3,.2,.1]],tool_rotations=rotations,
        duration_s=2.,execute=True,motion_phase='empty_free')
    assert report['waypoints_m']==[[.1,.2,.3],[.3,.2,.1]]
    assert robot.move_path.call_count==1
    assert robot.move_path.call_args.kwargs['tool_rotations']==rotations
    assert robot.plan_path.call_args.kwargs=={'tool_rotations':rotations}


def test_full_rotation_reuses_public_planner_and_executor(monkeypatch,tmp_path):
    robot=Mock()
    robot.state.return_value={'ee_xyz_m':[.2,.3,.4]}
    robot.tool_axis.return_value=np.array([0.,0.,-1.])
    robot.plan_path.return_value={'valid':True}
    robot.move_path.return_value={'status':'needs_image_review','rotation_error_deg':.8}
    capture=Mock(return_value={'snapshot':{'image':'current.png'}})
    monkeypatch.setattr(api,'_path_apis',lambda *args:(robot,Mock(return_value={'ok':True}),capture))
    report=api.move_path_and_capture(hub_root=tmp_path,output=tmp_path/'full',arm='test',
        camera='test',authorization='current review',waypoint_deltas=[[0,0,.05]],
        duration_s=1.5,motion_phase='empty_free',execute=True,preserve_rotation=True)
    assert robot.plan_path.call_args.kwargs == {'preserve_rotation':True}
    assert robot.move_path.call_args.kwargs == {'duration_s':1.5,'preserve_rotation':True}
    assert report['stages']['motion']['result']['rotation_error_deg']==.8
    assert capture.call_count==1


@pytest.mark.parametrize('failure', [None, 'close', 'path', 'open', 'interrupted'])
def test_grip_path_release_preserves_failures_and_one_capture(monkeypatch, tmp_path, failure):
    import json
    robot = Mock()
    robot.state.return_value = {'ee_xyz_m': [.1, .2, .3], 'gripper_ratio': .99}
    robot.tool_axis.return_value = np.array([0., 0., -1.])
    robot.plan_path.return_value = {'valid': True}
    robot.attached_payload.side_effect = lambda: nullcontext()
    output = tmp_path/'transfer'
    calls = []

    def grip(**options):
        phase = 'close' if options['ratio'] == 0 else 'open'
        calls.append(phase)
        saved = json.loads((output/'report.json').read_text())
        stage = 'grip_before' if phase == 'close' else 'grip_after'
        assert saved['stages'][stage]['status'] == 'inflight'
        if failure == phase:
            raise RuntimeError('unknown gripper outcome')
        return {'measured': .8 if phase == 'close' else .99}

    def move(*args, **kwargs):
        calls.append('path')
        if failure == 'path':
            raise RuntimeError('lease lost')
        return {'status': 'interrupted' if failure == 'interrupted' else 'needs_image_review'}

    robot.grip.side_effect = grip
    robot.move_path.side_effect = move
    capture = Mock(return_value={'snapshot': {'image': 'actual.png'}})
    monkeypatch.setattr(api, '_path_apis', lambda *args:
        (robot, Mock(return_value={'ok': True}), capture))
    report = api.move_path_and_capture(hub_root=tmp_path, output=output,
        arm='test', camera='test', authorization='reviewed current body and support route',
        waypoint_deltas=[[0, 0, .1], [.1, 0, .1], [.1, 0, 0]],
        duration_s=1.5, execute=True, preserve_rotation=True,
        grip_before={'ratio': 0, 'settle_s': .35},
        grip_after={'ratio': .99, 'settle_s': .35})
    expected = ['close'] if failure == 'close' else ['close', 'path']
    if failure in (None, 'open'):
        expected.append('open')
    assert calls == expected
    assert capture.call_count == robot.hold.call_count == 1
    assert not report['placement_confirmed'] and not report['grasp_confirmed']
    assert report['manipulation_through_capture_s'] <= report['elapsed_s'] + .001
    if failure in ('close', 'open'):
        stage = 'grip_before' if failure == 'close' else 'grip_after'
        assert report['stages'][stage]['status'] == 'outcome_unknown'
        assert report['status'] == stage+'_error'


def test_dry_route_with_grip_actions_never_grips(monkeypatch, tmp_path):
    robot = Mock()
    robot.state.return_value = {'ee_xyz_m': [0, 0, 0]}
    robot.tool_axis.return_value = np.array([0., 0., -1.])
    robot.plan_path.return_value = {'valid': True}
    capture = Mock()
    monkeypatch.setattr(api, '_path_apis', lambda *args:
        (robot, Mock(return_value={'ok': True}), capture))
    result = api.move_path_and_capture(hub_root=tmp_path, output=tmp_path/'dry',
        arm='test', camera='test', authorization='preview', duration_s=1,
        waypoint_deltas=[[0, 0, .1]], grip_before={'ratio': 0}, grip_after={'ratio': 1})
    assert result['status'] == 'planned'
    robot.grip.assert_not_called()
    robot.move_path.assert_not_called()
    capture.assert_not_called()


def test_public_empty_grasp_verdict_reopens_and_recaptures_for_relocalization(monkeypatch, tmp_path):
    robot = Mock()
    robot.state.return_value = {'ee_xyz_m': [0, 0, 0], 'gripper_ratio': .92}
    robot.tool_axis.return_value = np.array([0., 0., -1.])
    robot.plan_path.return_value = {'valid': True}
    robot.grip.side_effect = [{'grasp': 'closed on nothing', 'measured': .0057},
                              {'measured': .92}]
    capture = Mock(return_value={'snapshot': {'image': 'new-target.png'}})
    monkeypatch.setattr(api, '_path_apis', lambda *args:
        (robot, Mock(return_value={'ok': True}), capture))
    result = api.move_path_and_capture(hub_root=tmp_path, output=tmp_path/'empty',
        arm='test', camera='test', authorization='reviewed trial', duration_s=1,
        waypoint_deltas=[[0, 0, .1]], execute=True,
        grip_before={'ratio': 0, 'settle_s': .35}, grip_after={'ratio': 1})
    assert result['status'] == 'needs_regrasp'
    assert robot.grip.call_args.kwargs == {'ratio': .92, 'settle_s': .35}
    assert robot.grip.call_count == 2
    robot.move_path.assert_not_called()
    assert capture.call_count == robot.hold.call_count == 1
    assert result['stages']['capture']['report']['snapshot']['image'] == 'new-target.png'


@pytest.mark.parametrize('held_ratio', [.3, .7])
def test_relative_release_uses_post_path_measurement(monkeypatch, tmp_path, held_ratio):
    robot = Mock()
    current = {'ee_xyz_m': [0, 0, 0], 'gripper_ratio': .99}
    robot.state.side_effect = lambda: dict(current)
    robot.tool_axis.return_value = np.array([0., 0., -1.])
    robot.plan_path.return_value = {'valid': True}
    robot.attached_payload.side_effect = lambda: nullcontext()
    def move(*args, **kwargs):
        current['gripper_ratio'] = held_ratio
        return {'status': 'needs_image_review'}
    robot.move_path.side_effect = move
    robot.grip.return_value = {'measured': held_ratio + .25*(1-held_ratio)}
    capture = Mock(return_value={'snapshot': {'image': 'after-release.png'}})
    monkeypatch.setattr(api, '_path_apis', lambda *args:
        (robot, Mock(return_value={'ok': True}), capture))
    options = {'open_remaining_fraction': .25, 'settle_s': .4}
    result = api.move_path_and_capture(hub_root=tmp_path, output=tmp_path/'relative',
        arm='test', camera='test', authorization='reviewed supported release',
        waypoint_deltas=[[0, 0, .1]], duration_s=1, execute=True,
        grip_after=options)
    robot.grip.assert_called_once_with(ratio=pytest.approx(held_ratio+.25*(1-held_ratio)), settle_s=.4)
    record = result['stages']['grip_after']
    assert record['measured_before']['gripper_ratio'] == held_ratio
    assert record['options'] == options
    assert 'ratio' not in options
    assert not result['placement_confirmed']
    assert capture.call_count == 1
