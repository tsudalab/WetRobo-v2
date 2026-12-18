"""No-arm move/detail composition preserves evidence and physical verdicts."""
import sys
from types import SimpleNamespace
import pytest
import reviewed_vertical_move as api


def test_current_snapshot_is_forwarded_without_motion(monkeypatch,tmp_path):
    source=tmp_path/'views.json'
    api.save(source,{'frames':[{'camera':'side','raw':'actual.png'}]})
    seen=[]
    def render(views,**options):
        seen.append((views,options))
        return {'image':'detail.png','source_sha256':'actualhash'}
    monkeypatch.setitem(sys.modules,'grasp_from_above',SimpleNamespace(render_review_detail=render))
    receipt={'status':'goal_unconfirmed','motion_commanded':True,
             'snapshot_stage':'after','snapshot':{'source':str(source)}}
    result=api.attach_review_detail(receipt,camera='side',box=[1,2,30,40],output=tmp_path/'detail')
    assert result is receipt and result['status']=='goal_unconfirmed'
    assert result['review_detail']['source_sha256']=='actualhash'
    assert seen[0][1]['camera']=='side' and seen[0][0]['frames'][0]['raw']=='actual.png'


@pytest.mark.parametrize('after',[True,False])
def test_missing_evidence_retains_original_status(tmp_path,after):
    receipt={'status':'motion_interrupted','motion_commanded':True,
             'snapshot_stage':'after' if after else 'before',
             'snapshot':{'source':str(tmp_path/'absent.json')}}
    result=api.attach_review_detail(receipt,camera='head',output=tmp_path/'detail')
    assert result['status']=='motion_interrupted'
    assert result['review_detail']['status']=='error'
    if not after:assert 'pre-motion' in result['review_detail']['error']
