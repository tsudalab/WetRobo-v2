"""No-arm tests for capture -> existing path/event composition, 2026-10-24."""
from pathlib import Path
import pytest
import reviewed_vertical_move as api


@pytest.fixture(autouse=True)
def no_hardware_geometry(monkeypatch):
    monkeypatch.setattr(api, '_current_tool_geometry', lambda options:
        {'jaw_point_m': [1., 2., 3.], 'jaw_tip_m': [1., 2., 3.02]})


@pytest.mark.parametrize('tool,key', [('jaw', 'jaw_point_m'), ('tip', 'jaw_tip_m')])
def test_relative_target_reads_current_public_tool_geometry(monkeypatch, tmp_path, tool, key):
    import sys
    import types
    import numpy as np
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'carry/bottle_to_front'))
    robot = types.SimpleNamespace(down_axis=lambda: np.array([-1., 0., 0.]))
    hub = types.ModuleType('hub')
    motion = types.ModuleType('hub.motion')
    clearance = types.ModuleType('hub.clearance')
    motion.Arm = lambda name: robot
    geometry = {'jaw_point_m': [1., 2., 3.], 'jaw_tip_m': [1., 2., 4.]}
    calls = []
    def current(actual):
        assert actual is robot
        calls.append(tool)
        return dict(geometry)
    clearance.jaw_point = current
    for name, module in [('hub', hub), ('hub.motion', motion), ('hub.clearance', clearance)]:
        monkeypatch.setitem(sys.modules, name, module)
    measured = dict(camera='view', frame_s=42,
        selections={'body': {'point_robot_m': [2., 3., 5.]}})
    opts = dict(hub_root=tmp_path, arm='runtime', measurement_relative_target='body',
                measurement_reference_tool=tool, measurement_target_offset_m=.1)
    first = api._measurement_delta(opts, measured)
    np.testing.assert_allclose(first['delta_m'], np.array([2.1, 3., 5.])-geometry[key])
    geometry[key] = [2., 3., 4.]
    second = api._measurement_delta(opts, measured)
    np.testing.assert_allclose(second['delta_m'], [.1, 0., 1.])
    assert calls == [tool, tool]
    assert set(measured['selections']) == {'body'}
    assert second['tool_reference']['kind'] == tool


def options(tmp_path, **changes):
    return dict(hub_root=tmp_path, output=tmp_path/'attempt', arm='runtime-arm',
        camera='runtime-camera', motion_phase='empty_free', scene_review='Actual scene',
        duration_s=2., waypoint_deltas=[[.02, 0, 0]], **changes)


def test_absolute_return_points_delegate_without_converting_to_deltas(monkeypatch, tmp_path):
    calls = []
    def capture(**kwargs):
        calls.append('capture')
        return {'before': {'ee_xyz_m': [9., 8., 7.]}, 'snapshot': {'url': 'fresh'}}
    def move(**kwargs):
        calls.append('move')
        assert kwargs['waypoint_targets'] == [[.1, .2, .3]]
        assert kwargs['waypoint_deltas'] is None
        assert kwargs['level_closing']['target_point'] == 'flange'
        assert kwargs['execute'] is False
        return {'status': 'no_motion', 'stages': {'move_capture': {'report': {
            'status': 'planned', 'motion_commanded': False, 'stages': {}}}}}
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (capture, None, move))
    args = options(tmp_path)
    args.pop('waypoint_deltas')
    result = api.reviewed_vertical_move(**args, waypoint_targets=[[.1, .2, .3]],
        level_closing={'target_point': 'flange'}, execute=False)
    assert calls == ['capture', 'move']
    assert result['status'] == 'planned'


def test_cli_forwards_native_per_waypoint_axes(monkeypatch, tmp_path):
    import sys
    axes = [[0, 0, -1], [1, 0, 0]]
    api.save(tmp_path/'axes.json', axes)
    api.save(tmp_path/'points.json', [[0, 0, .1], [.1, 0, .1]])
    calls = []
    monkeypatch.setattr(api, 'reviewed_vertical_move', lambda session=None, **kw:
        calls.append(kw) or {'status': 'planned'})
    monkeypatch.setattr(sys, 'argv', ['reviewed_vertical_move.py',
        '--hub-root', str(tmp_path), '--arm', 'runtime', '--camera', 'view',
        '--output', str(tmp_path/'run'), '--waypoint-targets', str(tmp_path/'points.json'),
        '--tool-axes', str(tmp_path/'axes.json'), '--scene-review', 'synthetic clear route', '--plan-only'])
    api.main()
    assert calls[0]['tool_axis'] == axes
    assert calls[0]['waypoint_targets'] == [[0, 0, .1], [.1, 0, .1]]
    assert calls[0]['execute'] is False


