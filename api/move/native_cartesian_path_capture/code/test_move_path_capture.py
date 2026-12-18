"""Robot-free orchestration failure tests; no live arm import, 2026-10-24."""
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'bottle_to_front'))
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
