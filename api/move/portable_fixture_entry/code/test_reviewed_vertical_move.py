"""Offline tests for one-call plan/move evidence and prevention of uncertain retries."""
from pathlib import Path
import pytest
import reviewed_vertical_move as api

_renew_after_motion = api._renew_after_motion


@pytest.fixture(autouse=True)
def no_hardware_lease_renewal(monkeypatch):
    monkeypatch.setattr(api, '_current_tool_geometry', lambda options:
        dict(jaw_point_m=[0.1, 0.2, 0.3], jaw_tip_m=[0.1, 0.2, 0.315]))
    monkeypatch.setattr(api,'_renew_after_motion',lambda result,options:
        _renew_after_motion(result,options,renew_api=lambda arm:dict(arm=arm,ttl_s=123)))


def test_postmotion_renewal_preserves_motion_and_never_reacquires(tmp_path,monkeypatch):
    result={'motion_commanded':True,'status':'needs_image_review',
            'receipt':str(tmp_path/'report.json'),'stages':{}}
    def denied(arm):raise RuntimeError('no live own lease')
    updated=_renew_after_motion(result,{'arm':'test-arm'},renew_api=denied)
    assert updated['status']=='needs_image_review'
    assert updated['motion_commanded'] is True
    assert updated['stages']['lease_renewal']['status']=='error'


def test_readonly_motion_plan_does_not_renew_lease():
    result={'motion_commanded':False,'status':'plan_unavailable'}
    _renew_after_motion(result,{},renew_api=lambda arm:pytest.fail('read-only lease mutation'))
    assert 'stages' not in result


def test_reconstruction_composition_calls_lower_apis_and_preserves_uncertainty(tmp_path):
    order=[]
    scene=dict(status='partial', motion_ready=False, artifacts={'model':'current-model'})
    def reconstruct(**kwargs):
        order.append('scene')
        assert kwargs['target']=='new lab fixture'
        assert api.read(tmp_path/'attempt/report.json')['status']=='reconstructing'
        return scene
    def move(**kwargs):
        order.append('move')
        assert kwargs['measurement_relative_target']=='current-support'
        assert kwargs['arm']=='runtime-arm'
        return dict(status='needs_image_review',motion_commanded=True,snapshot={'image':'fresh'})
    result=api.reconstruct_and_move(output=tmp_path/'attempt',
        reconstruction_options={'target':'new lab fixture'}, reconstruct_api=reconstruct,
        move_api=move, select_move=lambda scene:{'measurement_relative_target':'current-support'},
        arm='runtime-arm',execute=True)
    assert order==['scene','move']
    assert result['stages']['scene']['result']['motion_ready'] is False
    assert result['snapshot']['image']=='fresh'


def test_saved_scene_continuation_is_explicit_and_motion_failure_not_replayed(tmp_path):
    saved=tmp_path/'scene.json'
    api.save(saved,{'status':'partial','input':{'capture_age_s':123}})
    def interrupted(**kwargs):
        raise RuntimeError('native receipt interrupted')
    result=api.reconstruct_and_move(output=tmp_path/'attempt',
        reconstruction_receipt=saved,move_api=interrupted,execute=True)
    assert result['stages']['scene']['mode']=='explicit_scene_continuation'
    assert result['stages']['scene']['result']['input']['capture_age_s']==123
    assert result['motion_commanded'] is None
    assert result['motion_outcome_unknown'] is True


def test_reconstruction_cli_keeps_requested_capture_composition(tmp_path,monkeypatch):
    import sys
    saved=tmp_path/'scene.json';api.save(saved,{'status':'partial'})
    calls=[]
    def capture(session,**kwargs):
        calls.append(kwargs)
        return {'status':'captured','motion_commanded':False}
    monkeypatch.setattr(api,'reviewed_move_and_capture',capture)
    monkeypatch.setattr(sys,'argv',['reviewed_vertical_move.py',
        '--reconstruction-receipt',str(saved),'--output',str(tmp_path/'attempt'),
        '--hub-root',str(tmp_path),'--arm','test-arm','--camera','test-camera',
        '--native-path','--distance-m','0.06','--scene-review','synthetic free region',
        '--capture-output',str(tmp_path/'fresh'),'--plan-only'])
    api.main()
    assert len(calls)==1
    assert calls[0]['capture_output']==tmp_path/'fresh'
    assert not calls[0]['execute']


