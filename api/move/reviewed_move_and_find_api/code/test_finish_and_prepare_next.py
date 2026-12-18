"""Verify receipt handoff, review boundaries and no uncertain physical replay."""
import copy
from pathlib import Path
import pytest
import finish_and_prepare_next as api


def setup(tmp_path, monkeypatch, status='needs_final_image_review'):
    session=tmp_path/'session.json'
    api.save(session,dict(regrasp_config='policy.json',reference='reference'))
    child=dict(status=status,snapshot={'source':'empty.json'},stages={'cycle':{'result':{'stages':{
        'source':{'result':{'receipt':'turn.json'}},
        'release':{'result':{'receipt':'release.json'}},'empty_move':{'result':{}}}}}})
    calls=[]
    def grasp(*args,**kwargs):
        calls.append(('cycle',kwargs));return copy.deepcopy(child)
    def find(output,**kwargs):
        output=Path(output);output.mkdir(parents=True,exist_ok=True)
        calls.append(('find',kwargs))
        if not (output/'report.json').exists():
            api.save(output/'report.json',dict(config=kwargs))
        return dict(status='needs_image_review' if kwargs.get('review') else 'needs_mask_review',
                    snapshot={'source':'approach.json' if kwargs.get('review') else 'masks.json'},
                    measured={'example_angle':-40})
    monkeypatch.setattr(api.grasp,'advance',grasp)
    monkeypatch.setattr(api.finder,'advance',find)
    return tmp_path/'run',session,child,calls


def test_handoff_review_and_completion_once(tmp_path,monkeypatch):
    run,session,child,calls=setup(tmp_path,monkeypatch)
    result=api.advance(run,session=session,cycle_run='previous')
    assert result['next_requirement']=='needs_mask_review'
    assert calls[-1][1]['turn_receipt']=='turn.json'
    assert calls[-1][1]['release']=='release.json'
    result=api.advance(run,mask_review='actual.json')
    assert result['status']=='needs_image_review'
    assert result['snapshot']['source']=='approach.json'
    assert result['stages']['find']['result']['measured']['example_angle']==-40
    assert result['stages']['cycle']['elapsed_s']>=0
    api.advance(run)
    assert [x[0] for x in calls]==['cycle','find','find']


def test_pending_empty_review_does_not_start_preparation(tmp_path,monkeypatch):
    run,session,child,calls=setup(tmp_path,monkeypatch,'needs_empty_review')
    result=api.advance(run,session=session,cycle_run='previous')
    assert result['status']=='finish_cycle' and len(calls)==1
    child['status']='needs_final_image_review'
    api.advance(run,empty_review='actual.json')
    assert [x[0] for x in calls]==['cycle','cycle','find']


def test_observe_retains_existing_review_boundary(tmp_path,monkeypatch):
    run,session,child,calls=setup(tmp_path,monkeypatch)
    api.advance(run,session=session,cycle_run='previous',observe=True)
    assert len(calls)==1
    api.advance(run)
    api.advance(run,observe=True)
    assert calls[-1][1]['refresh'] is True


@pytest.mark.parametrize('fault',['turn','release','angle'])
def test_existing_preparation_cannot_switch_receipts(tmp_path,monkeypatch,fault):
    run,session,child,calls=setup(tmp_path,monkeypatch)
    existing=tmp_path/'existing'
    existing.mkdir()
    config=dict(config='policy.json',turn_receipt='turn.json',release='release.json',reference='reference',reset_angle_deg=-40)
    if fault=='angle':config['reset_angle_deg']=-50
    else:config['turn_receipt' if fault=='turn' else 'release']='wrong.json'
    api.save(existing/'report.json',dict(config=config))
    with pytest.raises(ValueError,match='Existing preparation'):
        api.advance(run,session=session,cycle_run='previous',preparation_run=existing,reset_angle_deg=-40)
    assert [x[0] for x in calls]==['cycle']


def test_uncertain_dispatch_cannot_replay(tmp_path,monkeypatch):
    run,session,child,calls=setup(tmp_path,monkeypatch)
    def crash(*args,**kwargs):
        calls.append(('crashed',{}));raise KeyboardInterrupt
    monkeypatch.setattr(api.grasp,'advance',crash)
    with pytest.raises(KeyboardInterrupt):api.advance(run,session=session,cycle_run='previous')
    with pytest.raises(RuntimeError,match='Unresolved'):api.advance(run)
    assert len(calls)==1


def test_future_mask_review_cannot_preapprove_empty_motion(tmp_path,monkeypatch):
    run,session,child,calls=setup(tmp_path,monkeypatch)
    with pytest.raises(ValueError,match='Future mask'):
        api.advance(run,session=session,cycle_run='previous',empty_review='empty',mask_review='future')
    assert not calls
