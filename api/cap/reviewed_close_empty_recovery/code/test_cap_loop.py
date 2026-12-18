"""Offline behavior tests; simulated measurements never qualify this real bench."""
import copy
import json
import shutil
import time
from pathlib import Path
import pytest
import cap_loop as api


class FakeBackend:
    def __init__(self,hardware=False):
        self.policy=dict(direction=1,position_tolerance_m=.004,angle_tolerance_deg=1.,
                         axis_tolerance_deg=2.,aperture_tolerance=.02,max_cycles=10)
        self.hardware=hardware;self.roll=0.;self.pos=[0.,0.,0.];self.gap=.6
        self.calls=[];self.photos=[];self.fail=None;self.changed=False;self.context='bench-a'
    def binding(self):return self.context
    def setup(self):
        return dict(anchor_m=[0,0,0],hover_m=[0,0,.04],axis=[0,0,-1],
                    initial_roll_deg=0,roll_start_deg=0,roll_end_deg=60,closed_ratio=.6,hardware=self.hardware)
    def state(self):return dict(roll_deg=self.roll,ee_xyz_m=self.pos[:],gripper_ratio=self.gap)
    def assert_unchanged(self,state):
        if self.changed:raise RuntimeError('Pose changed')
    def validate_state(self,*args):pass
    def perform(self,name):
        self.calls.append(name)
        if self.fail==name:raise RuntimeError('native stop')
        if self.fail=='crash_'+name:raise KeyboardInterrupt()
        return dict(ok=True,hardware_motion=True)
    def turn_to_limit(self,angle):
        r=self.perform('turn');self.roll+=angle;return dict(r,achieved_angle_deg=angle)
    def release(self):
        r=self.perform('release');self.gap=.98;return r
    def lift(self,goal):
        r=self.perform('lift');self.pos=goal[:];return r
    def rewind_to_limit(self,angle):
        r=self.perform('rewind');self.roll+=angle;return dict(r,achieved_angle_deg=angle)
    def lower(self,goal):
        r=self.perform('lower');self.pos=goal[:];return r
    def regrasp(self):
        r=self.perform('close');self.gap=.6;return r
    def hold(self):self.calls.append('hold')
    def capture(self,path):
        self.photos.append(str(path))
        return dict(snapshot={'source':str(path/'report.json'),'url':'test-only'},cameras=['side','head','depth'],captured_s=time.time())


def actual(p):
    return dict(snapshot=p['evidence']['snapshot']['source'],reviewed_cameras=p['evidence']['cameras'],
                accepted=True,bottle_supported=True,sweep_clear=True,both_pads_on_cap=True,
                empty_gripper=True,scene_unchanged=True,evidence='SIMULATED review in an offline test')


def replay(tmp_path,name='run',hardware=False):
    b=FakeBackend(hardware);loop=api.CapLoop(b,tmp_path/name)
    loop.start(130);result=loop.run_to_angle(actual)
    return b,loop,result


def certificate(tmp_path):
    reports=[]
    for i in range(3):
        _,loop,_=replay(tmp_path,'evidence'+str(i),hardware=True);reports.append(loop.path)
    q=api.qualify(reports);path=tmp_path/'qualification.json';api.save(path,q)
    return path,reports


def test_fixed_interval_full_sequence_and_only_loaded_credit(tmp_path):
    b,loop,result=replay(tmp_path)
    assert result['status']=='complete' and result['achieved_deg']==130
    assert b.calls==['turn','release','lift','rewind','lower','close']*2+['turn','release','lift']
    assert b.roll==10 and b.gap==.98 and b.pos==[0,0,.04]
    assert len(b.photos)==len(b.calls)+1
    loop.run_to_angle(actual)
    assert len(b.calls)==15  # completed calls are idempotent