def session(tmp_path):
    path = tmp_path/'session.json'
    api.save(path, dict(config=dict(hub_root='/hub', arm='test-arm', camera='side',
                                   motion_phase='empty_free', execute=True, planning_margin_m=.01)))
    return path


def adapter(monkeypatch, *, valid=True, interrupted=False, crash=False, no_dispatch=False):
    calls=[]
    def run(stage, **kwargs):
        calls.append(dict(stage=stage, **kwargs))
        output=Path(kwargs['output'])
        if stage=='capture_before':
            output.mkdir()
            api.save(output/'report.json', dict(snapshot=dict(url='before-image')))
        elif stage=='plan':
            api.save(output, dict(plan=dict(valid=valid, reasons=[] if valid else ['unreachable'])))
        else:
            if crash:
                raise KeyboardInterrupt
            output.mkdir()
            value=dict(motion_commanded=not no_dispatch, path=dict(ok=not no_dispatch), audit=dict(ok=not no_dispatch))
            if not no_dispatch:
                value.update(after=dict(q_rad=[1]), hold_completed_s=1,
                             result=dict(residual_mm=2.1, within_tolerance=True),
                             multiview=dict(snapshot=dict(url='after-image'), frames=[dict(camera='side')]))
            if interrupted:
                value['error']='Native tracking stop'
            api.save(output/'report.json', value)
    monkeypatch.setattr(api, '_motion_apis', lambda: {
        stage: (lambda _stage=stage, **kwargs: run(_stage, **kwargs))
        for stage in ('capture_before', 'plan', 'move')})
    return calls


def test_common_policy_and_changed_arguments_return_all_stages(tmp_path, monkeypatch):
    path=session(tmp_path);calls=adapter(monkeypatch)
    result=api.reviewed_vertical_move(path, distance_m=.04, toward_down_deg=-5, scene_review='Actual empty scene')
    assert len(calls)==3
    assert calls[1]['distance_m']==.04
    assert calls[2]['execute'] is True
    assert result['motion_commanded']
    assert result['stages']['motion']['measured']['residual_mm']==2.1
    assert result['stages']['path']['native']['ok']
    assert result['snapshot']['url']=='after-image'
    assert result['snapshot_stage']=='after'
    assert result['elapsed_s']>=0
    assert 'inflight' not in api.read(path)
    assert result['stages']['tool_geometry']['result']['jaw_tip_m'] == [0.1, 0.2, 0.315]


def test_geometry_failure_is_evidence_and_does_not_cancel_reviewed_move(tmp_path, monkeypatch):
    def unavailable(options):
        raise RuntimeError('geometry observation unavailable')
    monkeypatch.setattr(api, '_current_tool_geometry', unavailable)
    calls = adapter(monkeypatch)
    result = api.reviewed_vertical_move(session(tmp_path), distance_m=.04,
        scene_review='Authorized current empty scene')
    assert result['motion_commanded'] is True
    assert calls[-1]['stage'] == 'move'
    assert result['stages']['tool_geometry']['status'] == 'error'


def test_measurement_then_motion_retains_values_and_images(tmp_path, monkeypatch):
    calls = adapter(monkeypatch)
    measured = dict(selections={'cap': {'point_m': [1, 2, 3]}},
                    image_url='measurement-image', motion_commanded=False)
    def measure(**kwargs):
        calls.append(dict(stage='measurement', **kwargs))
        return measured
    monkeypatch.setattr(api, '_measurement_api', lambda: measure)
    result = api.reviewed_vertical_move(session(tmp_path), distance_m=.04,
        scene_review='Current attached payload in free upward column',
        motion_phase='payload', measurement_camera='depth-camera',
        measurement_points=tmp_path/'current-points.json',
        measurement_target_frame='camera', measurement_window_px=0,
        measurement_table_point=[.3, .6])
    assert [c['stage'] for c in calls] == ['measurement', 'capture_before', 'plan', 'move']
    assert calls[0]['window_px'] == 0
    assert calls[0]['target_frame'] == 'camera'
    assert calls[0]['table_point'] == [.3, .6]
    assert calls[-1]['motion_phase'] == 'payload'
    assert result['stages']['measurement']['result'] == measured
    assert result['snapshot']['url'] == 'after-image'
    assert api.read(result['receipt']) == result


