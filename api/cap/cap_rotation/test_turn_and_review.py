"""Verify single dispatch and honest combined partial/failure evidence offline."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
import turn_and_review as api


def setup_session(tmp_path):
    config=dict(hub_root='/hub',precision_policy='precision.json',
        pointing_tolerance_deg=12,pointing_review='reviewed trial',
        planning_margin_m=.01,margin_review='actual scene',max_angle_deg=54,
        range_review='reviewed bounded range')
    state=dict(grasp='grasp.json',views='before.json',previous_turn='prior.json')
    session=tmp_path/'session.json';api.save(session,dict(config=config,state=state))
    review=tmp_path/'review.json';api.save(review,dict(views='before.json'))
    return session,review


def test_maximum_goal_forwards_speed_policy_without_literal_angle(tmp_path):
    session, review = setup_session(tmp_path)
    data = api.read(session)
    data['config'].update(segment_duration_s=1, endpoint_tolerance_deg=1,
                          endpoint_review='locked cap trial', max_corrections=0)
    command = api.build_command(data['config'], data['state'], None, review,
                                tmp_path/'out', maximum_direction=-1)
    assert '--angle-deg' not in command
    for key, value in {'maximum-direction':'-1', 'segment-duration-s':'1',
                       'endpoint-tolerance-deg':'1', 'max-corrections':'0'}.items():
        assert command[command.index('--'+key)+1] == value
    with pytest.raises(ValueError, match='Choose'):
        api.build_command(data['config'], data['state'], 30, review,
                          tmp_path/'out', maximum_direction=-1)


def test_partial_keeps_capture_and_actual_angle(tmp_path,monkeypatch):
    session,review=setup_session(tmp_path);calls=[];out=tmp_path/'turn'
    def run(command,**kwargs):
        calls.append(command);out.mkdir()
        api.save(out/'report.json',dict(motion_attempted=True,profile_restored=True,
            requested_angle_deg=-30,error='held_joint_drift',
            refusal_report=dict(achieved_angle_deg=-17,remaining_angle_deg=-13,
                reached=False,failed_criteria=['held_joint_drift']),
            multiview=dict(stationary=True,snapshot=dict(source='after.json',url='image'),
                frames=[dict(camera='side',url='side-image')]),after=dict(gripper_ratio=.6)))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(api.subprocess,'run',run)
    result=api.turn(session,angle_deg=-30,review=review,output=out)
    assert len(calls)==1
    assert result['rotation']['achieved_deg']==-17
    assert result['rotation']['reached'] is False
    assert result['capture']['status']=='captured'
    assert result['bottle_rotation_verified'] is False
    assert api.read(session)['state']['previous_turn']==str(out/'report.json')
    assert api.read(session)['state']['views']=='after.json'
    assert '--planning-margin-m' in calls[0]


def test_unresolved_dispatch_never_replays(tmp_path,monkeypatch):
    session,review=setup_session(tmp_path)
    data=api.read(session);data['inflight']={'output':'unknown'};api.save(session,data)
    monkeypatch.setattr(api.subprocess,'run',lambda *a,**k:pytest.fail('redispatched'))
    with pytest.raises(RuntimeError,match='unresolved'):
        api.turn(session,angle_deg=-30,review=review)


def test_process_interruption_retains_dispatch_marker(tmp_path,monkeypatch):
    session,review=setup_session(tmp_path)
    def interrupted(*args,**kwargs):raise KeyboardInterrupt
    monkeypatch.setattr(api.subprocess,'run',interrupted)
    with pytest.raises(KeyboardInterrupt):
        api.turn(session,angle_deg=-30,review=review,output=tmp_path/'turn')
    assert api.read(session)['inflight']


def test_log_collision_does_not_claim_dispatch(tmp_path,monkeypatch):
    session,review=setup_session(tmp_path)
    (tmp_path/'turn.log').write_text('existing evidence')
    monkeypatch.setattr(api.subprocess,'run',lambda *a,**k:pytest.fail('dispatched'))
    with pytest.raises(FileExistsError):
        api.turn(session,angle_deg=20,review=review,output=tmp_path/'turn')
    assert 'inflight' not in api.read(session)
    assert (tmp_path/'turn.log').read_text()=='existing evidence'


def test_capture_failure_preserves_rotation_failure(tmp_path):
    result=api.summarize(dict(motion_attempted=True,error='native tracking fault',
        refusal_report=dict(achieved_angle_deg=-2,reached=False),
        multiview_error='camera unavailable'),'receipt')
    assert result['rotation']['error']=='native tracking fault'
    assert result['capture']['status']=='unavailable'
    assert result['capture']['error']=='camera unavailable'
    assert not result['rotation']['reached']


def test_late_sweep_refusal_overrides_initial_pass():
    result=api.summarize(dict(refusal_report=dict(
        plan=dict(ok=True,sweep=dict(ok=True)),
        scene_refreshes=[dict(sweep=dict(ok=False,margin_m=.01,
            segments=[dict(min_clearance_m=.01078)],refusal_evidence=dict(video_url='refusal.mp4')))])), 'receipt')
    assert result['path']['initial_ok'] is True
    assert result['path']['ok'] is False
    assert result['path']['minimum_clearance_m']==.01078
    assert result['path']['refusal_evidence']['video_url']=='refusal.mp4'


def test_mismatched_review_never_dispatches(tmp_path,monkeypatch):
    session,review=setup_session(tmp_path);api.save(review,dict(views='old.json'))
    monkeypatch.setattr(api.subprocess,'run',lambda *a,**k:pytest.fail('dispatched'))
    with pytest.raises(ValueError,match='exact current'):
        api.turn(session,angle_deg=15,review=review)


def test_native_failure_history_not_hidden_by_wrapper(tmp_path):
    session,review=setup_session(tmp_path);data=api.read(session)
    data['state']['contact_labels']=['visually_reviewed_self_part']
    command=api.build_command(data['config'],data['state'],20,review,tmp_path/'out')
    assert command[command.index('--previous-turn')+1]=='prior.json'
    assert '--bind-reviewed-interpretation' in command
    assert '--execute-authorized-trial' in command
    assert command[command.index('--contact-label')+1]=='visually_reviewed_self_part'


def test_pre_dispatch_refusal_captures_without_retry_or_fake_history(tmp_path,monkeypatch):
    session,review=setup_session(tmp_path);calls=[]
    def refused(command,**kwargs):
        calls.append(command)
        kwargs['stdout'].write('RuntimeError: stale review\n');kwargs['stdout'].flush()
        return SimpleNamespace(returncode=1)
    def capture(config,state,output):
        output.mkdir(parents=True)
        return dict(stationary=True,snapshot=dict(source='fresh.json',url='fresh-image'))
    monkeypatch.setattr(api.subprocess,'run',refused)
    monkeypatch.setattr(api,'capture_current',capture)
    result=api.turn(session,angle_deg=-30,review=review,output=tmp_path/'turn')
    assert len(calls)==1
    assert not result['rotation']['attempted']
    assert result['rotation']['requested_deg']==-30
    assert result['rotation']['error']=='RuntimeError: stale review'
    assert result['capture']['status']=='captured'
    assert api.read(session)['state']['previous_turn']=='prior.json'
    assert api.read(session)['state']['views']=='fresh.json'


def test_turn_and_journey_return_one_result_without_auto_credit(tmp_path, monkeypatch):
    session, review = setup_session(tmp_path)
    manifest = tmp_path/'journey.json'
    api.save(manifest, dict(outbound_sign=-1, endpoint_tolerance_deg=.5, strokes=[]))
    data = api.read(session)
    data['config']['journey'] = str(manifest)
    api.save(session, data)
    out = tmp_path/'turn'
    def run(command, **kwargs):
        out.mkdir()
        api.save(out/'report.json', dict(motion_attempted=True, profile_restored=True,
            requested_angle_deg=-30, result=dict(achieved_angle_deg=-29.7, reached=True),
            multiview=dict(snapshot=dict(source='after.json', url='combined-image'),
                           frames=[dict(camera=k, url=k) for k in ['side', 'head', 'realsense']])))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(api.subprocess, 'run', run)
    result = api.turn(session, angle_deg=-30, review=review, output=out)
    assert result['rotation']['achieved_deg'] == -29.7
    assert len(result['capture']['cameras']) == 3
    assert result['journey']['verified']['totals_deg']['outbound'] == 0
    assert result['journey']['pending']['receipt'] == str(out/'report.json')
    assert api.read(session)['journey_pending'] == result['journey']['pending']
    assert api.read(out/'combined-result.json') == result