def test_level_capture_path_preserves_load_warning_and_current_evidence(monkeypatch, tmp_path):
    """The composed entry keeps both images and an adverse native result."""
    calls = []
    level = {'held_joints': [5], 'spacing_m': .01, 'target_point': 'jaw'}
    fixture = {'completion':'current-model', 'scene_report':'current-frame', 'parts':['roof']}
    before = {'before': {'gripper_ratio': .99}, 'snapshot': {'url': 'before'}}
    warning = {'fault': 'approach contact warning'}
    def capture(**kwargs):
        calls.append('capture')
        return before
    def geometry(options):
        calls.append('geometry')
        assert options['arm'] == 'runtime-arm'
        return {'jaw_point_m': [4., 5., 6.]}
    def move(**kwargs):
        calls.append('move')
        assert kwargs['level_closing'] == level
        assert kwargs['fixture_model'] == fixture
        assert kwargs['arm'] == 'runtime-arm'
        assert kwargs['execute'] is True
        return {'status': 'needs_event_review', 'stages': {'move_capture': {'report': {
            'status': 'needs_image_review', 'motion_commanded': True,
            'after': {'gripper_ratio': .99}, 'hold_completed_s': 42,
            'contact_load': warning,
            'stages': {'capture': {'report': {'snapshot': {'url': 'after'}}}}
        }}}}
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (capture, None, move))
    monkeypatch.setattr(api, '_current_tool_geometry', geometry)
    result = api.reviewed_vertical_move(**options(tmp_path, execute=True, level_closing=level, fixture_model=fixture))
    assert calls == ['capture', 'geometry', 'move']
    assert result['stages']['tool_geometry']['result']['jaw_point_m'] == [4., 5., 6.]
    assert result['move']['contact_load'] == warning
    assert result['status'] == 'needs_image_review'
    assert result['stages']['capture_before']['result']['report'] is before
    assert result['snapshot'] == {'url': 'after'}
    assert result['snapshot_stage'] == 'after'


def test_measured_route_lifts_along_runtime_up_without_changing_final_goal():
    derived = {'delta_m': [.1, -.2, .3], 'up': [1., 0., 0.]}
    assert api._measurement_waypoints(derived) == [[.1, -.2, .3]]
    assert api._measurement_waypoints(derived, .17) == [[.17, 0., 0.], [.1, -.2, .3]]
    assert api._measurement_waypoints(derived, translate_first=True) == [[0., -.2, .3], [.1, -.2, .3]]
    assert api._measurement_waypoints(derived, .17, translate_first=True) == [
        [.17, 0., 0.], [.17, -.2, .3], [.1, -.2, .3]]
    assert derived['delta_m'] == [.1, -.2, .3]


def test_native_vertical_target_uses_existing_geometry_and_current_state(monkeypatch, tmp_path):
    import sys
    import numpy as np
    from unittest.mock import Mock
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'carry/bottle_to_front'))
    import move_reviewed
    robot = Mock()
    robot.state.return_value = {'ee_xyz_m':[1.,2.,3.], 'gripper_ratio':1.}
    robot.ee.return_value = np.array([1.,2.,3.])
    robot.tool_axis.return_value = np.array([0.,0.,1.])
    robot.profile = {'frame':{'vertical_m':[2.,0.,0.]},
                     'tool':{'jaw_point_link6_m':[0.,0.,.1]}}
    robot.plan_path.return_value = {'valid':True}
    monkeypatch.setattr(move_reviewed, '_path_apis', lambda *args: (
        robot, lambda *a,**kw:{'ok':True}, Mock()))
    result = move_reviewed.move_path_and_capture(hub_root=tmp_path,
        output=tmp_path/'native', arm='runtime-arm', camera='runtime-camera',
        authorization='Current reviewed pose', duration_s=2., execute=False,
        vertical_distance_m=-.02, toward_down_deg=5.)
    axis = np.array([-np.sin(np.radians(5)),0,np.cos(np.radians(5))])
    delta = np.array([-.02,0,0])+.1*(np.array([0,0,1])-axis)
    np.testing.assert_allclose(result['waypoints_m'], [np.array([1,2,3])+delta])
    np.testing.assert_allclose(result['tool_axis'], axis)
    assert result['status']=='planned' and not result['motion_commanded']
    robot.move_path.assert_not_called()


