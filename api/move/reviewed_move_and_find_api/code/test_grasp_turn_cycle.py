"""Offline composition checks: no unreviewed turn and no repeated closure."""
from pathlib import Path
import pytest
import grasp_turn_cycle as api


@pytest.mark.parametrize('gap,status,expected',[(.0014,'closed_unverified','needs_recovery_review'),
    (.62,'closed_unverified','needs_turn_review'),(.0014,'closure_interrupted','closure_requires_review')])
def test_measured_empty_composition_reuses_recovery_without_reclosing(tmp_path,monkeypatch,gap,status,expected):
    import sys,types
    grasp=tmp_path/'grasp';grasp.mkdir();api.save(grasp/'receipt.json',dict(arm='test',camera='side'))
    config=tmp_path/'config.json';api.save(config,dict(arm='test',camera='side',hub_root='/hub'))
    calls=[]
    def close(*args):
        calls.append('close')
        return dict(result=dict(status=status,close=dict(after=dict(gripper_ratio=gap),empty_closed_ratio=.0014)))
    def recover(*args):
        calls.append('recover')
        if len(args)==2:return dict(status='needs_review',evidence=dict(snapshot={'source':'empty.json'}))
        return dict(status='needs_grasp_review',after_views=dict(snapshot={'source':'after.json'}))
    monkeypatch.setattr(api,'close_grasp',close)
    monkeypatch.setitem(sys.modules,'recover_empty_close',types.SimpleNamespace(recover=recover))
    run=tmp_path/'combined'
    r=api.close_and_prepare_recovery(run,config=config,grasp_run=grasp,contact_review='actual.json')
    assert r['status']==expected
    api.close_and_prepare_recovery(run,config=config)
    assert calls.count('close')==1
    if expected=='needs_recovery_review':
        with pytest.raises(ValueError,match='config must match'):
            api.close_and_prepare_recovery(run,config=tmp_path/'other.json',observe=True)
        assert calls==['close','recover']
        r=api.close_and_prepare_recovery(run,config=config,recovery_review='review.json',depth_m=.015)
        assert r['status']=='needs_grasp_review' and calls==['close','recover','recover']
    else:assert calls==['close']


def setup(tmp_path,monkeypatch):
    grasp=tmp_path/'grasp';grasp.mkdir()
    api.save(grasp/'receipt.json',dict(arm='test',camera='side'))
    turn=tmp_path/'turn.json';api.save(turn,dict(config=dict(hub_root='/hub')))
    vertical=tmp_path/'vertical.json';api.save(vertical,dict(config=dict(arm='test',hub_root='/hub',camera='side')))
    session=tmp_path/'session.json';api.save(session,dict(turn_session=str(turn),vertical_session=str(vertical)))
    calls=[]
    def close(*a):
        calls.append('close')
        return dict(returncode=0,receipt=str(grasp/'receipt.json'),
            result=dict(status='closed_unverified'),snapshot=dict(source='fresh.json',url='image'))
    def cycle(*a,**k):
        calls.append(('cycle',k))
        return dict(status='needs_support_review',stages={'source':{'result':{'rotation':{'attempted':True,'profile_restored':True},'snapshot':{'source':'turned.json'}}}})
    monkeypatch.setattr(api,'close_grasp',close);monkeypatch.setattr(api.cycle,'advance',cycle)
    return session,grasp,calls


def test_closure_waits_for_actual_postclose_review(tmp_path,monkeypatch):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    result=api.advance(run,session=session,grasp_run=grasp,contact_review='contact.json')
    assert result['status']=='needs_turn_review' and calls==['close']
    result=api.advance(run,turn_review={'views':'fresh.json','evidence':'Actual current pads'})
    assert result['status']=='needs_support_review'
    assert calls[1][1]['grasp']==str(grasp/'receipt.json')
    assert calls[1][1]['views']=='fresh.json' and calls[1][1]['maximum_direction']==1
    api.advance(run)
    assert len(calls)==2


def test_cannot_pass_another_observation_as_postclose_review(tmp_path,monkeypatch):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    api.advance(run,session=session,grasp_run=grasp,contact_review='contact.json')
    with pytest.raises(ValueError,match='postclose'):
        api.advance(run,turn_review={'views':'old.json'})
    assert calls==['close']


def test_actual_callback_can_continue_in_same_call(tmp_path,monkeypatch):
    session,grasp,calls=setup(tmp_path,monkeypatch)
    result=api.advance(tmp_path/'run',session=session,grasp_run=grasp,contact_review='contact.json',
        angle_deg=8,reviewer=lambda stage,result:dict(views=result['snapshot']['source']))
    assert result['status']=='needs_support_review' and len(calls)==2
    assert calls[1][1]['angle_deg']==8 and calls[1][1]['maximum_direction'] is None


def test_uncertain_close_cannot_be_replayed(tmp_path,monkeypatch):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    def crash(*a):raise KeyboardInterrupt
    monkeypatch.setattr(api,'close_grasp',crash)
    with pytest.raises(KeyboardInterrupt):api.advance(run,session=session,grasp_run=grasp,contact_review='contact.json')
    with pytest.raises(RuntimeError,match='unresolved'):api.advance(run)


def test_failed_close_never_turns(tmp_path,monkeypatch):
    session,grasp,calls=setup(tmp_path,monkeypatch)
    monkeypatch.setattr(api,'close_grasp',lambda *a:dict(returncode=0,result=dict(status='closure_interrupted')))
    result=api.advance(tmp_path/'run',session=session,grasp_run=grasp,contact_review='contact.json',turn_review={'views':'fresh.json'})
    assert result['status']=='closure_requires_review' and not calls


