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


def test_close_review_argument_is_not_confused_with_new_global_face_review_flag():
    result = subprocess.run([sys.executable, str(Path(__file__).with_name('grasp_from_above.py')),
        '--hub-root', '.', '--arm', 'test', '--camera', 'test', '--run', 'unused',
        '--review-face', 'close', '--review', 'unused.json', '--help'],
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert '--bind-reviewed-interpretation' in result.stdout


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


def test_current_pose_review_still_requires_new_contact_evidence(attempt,tmp_path,monkeypatch):
    _,arm,review,_=attempt
    arm.gripper=lambda:1.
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
    with pytest.raises(RuntimeError,match='new grasp attempt'):
        session.review_current_pose(scene_review='Do not reuse previous attempt')


def test_current_pose_review_rejects_closed_gripper(attempt,tmp_path):
    _,arm,_,_=attempt
    arm.gripper=lambda:.6
    session=TopGrasp(hub_root=tmp_path,arm='test',camera='front',run=tmp_path/'new',review_cameras=['front'])
    with pytest.raises(RuntimeError,match='open gripper'):
        session.review_current_pose(scene_review='No unreviewed regrasp')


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
    def call(*args):
        calls.append(args)
        (session.directory/'close').mkdir()
        (session.directory/'close'/'report.json').write_text('{"motion_commanded":true}')
    monkeypatch.setattr(session, '_call', call)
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
def test_approach_step_reviews_orientation_before_imported_motion(attempt, monkeypatch, accepted):
    session, _, _, _ = attempt
    order = []
    def review(**kwargs):
        order.append('review')
        return dict(status='needs_contact_review' if accepted else 'needs_cap_face_alignment',
                    cap_face_parallel_confirmed=accepted)
    def move(**kwargs):
        order.append('move')
        assert kwargs['distance_m'] == -.015 and kwargs['motion_phase'] == 'approach'
        return dict(motion_commanded=True, move=dict(multiview=dict(
            snapshot=dict(source='fresh-views.json'),
            frames=[dict(camera='test', observation='fresh-observation')])))
    monkeypatch.setattr(session, 'review_current_pose', review)
    monkeypatch.setitem(sys.modules, 'reviewed_vertical_move', types.SimpleNamespace(reviewed_vertical_move=move))
    result = session.approach_step(distance_m=-.015, scene_review='Current clear gap reviewed')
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
    session.correct_face = lambda _: observed.append('correct') or True
    assert session._confirm_cap_face({}, 'before_descent')
    assert observed == ['measure','correct','measure']
    observed.clear()
    sequence = iter([False])
    assert not session._confirm_cap_face({}, 'before_close')
    assert observed == ['measure'] and not calls


def test_other_flask_cannot_satisfy_previous_target(attempt, monkeypatch):
    session, _, _, _ = attempt
    receipt = dict(cap_face_target_id='target-one')
    assert not session._confirm_cap_face(receipt, 'before_close')
    assert receipt['cap_face_identity_error']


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
