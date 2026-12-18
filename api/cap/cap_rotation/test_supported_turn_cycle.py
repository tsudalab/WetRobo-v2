"""Offline checks for reviewed stage handoffs, one dispatch and crash recovery."""
import time
from pathlib import Path
import pytest
import supported_turn_cycle as api


def setup(tmp_path, monkeypatch):
    grasp = tmp_path/'grasp.json'
    api.save(grasp, dict(arm='test-arm', camera='side'))
    turn, vertical = tmp_path/'turn.json', tmp_path/'vertical.json'
    api.save(turn, dict(config=dict(hub_root='/hub'), state=dict(grasp=str(grasp))))
    api.save(vertical, dict(config=dict(hub_root='/hub', arm='test-arm')))
    calls = []
    def evidence(name, opening):
        path = tmp_path/(name+'.json')
        api.save(path, dict(stationary=True, after=dict(arm='test-arm', gripper_ratio=opening),
            frames=[dict(camera=k, frame_unix_s=time.time(), observation=k) for k in ('side','head','rs')]))
        return dict(snapshot=dict(source=str(path), url=name+'-image'))
    before, released, moved = evidence('before', .6), evidence('released', .99), evidence('moved', .99)
    def observe(*a, **k):
        calls.append('source'); return dict(capture=before)
    def release(*a, **k):
        calls.append('release'); return dict(after=dict(gripper_ratio=.99), multiview=released)
    def move(*a, **k):
        calls.append(('move', k)); return dict(status='needs_image_review', **moved)
    monkeypatch.setattr(api.turning, 'observe', observe)
    monkeypatch.setattr(api, 'release', release)
    monkeypatch.setattr(api, 'reviewed_vertical_move', move)
    monkeypatch.setattr(api, 'check_current', lambda *a, **k: None)
    return turn, vertical, calls, before, released


def review(evidence, empty=False):
    fields = ('empty_gripper','bottle_supported','whole_empty_sweep_clear') if empty else (
        'upright','base_on_table','stable','opening_sweep_clear')
    return dict(views=api.snapshot(evidence)['source'], reviewed_cameras=['side','head','rs'],
                evidence='Actual images reviewed', **{k:True for k in fields})


def test_resumes_handoffs_without_replaying_prior_stages(tmp_path, monkeypatch):
    turn, vertical, calls, before, released = setup(tmp_path, monkeypatch)
    run = tmp_path/'cycle'
    result = api.advance(run, turn_session=turn, vertical_session=vertical,
                         distance_m=.04, toward_down_deg=-5)
    assert result['status'] == 'needs_support_review' and calls == ['source']
    result = api.advance(run, release_review=review(before))
    assert result['status'] == 'needs_empty_review' and calls == ['source','release']
    result = api.advance(run, empty_review=review(released, True))
    assert result['status'] == 'needs_final_image_review'
    assert calls[-1][1]['distance_m'] == .04
    assert calls[-1][1]['toward_down_deg'] == -5
    assert calls[-1][1]['motion_phase'] == 'empty_free'
    assert set(result['stages']) == {'source','release','empty_move'}
    api.advance(run)
    assert len(calls) == 3


def test_one_python_call_with_actual_reviewer_callback(tmp_path, monkeypatch):
    turn, vertical, calls, _, _ = setup(tmp_path, monkeypatch)
    result = api.advance(tmp_path/'cycle', turn_session=turn, vertical_session=vertical,
        distance_m=0, toward_down_deg=2, yaw_deg=-10,
        reviewer=lambda stage, evidence: review(evidence, stage == 'empty'))
    assert result['status'] == 'needs_final_image_review'
    assert len(calls) == 3 and calls[-1][1]['yaw_deg'] == -10


