"""Hardware-free observed-tool correction refusal and frame contracts, 2026-10-24."""
import copy
import json
from types import SimpleNamespace
import numpy as np
import pytest
from plan_from_landmark import observed_tool_correction


def fixture(tmp_path):
    state = dict(arm='other_arm', q_rad=[0.]*6, ee_xyz_m=[.3, .2, .5], gripper_ratio=.95)
    capture = tmp_path/'capture.json'
    capture.write_text(json.dumps(dict(stationary=True, after=state)))
    robot = SimpleNamespace(state=lambda:state, tool_axis=lambda:[0., 0., -1.],
        profile={'tool':{'jaw_tip_link6_m':[0., 0., .12], 'jaw_point_link6_m':[0., 0., .10]}})
    tool = dict(usable_candidate=True, point_robot_m=[.32, .18, .37],
        views=[dict(camera='a', frame_s=99.), dict(camera='b', frame_s=99.1)], capture_report=str(capture))
    target = copy.deepcopy(tool)
    target['point_robot_m'] = [.4, .3, .2]
    return robot, target, tool, state


def test_measured_tip_offset_and_different_runtime_tool(tmp_path):
    robot, target, tool, state = fixture(tmp_path)
    result = observed_tool_correction(robot, target, tool, now_s=100.)
    np.testing.assert_allclose(result['correction_m'], [-.02, .02, .01])
    # corrected model-jaw goal implies this actual observed-tip goal:
    goal = np.array(target['point_robot_m'])+result['correction_m']-np.array([0, 0, -.10])
    actual_tip = np.array(tool['point_robot_m'])+goal-state['ee_xyz_m']
    np.testing.assert_allclose(actual_tip, np.array(target['point_robot_m'])+[0, 0, -.02])
    assert result['calibration_changed'] is False


@pytest.mark.parametrize('fault', ['stale', 'rejected', 'nan', 'frames', 'pose', 'closed', 'bound', 'transverse', 'arm'])
def test_invalid_evidence_is_refused(tmp_path, fault):
    robot, target, tool, state = fixture(tmp_path)
    kwargs = dict(now_s=100.)
    if fault == 'stale': kwargs['now_s'] = 300.
    if fault == 'rejected': tool['usable_candidate'] = False
    if fault == 'nan': tool['point_robot_m'][0] = float('nan')
    if fault == 'frames': tool['views'][0]['frame_s'] += .01
    if fault == 'pose': state['q_rad'][0] = .002
    if fault == 'closed': state['gripper_ratio'] = .4
    if fault == 'bound': kwargs['max_correction_m'] = .01
    if fault == 'transverse': robot.profile['tool']['jaw_tip_link6_m'][0] = .01
    if fault == 'arm': state['arm'] = 'wrong_arm'
    with pytest.raises(ValueError): observed_tool_correction(robot, target, tool, **kwargs)


def test_pad_midpoint_has_explicit_semantics(tmp_path):
    robot, target, tool, _ = fixture(tmp_path)
    result = observed_tool_correction(robot, target, tool, now_s=100., tool_landmark='jaw_point')
    np.testing.assert_allclose(result['correction_m'], [-.02, .02, .03])