def test_failed_measurement_is_durable_and_never_dispatches(tmp_path, monkeypatch):
    calls = adapter(monkeypatch)
    def measure(**kwargs):
        raise RuntimeError('camera read failed')
    monkeypatch.setattr(api, '_measurement_api', lambda: measure)
    result = api.reviewed_vertical_move(session(tmp_path), distance_m=.04,
        scene_review='Current scene', measurement_camera='head',
        measurement_points=tmp_path/'points.json')
    assert calls == []
    assert not result['motion_commanded']
    assert result['stages']['measurement']['status'] == 'error'
    assert 'camera read failed' in result['error']


def test_saved_measurement_pixels_are_never_reused(tmp_path, monkeypatch):
    path = session(tmp_path)
    data = api.read(path)
    data['config'].update(measurement_camera='old-camera', measurement_points='old-pixels.json')
    api.save(path, data)
    adapter(monkeypatch)
    monkeypatch.setattr(api, '_measurement_api', lambda: pytest.fail('stale measurement'))
    result = api.reviewed_vertical_move(path, distance_m=.04, scene_review='New current scene')
    assert 'measurement' not in result['stages']


def test_invalid_plan_never_calls_move(tmp_path, monkeypatch):
    calls=adapter(monkeypatch, valid=False)
    result=api.reviewed_vertical_move(session(tmp_path),distance_m=.04,scene_review='Actual scene')
    assert len(calls)==2
    assert result['status']=='no_valid_plan'
    assert not result['motion_commanded']
    assert result['stages']['plan']['reasons']==['unreachable']
    assert result['snapshot_stage']=='before'


def test_descent_keeps_approach_phase_for_lower_contact_guard(tmp_path, monkeypatch):
    calls=adapter(monkeypatch)
    result=api.reviewed_vertical_move(session(tmp_path),distance_m=-.025,
        motion_phase='approach',scene_review='Reviewed cap descent')
    assert calls[-1]['motion_phase']=='approach'
    assert result['motion_commanded']


@pytest.mark.parametrize('duration', [None, 1.2, 3.0])
def test_duration_matches_preview_and_dispatch(tmp_path, monkeypatch, duration):
    calls = adapter(monkeypatch)
    result = api.reviewed_vertical_move(session(tmp_path), distance_m=.04,
        duration_s=duration, scene_review='Current free translation', execute=False)
    assert calls[1]['duration_s'] == calls[2]['duration_s'] == duration
    assert calls[2]['execute'] is False
    assert result['requested_duration_s'] == duration


def test_translation_planner_forwards_duration_to_native_predictor(tmp_path, monkeypatch):
    import sys
    from types import ModuleType, SimpleNamespace
    import numpy as np
    import plan_vertical_translation as planner
    robot = SimpleNamespace(profile={'frame': {'vertical_m': [0, 0, 1]},
                                    'tool': {'jaw_point_link6_m': [0, 0, .1]}},
                            tool_axis=lambda: np.array([0., 0., -1.]),
                            ee=lambda: np.array([.2, .3, .4]))
    motion = ModuleType('hub.motion')
    motion.Arm = lambda name: robot
    hub = ModuleType('hub')
    hub.motion = motion
    native = ModuleType('validate_pose')
    received = []
    def preview(*args, **kwargs):
        received.append(kwargs)
        return {'valid': False, 'reasons': ['test-only unreachable pose']}
    native.plan_reviewed_approach = preview
    native._pose = lambda *args: pytest.fail('No motion or forward pose needed')
    for name, module in [('hub', hub), ('hub.motion', motion), ('validate_pose', native)]:
        monkeypatch.setitem(sys.modules, name, module)
    result = planner.plan_vertical_translation(hub_root=tmp_path, arm='fake',
        distance_m=.04, output=tmp_path/'preview.json', duration_s=1.2,
        solver='position_axis')
    assert received == [{'solver': 'position_axis', 'duration_s': 1.2}]
    assert result['motion_commanded'] is False


@pytest.mark.parametrize('valid',[True,False])
def test_horizontal_only_reuses_normal_plan_and_motion_gates(tmp_path,monkeypatch,valid):
    calls=adapter(monkeypatch,valid=valid)
    result=api.reviewed_vertical_move(session(tmp_path),distance_m=0,
        lateral_delta=[.03,0,0],scene_review='Actual empty horizontal alignment')
    assert calls[1]['lateral_delta']==[.03,0,0]
    assert len(calls)==(3 if valid else 2)
    assert result['motion_commanded'] is valid