def test_native_vertical_composition_forwards_without_stored_waypoints(monkeypatch, tmp_path):
    def move(**kw):
        assert kw['waypoint_deltas'] is None
        assert kw['vertical_distance_m']==-.02 and kw['toward_down_deg']==5.
        assert kw['execute'] is False
        return {'status':'no_motion', 'stages':{'move_capture':{'report':{
            'status':'planned', 'motion_commanded':False}}}}
    monkeypatch.setattr(api,'_path_stage_apis',lambda: (
        lambda **kw:{'snapshot':{'url':'current'}},None,move))
    config=options(tmp_path,execute=False,native_path=True,distance_m=-.02,toward_down_deg=5.)
    config.pop('waypoint_deltas')
    result=api.reviewed_vertical_move(**config)
    assert result['status']=='planned' and not result['motion_commanded']


@pytest.mark.parametrize('up,current_axis', [([1.,0.,0.], [0.,0.,1.]),
                                            ([0.,.6,.8], [1.,0.,0.])])
def test_runtime_down_preserves_requested_jaw_translation(monkeypatch, tmp_path, up, current_axis):
    import numpy as np
    from unittest.mock import Mock
    import move_reviewed
    robot = Mock()
    robot.state.return_value = {'ee_xyz_m': [1.,2.,3.], 'gripper_ratio': .8}
    robot.ee.return_value = np.array([1.,2.,3.])
    robot.tool_axis.return_value = np.array(current_axis)
    robot.down_axis.return_value = -np.array(up)
    robot.profile = {'frame': {'vertical_m': up},
                     'tool': {'jaw_point_link6_m': [0.,0.,.12]}}
    robot.plan_path.return_value = {'valid': True}
    monkeypatch.setattr(move_reviewed, '_path_apis', lambda *args: (
        robot, lambda *a, **kw: {'ok': True}, Mock()))
    result = move_reviewed.move_path_and_capture(hub_root=tmp_path,
        output=tmp_path/'down', arm='runtime-arm', camera='runtime-camera',
        authorization='Current empty-hand review', duration_s=2., execute=False,
        vertical_distance_m=.03, point_down=True)
    assert result['status'] == 'planned'
    np.testing.assert_allclose(result['tool_axis'], -np.array(up))
    final_jaw = np.array(result['waypoints_m'][0])+.12*np.array(result['tool_axis'])
    initial_jaw = np.array([1.,2.,3.])+.12*np.array(current_axis)
    np.testing.assert_allclose(final_jaw-initial_jaw, .03*np.array(up))
    robot.down_axis.assert_called_once()
    robot.move_path.assert_not_called()


def test_runtime_down_forwarding_and_no_session_replay(monkeypatch, tmp_path):
    recorded = []
    def move(**kw):
        recorded.append(kw)
        return {'status':'no_motion', 'stages':{'move_capture':{'report':{
            'status':'planned', 'motion_commanded':False}}}}
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (
        lambda **kw: {'snapshot': {'url': 'current'}}, None, move))
    config = options(tmp_path, execute=False, native_path=True, distance_m=0., point_down=True)
    config.pop('waypoint_deltas')
    api.reviewed_vertical_move(**config)
    assert recorded[0]['point_down'] is True
    assert recorded[0]['vertical_distance_m'] == 0.
    session = tmp_path/'session.json'
    api.save(session, {'config': dict(config, hub_root=str(tmp_path),
                                     output=str(tmp_path/'old'))})
    monkeypatch.setattr(api, 'run', lambda opts: opts)
    result = api.reviewed_vertical_move(session, output=str(tmp_path/'next'),
        scene_review='Fresh current review', waypoint_deltas=[[.02,0,0]])
    assert 'point_down' not in result


def test_native_path_optional_measurement_preserves_lower_evidence(monkeypatch, tmp_path):
    order = []
    def measure(**kw):
        order.append('measure')
        assert kw['points'] == 'current.json' and kw['window_px'] == 0
        assert kw['observation'] == 'retained-current-exposure'
        return {'selections': {'surface': {'height_above_table_m': .1}}}
    def capture(**kw):
        order.append('capture')
        return {'snapshot': {'url': 'current'}, 'frames': [
            {'camera': 'depthcam', 'observation': 'retained-current-exposure'}]}
    def move(**kw):
        order.append('move')
        return {'status':'no_motion', 'stages': {'move_capture': {'report': {
            'motion_commanded':False, 'status':'planned', 'stages':{}}}}}
    monkeypatch.setattr(api, '_measurement_api', lambda: measure)
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (capture, None, move))
    result = api.reviewed_vertical_move(**options(tmp_path, execute=False,
        measurement_camera='depthcam', measurement_points='current.json', measurement_window_px=0))
    assert order == ['capture', 'measure', 'move']
    assert result['stages']['measurement']['result']['selections']['surface']['height_above_table_m'] == .1


