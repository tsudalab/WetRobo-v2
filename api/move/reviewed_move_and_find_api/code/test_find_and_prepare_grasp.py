"""Composition gates: mask evidence, fresh pose and uncertain-dispatch recovery."""
import pytest
import find_and_prepare_grasp as api


def setup(tmp_path,monkeypatch):
    config=tmp_path/'config.json';api.save(config,{'arm':'test'})
    views=tmp_path/'views.json';api.save(views,{})
    calls=[]
    monkeypatch.setattr(api,'detect',lambda *args:dict(parts=[dict(name='finger',result={'found':[{}]})],
        views=str(views),snapshot={'source':str(views)},created_s=api.time.time()))
    monkeypatch.setattr(api,'check_current',lambda *args,**kwargs:None)
    def prepare(**kwargs):
        calls.append(kwargs);return dict(status='needs_image_review',snapshot={'source':'after.json'})
    monkeypatch.setattr(api.preparation,'prepare',prepare)
    output=tmp_path/'run'
    api.advance(output,config=config,turn_receipt='turn.json',release='release.json',reference='reference')
    review=dict(detection_report=str(output/'report.json'),views=str(views),
        self_parts={'finger':dict(robot_part=True,mask_reviewed=True,evidence='Actual mask')})
    return output,review,calls


def test_no_motion_until_bound_review_then_handoff_once(tmp_path,monkeypatch):
    output,review,calls=setup(tmp_path,monkeypatch)
    assert not calls
    result=api.advance(output,review=review)
    assert calls[0]['views']==review['views'] and result['snapshot']['source']=='after.json'
    api.advance(output)
    assert len(calls)==1


@pytest.mark.parametrize('fault',['source','label','judgement','expired','pose'])
def test_invalid_evidence_never_dispatches(tmp_path,monkeypatch,fault):
    output,review,calls=setup(tmp_path,monkeypatch)
    if fault=='source':review['views']='other.json'
    if fault=='label':review['self_parts']['unknown']=review['self_parts']['finger']
    if fault=='judgement':review['self_parts']['finger']['mask_reviewed']=False
    if fault=='expired':
        data=api.read(output/'report.json');data['stages']['find']['result']['created_s']-=121;api.save(output/'report.json',data)
    if fault=='pose':
        def changed(*args,**kwargs):raise RuntimeError('Changed pose')
        monkeypatch.setattr(api,'check_current',changed)
    with pytest.raises((ValueError,RuntimeError)):api.advance(output,review=review)
    assert not calls


def test_uncertain_preparation_is_never_replayed(tmp_path,monkeypatch):
    output,review,calls=setup(tmp_path,monkeypatch)
    def crash(**kwargs):raise KeyboardInterrupt
    monkeypatch.setattr(api.preparation,'prepare',crash)
    with pytest.raises(KeyboardInterrupt):api.advance(output,review=review)
    with pytest.raises(RuntimeError,match='Unresolved'):api.advance(output,review=review)