@pytest.mark.parametrize('distance',[.001,.09])
def test_horizontal_only_rejects_outside_reviewed_translation_range(tmp_path,monkeypatch,distance):
    calls=adapter(monkeypatch)
    with pytest.raises(ValueError):
        api.reviewed_vertical_move(session(tmp_path),distance_m=0,
            lateral_delta=[distance,0,0],scene_review='Actual scene')
    assert not calls


def test_native_stop_retains_actual_motion_and_after_images(tmp_path, monkeypatch):
    calls=adapter(monkeypatch, interrupted=True)
    result=api.reviewed_vertical_move(session(tmp_path),distance_m=.04,scene_review='Actual scene')
    assert len(calls)==3
    assert result['status']=='motion_interrupted'
    assert result['stages']['motion']['error']=='Native tracking stop'


def test_subcentimetre_vertical_component_allowed_for_substantial_oblique_move(tmp_path, monkeypatch):
    calls = adapter(monkeypatch)
    result = api.reviewed_vertical_move(session(tmp_path), distance_m=-.002,
        lateral_delta=[.07, 0, 0], scene_review='Actual oblique transfer')
    assert len(calls) == 3 and result['motion_commanded']
    assert result['snapshot']['url']=='after-image'


def test_interrupted_dispatch_blocks_replay(tmp_path, monkeypatch):
    path=session(tmp_path);adapter(monkeypatch, crash=True)
    with pytest.raises(KeyboardInterrupt):
        api.reviewed_vertical_move(path,distance_m=.04,scene_review='Actual scene')
    assert api.read(path)['inflight']
    monkeypatch.setattr(api,'_motion_apis',lambda:pytest.fail('replayed'))
    with pytest.raises(RuntimeError,match='unresolved'):
        api.reviewed_vertical_move(path,distance_m=.04,scene_review='Actual scene')


def test_empty_review_not_inherited(tmp_path,monkeypatch):
    path=session(tmp_path);data=api.read(path);data['config']['scene_review']='old';api.save(path,data)
    monkeypatch.setattr(api,'_motion_apis',lambda:pytest.fail('dispatched'))
    with pytest.raises(ValueError,match='scene_review'):
        api.reviewed_vertical_move(path,distance_m=.04)


def test_refused_path_keeps_before_image_honestly_labelled(tmp_path,monkeypatch):
    path=session(tmp_path);adapter(monkeypatch,no_dispatch=True)
    result=api.reviewed_vertical_move(path,distance_m=.04,scene_review='Actual scene')
    assert result['status']=='path_refused'
    assert not result['motion_outcome_unknown']
    assert result['snapshot_stage']=='before'
    assert 'inflight' not in api.read(path)


def test_plan_only_never_forwards_execution(tmp_path,monkeypatch):
    calls=adapter(monkeypatch,no_dispatch=True)
    api.reviewed_vertical_move(session(tmp_path),distance_m=.04,scene_review='Actual scene',execute=False)
    assert calls[-1]['execute'] is False


def test_pointing_yaw_uses_existing_planner_and_retains_guards(tmp_path,monkeypatch):
    calls=adapter(monkeypatch,no_dispatch=True)
    api.reviewed_vertical_move(session(tmp_path),distance_m=0,yaw_deg=-15,
                               scene_review='Actual fixed-jaw sweep',execute=False)
    assert calls[1]['yaw_deg']==-15
    assert calls[-1]['planning_margin_m']==.01


@pytest.mark.parametrize('interrupted', [False, True])
def test_composition_retains_motion_verdict_and_searches_once(tmp_path, monkeypatch, interrupted):
    path = session(tmp_path)
    calls = adapter(monkeypatch, interrupted=interrupted)
    searches = []
    def search(**args):
        searches.append(args)
        return dict(results=[dict(name='example')], indexed=42)
    monkeypatch.setattr(api, '_catalog_search', lambda root: search)
    result = api.reviewed_move_and_find_api(path, distance_m=.04,
        scene_review='Current scene', query='supported release', limit=3)
    assert len(calls) == 3 and searches == [dict(query='supported release', limit=3)]
    assert result['status'] == ('motion_interrupted' if interrupted else 'needs_image_review')
    assert result['stages']['move']['snapshot']['url'] == 'after-image'
    assert result['stages']['find_api']['result']['indexed'] == 42
    assert api.read(result['receipt']) == result