@pytest.mark.parametrize('execute', [False, True])
@pytest.mark.parametrize('preserve_rotation', [False, True])
@pytest.mark.parametrize('translate_first', [False, True])
def test_fresh_measured_delta_reaches_existing_move_api(monkeypatch, tmp_path, execute,preserve_rotation,translate_first):
    measured = {'camera': 'current-camera', 'frame_s': 42, 'selections': {}}
    monkeypatch.setattr(api, '_measurement_api', lambda: lambda **kw: measured)
    def derive(opts, value):
        assert value is measured
        assert opts['measurement_reference_points'] == ['near', 'far']
        return {'delta_m': [.01, -.03, .02], 'up': [1.,0.,0.], 'frame_s': 42}
    monkeypatch.setattr(api, '_measurement_delta', derive)
    def move(**kw):
        expected = [[0., -.03, .02], [.01, -.03, .02]] if translate_first else [[.01, -.03, .02]]
        assert kw['waypoint_deltas'] == expected
        assert kw['execute'] is execute
        assert kw.get('preserve_rotation',False) is preserve_rotation
        return {'status': 'needs_event_review', 'stages': {'move_capture': {'report': {
            'status': 'native_partial', 'motion_commanded': execute,
            'after': {'arm': 'runtime-arm'}, 'hold_completed_s': 43}}}}
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (
        lambda **kw: {'snapshot': {'url': 'current'}}, None, move))
    config = options(tmp_path, execute=execute, preserve_rotation=preserve_rotation, measurement_camera='side',
        measurement_points='current.json', measurement_relative_target='cap',
        measurement_reference_points=['near', 'far'], measurement_translate_first=translate_first)
    config.pop('waypoint_deltas')
    result = api.reviewed_vertical_move(**config)
    assert result['status'] == 'native_partial'
    assert result['stages']['relative_target']['frame_s'] == 42


@pytest.mark.parametrize('execute', [False, True])
@pytest.mark.parametrize('query', [None, 'current empty withdrawal'])
def test_order_live_state_and_lower_receipts(monkeypatch, tmp_path, execute, query):
    import sys
    import numpy as np
    from unittest.mock import Mock
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'carry/bottle_to_front'))
    import move_reviewed
    order = []
    robot = Mock()
    # State changes during the initial observation: the lower API must use the
    # state read when it plans, not an old absolute goal from the first frame.
    robot.state.return_value = {'ee_xyz_m': [1., 2., 3.], 'gripper_ratio': .2}
    robot.tool_axis.return_value = np.array([0., 0., -1.])
    robot.plan_path.return_value = {'valid': True, 'residual_mm': .2}
    robot.move_path.return_value = {'status': 'needs_image_review', 'residual_mm': .3}
    def captured(**kwargs):
        order.append('capture')
        assert kwargs['cameras'] == ['cam-a', 'cam-b']
        robot.state.return_value = {'ee_xyz_m': [4., 5., 6.], 'gripper_ratio': .3}
        return {'snapshot': {'url': 'before'}, 'stationary': True}
    def searched(**kwargs):
        order.append('search')
        assert kwargs.pop('search_first') is True
        assert kwargs.pop('query') == query
        assert kwargs.pop('limit') == 3
        return {'stages': {'find_api': {'result': ['existing-api']},
            'capture': {'report': captured(**kwargs)}}}
    def moved(**kwargs):
        order.append('move')
        return move_reviewed.move_capture_and_mark_event(**kwargs)
    monkeypatch.setattr(move_reviewed, '_path_apis', lambda *args: (
        robot, lambda *a, **k: {'ok': True, 'skipped': True},
        lambda **k: {'snapshot': {'url': 'after', 'source': 'actual-receipt'}}))
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (captured, searched, moved))
    result = api.reviewed_vertical_move(**options(tmp_path, execute=execute,
        find_api_before_query=query, find_api_limit=3, cameras=['cam-a', 'cam-b']))
    assert order == (['search'] if query else []) + ['capture', 'move']
    np.testing.assert_allclose(result['move']['waypoints_m'], [[4.02, 5., 6.]])
    assert result['move']['before']['gripper_ratio'] == .3
    assert result['motion_commanded'] is execute
    assert robot.move_path.call_count == int(execute)
    assert result['status'] == ('needs_image_review' if execute else 'planned')
    assert result['snapshot']['url'] == ('after' if execute else 'before')
    assert result['stages']['plan']['plan']['residual_mm'] == .2
    assert api.read(result['event_receipt']) == result['stages']['move_capture_event']
    assert api.read(result['receipt']) == result
    with pytest.raises(FileExistsError):
        api.reviewed_vertical_move(**options(tmp_path, execute=execute))
    assert robot.move_path.call_count == int(execute)


