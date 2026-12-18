"""Robot-free fit composition gates and pointing conversion tests."""
import time
from types import SimpleNamespace
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
import fit_move_capture as api


@pytest.mark.parametrize('up', [[0, 0, 1], [0, 1, 1], [1, 2, 3]])
def test_angles_reconstruct_target_in_runtime_frame(up):
    up = api.unit(up)
    a, b = api.unit([.6, .1, -.8]), api.unit([.8, -.05, -.6])
    angles = api.pointing_arguments(a, b, up)
    yawed = Rotation.from_rotvec(up*np.radians(angles['yaw_deg'])).apply(a)
    turn = api.unit(np.cross(yawed, -up))
    actual = Rotation.from_rotvec(turn*np.radians(angles['toward_down_deg'])).apply(yawed)
    np.testing.assert_allclose(actual, b, atol=1e-10)


def setup(tmp_path, monkeypatch, valid=True):
    state = dict(arm='test', q_rad=[0.]*6, gripper_ratio=.5)
    views = tmp_path/'views.json'
    api.save(views, dict(stationary=True, after=state,
                        frames=[dict(frame_unix_s=time.time())]))
    robot = SimpleNamespace(state=lambda: state, tool_axis=lambda: [.6, 0, -.8], ee=lambda: np.zeros(3),
                            profile={'frame': {'vertical_m': [0, 0, 1]}, 'tool': {'jaw_point_link6_m': [0, 0, .1]}})
    def preview(*a, **kw):
        return dict(reachable=valid, plane_tilt_candidate=valid, pose_unchanged=True,
                    current_jaw_model_m=[.06, 0, -.08],
                    stages=[dict(tool_axis=[.6, 0, -.8], plan={'goal': [.04, 0, .03]})])
    monkeypatch.setattr(api, '_dependencies', lambda _: (lambda _: robot, preview))
    return dict(hub_root='/hub', arm='test', camera='testcam', delta_m=[.04, 0, .03],
                reviewed_views=views, scene_review='actual image', output=tmp_path/'run', execute=True)


def test_invalid_fit_never_dispatches(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch, valid=False)
    monkeypatch.setattr(api, 'reviewed_move_and_capture', lambda **kw: pytest.fail('moved'))
    result = api.fit_move_capture(**options)
    assert result['status'] == 'fit_rejected' and result['motion_commanded'] is False


@pytest.mark.parametrize('execute', [False, True])
def test_native_path_preserves_fitted_flange_axis_and_verdict(tmp_path, monkeypatch, execute):
    options = setup(tmp_path, monkeypatch)
    options['execute'] = execute
    robot_factory, original = api._dependencies('/hub')
    robot = robot_factory('test')
    robot.tool_axis = lambda: [0, 0, -1]
    robot.ee = lambda: np.array([.3, .2, .5])
    def preview(*a, **kw):
        return dict(reachable=True, plane_tilt_candidate=True, pose_unchanged=True,
            stages=[dict(tool_axis=[.6, 0, -.8], plan={'goal': [.28, .2, .51]})])
    monkeypatch.setattr(api, '_dependencies', lambda _: (lambda _: robot, preview))
    monkeypatch.setattr(api, 'reviewed_move_and_capture', lambda **kw: pytest.fail('segmented'))
    monkeypatch.setattr(api, 'pointing_arguments', lambda *a: pytest.fail('vertical yaw conversion'))
    calls = []
    def move(**kw):
        calls.append(kw)
        return dict(status='goal_unconfirmed', motion_commanded=kw['execute'],
            snapshot={'url':'actual-current-image'}, motion_outcome_unknown=False)
    monkeypatch.setattr(api, 'reviewed_vertical_move', move)
    result = api.fit_move_capture(**options, native_path=True, duration_s=2.)
    assert len(calls) == 1
    np.testing.assert_allclose(calls[0]['waypoint_deltas'], [[-.02, 0, .01]], atol=1e-12)
    assert calls[0]['tool_axis'] == [.6, 0, -.8]
    assert calls[0]['duration_s'] == 2. and calls[0]['execute'] is execute
    assert result['status'] == 'goal_unconfirmed'
    assert result['stages']['move_capture']['snapshot']['url'] == 'actual-current-image'


