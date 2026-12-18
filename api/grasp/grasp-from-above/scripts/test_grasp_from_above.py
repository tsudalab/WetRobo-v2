"""Exercise the independent grasp gates without connecting to a robot."""
import json
import hashlib
import sys
import time
import types
import subprocess
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from grasp_from_above import TopGrasp, downward_check, alignment_options


def test_cli_external_close_forwards_observation_and_trial_only_to_close(tmp_path, monkeypatch):
    import grasp_from_above as module
    review = tmp_path/'review.json'
    review.write_text('{}')
    calls = []
    monkeypatch.setattr(module.TopGrasp, 'close_with_evidence',
        lambda self, interpretation, **kwargs: calls.append(kwargs) or {'status':'tested'})
    module.main(['--hub-root', str(tmp_path), '--arm', 'arm-test', '--camera', 'rgb',
        '--run', str(tmp_path/'run'), 'close', '--review', str(review),
        '--observation', str(tmp_path/'current'), '--stationary-trial-reason', 'reviewed partial opening',
        '--capture-output', str(tmp_path/'after')])
    assert calls[0]['observation'] == tmp_path/'current'
    assert calls[0]['stationary_trial_reason'] == 'reviewed partial opening'
    assert calls[0]['capture_output'] == tmp_path/'after'
    assert calls[0]['capture_after'] is True


def test_cli_support_release_has_no_close_only_arguments(tmp_path, monkeypatch):
    import grasp_from_above as module
    calls = []
    monkeypatch.setattr(module.TopGrasp, 'release_support',
        lambda self, review, **kwargs: calls.append(kwargs) or {'status':'tested'})
    module.main(['--hub-root', str(tmp_path), '--arm', 'arm-test', '--camera', 'rgb',
        '--run', str(tmp_path/'run'), 'release-support'])
    assert 'observation' not in calls[0]
    assert 'stationary_trial_reason' not in calls[0]


@pytest.mark.parametrize('interrupted', [False, True])
def test_external_stationary_close_retains_negative_review_and_captures(tmp_path, monkeypatch, interrupted):
    observation = tmp_path/'observation'
    observation.mkdir()
    (observation/'report.json').write_text(json.dumps({
        'after': {'arm': 'measured-arm'}, 'camera': 'current-camera'}))
    order = []
    negative = {'closure_candidate': False, 'reasons': ['occluded']}
    def close(**kwargs):
        order.append('close')
        assert kwargs['observation'] == observation
        assert kwargs['stationary_trial_reason'] == 'Explicit stationary trial'
        assert kwargs['duration_s'] == 2.
        result = dict(decision=negative, motion_commanded=True, grasp_confirmed=False)
        if interrupted:
            kwargs['output'].mkdir()
            (kwargs['output']/'report.json').write_text(json.dumps(result))
            raise RuntimeError('postclose capture interrupted')
        return result
    views = {'snapshot': {'source': 'fresh-views.json'}, 'frames': []}
    def capture(**kwargs):
        order.append('capture')
        assert kwargs['arm'] == 'measured-arm'
        assert kwargs['output'] == tmp_path/'views'
        return views
    monkeypatch.setitem(sys.modules, 'close_reviewed', types.SimpleNamespace(close_reviewed=close))
    monkeypatch.setitem(sys.modules, 'capture_views', types.SimpleNamespace(
        capture_views=capture, capture_and_find_api=capture))
    session = TopGrasp(hub_root=tmp_path, arm='unused', camera='unused', run=tmp_path/'run')
    result = session.close_with_evidence({'visible': False}, observation=observation,
        stationary_trial_reason='Explicit stationary trial', duration_s=2.,
        capture_output=tmp_path/'views')
    assert order == ['close', 'capture']
    assert result['close']['decision'] == negative
    assert result['hardware_motion'] and not result['grasp_confirmed']
    assert result['postclose_views'] == views
    assert result['status'] == ('closure_interrupted' if interrupted else 'closed_unverified')
    with pytest.raises(FileExistsError):
        session.close_with_evidence({}, observation=observation)
    assert order == ['close', 'capture']