def test_catalog_failure_preserves_move_and_output_refuses_retry(tmp_path, monkeypatch):
    calls = adapter(monkeypatch)
    def search(**args):
        raise RuntimeError('catalog unavailable')
    monkeypatch.setattr(api, '_catalog_search', lambda root: search)
    options = dict(distance_m=.04, scene_review='Current scene', query='support',
                   output=str(tmp_path/'trial'))
    path = session(tmp_path)
    result = api.reviewed_move_and_find_api(path, **options)
    assert result['motion_commanded'] and not result['motion_outcome_unknown']
    assert result['stages']['find_api']['status'] == 'error'
    assert api.read(result['receipt'])['stages']['move']['move']['after']
    with pytest.raises(FileExistsError):
        api.reviewed_move_and_find_api(path, **options)
    assert len(calls) == 3


@pytest.mark.parametrize('query,limit', [('', 7), ('support', 0), ('support', True)])
def test_bad_search_arguments_fail_before_motion(tmp_path, monkeypatch, query, limit):
    monkeypatch.setattr(api, 'reviewed_vertical_move', lambda *a, **k: pytest.fail('motion'))
    with pytest.raises(ValueError):
        api.reviewed_move_and_find_api(query=query, limit=limit)


def test_uncertain_dispatch_is_not_repeated_or_hidden_by_search(tmp_path, monkeypatch):
    path = session(tmp_path)
    adapter(monkeypatch, crash=True)
    monkeypatch.setattr(api, '_catalog_search', lambda root: lambda **kw: pytest.fail('search'))
    with pytest.raises(KeyboardInterrupt):
        api.reviewed_move_and_find_api(path, distance_m=.04, scene_review='Current scene', query='support')
    assert api.read(path)['inflight']
    with pytest.raises(RuntimeError, match='unresolved'):
        api.reviewed_move_and_find_api(path, distance_m=.04, scene_review='Current scene', query='support')


def test_underreach_remains_unconfirmed_even_when_catalog_returns(tmp_path, monkeypatch):
    adapter(monkeypatch)
    real_read = api.read
    def read(path):
        result = real_read(path)
        if str(path).endswith('move/report.json'):
            result['result']['within_tolerance'] = False
        return result
    monkeypatch.setattr(api, 'read', read)
    monkeypatch.setattr(api, '_catalog_search', lambda root: lambda **kw: dict(results=[]))
    result = api.reviewed_move_and_find_api(session(tmp_path), distance_m=.04,
        scene_review='Current scene', query='support')
    assert result['status'] == 'goal_unconfirmed'
    assert result['stages']['find_api']['status'] == 'returned'


def test_interrupted_catalog_leaves_completed_motion_durable(tmp_path, monkeypatch):
    calls = adapter(monkeypatch)
    def search(**kw):
        raise KeyboardInterrupt
    monkeypatch.setattr(api, '_catalog_search', lambda root: search)
    output = tmp_path/'trial'
    with pytest.raises(KeyboardInterrupt):
        api.reviewed_move_and_find_api(session(tmp_path), output=output, distance_m=.04,
            scene_review='Current scene', query='support')
    result = api.read(output/'composition.json')
    assert result['motion_commanded'] and not result['motion_outcome_unknown']
    assert result['stages']['find_api']['status'] == 'running'
    assert result['stages']['move']['move']['after']
    assert len(calls) == 3


def test_followup_search_keeps_history_and_never_accesses_robot(tmp_path, monkeypatch):
    calls = adapter(monkeypatch)
    monkeypatch.setattr(api, '_catalog_search', lambda root: lambda **kw: dict(results=[kw]))
    first = api.reviewed_move_and_find_api(session(tmp_path), distance_m=.04,
        scene_review='Current scene', query='initial', limit=2)
    monkeypatch.setattr(api, 'reviewed_vertical_move', lambda *a, **kw: pytest.fail('motion replay'))
    monkeypatch.setattr(api, '_motion_apis', lambda: pytest.fail('robot access'))
    resumed = api.find_api_for_reviewed_move(first['receipt'], query='after reviewing image', limit=4)
    assert len(calls) == 3
    assert resumed['stages']['move'] == first['stages']['move']
    assert resumed['status'] == first['status']
    assert resumed['elapsed_s'] == first['elapsed_s']
    assert [s['query'] for s in resumed['search_history']] == ['initial', 'after reviewing image']
    assert resumed['stages']['find_api'] == resumed['search_history'][-1]
    assert api.read(first['receipt']) == resumed


