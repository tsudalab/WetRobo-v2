"""Robot-free combined capture/measurement/approach contracts, 2026-10-24."""
import json
from pathlib import Path
from unittest.mock import Mock
import pytest
import move_and_plan_grasp as api


def setup(monkeypatch, tmp_path, *, capture_status='needs_image_review', usable=True,
          move_status='needs_image_review', execute=True):
    capture = Mock(return_value=dict(status=capture_status, stages={
        'capture':{'report':{'snapshot':{'image':'/scene.png', 'url':'http://lab/scene.png'}}},
        'triangulation':{'report':{'usable_candidate':usable, 'ray_distance_m':[.001, .001]}}}))
    lower = Mock(return_value=dict(status=move_status, motion_commanded=execute,
        motion_outcome_unknown=False, stages={'movement':{'report':{'result':{'residual_mm':1.},
        'snapshot':{'image':'/after.png', 'url':'http://lab/after.png'}}}}))
    monkeypatch.setattr(api, '_capture_api', lambda config:capture)
    monkeypatch.setattr(api, 'plan_landmark_and_move', lower)
    kwargs = dict(session={'hub_root':'/hub', 'arm':'different_arm', 'camera':'side'},
        selections='current-points.json', output=tmp_path/'combined', capture_output=tmp_path/'images',
        authorization='Current object reviewed', execute=execute, lifts=[.04, 0], tilts=[45, 60],
        yaws=[90], max_frame_age_s=3., max_measurement_age_s=60.)
    return kwargs, capture, lower


def test_handoff_defaults_and_full_evidence(monkeypatch, tmp_path):
    kw, capture, lower = setup(monkeypatch, tmp_path)
    result = api.capture_plan_and_approach(**kw)
    assert capture.call_count == lower.call_count == 1
    assert capture.call_args.kwargs['arm'] == 'different_arm'
    assert capture.call_args.kwargs['max_frame_age_s'] == 3.
    assert lower.call_args.kwargs['measurement'] == tmp_path/'images/measurement/report.json'
    assert lower.call_args.kwargs['motion_phase'] == 'approach'
    assert lower.call_args.kwargs['tilts'] == [45, 60]
    assert lower.call_args.kwargs['max_measurement_age_s'] == 60.
    assert len(result['images']) == 2
    assert result == json.loads((tmp_path/'combined/result.json').read_text())


@pytest.mark.parametrize('status,usable', [('rejected', False), ('capture_error', False),
    ('triangulation_error', False), ('needs_image_review', False)])
def test_capture_refusal_never_plans(monkeypatch, tmp_path, status, usable):
    kw, _, lower = setup(monkeypatch, tmp_path, capture_status=status, usable=usable)
    result = api.capture_plan_and_approach(**kw)
    lower.assert_not_called()
    assert not result['motion_commanded'] and not result['motion_outcome_unknown']


@pytest.mark.parametrize('status', ['goal_unconfirmed', 'interrupted', 'outcome_unknown'])
def test_native_outcome_never_upgraded(monkeypatch, tmp_path, status):
    kw, _, lower = setup(monkeypatch, tmp_path, move_status=status)
    lower.return_value['motion_outcome_unknown'] = status == 'outcome_unknown'
    result = api.capture_plan_and_approach(**kw)
    assert result['status'] == status
    assert result['motion_outcome_unknown'] == (status == 'outcome_unknown')
    assert lower.call_count == 1


def test_preview_remains_motion_free(monkeypatch, tmp_path):
    kw, _, lower = setup(monkeypatch, tmp_path, execute=False, move_status='preview_only')
    result = api.capture_plan_and_approach(**kw)
    assert not lower.call_args.kwargs['execute'] and not result['motion_commanded']


@pytest.mark.parametrize('receipt', [False, True])
def test_dispatch_exception_keeps_unknown_or_saved_outcome(monkeypatch, tmp_path, receipt):
    kw, capture, lower = setup(monkeypatch, tmp_path)
    def fail(**args):
        if receipt:
            args['output'].mkdir()
            (args['output']/'result.json').write_text(json.dumps(dict(status='interrupted',
                motion_commanded=True, motion_outcome_unknown=False, error='guard stopped')))
        raise RuntimeError('lost caller response')
    lower.side_effect = fail
    result = api.capture_plan_and_approach(**kw)
    assert result['status'] == 'approach_error'
    assert result['motion_outcome_unknown'] is (not receipt)
    assert result['motion_commanded'] is receipt
    assert 'capture_and_triangulate' in result['stages']
    assert lower.call_count == 1
    with pytest.raises(FileExistsError):
        api.capture_plan_and_approach(**kw)
    assert capture.call_count == 1


@pytest.mark.parametrize('location', ['same', 'ancestor', 'approach', 'inside_approach'])
def test_output_overlap_never_captures(monkeypatch, tmp_path, location):
    kw, capture, lower = setup(monkeypatch, tmp_path)
    target = tmp_path/'new/combined'
    kw['output'] = target
    kw['capture_output'] = {'same':target, 'ancestor':target.parent,
        'approach':target/'approach', 'inside_approach':target/'approach/images'}[location]
    with pytest.raises(ValueError):
        api.capture_plan_and_approach(**kw)
    capture.assert_not_called(); lower.assert_not_called()