@pytest.mark.parametrize('direction', [None, -1, 1])
@pytest.mark.parametrize('level', [False, True])
def test_cli_auto_roll_forwards_reviewed_direction_without_fixed_angle(tmp_path, monkeypatch, direction, level):
    import grasp_from_above as module
    adapters = []
    monkeypatch.setattr(module, 'HubAlignmentAdapter',
        lambda *args, **kwargs: adapters.append(kwargs) or object())
    def correct(adapter, select, output, *, detail_box, detail_scale):
        assert detail_box == [10, 20, 40, 60]
        assert detail_scale == 3
        return {'reached': False}
    monkeypatch.setattr(module, 'run_face_correction', correct)
    def review(self, **kwargs):
        correction = self.correct_face({})
        assert correction == {'reached': False}
        assert self.correct_face({}) is False  # no automatic repeated roll
        return {'status': 'face_correction_interrupted'}
    monkeypatch.setattr(module.TopGrasp, 'review_current_pose', review)
    argv = ['--hub-root', str(tmp_path), '--arm', 'other-arm', '--camera', 'front',
            '--run', str(tmp_path/'attempt'), '--face-auto-roll',
            '--face-detail-box', '10', '20', '40', '60', '--face-detail-scale', '3']
    if direction is not None:
        argv += ['--face-roll-direction', str(direction)]
    if level:
        argv += ['--face-level-closing-axis']
    result = module.main(argv + ['review-current-pose', '--scene-review', 'fresh empty hover'])
    assert result['status'] == 'face_correction_interrupted'
    assert adapters == [dict(cameras=None, duration_s=5., direction=direction, prefer_level=level)]