@pytest.mark.parametrize('capture_failure', [True, False])
def test_failed_stage_retains_evidence_and_does_not_retry(monkeypatch, tmp_path, capture_failure):
    calls = []
    def capture(**kwargs):
        calls.append('capture')
        if capture_failure:
            raise RuntimeError('camera unavailable')
        return {'snapshot': {'url': 'before'}}
    def move(**kwargs):
        calls.append('move')
        raise KeyboardInterrupt('dispatch interrupted')
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (capture, None, move))
    if capture_failure:
        result = api.reviewed_vertical_move(**options(tmp_path, execute=True))
        assert result['status'] == 'adapter_error'
        assert not result['motion_outcome_unknown']
    else:
        with pytest.raises(KeyboardInterrupt):
            api.reviewed_vertical_move(**options(tmp_path, execute=True))
        result = api.read(tmp_path/'attempt/report.json')
        assert result['motion_outcome_unknown']
        assert result['snapshot']['url'] == 'before'
    assert calls == (['capture'] if capture_failure else ['capture', 'move'])


def test_saved_route_is_not_reused(monkeypatch, tmp_path):
    session = tmp_path/'session.json'
    config = options(tmp_path)
    config = {k: str(v) if isinstance(v, Path) else v for k, v in config.items()}
    api.save(session, {'config': config})
    monkeypatch.setattr(api, '_path_stage_apis', lambda: pytest.fail('Old route reused'))
    with pytest.raises(ValueError, match='distance_m'):
        api.reviewed_vertical_move(session, scene_review='New actual review')


def test_grip_actions_are_only_forwarded_from_current_call(monkeypatch, tmp_path):
    session = tmp_path/'session.json'
    config = options(tmp_path)
    config = {k: str(v) if isinstance(v, Path) else v for k, v in config.items()}
    config.update(grip_before={'ratio': 0}, grip_after={'ratio': 1})
    api.save(session, {'config': config})
    recorded = []
    monkeypatch.setattr(api, 'run', lambda opts: recorded.append(opts) or {'status': 'planned'})
    api.reviewed_vertical_move(session, scene_review='New current route',
                               waypoint_deltas=[[.03, 0, 0]])
    assert 'grip_before' not in recorded[0] and 'grip_after' not in recorded[0]
    api.reviewed_vertical_move(session, scene_review='New reviewed grip route',
                               waypoint_deltas=[[.04, 0, 0]], grip_before={'ratio': .1})
    assert recorded[1]['grip_before'] == {'ratio': .1}
    assert 'grip_after' not in recorded[1]


@pytest.mark.parametrize('query', [None, 'fixture contact recovery'])
def test_previous_review_then_capture_and_new_attempt(monkeypatch, tmp_path, query):
    calls = []
    old_review = {'views': 'old actual images', 'kind': None, 'note': 'actual review'}
    reviewer = lambda report: None
    def capture(**kwargs):
        calls.append('capture')
        return {'snapshot': {'url': 'current'}}
    def event_move(**kwargs):
        if kwargs.get('resume'):
            assert set(kwargs) == {'hub_root', 'output', 'resume', 'review'}
            assert kwargs['review'] is old_review
            calls.append('review_previous')
            return {'status': 'reviewed', 'stages': {'event': {'status': 'not_needed'}}}
        calls.append('new_attempt')
        assert kwargs['reviewer'] is reviewer
        return {'status': 'no_motion', 'stages': {'move_capture': {'report': {
            'status': 'planned', 'motion_commanded': False}}}}
    def search_capture(**kwargs):
        calls.append('search')
        assert kwargs['query'] == query and kwargs['search_first'] is True
        return {'stages': {'capture': {'report': capture(**kwargs)},
                           'find_api': {'result': ['existing recovery API']}}}
    monkeypatch.setattr(api, '_path_stage_apis', lambda: (capture, search_capture, event_move))
    result = api.reviewed_vertical_move(**options(tmp_path,
        previous_event_output=tmp_path/'old', previous_event_review=old_review,
        event_reviewer=reviewer, find_api_before_query=query))
    assert calls == ['review_previous'] + (['search'] if query else []) + ['capture', 'new_attempt']
    assert result['stages']['previous_event']['report']['status'] == 'reviewed'
    assert result['status'] == 'planned'