def test_resume_cannot_change_goal(tmp_path,monkeypatch):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    api.advance(run,session=session,grasp_run=grasp,contact_review='contact.json')
    with pytest.raises(ValueError,match='Resume'):api.advance(run,angle_deg=30)


@pytest.mark.parametrize('options',[{'angle_deg':float('nan')},{'angle_deg':90},{'distance_m':.5}])
def test_invalid_goals_refused_before_closure(tmp_path,monkeypatch,options):
    session,grasp,calls=setup(tmp_path,monkeypatch)
    with pytest.raises(ValueError):
        api.advance(tmp_path/'run',session=session,grasp_run=grasp,contact_review='contact.json',**options)
    assert not calls


def test_reviewed_continuation_does_not_close_again(tmp_path,monkeypatch):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    api.advance(run,session=session,grasp_run=grasp,contact_review='contact.json',
                turn_review={'views':'fresh.json'})
    result=api.advance(run,continue_turn=True,angle_deg=20,turn_review={'views':'turned.json'})
    assert calls.count('close')==1 and len(calls)==3
    assert calls[-1][1]['grasp'] is None and calls[-1][1]['angle_deg']==20
    assert len(result['previous_cycles'])==1


def test_continuation_after_release_refused(tmp_path,monkeypatch):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    api.advance(run,session=session,grasp_run=grasp,contact_review='contact.json',turn_review={'views':'fresh.json'})
    data=api.read(run/'report.json');data['stages']['cycle']['result']['stages']['release']={};api.save(run/'report.json',data)
    with pytest.raises(RuntimeError,match='released'):
        api.advance(run,continue_turn=True,angle_deg=20,turn_review={'views':'turned.json'})
    assert len(calls)==2


def test_observe_keeps_capture_shape_and_never_closes_again(tmp_path,monkeypatch):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    api.advance(run,session=session,grasp_run=grasp,contact_review='contact.json')
    monkeypatch.setattr(api.cycle.turning,'observe',lambda *a,**k:dict(
        capture={'snapshot':{'source':'fresh-again.json','url':'image'}}))
    result=api.advance(run,observe=True)
    assert result['snapshot']['source']=='fresh-again.json' and calls==['close']


@pytest.mark.parametrize('changed',[False,True])
def test_recover_requires_identical_undispatched_child(tmp_path,monkeypatch,changed):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    api.advance(run,session=session,grasp_run=grasp,contact_review='contact.json',turn_review={'views':'fresh.json'})
    data=api.read(run/'report.json');data['inflight']='cycle';api.save(run/'report.json',data)
    child=data['stages']['cycle']['result'];(run/'cycle').mkdir()
    if changed:child['inflight']={'stage':'release'}
    api.save(run/'cycle/cycle.json',child)
    if changed:
        with pytest.raises(RuntimeError,match='Child changed'):api.advance(run,recover_preflight=True)
    else:
        result=api.advance(run,recover_preflight=True)
        assert not result.get('inflight') and result['recoveries']
    assert len(calls)==2


@pytest.mark.parametrize('passed',[True,False])
def test_current_views_compose_preparation_and_close(tmp_path,monkeypatch,passed):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    def prepare(config,output):
        calls.append(('prepare',config))
        return dict(returncode=0,result={'pointing':{'passed':passed}},snapshot={'source':'open.json'})
    monkeypatch.setattr(api,'prepare_grasp',prepare)
    result=api.advance(run,session=session,current_views='open.json',scene_review='Actual all-camera scene',
                       contact_review='contact.json',pointing_tolerance_deg=5,pointing_review='Reviewed')
    assert calls[0][0]=='prepare' and calls[0][1]['grasp_run']==str(run/'grasp')
    assert calls[0][1]['current_views']=='open.json'
    assert (calls[-1]=='close') is passed
    assert result['status']==('needs_turn_review' if passed else 'pose_requires_review')


@pytest.mark.parametrize('unsafe',[False,True])
def test_preparation_retry_requires_proved_no_motion_and_fresh_review(tmp_path,monkeypatch,unsafe):
    session,grasp,calls=setup(tmp_path,monkeypatch);run=tmp_path/'run'
    def prepare(config,output):
        p=Path(config['grasp_run']);p.mkdir();api.save(p/'receipt.json',dict(hardware_motion=unsafe))
        return dict(returncode=1,result={},snapshot=None)
    monkeypatch.setattr(api,'prepare_grasp',prepare)
    api.advance(run,session=session,current_views='old.json',scene_review='Actual',contact_review='contact.json')
    monkeypatch.setattr(api.cycle.turning,'observe',lambda *a,**k:dict(snapshot={'source':'fresh.json'}))
    api.advance(run,observe=True)
    contact=tmp_path/'contact.json';api.save(contact,dict(source_views='fresh.json'))
    monkeypatch.setattr(api,'prepare_grasp',lambda *args:dict(returncode=0,result={'pointing':{'passed':True}}))
    if unsafe:
        with pytest.raises(RuntimeError,match='no retry'):
            api.advance(run,retry_preparation=True,contact_review=contact,scene_review='Fresh actual')
        assert not calls
    else:
        result=api.advance(run,retry_preparation=True,contact_review=contact,scene_review='Fresh actual')
        assert calls==['close'] and result['config']['current_views']=='fresh.json'
        assert result['config']['grasp_run']==str(run/'grasp-retry-1')
        assert len(result['previous_preparations'])==1