def test_close_review_argument_is_not_confused_with_new_global_face_review_flag():
    result = subprocess.run([sys.executable, str(Path(__file__).with_name('grasp_from_above.py')),
        '--hub-root', '.', '--arm', 'test', '--camera', 'test', '--run', 'unused',
        '--review-face', 'close', '--review', 'unused.json', '--help'],
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert '--bind-reviewed-interpretation' in result.stdout


def test_cli_horizontal_body_reference_reaches_existing_pointing_adapter(tmp_path, monkeypatch):
    import grasp_from_above as module
    adapters = []
    monkeypatch.setattr(module, 'HubPointingAlignmentAdapter',
        lambda *args, **kwargs: adapters.append(kwargs) or object())
    monkeypatch.setattr(module, 'run_face_correction', lambda *a, **k: {'status':'tested'})
    def review(self, **kwargs):
        return self.correct_face({})
    monkeypatch.setattr(module.TopGrasp, 'review_current_pose', review)
    result = module.main(['--hub-root',str(tmp_path),'--arm','other-arm',
        '--camera','front','--run',str(tmp_path/'attempt'),
        '--face-pointing-tilts-deg','20','40','--face-support-reference',
        'review-current-pose','--scene-review','current horizontal body edge'])
    assert result['status'] == 'tested'
    assert len(adapters) == 1
    assert adapters[0]['support_reference'] is True
    assert adapters[0]['pointing_tilts_deg'] == [20.,40.]


@pytest.mark.parametrize('search_error', [False, True])
def test_catalog_search_and_grasp_share_receipt_without_executing_suggestions(tmp_path, monkeypatch, search_error):
    order = []
    def search(**kwargs):
        order.append('search')
        assert kwargs == dict(query='current flask grasp', limit=3)
        if search_error:
            raise RuntimeError('catalog unavailable')
        return dict(results=[dict(name='suggestion-only', run='must never execute')])
    hub = types.ModuleType('hub')
    api = types.ModuleType('hub.apis')
    api.search = search
    monkeypatch.setitem(sys.modules, 'hub', hub)
    monkeypatch.setitem(sys.modules, 'hub.apis', api)
    session = TopGrasp(hub_root=tmp_path, arm='test', camera='test', run=tmp_path/'grasp',
                       find_api_query='current flask grasp', find_api_limit=3)
    # Constructor discovery must not create a grasp receipt that would prevent
    # the existing fresh-attempt method from starting.
    assert not (session.directory/'receipt.json').exists()
    order.append('grasp')
    result = session._save(dict(status='needs_contact_review', hardware_motion=False))
    session._save(result)
    assert order == ['search', 'grasp']
    assert result['status'] == 'needs_contact_review'
    assert result['api_search']['status'] == ('error' if search_error else 'returned')
    assert len(result['api_search_history']) == 1
    assert Path(result['api_search']['receipt']).is_file()
    # The same implementation also supports grasp->search without replaying
    # the physical action or replacing its original verdict.
    session._discover_apis('current flask grasp', limit=3)
    session._save(result)
    assert order == ['search', 'grasp', 'search']
    assert result['status'] == 'needs_contact_review'
    assert len(result['api_search_history']) == 2


@pytest.mark.parametrize('offset,tolerance,review', [
    ([.041,0,0],.005,'reviewed'), ([float('nan'),0,0],.005,'reviewed'),
    ([0,0],.005,'reviewed'), ([0,0,0],float('nan'),'reviewed'),
    ([0,0,0],.011,'reviewed'), ([.01,0,0],.005,''), ([0,0,0],.008,'')])
def test_alignment_hypotheses_require_bounded_finite_review(offset,tolerance,review):
    with pytest.raises(ValueError):alignment_options(offset,tolerance,review)


def test_reviewed_alignment_and_default_are_explicit():
    assert np.allclose(alignment_options([0,0,0],.005,''),[0,0,0])
    assert np.allclose(alignment_options([.016,.012,-.012],.008,'Actual hover images'),[.016,.012,-.012])


@pytest.mark.parametrize('opening', [1., .8757, .6])
def test_current_pose_review_still_requires_new_contact_evidence(attempt,tmp_path,monkeypatch,opening):
    _,arm,review,_=attempt
    arm.gripper=lambda:opening
    session=TopGrasp(hub_root=tmp_path,arm='test',camera='front',run=tmp_path/'new',
                     review_cameras=['front','side'])
    def capture(receipt):
        path=session.directory/'views.json'
        path.write_text(json.dumps(dict(stationary=True,after=dict(q_rad=[0]*6),frames=[
            dict(camera=c,observation=str(tmp_path/'observation')) for c in ['front','side']])))
        receipt['review_views']=str(path)
    monkeypatch.setattr(session,'_capture_all_views',capture)
    result=session.review_current_pose(scene_review='Supported bottle remains between open pads')
    assert result['status']=='needs_cap_face_review' and not result['hardware_motion']
    assert not result['grasp_confirmed']
    assert result['measured_gripper_ratio'] == opening
    with pytest.raises(RuntimeError,match='new grasp attempt'):
        session.review_current_pose(scene_review='Do not reuse previous attempt')


@pytest.mark.parametrize('fault',[None,'age','aperture','camera','pose'])
def test_reuse_approach_views_preserves_freshness_and_pose_gates(attempt,tmp_path,monkeypatch,fault):
    _,arm,_,_=attempt
    arm.gripper=lambda:.99
    session=TopGrasp(hub_root=tmp_path,arm='test',camera='front',run=tmp_path/'reuse',review_cameras=['front','side'])
    monkeypatch.setattr(session,'_capture_all_views',lambda _:pytest.fail('Duplicate capture'))
    data=dict(stationary=True,after=dict(arm='test',q_rad=[0]*6,gripper_ratio=.99),snapshot={},
              frames=[dict(camera=c,frame_unix_s=time.time(),observation='obs') for c in ['front','side']])
    if fault=='age':data['frames'][0]['frame_unix_s']-=121
    if fault=='aperture':data['after']['gripper_ratio']=.95
    if fault=='camera':data['frames'].pop()
    if fault=='pose':data['after']['q_rad'][0]=.01
    path=tmp_path/'reuse-views.json';path.write_text(json.dumps(data))
    if fault:
        with pytest.raises(RuntimeError):session.review_current_pose(scene_review='Actual images reviewed',current_views=path)
    else:
        result=session.review_current_pose(scene_review='Actual images reviewed',current_views=path)
        assert result['reused_current_views'] and result['status']=='needs_cap_face_review'


@pytest.fixture
def attempt(tmp_path, monkeypatch):
    arm = types.SimpleNamespace(tool_axis=lambda: np.array([0., -1., 0.]),
                                down_axis=lambda: np.array([0., -1., 0.]),
                                q=lambda: np.zeros(6))
    hub = types.ModuleType('hub')
    motion = types.ModuleType('hub.motion')
    motion.Arm = lambda name: arm
    monkeypatch.setitem(sys.modules, 'hub', hub)
    monkeypatch.setitem(sys.modules, 'hub.motion', motion)
    obs = tmp_path/'attempt'/'observation'
    obs.mkdir(parents=True)
    (obs/'raw.png').write_bytes(b'image evidence')
    (obs/'report.json').write_text(json.dumps(dict(frame_s=time.time(), after=dict(q_rad=[0]*6))))
    session = TopGrasp(hub_root=tmp_path, arm='test', camera='test', run=tmp_path/'attempt',
                       review_face=lambda *args: {}, face_tolerance_deg=5.)
    monkeypatch.setattr('grasp_from_above.HubAlignmentAdapter', lambda *args, **kwargs: object())
    monkeypatch.setattr('grasp_from_above.align_face_to_fingers', lambda *args, **kwargs:
        dict(status='measured_only', before=dict(kind='camera_frame_line_plane_alignment',
             target_id='synthetic-cap', parallel_within_tolerance=True, approximately_parallel=True,
             line_plane_angle_deg=1.)))
    view_path = tmp_path/'views.json'
    view_path.write_text(json.dumps(dict(stationary=True, after=dict(q_rad=[0]*6), frames=[
        dict(camera=camera, frame_unix_s=time.time(), raw=str(obs/'raw.png')) for camera in ('front','side')
    ])))
    session._save(dict(status='needs_contact_review', arm='test', camera='test', observation=str(obs),
                       review_views=str(view_path), review_cameras=['front','side']))
    calls = []
    def close_reviewed(**kwargs):
        calls.append(kwargs)
        return dict(motion_commanded=True)
    monkeypatch.setitem(sys.modules, 'close_reviewed', types.SimpleNamespace(close_reviewed=close_reviewed))
    review = dict(fingers={name: dict(placement='beside_target', evidence='Visible lateral pad overlap')
                           for name in ('left', 'right')}, target_in_gap=True, opposing_sides=True,
                  target_moved=False, bounded_trial_justified=True, directly_above_target=True,
                  depth_limitations='Single-view depth does not prove pressure or attachment')
    review['views'] = {camera: dict(image_sha256=hashlib.sha256((obs/'raw.png').read_bytes()).hexdigest(),
                                    evidence='Visible opposing cap pads', consistent_with_cap_grasp=True)
                      for camera in ('front','side')}
    return session, arm, review, calls


def test_wrong_axis_cannot_be_replaced_by_contact_review(attempt):
    session, arm, review, calls = attempt
    arm.tool_axis = lambda: np.array([1., 0., 0.])
    assert session.close(review)['status'] == 'needs_pose_correction'
    assert not calls


def test_body_fit_prefers_body_and_resume_keeps_part(attempt, tmp_path):
    session, arm, review, calls = attempt
    session.body_fits_opening = True
    for entry in review['views'].values():
        entry.pop('consistent_with_cap_grasp')
        entry['consistent_with_body_grasp'] = True
    result = session.close(review)
    assert result['grasp_part'] == 'body'
    assert result['body_face_parallel_confirmed']
    assert 'cap_face_parallel_confirmed' not in result
    assert result['status'] == 'closed_unverified' and len(calls) == 1
    resumed = TopGrasp(hub_root=tmp_path, arm='test', camera='test', run=session.directory)
    assert resumed._grasp_part(result) == 'body'


def test_cap_contact_review_does_not_certify_body_contact(attempt):
    session, arm, review, calls = attempt
    session.body_fits_opening = True
    result = session.close(review)
    assert result['status'] == 'contact_review_required'
    assert not calls


def test_explicit_cap_task_keeps_cap_selection(attempt):
    session, arm, review, calls = attempt
    session.body_fits_opening = True
    session.grasp_part = 'cap'
    result = session.close(review)
    assert result['grasp_part'] == 'cap'
    assert len(calls) == 1


@pytest.mark.parametrize('kind,parallel', [
    ('camera_frame_line_plane_alignment', False),
    ('camera_frame_line_plane_alignment', None),
    ('projected_lines', True)])
def test_mandatory_face_check_cannot_be_replaced_by_good_contact(attempt, monkeypatch, kind, parallel):
    session, _, review, calls = attempt
    monkeypatch.setattr('grasp_from_above.align_face_to_fingers', lambda *args, **kwargs:
        dict(before=dict(kind=kind, approximately_parallel=parallel, target_id='cap')))
    result = session.close(review)
    assert result['status'] == 'needs_cap_face_alignment'
    assert not calls and not result['cap_face_parallel_confirmed']


def test_missing_face_reviewer_does_not_close(attempt):
    session, _, review, calls = attempt
    session.review_face = None
    assert session.close(review)['status'] == 'needs_cap_face_review'
    assert not calls


@pytest.mark.parametrize('angle,numerical_pass', [(None, None), (24.4, False)])
def test_approximate_visual_review_accepts_missing_or_nonideal_depth_angle(attempt, monkeypatch, angle, numerical_pass):
    session, _, review, calls = attempt
    monkeypatch.setattr('grasp_from_above.align_face_to_fingers', lambda *args, **kwargs:
        dict(before=dict(kind='camera_frame_line_plane_alignment', target_id='synthetic-cap',
                         approximately_parallel=True, line_plane_angle_deg=angle,
                         parallel_within_tolerance=numerical_pass)))
    result = session.close(review)
    assert result['status'] == 'closed_unverified'
    assert result['cap_face_parallel_confirmed'] and len(calls) == 1
    assert result['cap_face']['line_plane_angle_deg'] == angle


@pytest.mark.parametrize('accepted', [False, True])
@pytest.mark.parametrize('preserve_rotation', [False, True])
def test_approach_step_reviews_orientation_before_imported_motion(attempt, monkeypatch, accepted, preserve_rotation):
    session, _, _, _ = attempt
    order = []
    def review(**kwargs):
        order.append('review')
        return dict(status='needs_contact_review' if accepted else 'needs_cap_face_alignment',
                    cap_face_parallel_confirmed=accepted)
    def move(**kwargs):
        order.append('move')
        assert kwargs['distance_m'] == -.015 and kwargs['motion_phase'] == 'approach'
        views = dict(
            snapshot=dict(source='fresh-views.json'),
            frames=[dict(camera='test', observation='fresh-observation')])
        if preserve_rotation:
            assert kwargs['native_path'] is True and kwargs['preserve_rotation'] is True
            assert kwargs['duration_s'] == 1.7
            return dict(motion_commanded=True, move=dict(stages=dict(capture=dict(report=views))))
        assert 'native_path' not in kwargs
        return dict(motion_commanded=True, move=dict(multiview=views))
    monkeypatch.setattr(session, 'review_current_pose', review)
    monkeypatch.setitem(sys.modules, 'reviewed_vertical_move', types.SimpleNamespace(reviewed_vertical_move=move))
    result = session.approach_step(distance_m=-.015, scene_review='Current clear gap reviewed',
                                  preserve_rotation=preserve_rotation, duration_s=1.7)
    assert order == (['review', 'move'] if accepted else ['review'])
    if accepted:
        assert result['observation'] == 'fresh-observation'
        assert result['review_views'] == 'fresh-views.json'
        assert result['status'] == 'needs_contact_review'
        assert result['hardware_motion'] and result['pointing']['passed']


def test_previous_pass_is_remeasured_at_close(attempt, monkeypatch):
    session, _, review, calls = attempt
    receipt = json.loads((session.directory/'receipt.json').read_text())
    receipt['cap_face_parallel_confirmed'] = True
    session._save(receipt)
    monkeypatch.setattr('grasp_from_above.align_face_to_fingers', lambda *args, **kwargs:
        dict(before=dict(kind='camera_frame_line_plane_alignment', approximately_parallel=False)))
    assert session.close(review)['status'] == 'needs_cap_face_alignment'
    assert not calls


def test_correction_requires_new_measurement_and_never_runs_after_contact(attempt, monkeypatch):
    session, _, _, calls = attempt
    sequence = iter([False, True])
    observed = []
    def measure(*args, **kwargs):
        observed.append('measure')
        assert kwargs['measure_only'] is True
        return dict(before=dict(kind='camera_frame_line_plane_alignment', target_id='cap',
                                approximately_parallel=next(sequence)))
    monkeypatch.setattr('grasp_from_above.align_face_to_fingers', measure)
    session.correct_face = lambda _: observed.append('correct') or dict(reached=True, hardware_motion=True)
    receipt = dict(status='needs_contact_review', hardware_motion=False)
    assert session._confirm_cap_face(receipt, 'before_descent')
    assert observed == ['measure','correct','measure']
    assert receipt['status'] == 'needs_contact_review'
    assert receipt['hardware_motion'] and 'next_step' not in receipt
    observed.clear()
    sequence = iter([False])
    assert not session._confirm_cap_face({}, 'before_close')
    assert observed == ['measure'] and not calls


def test_other_flask_cannot_satisfy_previous_target(attempt, monkeypatch):
    session, _, _, _ = attempt
    receipt = dict(cap_face_target_id='target-one')
    assert not session._confirm_cap_face(receipt, 'before_close')
    assert receipt['cap_face_identity_error']


@pytest.mark.parametrize('search', [False, True])
@pytest.mark.parametrize('kind', [None, 'missed_grasp'])
def test_close_capture_review_event_composes_imports_and_resume_never_recloses(attempt, monkeypatch, search, kind):
    session, _, review, calls = attempt
    order = []
    views = dict(snapshot=dict(source='fresh-postclose.json', url='current-image'), frames=[])
    def capture(**kwargs):
        assert len(calls) == 1
        assert kwargs['arm'] == 'test' and kwargs['cameras'] == ['front','side']
        order.append('capture')
        return views
    def search_capture(**kwargs):
        assert kwargs.pop('query') == 'current recovery'
        assert kwargs.pop('limit') == 3 and kwargs.pop('search_first') is True
        order.append('search')
        return dict(stages=dict(capture=dict(report=capture(**kwargs))))
    monkeypatch.setitem(sys.modules, 'capture_views', types.SimpleNamespace(
        capture_views=capture, capture_and_find_api=search_capture))
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'carry/bottle_to_front'))
    import move_reviewed
    def mark(event_kind, note, **kwargs):
        order.append('mark')
        assert event_kind == kind and kwargs['arm'] == 'test' and kwargs['at'] == 123.
        return dict(id='event-one')
    monkeypatch.setattr(move_reviewed, '_event_api', lambda _: (mark, {'missed_grasp'}, 'test-member'))
    event = dict(views='fresh-postclose.json', kind=kind, note='Actual current-image review', observed_at_s=123.)
    def reviewer(result):
        order.append('review')
        assert result['postclose_views'] == views and result['status'] == 'closed_unverified'
        return event
    result = session.close_with_evidence(review, duration_s=.4, settle_s=.8,
        find_api_query='current recovery' if search else None, find_api_limit=3, review_event=reviewer)
    expected = (['search'] if search else [])+['capture','review']+(['mark'] if kind else [])
    assert order == expected
    assert calls[0]['duration_s'] == .4 and calls[0]['settle_s'] == .8
    assert result['postclose_event']['stages']['event']['status'] == ('recorded' if kind else 'not_needed')
    assert not result['grasp_confirmed'] and result['hardware_motion']
    assert result['close_composition_elapsed_s'] >= 0
    session.review_close_event(event)
    assert order == expected and len(calls) == 1