def test_waits_for_real_review_without_motion(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run');loop.start(50)
    assert loop.run_to_angle()['status']=='needs_review' and not b.calls
    def wrong(p):return dict(actual(p),snapshot='old.json')
    with pytest.raises(ValueError):loop.run_to_angle(wrong)
    assert not b.calls
    one=[True]
    def once(p):return actual(p) if one and one.pop() else None
    assert loop.run_to_angle(once)['status']=='needs_review'
    assert b.calls==['turn']


def test_capture_only_recovery_does_not_repeat_successful_motion(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'capture');loop.start(50)
    capture=b.capture
    def unavailable(path):raise RuntimeError('Complete stationary review capture unavailable')
    b.capture=unavailable
    d=loop.advance(actual)
    assert d['status']=='fault' and d['phase']=='release' and len(d['events'])==1
    b.capture=capture
    d=loop.observe()
    assert d['status']=='needs_review' and d['pending']['boundary']=='turn'
    assert b.calls.count('turn')==1 and d['achieved_deg']==50
    assert len(d['capture_recoveries'])==1 and not d.get('inflight')


def test_capture_recovery_never_clears_native_motion_fault(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'native');loop.start(50)
    b.fail='turn';loop.advance(actual)
    with pytest.raises(ValueError):loop.observe()


def test_individual_stage_apis_compose_same_state(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run');loop.start(100)
    assert loop.turn_to_limit(actual)['phase']=='release'
    assert loop.release_and_lift(actual)['phase']=='rewind'
    assert loop.rewind_to_limit(actual)['phase']=='lower'
    assert loop.lower_and_regrasp(actual)['phase']=='turn'
    assert loop.run_to_angle(actual)['status']=='complete'


def test_batch_reset_keeps_contact_boundaries_and_never_fabricates_reviews(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run');loop.start(130)
    with pytest.raises(ValueError):loop.enable_empty_reset_batch('not proven')
    loop.turn_to_limit(actual);loop.release_and_lift(actual)
    loop.rewind_to_limit(actual);loop.lower_and_regrasp(actual)
    # Run only the next turn, leaving its actual post-turn review pending.
    r=loop.turn_to_limit()
    assert r['phase']=='release' and r['pending']['boundary']=='turn'
    loop.enable_empty_reset_batch('First actual reset worked; keep all contact reviews')
    photos=len(b.photos);calls=len(b.calls)
    one=[True]
    r=loop.run_to_angle(lambda p:actual(p) if one and one.pop() else None)
    assert b.calls[calls:]==['release','lift','rewind','lower']
    assert len(b.photos)==photos+1 and r['pending']['boundary']=='lower'
    assert r['phase']=='close'  # It cannot close without a new actual review.


def stable_prefix(tmp_path):
    b=FakeBackend(True);loop=api.CapLoop(b,tmp_path/'stable');loop.start(360)
    loop.turn_to_limit(actual)
    for i in range(3):
        loop.release_and_lift(actual);loop.rewind_to_limit(actual);loop.lower_and_regrasp(actual)
        loop.turn_to_limit(actual if i<2 else None)
    return b,loop


@pytest.mark.parametrize('damage',['none','repair','missing_review','native_fault','simulated','changed'])
def test_same_run_stable_batch_requires_clean_evidence_and_stops_on_fault(tmp_path,damage):
    b,loop=stable_prefix(tmp_path);d=api.read(loop.path)
    if damage=='repair':d['repairs']=[{'fault':'old fault'}]
    if damage=='missing_review':d['reviews'].pop()
    if damage=='simulated':d['setup']['hardware']=False
    if damage=='changed':b.context='changed'
    api.save(loop.path,d)
    if damage not in ('none','native_fault'):
        with pytest.raises(ValueError):loop.enable_stable_cycle_batch('Actual three stable cycles')
        return
    photos=len(b.photos);calls=len(b.calls)
    loop.enable_stable_cycle_batch('Actual three stable cycles')
    if damage=='native_fault':b.fail='rewind'
    r=loop.run_to_angle(actual)
    if damage=='native_fault':
        assert r['status']=='fault' and 'stable_cycle_batch' not in r
        assert len(r['revoked_batches'])==1 and b.calls[-1]=='hold'
        assert b.calls[calls:]==['release','lift','rewind','hold']
    else:
        assert r['status']=='complete' and r['achieved_deg']==360
        assert len(b.photos)==photos+1  # only final; no invented internal reviews
        assert r['reviews'][-1]['boundary']=='final'


@pytest.mark.parametrize('dispatched',[False,True])
def test_hover_repair_preserves_angle_and_rejects_physical_fault(tmp_path,dispatched):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run');loop.start(130)
    class LiftRefusal(RuntimeError):
        report={'hardware_motion':dispatched,'plan':{'valid':False}}
    def refused(goal):raise LiftRefusal('axis infeasible')
    b.lift=refused
    result=loop.run_to_angle(actual)
    assert result['status']=='fault' and result['achieved_deg']==60
    b.plan_empty_hover=lambda setup, maximum:dict(hover_m=[0,.01,.04],hover_axis=[0,.1,-.995])
    calls=b.calls[:]
    if dispatched:
        with pytest.raises(ValueError):loop.repair_empty_hover(max_deviation_deg=10,review='Reviewed empty lift')
    else:
        repaired=loop.repair_empty_hover(max_deviation_deg=10,review='Reviewed empty lift')
        assert repaired['status']=='needs_review' and repaired['phase']=='lift'
        assert repaired['achieved_deg']==60 and repaired['setup']['anchor_m']==[0,0,0]
        assert len(repaired['repairs'])==1 and 'inflight' not in repaired
    assert b.calls==calls


@pytest.mark.parametrize('error', ['Continuous roll gripper opening changed','native torque stop'])
@pytest.mark.parametrize('width',[.59,.575,.55,.62])
def test_partial_turn_credit_requires_specific_review_and_never_retries(tmp_path,error,width):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run');loop.start(60)
    b.state=lambda:dict(q_rad=[0,0,0,0,0,.2],gripper_ratio=width,roll_deg=11.46)
    d=api.read(loop.path)
    ev=b.capture(tmp_path/'exception')
    d.update(status='fault',phase='turn',inflight='turn',fault=error,exception_views=ev,
        failure_receipt=dict(hardware_motion=True,error=error,final_q_rad=[0,0,0,0,0,.2],
            requested_angle_deg=60,plan=dict(start_q_rad=[0]*6,gripper_ratio=.61,joint6_roll_sign=1)))
    d['policy']['review_joint_tolerance_rad']=.005
    b.policy['review_joint_tolerance_rad']=.005
    api.save(loop.path,d)
    review=dict(actual({'evidence':ev}),body_followed=True,cap_seated_further=True)
    if error!='Continuous roll gripper opening changed' or width in (.55,.62):
        with pytest.raises(ValueError):loop.accept_seated_partial_turn(review)
    else:
        result=loop.accept_seated_partial_turn(review)
        assert result['phase']=='release' and result['achieved_deg']==pytest.approx(11.4591559)
        assert result['events'][-1]['result']['ok'] is False
        assert result['events'][-1]['result']['interrupted'] is True
        assert result['repairs'][-1]['fault']==error
        assert result['reviewed_release_setup']['closed_ratio']==width
        assert result['setup']['closed_ratio']!=width
    assert b.calls==[]  # bookkeeping and fresh observation only, never a retry


@pytest.mark.parametrize('changed_key',['axis_tolerance_deg','angle_tolerance_deg'])
def test_cycle_pointing_review_cannot_change_roll_endpoint_policy(tmp_path,changed_key):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run');loop.start(60)
    d=api.read(loop.path);ev=b.capture(tmp_path/'exception')
    d.update(status='fault',phase='turn',inflight='turn',failure_receipt={},exception_views=ev,
             fault='RuntimeError: Pointing drift outside original cycle envelope')
    api.save(loop.path,d)
    b.policy[changed_key]+=1
    review=actual({'evidence':ev})
    if changed_key=='angle_tolerance_deg':
        with pytest.raises(ValueError):loop.accept_pointing_settling(review)
    else:
        result=loop.accept_pointing_settling(review)
        assert result['phase']=='turn' and result['status']=='needs_review'
        assert result['achieved_deg']==0 and result['policy']['axis_tolerance_deg']==3
        assert result['repairs'][-1]['old_policy']['axis_tolerance_deg']==2
    assert b.calls==[]


@pytest.mark.parametrize('stage',['turn','release','lift','rewind','lower','close'])
def test_native_fault_holds_captures_and_never_replays(tmp_path,stage):
    b=FakeBackend();b.fail=stage;loop=api.CapLoop(b,tmp_path/'run');loop.start(130)
    r=loop.run_to_angle(actual)
    assert r['status']=='fault' and r['inflight']==stage
    assert 'exception_views' in r and b.calls[-1]=='hold'
    before=b.calls[:];loop.run_to_angle(actual);assert b.calls==before


def test_interrupted_dispatch_stays_uncertain(tmp_path):
    b=FakeBackend();b.fail='crash_release';loop=api.CapLoop(b,tmp_path/'run');loop.start(130)
    with pytest.raises(KeyboardInterrupt):loop.run_to_angle(actual)
    count=len(b.calls);assert loop.run_to_angle(actual)['inflight']=='release';assert len(b.calls)==count


def test_unqualified_endpoint_mode_refuses_before_motion(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run')
    with pytest.raises(ValueError,match='stability'):loop.start(130,mode='endpoints')
    assert not b.calls and not b.photos


def test_qualified_endpoint_mode_has_exactly_two_review_captures(tmp_path):
    cert,_=certificate(tmp_path);b=FakeBackend(True);loop=api.CapLoop(b,tmp_path/'fast')
    loop.start(130,mode='endpoints',qualification=cert)
    result=loop.run_to_angle(actual)
    assert result['status']=='complete' and len(b.photos)==2 and len(result['reviews'])==2
    assert len(b.calls)==15 and result['achieved_deg']==130


@pytest.mark.parametrize('fault',['duplicate','simulated','missing_review','changed_receipt','expired','no_regrasp','wrong_order'])
def test_bad_stability_evidence_never_qualifies(tmp_path,fault):
    cert,paths=certificate(tmp_path)
    if fault=='duplicate':paths=[paths[0]]*3
    else:
        d=api.read(paths[0])
        if fault=='simulated':d['setup']['hardware']=False
        if fault=='missing_review':d['reviews'].pop()
        if fault=='expired':d['finished_s']-=3601
        if fault=='no_regrasp':d['cycles']=0
        if fault=='wrong_order':d['events'][0]['action']='release'
        if fault=='changed_receipt':d['events'][0]['result']['achieved_angle_deg']=1
        api.save(paths[0],d)
    with pytest.raises(ValueError):api.qualify(paths)


def test_changed_configuration_or_pose_prevents_dispatch(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run');loop.start(130)
    b.context='other'
    with pytest.raises(ValueError):loop.run_to_angle(actual)
    b.context='bench-a';b.changed=True
    with pytest.raises(RuntimeError):loop.run_to_angle(actual)
    assert not b.calls


def test_budget_does_not_turn_into_an_unbounded_loop(tmp_path):
    b=FakeBackend();b.policy['max_cycles']=1;loop=api.CapLoop(b,tmp_path/'run');loop.start(200)
    r=loop.run_to_angle(actual)
    assert r['status']=='fault' and r['fault']=='Cycle budget exhausted'
    assert b.calls.count('turn')==2 and b.calls.count('rewind')==1


def test_endpoint_exception_adds_a_capture_and_stops(tmp_path):
    cert,_=certificate(tmp_path);b=FakeBackend(True);b.fail='lower'
    loop=api.CapLoop(b,tmp_path/'fast');loop.start(130,mode='endpoints',qualification=cert)
    result=loop.run_to_angle(actual)
    assert result['status']=='fault' and len(b.photos)==2  # initial plus exception
    assert b.calls[-1]=='hold' and 'close' not in b.calls


def test_qualification_tampering_and_new_scene_are_rejected(tmp_path):
    cert,reports=certificate(tmp_path);r=api.read(reports[0]);r['reviews'][0]['evidence']='changed'
    api.save(reports[0],r);b=FakeBackend(True);loop=api.CapLoop(b,tmp_path/'fast')
    with pytest.raises(ValueError,match='Qualification'):loop.start(130,mode='endpoints',qualification=cert)
    assert not b.calls


def test_endpoint_mode_requires_current_scene_confirmation(tmp_path):
    cert,_=certificate(tmp_path);b=FakeBackend(True);loop=api.CapLoop(b,tmp_path/'fast')
    loop.start(130,mode='endpoints',qualification=cert)
    with pytest.raises(ValueError):loop.run_to_angle(lambda p:dict(actual(p),scene_unchanged=False))
    assert not b.calls


@pytest.mark.parametrize('changed',['axis','closed_ratio'])
def test_endpoint_mode_rejects_changed_grasp_envelope(tmp_path,changed):
    cert,_=certificate(tmp_path);b=FakeBackend(True)
    setup=b.setup()
    setup[changed]=[.2,0,-(1-.2**2)**.5] if changed=='axis' else .7
    b.setup=lambda:setup
    loop=api.CapLoop(b,tmp_path/'changed-grasp')
    with pytest.raises(ValueError,match='envelope'):loop.start(130,mode='endpoints',qualification=cert)
    assert not b.calls and not b.photos


def test_observe_refreshes_stale_image_without_replaying_motion(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run');loop.start(130)
    remaining_reviews=[True]
    loop.turn_to_limit(lambda p:actual(p) if remaining_reviews and remaining_reviews.pop() else None)
    old=api.read(loop.path);old['pending']['evidence']['captured_s']-=121;api.save(loop.path,old)
    with pytest.raises(ValueError,match='Fresh'):loop.release_and_lift(actual)
    calls=b.calls[:];fresh=loop.observe()
    assert b.calls==calls and fresh['phase']=='release' and fresh['events']==old['events']
    assert fresh['pending']['evidence']['snapshot']!=old['pending']['evidence']['snapshot']
    assert loop.run_to_angle(actual)['status']=='complete'


def test_observe_cannot_rebase_a_changed_pose(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run');loop.start(130)
    b.changed=True
    with pytest.raises(RuntimeError,match='Pose'):loop.observe()
    assert not b.calls and len(b.photos)==1


def test_initial_capture_fault_returns_a_durable_receipt_without_replay(tmp_path):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'run')
    def unavailable(path):raise RuntimeError('camera unavailable')
    b.capture=unavailable
    result=loop.start(130)
    assert result['status']=='fault' and result['inflight']=='initial_capture'
    assert 'camera unavailable' in result['fault'] and result['capture_error']
    assert b.calls==['hold']
    assert loop.run_to_angle()==result and b.calls==['hold']


@pytest.mark.parametrize('native_fault',[False,True])
def test_supported_release_recovery_is_one_use_without_turn_credit(tmp_path,native_fault):
    b=FakeBackend();loop=api.CapLoop(b,tmp_path/'release');loop.start(60)
    b.gap=.565;ev=b.capture(tmp_path/'exception');d=api.read(loop.path)
    d.update(status='fault',phase='release',inflight='release',exception_views=ev,
        failure_receipt={'error':'native stop'} if native_fault else {},
        fault='RuntimeError: Grasp width changed; inspect attachment')
    api.save(loop.path,d)
    if native_fault:
        with pytest.raises(ValueError):loop.accept_supported_release(actual({'evidence':ev}))
        assert b.calls==[]
    else:
        r=loop.accept_supported_release(actual({'evidence':ev}))
        assert r['achieved_deg']==0 and b.calls==[]
        assert r['reviewed_release_setup']['closed_ratio']==.565
        assert r['setup']['closed_ratio']==.6
        r=loop.release_and_lift(actual)
        assert 'reviewed_release_setup' not in r and b.calls==['release','lift']


def test_copied_reports_are_not_independent_physical_replays(tmp_path):
    _,paths=certificate(tmp_path)
    for path in paths[1:]:shutil.copyfile(paths[0],path)
    with pytest.raises(ValueError,match='Distinct physical'):api.qualify(paths)


@pytest.mark.parametrize('change',['contact','camera','time','nan_angle','string_hardware'])
def test_qualification_revalidates_actual_stage_evidence(tmp_path,change):
    _,paths=certificate(tmp_path);r=api.read(paths[0]);v=r['reviews'][1]
    if change=='contact':v['both_pads_on_cap']=False
    if change=='camera':v['reviewed_cameras']=['side']
    if change=='time':v['reviewed_s']+=121
    if change=='nan_angle':r['achieved_deg']=float('nan')
    if change=='string_hardware':r['setup']['hardware']='false'
    paths[0].write_text(json.dumps(r))
    with pytest.raises(ValueError):api.qualify(paths)
