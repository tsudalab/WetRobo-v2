"""Check native adapter refusals without connecting to or moving hardware."""
from contextlib import nullcontext
from types import SimpleNamespace
import numpy as np
import pytest
from hub_backend import HubBackend, StageRefused, DEFAULTS, accepted_detection, require_calibration


def backend(tmp_path):
    calls=[]
    arm=SimpleNamespace(gripper=lambda:.98,q=lambda:np.zeros(6),tool_axis=lambda:np.array([0,0,-1]),
        tabletop_contact=lambda phase:nullcontext(),attached_payload=lambda **kw:nullcontext(),
        grip=lambda *a,**kw:calls.append('grip') or {},
        move_to=lambda *a,**kw:calls.append('move') or {'within_tolerance':True},
        roll_tool_by=lambda *a,**kw:calls.append(('roll',a,kw)) or {'reached':True,'achieved_angle_deg':a[0]})
    b=HubBackend.__new__(HubBackend);b.arm=arm;b.policy=DEFAULTS.copy();b.artifacts=tmp_path
    b.setup_data={'axis':[0,0,-1],'closed_ratio':.6}
    b.config=dict(camera='side',self_labels=['finger'],target_contact_labels=['cap'],envelope_review='Actual reviewed test envelope')
    b.plan_pose=lambda *a,**kw:dict(valid=True,start_q=[0]*6,opening_ratio=.98)
    b.clearance=SimpleNamespace(check_path=lambda *a,**kw:dict(ok=True))
    b.audit_sweep=lambda *a,**kw:dict(ok=True)
    return b,calls


@pytest.mark.parametrize('failure',['ik','native_path','articulated_path','changed_pose','changed_aperture'])
def test_move_cannot_dispatch_after_failed_geometry_or_freshness(tmp_path,failure):
    b,calls=backend(tmp_path)
    if failure=='ik':b.plan_pose=lambda *a,**kw:dict(valid=False)
    if failure=='native_path':b.clearance.check_path=lambda *a,**kw:dict(ok=False)
    if failure=='articulated_path':b.audit_sweep=lambda *a,**kw:dict(ok=False)
    if failure=='changed_pose':b.arm.q=lambda:np.ones(6)
    if failure=='changed_aperture':b.arm.gripper=lambda:.8
    with pytest.raises(StageRefused):b.lift([0,0,.04])
    assert not calls


def test_measured_translation_endpoint_must_pass(tmp_path):
    b,calls=backend(tmp_path)
    b.arm.move_to=lambda *a,**kw:calls.append('move') or {'within_tolerance':False}
    with pytest.raises(StageRefused):b.lower([0,0,0])
    assert calls==['move']


def test_empty_rewind_keeps_bottle_in_geometry(tmp_path):
    b,calls=backend(tmp_path)
    b.rewind_to_limit(-40)
    assert calls[0][2]['ignore']==['finger']
    b.turn_to_limit(40)
    assert calls[1][2]['ignore']==['finger','cap']
    assert 'max_corrections' not in calls[1][2]  # native goal API owns normal underreach correction


def test_opening_must_finish_before_lift(tmp_path):
    b,calls=backend(tmp_path);b.arm.gripper=lambda:.6
    with pytest.raises(StageRefused,match='Opening'):b.release()
    assert calls==['grip']


def test_native_roll_exceptions_propagate_without_retry(tmp_path):
    b,calls=backend(tmp_path)
    def stopped(*a,**kw):calls.append('stop');raise RuntimeError('native torque stop')
    b.arm.roll_tool_by=stopped
    with pytest.raises(RuntimeError,match='native torque'):b.turn_to_limit(40)
    assert calls==['stop']


def test_continuous_stroke_and_empty_rewind_use_public_api_once(tmp_path):
    b,calls=backend(tmp_path);b.config['roll_mode']='continuous'
    b.policy['segment_duration_s']=2.
    def continuous(angle,**kw):
        calls.append((angle,kw));return dict(reached=True,achieved_angle_deg=angle-.2)
    b.arm.roll_tool_continuous=continuous
    assert b.turn_to_limit(43)['counts_as_bottle_rotation'] is True
    assert b.rewind_to_limit(-43)['counts_as_bottle_rotation'] is False
    assert len(calls)==2
    assert calls[0][1]['ignore']==['finger','cap']
    assert calls[1][1]['ignore']==['finger']
    assert calls[0][1]['duration_s']==2.
    assert 'segment_duration_s' not in calls[0][1]