def test_postclose_capture_failure_preserves_close_receipt_without_retry(attempt, monkeypatch):
    session, _, review, calls = attempt
    def capture(**kwargs):
        raise RuntimeError('camera unavailable')
    monkeypatch.setitem(sys.modules, 'capture_views', types.SimpleNamespace(
        capture_views=capture, capture_and_find_api=capture))
    result = session.close_with_evidence(review, review_event=lambda _: pytest.fail('No images to review'))
    assert len(calls) == 1 and result['status'] == 'closed_unverified'
    assert result['postclose_capture']['status'] == 'error' and result['close']['motion_commanded']
    assert not result['grasp_confirmed']


def test_lower_observation_failure_retains_dispatched_close_and_gets_new_views(attempt, monkeypatch):
    session, _, review, calls = attempt
    def close_reviewed(**kwargs):
        calls.append(kwargs)
        kwargs['output'].mkdir()
        (kwargs['output']/'report.json').write_text(json.dumps(dict(
            motion_commanded=True, result=dict(measured=.01), hold_completed_s=123.)))
        raise RuntimeError('single-camera observation failed after closure')
    monkeypatch.setitem(sys.modules, 'close_reviewed', types.SimpleNamespace(close_reviewed=close_reviewed))
    views = dict(snapshot=dict(source='new-postclose.json'), frames=[])
    monkeypatch.setitem(sys.modules, 'capture_views', types.SimpleNamespace(
        capture_views=lambda **kwargs: views, capture_and_find_api=lambda **kwargs: None))
    result = session.close_with_evidence(review)
    assert len(calls) == 1 and result['status'] == 'closure_interrupted'
    assert result['hardware_motion'] and result['close']['result']['measured'] == .01
    assert result['postclose_views'] == views and not result['grasp_confirmed']