def test_native_path_can_refresh_without_replaying_motion(tmp_path, monkeypatch):
    path = tmp_path/'move/report.json'
    path.parent.mkdir()
    lower = dict(mode='waypoint_path', receipt=str(path), status='needs_image_review',
        motion_commanded=True, hub_root='/hub', arm='current-arm')
    api.save(path, lower)
    assert api._fitted_move_receipt({'stages': {'move_capture': lower}}) == path
    api.save(path, {**lower, 'status': 'different'})
    with pytest.raises(ValueError, match='differs'):
        api._fitted_move_receipt({'stages': {'move_capture': lower}})


def test_measured_object_direction_reaches_existing_fitter(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch, valid=False)
    robot_factory, preview = api._dependencies('/hub')
    calls = []
    def capture(*args, **kwargs):
        calls.append(kwargs)
        return preview(*args, **kwargs)
    monkeypatch.setattr(api, '_dependencies', lambda _: (robot_factory, capture))
    result = api.fit_move_capture(**options, source_normal=[2., 3., 4.], target_normal=[0.,1.,1.])
    np.testing.assert_allclose(calls[0]['source_normal'], api.unit([2, 3, 4]))
    assert result['source_normal'] == calls[0]['source_normal']
    np.testing.assert_allclose(calls[0]['target_normal'], api.unit([0,1,1]))
    assert result['target_normal'] == calls[0]['target_normal']
    with pytest.raises(ValueError):
        api.fit_move_capture(**options, source_normal=[0, 0, 0])


def test_actual_composition_preserves_lower_receipt_and_parameters(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch)
    calls = []
    def move(**kw):
        calls.append(kw)
        return dict(status='goal_unconfirmed', motion_commanded=True, stages={'capture_refresh': {'status': 'error'}})
    monkeypatch.setattr(api, 'reviewed_move_and_capture', move)
    measurement = dict(measurement_camera='depthcam', measurement_points='current.json',
                       measurement_target_frame='camera', measurement_window_px=0)
    result = api.fit_move_capture(**options, measurement_options=measurement, duration_s=1.2)
    assert len(calls) == 1 and calls[0]['distance_m'] == pytest.approx(.03)
    np.testing.assert_allclose(calls[0]['lateral_delta'], [.04, 0, 0])
    assert result['status'] == 'goal_unconfirmed'
    assert all(calls[0][key] == value for key, value in measurement.items())
    assert calls[0]['duration_s'] == result['requested_duration_s'] == 1.2
    assert api.read(result['receipt']) == result


def test_stale_review_refuses_before_fit(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch)
    views = api.read(options['reviewed_views'])
    views['frames'][0]['frame_unix_s'] -= 130
    api.save(options['reviewed_views'], views)
    monkeypatch.setattr(api, 'reviewed_move_and_capture', lambda **kw: pytest.fail('moved'))
    result = api.fit_move_capture(**options)
    assert result['status'] == 'error' and 'Fresh' in result['error']
    assert result['motion_outcome_unknown'] is False


def test_dispatch_exception_is_not_retry_authority(tmp_path, monkeypatch):
    options = setup(tmp_path, monkeypatch)
    def fail(**kw):
        raise RuntimeError('receipt unavailable')
    monkeypatch.setattr(api, 'reviewed_move_and_capture', fail)
    result = api.fit_move_capture(**options)
    assert result['motion_outcome_unknown'] is True
    with pytest.raises(FileExistsError):
        api.fit_move_capture(**options)