def test_legacy_receipt_and_unknown_outcome_survive_search_failure(tmp_path, monkeypatch):
    receipt = tmp_path/'composition.json'
    move = dict(status='adapter_error', motion_commanded=True,
                motion_outcome_unknown=True, receipt='report.json')
    legacy = dict(status='adapter_error', motion_commanded=True, motion_outcome_unknown=True,
                  stages=dict(move=move, find_api=dict(status='returned', query='old')))
    api.save(receipt, legacy)
    def unavailable(root):
        raise ImportError('catalog unavailable')
    monkeypatch.setattr(api, '_catalog_search', unavailable)
    monkeypatch.setattr(api, '_motion_apis', lambda: pytest.fail('robot access'))
    result = api.find_api_for_reviewed_move(receipt, query='recovery guidance')
    assert result['motion_outcome_unknown'] and result['status'] == 'adapter_error'
    assert result['stages']['move'] == move
    assert result['search_history'][0] == legacy['stages']['find_api']
    assert result['stages']['find_api']['status'] == 'error'


def test_followup_search_lock_prevents_lost_updates(tmp_path, monkeypatch):
    adapter(monkeypatch)
    monkeypatch.setattr(api, '_catalog_search', lambda root: lambda **kw: {})
    first = api.reviewed_move_and_find_api(session(tmp_path), distance_m=.04,
        scene_review='Current scene', query='initial')
    receipt = Path(first['receipt'])
    before = receipt.read_bytes()
    with api.locked(receipt):
        with pytest.raises(BlockingIOError):
            api.find_api_for_reviewed_move(receipt, query='concurrent')
    assert receipt.read_bytes() == before


@pytest.mark.parametrize('query,limit', [('', 7), ('x', 0), ('x', True)])
def test_bad_followup_search_does_not_touch_receipt(tmp_path, query, limit):
    receipt = tmp_path/'composition.json'
    receipt.write_text('{}')
    with pytest.raises(ValueError):
        api.find_api_for_reviewed_move(receipt, query=query, limit=limit)
    assert receipt.read_text() == '{}'


def test_unrelated_receipt_cannot_be_rewritten(tmp_path):
    receipt = tmp_path/'report.json'
    receipt.write_text('{"status":"other"}')
    with pytest.raises(ValueError, match='composition'):
        api.find_api_for_reviewed_move(receipt, query='x')
    assert receipt.read_text() == '{"status":"other"}'


@pytest.mark.parametrize('extra', [['--execute'], ['--distance-m', '.04'], ['--session', 'session.json']])
def test_search_only_cli_rejects_motion_options(monkeypatch, extra):
    monkeypatch.setattr(api.sys, 'argv', ['reviewed_vertical_move.py', '--resume-find-api',
        'composition.json', '--find-api-query', 'x', *extra])
    monkeypatch.setattr(api, 'find_api_for_reviewed_move', lambda *a, **kw: pytest.fail('called'))
    with pytest.raises(SystemExit) as exc:
        api.main()
    assert exc.value.code == 2


def fake_capture(monkeypatch, *, fail=False, stationary=True):
    calls = []
    def capture(**options):
        calls.append(options)
        if fail:
            raise RuntimeError('camera unavailable')
        return dict(stationary=stationary, after=dict(arm=options['arm'], gripper_ratio=.5),
                    snapshot=dict(url='fresh-image'))
    monkeypatch.setattr(api, '_capture_api', lambda selections: capture)
    return calls


def test_move_capture_imports_lower_stages_and_appends_refresh_without_replay(tmp_path, monkeypatch):
    motion = adapter(monkeypatch)
    captures = fake_capture(monkeypatch)
    result = api.reviewed_move_and_capture(session(tmp_path), distance_m=.04,
        scene_review='Current scene', output=tmp_path/'move', capture_output=tmp_path/'fresh')
    assert len(motion) == 3 and len(captures) == 1
    assert result['stages']['move']['snapshot']['url'] == 'after-image'
    assert result['stages']['capture_refresh']['report']['snapshot']['url'] == 'fresh-image'
    assert captures[0]['arm'] == 'test-arm'
    monkeypatch.setattr(api, '_motion_apis', lambda: pytest.fail('robot command'))
    again = api.capture_for_reviewed_move(result['receipt'], output=tmp_path/'fresh2')
    assert len(again['capture_history']) == 2 and len(captures) == 2
    assert again['stages']['move'] == result['stages']['move']
    assert again['status'] == result['status']