def test_corrected_face_hands_off_fresh_observation(attempt, monkeypatch):
    session, _, _, _ = attempt
    views = dict(snapshot=dict(source='new-view-receipt', url='new-image'),
                 frames=[dict(camera='test', observation='new-observation')])
    sequence = iter([False, True])
    monkeypatch.setattr('grasp_from_above.align_face_to_fingers', lambda *a, **k:
        dict(before_views=views, before=dict(kind='camera_frame_line_plane_alignment',
             target_id='cap', approximately_parallel=next(sequence))))
    session.correct_face = lambda _: dict(reached=True, hardware_motion=True)
    receipt = dict(status='needs_contact_review', observation='old-observation', review_views='old-views')
    assert session._confirm_cap_face(receipt, 'current_pose')
    assert receipt['observation'] == 'new-observation' and receipt['review_views'] == 'new-view-receipt'
    assert receipt['status'] == 'needs_contact_review' and receipt['pointing']['passed']


def test_interrupted_face_correction_is_recaptured_without_retry_or_success(attempt, monkeypatch):
    session, _, _, calls = attempt
    order = []
    def measure(*args, **kwargs):
        order.append('measure')
        return dict(before=dict(kind='camera_frame_line_plane_alignment', target_id='cap',
                                approximately_parallel=len(order)>1))
    def correct(result):
        order.append('correct')
        return dict(reached=False, hardware_motion=True, error='native partial motion')
    monkeypatch.setattr('grasp_from_above.align_face_to_fingers', measure)
    session.correct_face = correct
    receipt = dict(status='needs_contact_review')
    assert not session._confirm_cap_face(receipt, 'current_pose')
    assert order == ['measure','correct','measure'] and not calls
    assert receipt['status'] == 'face_correction_interrupted' and receipt['hardware_motion']
    assert receipt['cap_face_parallel_confirmed']