def test_fitted_position_is_preserved_and_large_adjustments_refused():
    fit = dict(current_jaw_model_m=[.4, .1, 1.], stages=[dict(
        tool_axis=[0, 0, -1], plan={'goal': [.4, .15, 1.098]})])
    delta, error = api.fitted_displacement(fit, [0, .05, 0], .1, max_adjustment_m=.005)
    np.testing.assert_allclose(np.array([.4, .1, 1.])+delta-[0, 0, -.1], [.4, .15, 1.098])
    assert error == pytest.approx(.002)
    with pytest.raises(ValueError, match='adjustment'):
        api.fitted_displacement(fit, [0, .05, 0], .1, max_adjustment_m=.001)
    exact_start = np.array([.40003, .09998, 1.00003])
    delta, _ = api.fitted_displacement(fit, [0, .05, 0], .1,
                                      max_adjustment_m=.005, current_jaw=exact_start)
    np.testing.assert_allclose(exact_start+delta-[0, 0, -.1], [.4, .15, 1.098], atol=1e-15)


def sequence_setup(tmp_path, monkeypatch, capture_status='needs_image_review'):
    options = setup(tmp_path, monkeypatch)
    config = {k: v for k, v in options.items() if k not in
              ('output', 'reviewed_views', 'scene_review', 'execute')}
    calls = []
    def capture(receipt, **kw):
        calls.append(('capture', receipt, kw))
        kw['output'].mkdir()
        api.save(kw['output']/'report.json', api.read(options['reviewed_views']))
        return dict(status='goal_unconfirmed', stages=dict(capture_refresh=dict(
            status=capture_status, report=dict(snapshot=dict(url='fresh-image')))))
    monkeypatch.setattr(api, 'capture_for_reviewed_move', capture)
    def move(**kw):
        calls.append(('fit_move', kw))
        return dict(status='needs_image_review', motion_commanded=kw['execute'])
    monkeypatch.setattr(api, 'reviewed_move_and_capture', move)
    return config, calls


def test_prepare_resume_handoff_uses_exact_capture_and_never_repeats(tmp_path, monkeypatch):
    config, calls = sequence_setup(tmp_path, monkeypatch)
    output = tmp_path/'sequence'
    prepared = api.reviewed_then_fit_move_capture(output=output, fit_options=config,
                                                  resume_capture='prior.json')
    assert prepared['status'] == 'needs_review' and len(calls) == 1
    assert prepared['reviewed_views'] == str(output/'first_capture'/'report.json')
    done = api.reviewed_then_fit_move_capture(output=output, resume=True,
        scene_review='Actually reviewed fresh-image', execute=True)
    assert done['motion_commanded'] and len(calls) == 2
    assert done['stages']['first'] == prepared['stages']['first']
    assert api.read(done['receipt']) == done
    with pytest.raises(RuntimeError, match='no automatic replay'):
        api.reviewed_then_fit_move_capture(output=output, resume=True,
            scene_review='do not repeat', execute=True)
    assert len(calls) == 2


@pytest.mark.parametrize('status', ['error', 'capture_unstable', 'rejected'])
def test_failed_first_capture_never_fits(tmp_path, monkeypatch, status):
    config, calls = sequence_setup(tmp_path, monkeypatch, status)
    result = api.reviewed_then_fit_move_capture(output=tmp_path/'sequence', fit_options=config,
        resume_capture='prior.json', reviewer=lambda _: pytest.fail('reviewed invalid capture'))
    assert result['status'] == 'first_stage_requires_recovery' and len(calls) == 1


def test_review_callback_can_complete_in_one_function_call(tmp_path, monkeypatch):
    config, calls = sequence_setup(tmp_path, monkeypatch)
    def review(result):
        assert result['stages']['first']['stages']['capture_refresh']['report']['snapshot']['url'] == 'fresh-image'
        return dict(scene_review='Current object reviewed', execute=True)
    result = api.reviewed_then_fit_move_capture(output=tmp_path/'sequence', fit_options=config,
        resume_capture='prior.json', reviewer=review)
    assert result['motion_commanded'] and len(calls) == 2