@pytest.mark.parametrize('usable', [True, False])
def test_tool_reuses_exact_capture_and_rejection_blocks_dispatch(monkeypatch, tmp_path, usable):
    kw, capture, lower = setup(monkeypatch, tmp_path)
    measure = Mock(return_value=dict(usable_candidate=usable, point_robot_m=[.2,.3,.4],
        images=['/tool.png']))
    monkeypatch.setattr(api, '_tool_measurement_api', lambda config:measure)
    kw['tool_selections'] = 'tool-current-points.json'
    result = api.capture_plan_and_approach(**kw)
    assert measure.call_args.kwargs['capture_report'] == tmp_path/'images/report.json'
    assert measure.call_args.kwargs['selections'] == 'tool-current-points.json'
    assert capture.call_count == 1
    if usable:
        assert lower.call_args.kwargs['tool_measurement'] == tmp_path/'images/tool_measurement/report.json'
    else:
        lower.assert_not_called()
        assert result['status'] == 'tool_measurement_rejected'
        assert not result['motion_commanded']


def test_tool_correction_never_rotates_from_observed_pose(monkeypatch, tmp_path):
    kw, capture, lower = setup(monkeypatch, tmp_path)
    kw['session']['keep_axis'] = False
    with pytest.raises(ValueError, match='unchanged pointing'):
        api.capture_plan_and_approach(**kw, tool_selections='tool.json')
    capture.assert_not_called(); lower.assert_not_called()


def test_relative_mode_retains_absolute_disagreement_and_calls_existing_move(monkeypatch, tmp_path):
    kw, capture, lower = setup(monkeypatch, tmp_path, capture_status='rejected', usable=False, execute=False)
    target = capture.return_value['stages']['triangulation']['report']
    target.update(point_robot_m=[.3,.4,.5], ray_distance_m=[.039,.039])
    reference = dict(usable_candidate=False, point_robot_m=[.2,.3,.4], ray_distance_m=[.011,.011])
    measure = Mock(return_value=reference)
    relative = Mock(return_value=dict(target=target, reference=reference,
        relative_translation={'delta_m':[.1,.1,.15]},
        movement={'status':'no_motion','stages':{'move_capture':{'report':{
            'status':'planned','motion_commanded':False}}}}))
    monkeypatch.setattr(api, '_tool_measurement_api', lambda config:measure)
    monkeypatch.setattr(api, 'move_relative_landmarks', relative)
    result = api.capture_plan_and_approach(**kw, tool_selections='tool.json',
        relative_target_offset_m=.05, duration_s=2.)
    lower.assert_not_called()
    assert result['status'] == 'preview_only' and not result['motion_commanded']
    assert relative.call_args.args[1] is target
    assert relative.call_args.args[2] is reference
    assert relative.call_args.kwargs['offset_m'] == .05
    assert relative.call_args.kwargs['duration_s'] == 2.
    assert not relative.call_args.kwargs['execute']
    assert result['stages']['tool_triangulation']['verdict'] == 'rejected'
    assert result['stages']['relative_landmark_movement']['report']['target']['ray_distance_m'] == [.039,.039]


def test_relative_dispatch_failure_never_retries(monkeypatch, tmp_path):
    kw, capture, lower = setup(monkeypatch, tmp_path)
    monkeypatch.setattr(api, '_tool_measurement_api', lambda config:Mock(return_value={'usable_candidate':True}))
    relative = Mock(side_effect=RuntimeError('lost response'))
    monkeypatch.setattr(api, 'move_relative_landmarks', relative)
    result = api.capture_plan_and_approach(**kw, tool_selections='tool.json', relative_target_offset_m=.04)
    assert result['status'] == 'relative_landmark_movement_error'
    assert result['motion_outcome_unknown'] is True
    assert relative.call_count == 1


@pytest.mark.parametrize('execute', [False, True])
@pytest.mark.parametrize('level', [None, {'held_joints':[5], 'target_point':'jaw'}])
def test_relative_helper_uses_runtime_vertical_and_imported_mover(monkeypatch, tmp_path, execute, level):
    import sys
    from types import ModuleType
    import numpy as np
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/'bottle_to_front'))
    # Keep real relative_point_delta arithmetic; replace only hardware boundaries.
    hub = ModuleType('hub')
    motion = ModuleType('hub.motion')
    arm = Mock()
    arm.down_axis.return_value = np.array([-1., 0., 0.])
    motion.Arm = Mock(return_value=arm)
    hub.motion = motion
    mover = ModuleType('move_reviewed')
    mover.move_capture_and_mark_event = Mock(return_value={'status':'observed'})
    monkeypatch.setitem(sys.modules, 'hub', hub)
    monkeypatch.setitem(sys.modules, 'hub.motion', motion)
    monkeypatch.setitem(sys.modules, 'move_reviewed', mover)
    target = dict(point_robot_m=[.4,.2,.7], views=[{'frame_s':8.}, {'frame_s':9.}],
                  usable_candidate=False, ray_distance_m=[.039,.039])
    reference = dict(point_robot_m=[.3,.25,.6], usable_candidate=False)
    result = api.move_relative_landmarks({'hub_root':'/hub', 'arm':'new_arm',
        'camera':'new_camera', 'cameras':['new_camera'], 'level_closing':level}, target, reference,
        output=tmp_path/'move', offset_m=.05, authorization='Current scene',
        duration_s=1.7, execute=execute)
    motion.Arm.assert_called_once_with('new_arm')
    call = mover.move_capture_and_mark_event.call_args.kwargs
    assert call['execute'] is execute and call['preserve_rotation'] is (level is None)
    assert call['level_closing'] == level
    assert call['camera'] == 'new_camera' and call['duration_s'] == 1.7
    assert call['waypoint_deltas'][0] == pytest.approx([.15,-.05,.1])
    assert result['relative_translation']['frame_s'] == 9.
    assert result['target'] is target and result['reference'] is reference
    assert not result['target']['usable_candidate']