@pytest.mark.parametrize('fail,stationary', [(True, True), (False, False)])
def test_capture_failure_does_not_upgrade_or_erase_motion(tmp_path, monkeypatch, fail, stationary):
    adapter(monkeypatch, interrupted=True)
    fake_capture(monkeypatch, fail=fail, stationary=stationary)
    result = api.reviewed_move_and_capture(session(tmp_path), distance_m=.04,
        scene_review='Current scene', capture_output=tmp_path/'fresh')
    assert result['status'] == 'motion_interrupted'
    assert result['stages']['capture_refresh']['status'] == ('error' if fail else 'capture_unstable')
    assert api.read(result['receipt']) == result


def test_capture_output_validation_precedes_motion(tmp_path, monkeypatch):
    monkeypatch.setattr(api, 'reviewed_vertical_move', lambda *a, **kw: pytest.fail('moved'))
    with pytest.raises(FileExistsError):
        api.reviewed_move_and_capture(capture_output=tmp_path)
    with pytest.raises(ValueError, match='contain'):
        api.reviewed_move_and_capture(output=tmp_path/'same', capture_output=tmp_path/'same')


def test_capture_rejects_other_arm_and_serializes_receipt_updates(tmp_path, monkeypatch):
    adapter(monkeypatch)
    fake_capture(monkeypatch)
    result = api.reviewed_move_and_capture(session(tmp_path), distance_m=.04,
        scene_review='Current scene', capture_output=tmp_path/'fresh')
    receipt = Path(result['receipt'])
    before = receipt.read_bytes()
    with pytest.raises(ValueError, match='arm differs'):
        api.capture_for_reviewed_move(receipt, output=tmp_path/'next', arm='other-arm')
    with api.locked(receipt):
        with pytest.raises(BlockingIOError):
            api.capture_for_reviewed_move(receipt, output=tmp_path/'next')
    assert receipt.read_bytes() == before


def test_capture_selection_reuses_existing_triangulation_and_preserves_rejection(tmp_path, monkeypatch):
    adapter(monkeypatch)
    selections = tmp_path/'points.json'
    api.save(selections, dict(cameras=dict(head={}, side={})))
    calls = []
    def capture(**kw):
        calls.append(kw)
        return dict(status='rejected', stages=dict(triangulation=dict(report=dict(usable_candidate=False))))
    monkeypatch.setattr(api, '_capture_api', lambda spec: capture)
    result = api.reviewed_move_and_capture(session(tmp_path), distance_m=.04,
        scene_review='Current scene', capture_output=tmp_path/'fresh', selections=selections,
        ray_tolerance_m=.003, max_frame_age_s=4., max_frame_span_s=.2,
        max_condition_number=80.)
    assert calls[0]['selections'] == selections and calls[0]['ray_tolerance_m'] == .003
    assert calls[0]['max_frame_age_s'] == 4. and calls[0]['max_frame_span_s'] == .2
    assert calls[0]['max_condition_number'] == 80.
    assert result['stages']['capture_refresh']['status'] == 'rejected'
    assert result['status'] == 'needs_image_review'


def test_capture_only_cli_refuses_execute(monkeypatch):
    monkeypatch.setattr(api.sys, 'argv', ['reviewed_vertical_move.py', '--resume-capture',
        'composition.json', '--capture-output', 'fresh', '--execute'])
    monkeypatch.setattr(api, 'capture_for_reviewed_move', lambda *a, **kw: pytest.fail('called'))
    with pytest.raises(SystemExit) as exc:
        api.main()
    assert exc.value.code == 2


@pytest.mark.parametrize('limit', [0, -1, float('nan'), float('inf'), True])
def test_capture_limits_rejected_before_movement(tmp_path, monkeypatch, limit):
    monkeypatch.setattr(api, 'reviewed_vertical_move', lambda *a, **kw: pytest.fail('moved'))
    with pytest.raises(ValueError, match='finite and positive'):
        api.reviewed_move_and_capture(capture_output=tmp_path/'fresh', max_frame_age_s=limit)