def test_final_approach_runs_face_check_before_target_or_motion(attempt, tmp_path, monkeypatch):
    session, arm, _, calls = attempt
    session.directory = tmp_path/'new-final-approach'
    session.review_cameras = ['front','side']
    session.review_face = None
    arm.profile = dict(tool=dict(jaw_point_link6_m=[0,0,.1]))
    arm.gripper = lambda: 1.
    hub = sys.modules['hub']
    monkeypatch.setattr(hub, 'identity', types.SimpleNamespace(load_token=lambda _: 'own-token'), raising=False)
    monkeypatch.setattr(hub, 'leases', types.SimpleNamespace(renew=lambda *args: None), raising=False)
    result = session.approach(target_pixel=[.5,.5], pad_below_top_m=.01,
                               target_review='Synthetic current cap; no hardware')
    assert result['status'] == 'needs_cap_face_review' and not calls
    assert not (session.directory/'measurement').exists()


def test_reviewed_five_degree_tolerance_keeps_separate_contact_gate(attempt):
    session, arm, review, calls = attempt
    receipt = json.loads((session.directory/'receipt.json').read_text())
    receipt.update(pointing_tolerance_deg=5., pointing_review='Operator permits5deg trial')
    session._save(receipt)
    angle=np.radians(3.75)
    arm.tool_axis=lambda: np.array([np.sin(angle), -np.cos(angle), 0.])
    review['fingers']['right']['placement']='occluded'
    result=session.close(review)
    assert result['pointing']['passed'] and result['status']=='contact_review_required'
    assert not calls