def test_stale_prepared_review_stops_without_repeating_capture(tmp_path, monkeypatch):
    config, calls = sequence_setup(tmp_path, monkeypatch)
    output = tmp_path/'sequence'
    prepared = api.reviewed_then_fit_move_capture(output=output, fit_options=config, resume_capture='old')
    views = api.read(prepared['reviewed_views'])
    views['frames'][0]['frame_unix_s'] -= 130
    api.save(prepared['reviewed_views'], views)
    result = api.reviewed_then_fit_move_capture(output=output, resume=True,
        scene_review='stale images', execute=True)
    assert result['status'] == 'error' and len(calls) == 1
    assert not result['motion_outcome_unknown']


def test_new_first_move_is_called_once_then_reviewed(tmp_path, monkeypatch):
    config, calls = sequence_setup(tmp_path, monkeypatch)
    def first(**kw):
        calls.append(('first_move', kw))
        kw['capture_output'].mkdir()
        api.save(kw['capture_output']/'report.json', dict(stationary=True))
        return dict(status='goal_unconfirmed', motion_commanded=True,
            stages=dict(capture_refresh=dict(status='needs_image_review')))
    monkeypatch.setattr(api, 'reviewed_move_and_capture', first)
    result = api.reviewed_then_fit_move_capture(output=tmp_path/'sequence', fit_options=config,
        first_move=dict(distance_m=.04, scene_review='reviewed before first move',
                        motion_phase='payload', execute=True))
    assert result['status'] == 'needs_review' and result['motion_commanded']
    assert len(calls) == 1 and calls[0][1]['distance_m'] == .04


def test_interrupted_fit_is_durable_and_not_replayable(tmp_path, monkeypatch):
    config, _ = sequence_setup(tmp_path, monkeypatch)
    output = tmp_path/'sequence'
    api.reviewed_then_fit_move_capture(output=output, fit_options=config, resume_capture='prior')
    def interrupt(**kw):
        raise KeyboardInterrupt
    monkeypatch.setattr(api, 'fit_move_capture', interrupt)
    with pytest.raises(KeyboardInterrupt):
        api.reviewed_then_fit_move_capture(output=output, resume=True,
            scene_review='Current images reviewed', execute=True)
    receipt = api.read(output/'sequence.json')
    assert receipt['status'] == 'fit_pending' and receipt['motion_outcome_unknown']
    with pytest.raises(RuntimeError, match='no automatic replay'):
        api.reviewed_then_fit_move_capture(output=output, resume=True,
            scene_review='Cannot retry', execute=True)


def test_unknown_fit_argument_refused_before_first_movement(tmp_path, monkeypatch):
    config, calls = sequence_setup(tmp_path, monkeypatch)
    config['misspelled_limit'] = .01
    with pytest.raises(TypeError, match='misspelled_limit'):
        api.reviewed_then_fit_move_capture(output=tmp_path/'sequence', fit_options=config,
            first_move=dict(distance_m=.04, scene_review='current image', execute=True))
    assert calls == []
    assert not (tmp_path/'sequence').exists()


def refresh_setup(tmp_path, monkeypatch, *, sequence=False, unknown=False):
    lower_path = tmp_path/'lower.json'
    lower = dict(status='goal_unconfirmed', receipt=str(lower_path), arm='runtime-arm',
        hub_root='/runtime-hub', motion_commanded=True, motion_outcome_unknown=unknown,
        stages=dict(move=dict(status='goal_unconfirmed', motion_commanded=True,
            receipt=str(tmp_path/'move.json'), residual_m=.009)))
    api.save(lower_path, lower)
    fitted = dict(status='goal_unconfirmed', motion_commanded=True,
        motion_outcome_unknown=unknown, stages=dict(move_capture=lower, fit=dict(error_m=.002)))
    source = (dict(status='goal_unconfirmed', motion_commanded=True,
        motion_outcome_unknown=unknown, stages=dict(fit_move_capture=fitted)) if sequence else fitted)
    source_path = tmp_path/'source.json'
    api.save(source_path, source)
    for name in ('fit_move_capture', 'reviewed_move_and_capture', 'reviewed_then_fit_move_capture'):
        monkeypatch.setattr(api, name, lambda *a, **kw: pytest.fail('Motion/fit replayed'))
    return source_path, lower_path, source


