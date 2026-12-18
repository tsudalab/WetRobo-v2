"""No-arm correction handoff preserves lower failures and does not retry."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent))
import grasp_from_above as grasp


@pytest.mark.parametrize('dispatched,status',[(False,'no_roll_candidate'),(True,'motion_incomplete'),(True,'measured_after_motion')])
@pytest.mark.parametrize('detail_box', [None, [10,20,40,60]])
def test_existing_correction_receipt_forwarded_once(monkeypatch,tmp_path,dispatched,status,detail_box):
    adapter=object(); selector=object(); calls=[]
    lower={'status':status,'dispatch_attempted':dispatched,
           'motion':{'reached':status=='measured_after_motion','actual_angle_deg':12.}}
    def correct(a,s,o,**kw):
        calls.append((a,s,o,kw));return lower
    monkeypatch.setattr(grasp,'align_face_to_fingers',correct)
    result=grasp.run_face_correction(adapter,selector,tmp_path,detail_box=detail_box,detail_scale=3)
    expected={'execute':True}
    if detail_box is not None:
        expected.update(detail_box=detail_box,detail_scale=3)
    assert calls==[(adapter,selector,tmp_path,expected)]
    assert result['composition'] is lower
    assert result['hardware_motion']==dispatched
    assert result['reached']==lower['motion']['reached']
    assert 'grasp_confirmed' not in result