@pytest.mark.parametrize('tolerance', [0., -1., 90., float('nan'), float('inf')])
def test_invalid_task_pointing_tolerance(tolerance):
    with pytest.raises(ValueError):
        downward_check([0,0,-1], [0,0,-1], tolerance)


@pytest.mark.parametrize('angle, accepted', [(4.99, True), (5.01, False)])
def test_configured_tolerance_boundary_at_closure(attempt, angle, accepted):
    session, arm, review, calls = attempt
    receipt = json.loads((session.directory/'receipt.json').read_text())
    receipt.update(pointing_tolerance_deg=5., pointing_review='Operator permits 5 deg')
    session._save(receipt)
    theta = np.radians(angle)
    arm.tool_axis = lambda: np.array([np.sin(theta), -np.cos(theta), 0.])
    result = session.close(review)
    assert result['pointing']['passed'] == accepted
    assert bool(calls) == accepted


@pytest.mark.parametrize('above', [False, None])
def test_downward_but_beside_cap_cannot_close(attempt, above):
    session, arm, review, calls = attempt
    review['directly_above_target'] = above
    result = session.close(review)
    assert result['pointing']['passed']
    assert result['contact']['reasons'] == ['directly_above_target_not_verified']
    assert not calls


@pytest.mark.parametrize('placement', ['occluded', 'on_top_or_rim', 'above_target', 'unknown'])
def test_pointing_down_cannot_replace_both_finger_review(attempt, placement):
    session, arm, review, calls = attempt
    review['fingers']['right']['placement'] = placement
    result = session.close(review)
    assert result['pointing']['passed']
    assert result['status'] == 'contact_review_required'
    assert not calls


