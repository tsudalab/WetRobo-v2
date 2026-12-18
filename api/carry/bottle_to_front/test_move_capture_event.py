"""No-arm composition, crash and callback contracts for observed event recording."""
import json
from unittest.mock import Mock
import pytest
import move_reviewed as api


@pytest.fixture
def setup(monkeypatch, tmp_path):
    events=[]
    moved={'before':{'arm':'current_arm','gripper_ratio':.52},'motion_commanded':True,
           'status':'needs_image_review','stages':{'capture':{'report':{
               'snapshot':{'source':'actual/views/report.json','url':'actual.png'}}}}}
    def move(**kwargs):
        events.append('move');return moved
    move_mock=Mock(side_effect=move)
    mark=Mock(side_effect=lambda *args,**kwargs:events.append('mark') or {'clip':'queued'})
    monkeypatch.setattr(api,'move_path_and_capture',move_mock)
    monkeypatch.setattr(api,'_event_api',lambda root:(mark,['success','collision'],'runtime_member'))
    review={'views':'actual/views/report.json','kind':'success','note':'actual flask retained',
            'observed_at_s':1234.5,'task':'test carry'}
    return tmp_path/'cycle',events,move_mock,mark,moved,review


def test_one_call_after_capture_callback_and_native_identity(setup):
    output,events,move,mark,moved,review=setup
    def reviewer(report):
        assert report['stages']['move_capture']['report'] is moved
        events.append('review');return review
    result=api.move_capture_and_mark_event(hub_root='hub',output=output,reviewer=reviewer,
        arm='current_arm',waypoint_deltas=[[.1,0,0]])
    assert events==['move','review','mark']
    assert result['status']=='reviewed'
    assert mark.call_args.kwargs['by']=='runtime_member'
    assert mark.call_args.kwargs['arm']=='current_arm'
    assert mark.call_args.kwargs['at']==1234.5


def test_pause_resume_and_repeated_resume_do_not_replay(setup):
    output,events,move,mark,moved,review=setup
    initial=api.move_capture_and_mark_event(hub_root='hub',output=output)
    assert initial['status']=='needs_event_review'
    for _ in range(2):
        result=api.move_capture_and_mark_event(hub_root='hub',output=output,resume=True,review=review)
    assert events==['move','mark']
    assert result['stages']['move_capture']['report']==moved


@pytest.mark.parametrize('failure',['reviewer','mark','move'])
def test_failures_keep_effects_and_never_repeat_uncertain_delivery(setup,failure):
    output,events,move,mark,moved,review=setup
    if failure=='move':move.side_effect=RuntimeError('interrupted dispatch')
    if failure=='mark':mark.side_effect=RuntimeError('reply lost after possible enqueue')
    def reviewer(report):
        if failure=='reviewer':raise RuntimeError('vision unavailable')
        return review
    result=api.move_capture_and_mark_event(hub_root='hub',output=output,reviewer=reviewer)
    expected={'move':'motion_outcome_unknown','mark':'event_outcome_unknown','reviewer':'review_error'}
    assert result['status']==expected[failure]
    api.move_capture_and_mark_event(hub_root='hub',output=output,resume=True,review=review)
    assert move.call_count==1
    assert mark.call_count==(0 if failure=='move' else 1)


def test_motion_fault_is_not_promoted_to_success_and_no_event_is_valid(setup):
    output,events,move,mark,moved,review=setup
    moved['status']='motion_error'
    review['kind']=None
    result=api.move_capture_and_mark_event(hub_root='hub',output=output,reviewer=lambda r:review)
    assert result['stages']['move_capture']['report']['status']=='motion_error'
    assert result['stages']['event']['status']=='not_needed'
    mark.assert_not_called()


def test_dry_run_and_premotion_event_do_not_mark(setup):
    output,events,move,mark,moved,review=setup
    with pytest.raises(ValueError,match='post-capture'):
        api.move_capture_and_mark_event(hub_root='hub',output=output,review=review)
    move.assert_not_called()
    moved['motion_commanded']=False
    result=api.move_capture_and_mark_event(hub_root='hub',output=output,reviewer=lambda r:review)
    assert result['status']=='no_motion'
    mark.assert_not_called()


def test_wrong_snapshot_review_does_not_emit_event(setup):
    output,events,move,mark,moved,review=setup
    review['views']='other/run/report.json'
    result=api.move_capture_and_mark_event(hub_root='hub',output=output,reviewer=lambda r:review)
    assert result['status']=='review_error'
    mark.assert_not_called()


@pytest.mark.parametrize('stage',['motion','event'])
def test_crash_marker_never_dispatches_again(setup,stage):
    output,events,move,mark,moved,review=setup
    output.mkdir()
    report={'status':stage+'_inflight','stages':{}}
    if stage=='event':report['stages']['event']={'status':'inflight'}
    (output/'report.json').write_text(json.dumps(report))
    api.move_capture_and_mark_event(hub_root='hub',output=output,resume=True,review=review)
    move.assert_not_called();mark.assert_not_called()


def test_concurrent_resume_cannot_enter_locked_cycle(setup):
    output,events,move,mark,moved,review=setup
    api.move_capture_and_mark_event(hub_root='hub',output=output)
    with (output/'event-cycle.lock').open('a') as lock:
        api.fcntl.flock(lock,api.fcntl.LOCK_EX|api.fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            api.move_capture_and_mark_event(hub_root='hub',output=output,resume=True,review=review)
    assert move.call_count==1
    mark.assert_not_called()