def test_capture_output_checks_session_configuration_before_movement(tmp_path, monkeypatch):
    path = session(tmp_path)
    data = api.read(path)
    data['config']['output'] = str(tmp_path/'parent'/'move')
    api.save(path, data)
    monkeypatch.setattr(api, 'reviewed_vertical_move', lambda *a, **kw: pytest.fail('moved'))
    with pytest.raises(ValueError, match='contain'):
        api.reviewed_move_and_capture(path, capture_output=tmp_path/'parent')


@pytest.mark.parametrize('search_error,capture_error', [(False, False), (True, False), (False, True)])
def test_search_then_capture_preserves_history_errors_and_uncertain_motion(
        tmp_path, monkeypatch, search_error, capture_error):
    receipt = tmp_path/'composition.json'
    move = dict(status='goal_unconfirmed', motion_commanded=True,
                motion_outcome_unknown=True, receipt='report.json')
    api.save(receipt, dict(status=move['status'], motion_commanded=True,
        motion_outcome_unknown=True, arm='test-arm', hub_root='/hub',
        stages=dict(move=move), search_history=[], capture_history=[]))
    calls = []
    def search(**kw):
        calls.append(('search', kw))
        if search_error:
            raise RuntimeError('catalog unavailable')
        return dict(results=[dict(name='support')])
    def capture(**kw):
        calls.append(('capture', kw))
        assert api.read(receipt)['stages']['find_api']['status'] != 'running'
        if capture_error:
            raise RuntimeError('camera unavailable')
        return dict(stationary=True, after=dict(gripper_ratio=.5), snapshot=dict(url='fresh'))
    monkeypatch.setattr(api, '_catalog_search', lambda root: search)
    monkeypatch.setattr(api, '_capture_api', lambda spec: capture)
    monkeypatch.setattr(api, '_motion_apis', lambda: pytest.fail('robot motion'))
    result = api.find_api_then_capture_for_reviewed_move(receipt, query='current support',
        output=tmp_path/'fresh', limit=4)
    assert [name for name, _ in calls] == ['search', 'capture']
    assert calls[0][1] == dict(query='current support', limit=4)
    assert result['stages']['move'] == move and result['motion_outcome_unknown']
    assert result['status'] == 'goal_unconfirmed'
    assert result['stages']['find_api']['status'] == ('error' if search_error else 'returned')
    assert result['stages']['capture_refresh']['status'] == ('error' if capture_error else 'needs_image_review')
    assert len(result['search_history']) == len(result['capture_history']) == 1
    assert api.read(receipt) == result


@pytest.mark.parametrize('changes', [dict(query=''), dict(limit=0), dict(max_frame_span_s=0),
                                    dict(max_condition_number=float('nan'))])
def test_search_capture_validates_before_either_stage(tmp_path, monkeypatch, changes):
    monkeypatch.setattr(api, 'find_api_for_reviewed_move', lambda *a, **kw: pytest.fail('search'))
    options = dict(query='support', output=tmp_path/'fresh')
    options.update(changes)
    with pytest.raises(ValueError):
        api.find_api_then_capture_for_reviewed_move('composition.json', **options)
    with pytest.raises(FileExistsError):
        api.find_api_then_capture_for_reviewed_move('composition.json', query='support', output=tmp_path)


@pytest.mark.parametrize('resume', ['--resume-capture', '--resume-find-api'])
def test_search_capture_cli_routes_both_resume_forms(monkeypatch, resume, capsys):
    calls = []
    def combined(receipt, **options):
        calls.append((receipt, options))
        return dict(status='goal_unconfirmed')
    monkeypatch.setattr(api, 'find_api_then_capture_for_reviewed_move', combined)
    monkeypatch.setattr(api.sys, 'argv', ['reviewed_vertical_move.py', resume,
        'composition.json', '--capture-output', 'fresh', '--arm', 'test-arm',
        '--find-api-query', 'support', '--find-api-limit', '4'])
    api.main()
    assert len(calls) == 1 and calls[0][0] == Path('composition.json')
    assert calls[0][1]['arm'] == 'test-arm' and calls[0][1]['limit'] == 4
    assert 'goal_unconfirmed' in capsys.readouterr().out