def test_moved_pose_requires_new_observation(attempt):
    session, arm, review, calls = attempt
    arm.q = lambda: np.array([.01, 0, 0, 0, 0, 0])
    assert session.close(review)['status'] == 'needs_pose_correction'
    assert not calls


def test_stale_image_does_not_close(attempt):
    session, arm, review, calls = attempt
    path = session.directory/'observation'/'report.json'
    obs = json.loads(path.read_text())
    obs['frame_s'] -= 121
    path.write_text(json.dumps(obs))
    assert session.close(review)['contact']['reasons'] == ['stale_image']
    assert not calls


def test_displaced_target_requires_relocalization(attempt):
    session, arm, review, calls = attempt
    review['target_moved'] = True
    result = session.close(review)
    assert result['contact']['status'] == 'relocalize'
    assert not calls


@pytest.mark.parametrize('problem', ['missing', 'contradiction', 'wrong_image'])
def test_every_captured_view_must_be_reviewed(attempt, problem):
    session, arm, review, calls = attempt
    if problem == 'missing':
        del review['views']['side']
    elif problem == 'contradiction':
        review['views']['side']['consistent_with_cap_grasp'] = False
    else:
        review['views']['side']['image_sha256'] = 'old image'
    result = session.close(review)
    assert 'side_not_reviewed_or_inconsistent' in result['contact']['reasons']
    assert not calls


def test_closed_is_not_verified_and_cannot_repeat(attempt):
    session, arm, review, calls = attempt
    result = session.close(review)
    assert result['status'] == 'closed_unverified'
    assert result['grasp_confirmed'] is False
    assert len(calls) == 1
    with pytest.raises(RuntimeError):
        session.close(review)
    assert len(calls) == 1


def test_down_comes_from_runtime_vertical():
    assert downward_check([0, -.707, -.707], [0, -1, -1])['passed']
    assert not downward_check([0, 0, -1], [0, -1, -1])['passed']
    with pytest.raises(ValueError):
        downward_check([0, 0, 0], [0, 0, -1])


@pytest.mark.parametrize('state', ['closed_unverified', 'closing', 'correcting_pose'])
def test_refinement_cannot_repeat_unknown_or_closed_motion(attempt, state):
    session, arm, review, calls = attempt
    session._save(dict(status=state))
    with pytest.raises(RuntimeError):
        session.refine_pose('Fresh scene reviewed')
    assert not calls


def test_refinement_rejects_changed_pose(attempt):
    session, arm, review, calls = attempt
    arm.gripper = lambda: .99
    arm.q = lambda: np.array([.01, 0, 0, 0, 0, 0])
    session._save(dict(status='needs_pose_correction', approach=dict(after=dict(q_rad=[0]*6))))
    with pytest.raises(RuntimeError, match='unchanged'):
        session.refine_pose('Fresh scene reviewed')
    assert not calls


def test_underreached_refinement_never_becomes_contact_approval(attempt, monkeypatch):
    session, arm, review, calls = attempt
    arm.gripper = lambda: .99
    receipt = dict(status='needs_pose_correction', contact_labels=[], arm='test', camera='test',
                   approach=dict(after=dict(q_rad=[0]*6)),selected_candidate='accepted-cone/candidate0.json')
    session._save(receipt)
    def move(script, *args):
        calls.append(script)
        assert args[args.index('--candidate')+1]=='accepted-cone/candidate0.json'
        output = Path(args[args.index('--output')+1]); output.mkdir()
        (output/'report.json').write_text(json.dumps(dict(motion_commanded=True,
            observation=dict(tool_axis=[.1, -1, 0]), result=dict(residual_mm=5.),
            after=dict(q_rad=[0]*6))))
    monkeypatch.setattr(session, '_call', move)
    monkeypatch.setattr(session, '_capture_all_views', lambda receipt: None)
    result = session.refine_pose('Fresh scene reviewed')
    assert result['status'] == 'needs_pose_correction'
    assert not result['pointing']['passed'] and result['contact'] is None
    assert len(calls) == 1
    with pytest.raises(RuntimeError):
        session.close(review)