@pytest.mark.parametrize('failure',['stop','underreach'])
def test_continuous_fault_never_falls_back_to_segmented_motion(tmp_path,failure):
    b,calls=backend(tmp_path);b.config['roll_mode']='continuous'
    def continuous(*a,**kw):
        calls.append('continuous')
        if failure=='stop':raise RuntimeError('native tracking stop')
        return dict(reached=False,achieved_angle_deg=2.)
    b.arm.roll_tool_continuous=continuous
    with pytest.raises((RuntimeError,StageRefused)):b.turn_to_limit(43)
    assert calls==['continuous']


@pytest.mark.parametrize('direction',[1,-1])
def test_setup_uses_both_registered_endpoints_and_runtime_vertical(tmp_path,direction):
    b,calls=backend(tmp_path);b.policy['direction']=direction;b._lease=lambda:None;b.sign=1
    b.state=lambda:dict(axis=[0,-1,0],ee_xyz_m=[1,2,3],roll_deg=0.,gripper_ratio=.6)
    b.arm.down_axis=lambda:np.array([0,-1,0])
    b.arm.profile={'gripper':{'empty_closed_ratio':0.}}
    b.arm.maximum_tool_roll=lambda *a,**kw:dict(angle_deg=direction*120.,command_interval_rad=[-2.0943951023931953,2.0943951023931953])
    result=b.setup()
    assert result['hover_m']==[1,2.04,3]
    assert abs(result['roll_end_deg']-direction*120)<.001
    assert abs(result['roll_start_deg']+direction*120)<.001
    assert -120<result['roll_start_deg']<120 and -120<result['roll_end_deg']<120
    assert not calls


@pytest.mark.parametrize('candidates,accepted',[
    ([],False),([{'accepted':False,'match':.8}],False),
    ([{'accepted':False},{'accepted':True}],True)])
def test_rejected_native_self_candidates_do_not_count_as_found(candidates,accepted):
    assert accepted_detection({'found':candidates}) is accepted


@pytest.mark.parametrize('cameras',[None,[],['side','side'],['head'],'side'])
def test_review_camera_set_must_match_the_bound_configuration(cameras):
    config=dict(camera='side',cameras=cameras,self_labels=['finger'],target_contact_labels=['cap'],
                scene_key='test',envelope_review='offline test')
    with pytest.raises(ValueError,match='review cameras'):
        HubBackend(SimpleNamespace(),config,'test-only')


def test_calibration_probe_uses_native_batch_shape_and_propagates_refusal():
    calls=[]
    def native(camera,points):
        calls.append(camera)
        assert points.shape==(1,3)
        return np.c_[points,np.ones(len(points))]@np.eye(4)
    assert require_calibration(SimpleNamespace(to_robot=native),'side').shape==(1,4)
    def refused(*args):raise RuntimeError('calibration withdrawn')
    with pytest.raises(RuntimeError,match='withdrawn'):
        require_calibration(SimpleNamespace(to_robot=refused),'side')
    assert calls==['side']


def test_empty_hover_preserves_runtime_jaw_target():
    from hub_backend import empty_hover_target
    anchor=np.array([.2,.1,.8]);axis=np.array([.1,0,-1]);axis/=np.linalg.norm(axis)
    down=np.array([0,0,-1.]);jaw=np.array([0,0,.15])
    r=empty_hover_target(anchor,axis,down,jaw,.04,5)
    actual=np.array(r['hover_m'])+np.array(r['hover_axis'])*jaw[2]
    assert np.allclose(actual,anchor+axis*jaw[2]-down*.04)
    with pytest.raises(ValueError):empty_hover_target(anchor,down,down,jaw,.04,5)
    with pytest.raises(ValueError):empty_hover_target(anchor,axis,down,jaw,.04,21)
