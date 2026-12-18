"""Ensure ordered travel accounting cannot claim720 from small alternations."""
import json
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).parent))
from rotation_journey import summarize


def spec(tmp_path,angles,legs=None):
    rows=[]
    for i,angle in enumerate(angles):
        path=tmp_path/f'{i}.json'
        path.write_text(json.dumps({'motion_attempted':True,'profile_restored':True,
            'refusal_report':{'achieved_angle_deg':angle,'reached':False}}))
        rows.append({'receipt':str(path),'leg':legs[i] if legs else 'outbound',
                     'body_corotation_reviewed':True,'image_evidence':'Reviewed body label'})
    return {'outbound_sign':-1,'endpoint_tolerance_deg':.5,'strokes':rows}


def test_partial_strokes_count_actual(tmp_path):
    result=summarize(spec(tmp_path,[-28.025,-29.472]))
    assert result['totals_deg']['outbound']==pytest.approx(57.497)
    assert not result['complete']


def test_small_alternating_strokes_do_not_count_as_full_outbound(tmp_path):
    with pytest.raises(ValueError,match='before outbound360'):
        summarize(spec(tmp_path,[-30,30],['outbound','return']))


def test_ordered_full_out_and_back(tmp_path):
    result=summarize(spec(tmp_path,[-60]*6+[60]*6,['outbound']*6+['return']*6))
    assert result['complete']


def test_empty_reset_not_counted(tmp_path):
    task=spec(tmp_path,[-30]);path=Path(task['strokes'][0]['receipt'])
    row=json.loads(path.read_text());row['counts_as_bottle_rotation']=False
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError,match='Empty reset'):summarize(task)


def test_duplicate_receipt_rejected(tmp_path):
    task=spec(tmp_path,[-30]);task['strokes']*=2
    with pytest.raises(ValueError,match='Duplicate'):summarize(task)


def test_reverse_outbound_stroke_rejected(tmp_path):
    with pytest.raises(ValueError,match='Opposite'):summarize(spec(tmp_path,[30]))


def test_one_way360_does_not_require_return(tmp_path):
    task=spec(tmp_path,[-60]*6);task['legs']=['outbound']
    result=summarize(task)
    assert result['complete'] and result['totals_deg']=={'outbound':360}


def test_one_way_rejects_reverse_leg(tmp_path):
    task=spec(tmp_path,[-360,30],['outbound','return']);task['legs']=['outbound']
    with pytest.raises(ValueError,match='order'):summarize(task)
