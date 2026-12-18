"""Ensure an empty rewind uses actual loaded travel,2026-10-22."""
import pytest
import json
from pathlib import Path
from types import SimpleNamespace
from prepare_next_grasp import rewind_angle, prepare


def test_uses_partial_measurement_not_request():
    receipt=dict(motion_attempted=True,profile_restored=True,requested_angle_deg=60,
                 refusal_report={'achieved_angle_deg':28.208})
    assert rewind_angle(receipt)==-28.208
    receipt['counts_as_bottle_rotation']=False
    with pytest.raises(ValueError):rewind_angle(receipt)


@pytest.mark.parametrize('angle',[None,float('nan'),float('inf'),0,61])
def test_bad_measurement_cannot_move(angle):
    with pytest.raises(ValueError):rewind_angle(dict(motion_attempted=True,profile_restored=True,
                                                   result={'achieved_angle_deg':angle}))


def test_interrupted_reset_never_approaches(tmp_path,monkeypatch):
    config=tmp_path/'config.json';config.write_text(json.dumps(dict(hub_root='hub',arm='arm',camera='side',margin_review='Reviewed')))
    turn=tmp_path/'turn.json';turn.write_text(json.dumps(dict(motion_attempted=True,profile_restored=True,result={'achieved_angle_deg':28})))
    calls=[]
    review=tmp_path/'review.json';review.write_text('{}')
    def runner(command,**kw):
        calls.append(command)
        path=Path(command[command.index('--output')+1]);path.mkdir()
        (path/'report.json').write_text(json.dumps(dict(profile_restored=True,error='Precision stop',result={'reached':False})))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr('prepare_next_grasp.subprocess.run',runner)
    result=prepare(config=config,turn_receipt=turn,release='release',views='views',review=review,reference='reference',output=tmp_path/'run')
    assert len(calls)==1 and result['status']=='reset_requires_review'
    assert not result.get('snapshot')


def test_reviewed_offset_is_forwarded_after_successful_reset(tmp_path,monkeypatch):
    config=tmp_path/'config.json';config.write_text(json.dumps(dict(hub_root='hub',arm='arm',camera='side',
        margin_review='Reviewed',approach_review='Actual scene',fixture_boxes=[],vertical_offset_m=-.01)))
    turn=tmp_path/'turn.json';turn.write_text(json.dumps(dict(motion_attempted=True,profile_restored=True,result={'achieved_angle_deg':28})))
    review=tmp_path/'review.json';review.write_text('{}');calls=[]
    def runner(command,**kw):
        calls.append(command);path=Path(command[command.index('--output')+1]);path.mkdir()
        (path/'report.json').write_text(json.dumps(dict(profile_restored=True,result={'reached':True},status='needs_image_review',snapshot={'source':'after.json'})))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr('prepare_next_grasp.subprocess.run',runner)
    result=prepare(config=config,turn_receipt=turn,release='release',views='views',review=review,reference='reference',output=tmp_path/'run')
    assert len(calls)==2 and calls[1][calls[1].index('--vertical-offset-m')+1]=='-0.01'
    assert result['snapshot']['source']=='after.json'


@pytest.mark.parametrize('offset',[float('nan'),.081])
def test_invalid_offset_refused_before_any_reset(tmp_path,offset):
    config=tmp_path/'config.json';config.write_text(json.dumps({'vertical_offset_m':offset}))
    with pytest.raises(ValueError,match='offset'):
        prepare(config=config,turn_receipt='absent',release='absent',views='absent',review='absent',reference='absent',output=tmp_path/'run')