def test_hull_composition_public_receipt_resolves_same_movement(tmp_path, monkeypatch):
    _, lower_path, source = refresh_setup(tmp_path, monkeypatch)
    wrapped = dict(status='needs_hull_result_review', stages=dict(fit_or_refresh=source))
    assert api._fitted_move_receipt(wrapped) == lower_path


@pytest.mark.parametrize('sequence', [False, True])
@pytest.mark.parametrize('unknown', [False, True])
def test_refresh_resolves_recorded_receipt_and_preserves_history(tmp_path, monkeypatch, sequence, unknown):
    source_path, lower_path, source = refresh_setup(tmp_path, monkeypatch,
                                                   sequence=sequence, unknown=unknown)
    calls = []
    def capture(receipt, **options):
        calls.append((receipt, options))
        result = api.read(receipt)
        result['stages']['capture_refresh'] = dict(status='needs_image_review',
            report=dict(after=dict(q_rad=[.2]*6, gripper_ratio=.4), snapshot=dict(url='new-image')))
        return result
    monkeypatch.setattr(api, 'capture_for_reviewed_move', capture)
    output = tmp_path/'refresh'
    result = api.refresh_fit_capture(source_path, output=output)
    assert len(calls) == 1 and calls[0][0] == lower_path
    assert calls[0][1]['output'] == output/'capture'
    assert result['status'] == 'goal_unconfirmed'
    assert result['refresh_status'] == 'needs_image_review'
    assert not result['motion_commanded'] and not result['motion_outcome_unknown']
    assert result['historical_motion_outcome_unknown'] == unknown
    assert result['stages']['source'] == source == api.read(source_path)
    assert result['stages']['refresh']['stages']['capture_refresh']['report']['snapshot']['url'] == 'new-image'
    assert api.read(result['receipt']) == result
    with pytest.raises(FileExistsError):
        api.refresh_fit_capture(source_path, output=output)
    assert len(calls) == 1


def test_refresh_search_and_measurement_forward_current_arguments(tmp_path, monkeypatch):
    source_path, lower_path, _ = refresh_setup(tmp_path, monkeypatch)
    calls = []
    def capture(receipt, **options):
        calls.append(('capture', receipt, options))
        return dict(status='goal_unconfirmed', stages=dict(
            capture_refresh=dict(status='rejected', report=dict(ray_distance_m=.02))))
    def search(result, **options):
        assert result['refresh_status'] == 'rejected'
        calls.append(('search', options))
        result['stages']['find_api'] = dict(status='error', error='catalog unavailable')
        return result
    monkeypatch.setattr(api, 'capture_for_reviewed_move', capture)
    monkeypatch.setattr(api, 'append_api_search', search)
    result = api.refresh_fit_capture(source_path, output=tmp_path/'refresh',
        query='current support plane', limit=4, selections='current.json',
        ray_tolerance_m=.003, max_frame_age_s=2., max_frame_span_s=.2, max_condition_number=80.)
    assert calls == [('capture', lower_path, dict(output=tmp_path/'refresh'/'capture',
        selections='current.json', ray_tolerance_m=.003, max_frame_age_s=2.,
        max_frame_span_s=.2, max_condition_number=80.)),
        ('search', dict(query='current support plane', limit=4, hub_root='/runtime-hub'))]
    assert result['refresh_status'] == 'rejected' and result['status'] == 'goal_unconfirmed'
    assert result['stages']['find_api']['status'] == 'error'


@pytest.mark.parametrize('failure', ['error', 'capture_unstable', 'raise'])
def test_refresh_failures_remain_durable_without_replay(tmp_path, monkeypatch, failure):
    source_path, _, source = refresh_setup(tmp_path, monkeypatch)
    def capture(*args, **kwargs):
        if failure == 'raise':
            raise RuntimeError('camera unavailable')
        return dict(stages=dict(capture_refresh=dict(status=failure)))
    monkeypatch.setattr(api, 'capture_for_reviewed_move', capture)
    result = api.refresh_fit_capture(source_path, output=tmp_path/'refresh')
    assert result['refresh_status'] == ('error' if failure == 'raise' else failure)
    assert result['stages']['source'] == source and not result['motion_commanded']
    assert api.read(result['receipt']) == result


