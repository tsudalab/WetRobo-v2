"""Offline public-adapter behavior tests; no hardware imports or robot commands."""
import copy
import sys
from pathlib import Path
from contextlib import contextmanager
import pytest
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from contact_policy import decide_contact_motion, move_with_contact_monitor


def review():
    return dict(authorization_source='standing operator policy',fresh_evidence=True,
                pose_matches=True,valid_pose=True,inside_workspace=True,guards_available=True,
                distance_m=.03,max_distance_m=.05,geometry_reasons=['tool_obstacle_clearance'],
                blockers=[dict(object_id='fixture',kind='large_fixed_fixture',reviewed=True)])


@pytest.mark.parametrize('kind',['large_fixed_fixture','grasp_target'])
def test_intended_contact_proceeds(kind):
    r=review();r['blockers'][0]['kind']=kind
    d=decide_contact_motion(r)
    assert d['action']=='proceed_with_load_monitor'
    assert not d['grasp_confirmed'] and not d['support_confirmed']


@pytest.mark.parametrize('change',[
    {'target_displaced':True},{'fresh_evidence':False},{'pose_matches':False},
    {'valid_pose':False},{'inside_workspace':False},{'guards_available':False},
    {'stop_requested':True},{'load_event':True},{'guard_fault':True},
    {'geometry_reasons':['intermediate_flange_outside_workspace']},
    {'blockers':[]},{'authorization_source':''},{'distance_m':.06},
    {'blockers':[dict(object_id='other',kind='unknown',reviewed=True)]},
])
def test_changed_or_unreviewed_evidence_never_moves(change):
    r=review();r.update(change)
    arm=FakeArm()
    with pytest.raises(ValueError):
        move_with_contact_monitor(arm,delta_m=[.03,0,0],tool_axis=[0,0,1],review=r)
    assert arm.calls==[]


class FakeArm:
    def __init__(self,fail=False):self.calls=[];self.fail=fail
    @contextmanager
    def tabletop_contact(self,phase):
        self.calls.append(('monitor',phase));yield self
    def report(self):return {'fault':'contact-load stop' if self.fail else None}
    def move_by(self,**kw):
        self.calls.append(('move',kw))
        if self.fail:raise RuntimeError('contact-load stop')
        return {'within_tolerance':True}
    def hold(self):self.calls.append(('hold',))


@pytest.mark.parametrize('fail',[False,True])
def test_one_public_move_always_holds_and_never_retries(fail):
    arm=FakeArm(fail)
    r=move_with_contact_monitor(arm,delta_m=[.03,0,0],tool_axis=[0,0,1],review=review())
    assert [c[0] for c in arm.calls]==['monitor','move','hold']
    assert arm.calls[1][1]['passes']==1
    assert r['next_action']==('inspect_stop' if fail else 'capture_and_review')


def test_changed_displacement_rejected():
    arm=FakeArm()
    with pytest.raises(ValueError):
        move_with_contact_monitor(arm,delta_m=[.04,0,0],tool_axis=[0,0,1],review=review())
    assert not arm.calls