def test_maximum_goal_dispatches_turn_and_cannot_change_on_resume(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    def execute(*args, **options):
        calls.append(options)
        return dict(capture=before)
    monkeypatch.setattr(api.turning, 'turn', execute)
    run = tmp_path/'cycle'
    result = api.advance(run, turn_session=turn, vertical_session=vertical,
                         maximum_direction=-1, turn_review='actual.json', distance_m=.04)
    assert result['status'] == 'needs_support_review'
    assert calls[0]['maximum_direction'] == -1 and calls[0]['angle_deg'] is None
    with pytest.raises(ValueError, match='Resume'):
        api.advance(run, maximum_direction=1)


def test_wrong_or_missing_camera_review_cannot_release(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    run = tmp_path/'cycle'
    api.advance(run, turn_session=turn, vertical_session=vertical, distance_m=.04)
    supplied = review(before); supplied['reviewed_cameras'] = ['side']
    with pytest.raises(ValueError, match='all-camera'):
        api.advance(run, release_review=supplied)
    assert calls == ['source']


def test_interrupted_release_retains_intent_and_never_replays(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    run = tmp_path/'cycle'
    api.advance(run, turn_session=turn, vertical_session=vertical, distance_m=.04)
    def crash(*a, **k): raise KeyboardInterrupt
    monkeypatch.setattr(api, 'release', crash)
    with pytest.raises(KeyboardInterrupt): api.advance(run, release_review=review(before))
    assert api.read(run/'cycle.json')['inflight']['stage'] == 'release'
    with pytest.raises(RuntimeError, match='unresolved'): api.advance(run, release_review=review(before))


def test_crash_after_receipt_before_transition_never_replays(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    run = tmp_path/'cycle'
    api.advance(run, turn_session=turn, vertical_session=vertical, distance_m=.04)
    save = api.save
    def crash(path, value):
        if value.get('status') == 'needs_empty_review' and 'inflight' not in value:
            raise KeyboardInterrupt
        save(path, value)
    monkeypatch.setattr(api, 'save', crash)
    with pytest.raises(KeyboardInterrupt): api.advance(run, release_review=review(before))
    assert api.read(run/'cycle.json')['inflight']['stage'] == 'release'
    with pytest.raises(RuntimeError, match='unresolved'): api.advance(run)
    assert calls.count('release') == 1


def test_release_fault_never_runs_empty_motion(tmp_path, monkeypatch):
    turn, vertical, calls, before, released = setup(tmp_path, monkeypatch)
    monkeypatch.setattr(api, 'release', lambda *a: dict(error='native stop', after=dict(gripper_ratio=.7), multiview=released))
    result = api.advance(tmp_path/'cycle', turn_session=turn, vertical_session=vertical,
        distance_m=.04, reviewer=lambda stage, evidence: review(evidence, stage == 'empty'))
    assert result['status'] == 'release_failed' and calls == ['source']


def test_pending_body_credit_blocks_release_without_review(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    data = api.read(turn); data['journey_pending'] = {'receipt':'pending'}; api.save(turn,data)
    def no_credit(*a): raise ValueError('exact body review missing')
    monkeypatch.setattr(api.turning, 'record_reviewed', no_credit)
    with pytest.raises(ValueError, match='body review'):
        api.advance(tmp_path/'cycle', turn_session=turn, vertical_session=vertical,
                    distance_m=.04, release_review=review(before))
    assert calls == ['source']


def test_different_arm_sessions_refused_before_motion(tmp_path, monkeypatch):
    turn, vertical, calls, _, _ = setup(tmp_path, monkeypatch)
    data=api.read(vertical); data['config']['arm']='other'; api.save(vertical,data)
    with pytest.raises(ValueError, match='same arm'):
        api.advance(tmp_path/'cycle', turn_session=turn, vertical_session=vertical, distance_m=.04)
    assert calls == []


def test_common_session_forwards_new_grasp_and_turn_inputs(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    common = tmp_path/'common.json'
    api.save(common, dict(turn_session=str(turn), vertical_session=str(vertical)))
    grasp = tmp_path/'new-grasp.json'
    api.save(grasp, dict(arm='test-arm', camera='side'))
    def execute(session, **options):
        calls.append(options)
        return dict(capture=before, rotation=dict(achieved_deg=15.8))
    monkeypatch.setattr(api.turning, 'turn', execute)
    result = api.advance(tmp_path/'cycle', session=common, angle_deg=16,
        turn_review='actual.json', grasp=grasp, views='fresh.json',
        attachment_motion='attachment.json', contact_labels=['reviewed-object'], distance_m=.04)
    assert result['status'] == 'needs_support_review'
    assert calls[0]['angle_deg'] == 16 and calls[0]['grasp'] == str(grasp)
    assert calls[0]['views'] == 'fresh.json'
    assert calls[0]['attachment_motion'] == 'attachment.json'
    assert calls[0]['contact_labels'] == ['reviewed-object']
    assert result['stages']['source']['result']['rotation']['achieved_deg'] == 15.8
    assert result['elapsed_wall_s'] >= 0


def test_pending_credit_is_recorded_before_release(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    state = api.read(turn); state['journey_pending'] = {'receipt':'pending'}; api.save(turn,state)
    def credit(session, path):
        assert api.read(path)['journey_credit']['receipt'] == 'pending'
        calls.append('credit')
        return dict(journey=dict(verified=True))
    monkeypatch.setattr(api.turning, 'record_reviewed', credit)
    supplied = review(before); supplied['journey_credit'] = dict(receipt='pending')
    result = api.advance(tmp_path/'cycle', turn_session=turn, vertical_session=vertical,
        distance_m=.04, release_review=supplied)
    assert calls == ['source', 'credit', 'release']
    assert result['stages']['accounting']['result']['journey']['verified']
    assert result['stages']['accounting']['elapsed_s'] >= 0


def test_stale_images_cannot_release(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    path = api.snapshot(before)['source']
    views = api.read(path); views['frames'][0]['frame_unix_s'] -= 121; api.save(path, views)
    with pytest.raises(ValueError, match='Fresh stationary'):
        api.advance(tmp_path/'cycle', turn_session=turn, vertical_session=vertical,
            distance_m=.04, release_review=review(before))
    assert calls == ['source']


def test_already_empty_open_confirmation_skips_endpoint_command(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    path = api.snapshot(before)['source']
    views = api.read(path); views['after']['gripper_ratio'] = .98
    views['snapshot'] = api.snapshot(before); api.save(path, views)
    def actual_review(stage, evidence):
        supplied = review(evidence, stage == 'empty')
        supplied['empty_gripper'] = True
        return supplied
    result = api.advance(tmp_path/'cycle', turn_session=turn, vertical_session=vertical,
        distance_m=.04, reviewer=actual_review)
    assert result['stages']['release']['result']['status'] == 'already_open_verified'
    assert calls[0] == 'source' and len(calls) == 2 and calls[1][0] == 'move'


def test_open_aperture_alone_does_not_skip_release(tmp_path, monkeypatch):
    turn, vertical, calls, before, _ = setup(tmp_path, monkeypatch)
    path = api.snapshot(before)['source']
    views = api.read(path); views['after']['gripper_ratio'] = .98; api.save(path, views)
    api.advance(tmp_path/'cycle', turn_session=turn, vertical_session=vertical,
        distance_m=.04, release_review=review(before))
    assert calls == ['source', 'release']


def test_refresh_review_boundary_keeps_motion_receipt(tmp_path,monkeypatch):
    turn,vertical,calls,before,released=setup(tmp_path,monkeypatch);run=tmp_path/'cycle'
    initial=api.advance(run,turn_session=turn,vertical_session=vertical,distance_m=.04)
    monkeypatch.setattr(api.turning,'observe',lambda *a,**k:dict(capture=released))
    refreshed=api.advance(run,refresh=True)
    assert refreshed['stages']==initial['stages'] and calls==['source']
    api.advance(run,release_review=review(released))
    assert calls==['source','release']