@pytest.mark.parametrize('invalid', ['missing_stage', 'wrong_receipt'])
def test_refresh_invalid_source_refused_before_capture(tmp_path, monkeypatch, invalid):
    source_path, lower_path, _ = refresh_setup(tmp_path, monkeypatch)
    if invalid == 'missing_stage':
        api.save(source_path, dict(status='needs_review', stages={}))
    else:
        lower = api.read(lower_path)
        lower['stages']['move']['residual_m'] = 1.
        api.save(lower_path, lower)
    monkeypatch.setattr(api, 'capture_for_reviewed_move', lambda *a, **kw: pytest.fail('captured'))
    with pytest.raises(ValueError):
        api.refresh_fit_capture(source_path, output=tmp_path/'refresh')
    assert not (tmp_path/'refresh').exists()


@pytest.mark.parametrize('fit_valid', [False, True])
@pytest.mark.parametrize('search_fails', [False, True])
def test_fit_then_search_preserves_motion_and_fit_outcomes(tmp_path, monkeypatch, fit_valid, search_fails):
    import reviewed_vertical_move as lower
    options = setup(tmp_path, monkeypatch, valid=fit_valid)
    calls = []
    def move(**kwargs):
        calls.append('move_capture')
        return dict(status='goal_unconfirmed', motion_commanded=True, motion_outcome_unknown=True)
    def search(**kwargs):
        saved = api.read(options['output']/'composition.json')
        assert saved['status'] == ('goal_unconfirmed' if fit_valid else 'fit_rejected')
        assert kwargs == dict(query='support now', limit=3)
        calls.append('search')
        if search_fails:
            raise RuntimeError('catalog unavailable')
        return dict(results=[dict(name='a suggestion, never execute')])
    monkeypatch.setattr(api, 'reviewed_move_and_capture', move)
    monkeypatch.setattr(lower, '_catalog_search', lambda root: search)
    result = api.fit_move_capture(**options, query='support now', limit=3)
    assert calls == (['move_capture', 'search'] if fit_valid else ['search'])
    assert result['status'] == ('goal_unconfirmed' if fit_valid else 'fit_rejected')
    assert result['motion_commanded'] == fit_valid
    assert result.get('motion_outcome_unknown', False) == fit_valid
    assert result['stages']['find_api']['status'] == ('error' if search_fails else 'returned')
    assert api.read(result['receipt']) == result


@pytest.mark.parametrize('query,limit', [('', 4), ('support', 0), ('support', True)])
def test_bad_search_arguments_refused_before_fitting_or_capture(tmp_path, monkeypatch, query, limit):
    options = setup(tmp_path, monkeypatch)
    monkeypatch.setattr(api, '_dependencies', lambda *a: pytest.fail('fit dependency used'))
    with pytest.raises(ValueError):
        api.fit_move_capture(**options, query=query, limit=limit)
    assert not options['output'].exists()
    source_path, _, _ = refresh_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(api, 'capture_for_reviewed_move', lambda *a, **kw: pytest.fail('captured'))
    with pytest.raises(ValueError):
        api.refresh_fit_capture(source_path, output=tmp_path/'refresh', query=query, limit=limit)
    assert not (tmp_path/'refresh').exists()


def test_bad_sequence_search_refused_before_first_motion(tmp_path, monkeypatch):
    config, calls = sequence_setup(tmp_path, monkeypatch)
    config.update(query='support', limit=0)
    with pytest.raises(ValueError):
        api.reviewed_then_fit_move_capture(output=tmp_path/'sequence', fit_options=config,
            first_move=dict(distance_m=.04, scene_review='current', execute=True))
    assert calls == [] and not (tmp_path/'sequence').exists()
