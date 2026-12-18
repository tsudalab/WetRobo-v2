"""Offline mocked roll adapter regression tests, 2026-10-12; no hardware imports."""
import importlib.util
import sys
import time
from pathlib import Path
from types import SimpleNamespace, ModuleType
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('proposed_roll',HERE/'proposed/hub/tool_roll.py')
roll=importlib.util.module_from_spec(spec);spec.loader.exec_module(roll)


class Arm:
    def __init__(self, driven=True):
        self.profile={'driven_joints':list(range(6 if driven else 5)),
            'tool':{'gripper':'stock Piper parallel gripper (confirmed)', 'mount_rotation_deg':42.,'jaw_point_link6_m':[0,0,.121]},
            'limits':{'tool_roll_joint_rad':[-2.0944,2.0944],'tool_roll_limit_source':'mock confirmed command bound','max_segment_rad':.14},
            'frame':{'vertical_m':[0,0,1]}}
        self.ik=SimpleNamespace(dof_ids=np.arange(6),model=SimpleNamespace(jnt_type=np.full(6,3),jnt_limited=np.ones(6),jnt_range=np.tile([-3.,3.],(6,1))))
        self.actual=np.array([0.,0.,0.,0.,0.,-1.]);self.streams=[];self.last_fk=None;self.name='mock'
        self.wmin=np.full(3,-2.);self.wmax=np.full(3,2.);self.response=1.;self.jaw_shift=False;self.guard_failure=None;self.other_drift=0.
    def q(self):return self.actual.copy()
    def gripper(self):return .7
    def _fk_pose(self,q):
        self.last_fk=np.array(q).copy();r=Rotation.from_euler('z',q[5])
        origin=np.array([0.,0.,.5])
        if self.jaw_shift:origin[0]=.01*q[5]
        return SimpleNamespace(rotation=lambda:r,translation=lambda:origin)
    def _stream(self,target,duration):
        self.streams.append(np.array(target).copy())
        if self.guard_failure:raise self.guard_failure
        self.actual+=(target-self.actual)*self.response
        self.actual[0]+=self.other_drift
        return {'mock_guarded':True}


@pytest.fixture
def world(monkeypatch):
    hub=ModuleType('hub');clear=ModuleType('hub.clearance');vision=ModuleType('hub.vision')
    clear.SITE_IN_LINK6=(0,0,0);clear.DEFAULT_MARGIN_M=.02;clear.ROOT=HERE
    vertices=np.array([[-.025,-.04,0],[.025,.04,.14],[.025,-.04,.14],[-.025,.04,0]])
    clear.tool_parts=lambda ratio:(vertices[:2],vertices[2:])
    state={'captures':0,'cloud':np.array([[1.,1.,1.]]),'refusals':[]}
    frame=SimpleNamespace(age_s=0.,unix_s=time.time(),rgb=np.zeros((8,8,3),np.uint8),fx=5,fy=5,cx=4,cy=4)
    state['frame']=frame
    def snapshot(camera):state['captures']+=1;return frame
    vision.snapshot=snapshot
    clear.obstacles=lambda *args,**kw:{'points':state['cloud'],'evidence_transform':np.eye(4)}
    identity=SimpleNamespace(current_member=lambda:'mock');registry=SimpleNamespace(MONITOR_URL='http://example.invalid')
    def save(bundle,*args):state['refusals'].append(bundle);return {'animation_url':'mock.gif'}
    hub.clearance=clear;hub.vision=vision;hub.identity=identity;hub.registry=registry;hub.refusal_video=SimpleNamespace(save=save)
    monkeypatch.setitem(sys.modules,'hub',hub)
    for name,module in [('clearance',clear),('vision',vision)]:monkeypatch.setitem(sys.modules,'hub.'+name,module)
    return state


def test_disabled_before_capture_or_fk(world):
    arm=Arm(False)
    with pytest.raises(roll.ToolRollRefused,match='driven_joints'):roll.roll_tool(arm,30,'side')
    assert not arm.streams and arm.last_fk is None and world['captures']==0


def test_capable_full_orientation_and_original_joint_hold(world):
    arm=Arm();start=arm.q();result=roll.roll_tool(arm,84,'side')
    assert result['ok'] and len(arm.streams)>1
    previous=start
    for command in arm.streams:
        assert np.max(abs(command-previous))<=.140000001
        np.testing.assert_array_equal(command[:5],start[:5]);previous=command
    assert abs(arm.q()[5]-start[5]-np.radians(84))<1e-9
    assert result['final_jaw_error_m']<1e-9 and result['final_orientation_error_deg']<1e-9


def test_verified_limit_required_and_intersected(world):
    arm=Arm();arm.profile['limits']={}
    with pytest.raises(roll.ToolRollRefused,match='verified runtime'):roll.plan_tool_roll(arm,30,'side')
    arm=Arm()
    with pytest.raises(roll.ToolRollRefused,match='exceeds'):roll.plan_tool_roll(arm,-84,'side')
    assert world['captures']==0 and not arm.streams


def test_non_axial_jaw_and_fk_jaw_translation_refused(world):
    arm=Arm();arm.profile['tool']['jaw_point_link6_m'][0]=.001
    with pytest.raises(roll.ToolRollRefused,match='non-axial'):roll.plan_tool_roll(arm,30,'side')
    arm=Arm();arm.jaw_shift=True
    with pytest.raises(roll.ToolRollRefused,match='does not prove'):roll.plan_tool_roll(arm,30,'side')
    np.testing.assert_array_equal(arm.last_fk,arm.q())


@pytest.mark.parametrize('response',[0.,-1.,.1])
def test_bad_joint_response_stops_after_first_segment(world,response):
    arm=Arm();arm.response=response
    with pytest.raises(roll.ToolRollRefused,match='Measured tool roll'):roll.roll_tool(arm,30,'side')
    assert len(arm.streams)==1


def test_guard_error_propagates_unchanged(world):
    arm=Arm();error=RuntimeError('30 Hz torque stop');arm.guard_failure=error
    with pytest.raises(RuntimeError) as caught:roll.roll_tool(arm,30,'side')
    assert caught.value is error and len(arm.streams)==1


def test_other_joints_drift_refuses(world):
    arm=Arm();arm.other_drift=.004
    with pytest.raises(roll.ToolRollRefused,match='Measured tool roll'):roll.roll_tool(arm,30,'side')
    assert len(arm.streams)==1


def test_rotation_intermediate_collision_and_evidence(world):
    arm=Arm();q=arm.q();q[5]+=np.radians(42)
    mounted=Rotation.from_euler('z',q[5]+np.radians(42)).as_matrix()
    point=mounted@np.array([.025,.04,.14])+[0,0,.5]
    world['cloud']=np.array([point])
    with pytest.raises(roll.ToolRollRefused,match='sweep refused') as caught:roll.roll_tool(arm,84,'side')
    assert not arm.streams and caught.value.report['sweep']['refusal_evidence']['animation_url']=='mock.gif'
    models=world['refusals'][0]['models_world'];assert len(models)>1 and not np.allclose(models[0],models[-1])


def test_stale_start_refused_before_dispatch(world,monkeypatch):
    arm=Arm();original=roll._sweep
    def change(*args,**kwargs):
        result=original(*args,**kwargs);arm.actual[5]+=.01;return result
    monkeypatch.setattr(roll,'_sweep',change)
    with pytest.raises(roll.ToolRollRefused,match='start state changed'):roll.roll_tool(arm,30,'side')
    assert not arm.streams


def test_contact_requires_existing_load_guard(world):
    arm=Arm()
    with pytest.raises(roll.ToolRollRefused,match='active arm.tabletop_contact'):roll.roll_tool(arm,30,'side',allow_table_contact=True)
    assert not arm.streams


def test_plan_restores_fk_and_dispatches_nothing(world):
    arm=Arm();result=roll.plan_tool_roll(arm,30,'side')
    assert result['ok'] and not arm.streams
    np.testing.assert_array_equal(arm.last_fk,arm.q())


def test_balanced_segments_avoid_deadband_tail(world):
    arm=Arm();start=arm.q();result=roll.roll_tool(arm,np.degrees(.15),'side')
    assert result['ok'] and len(arm.streams)==2
    assert abs(arm.streams[0][5]-start[5]-.075)<1e-9
    assert abs(arm.q()[5]-start[5]-.15)<1e-9


@pytest.mark.parametrize('invalid',[float('nan'),float('inf'),-.1,1.1])
def test_invalid_ratio_refused(world,invalid):
    arm=Arm();arm.gripper=lambda:invalid
    with pytest.raises(roll.ToolRollRefused,match='opening'):roll.roll_tool(arm,30,'side')
    assert not arm.streams


def test_nan_timestamp_refused(world):
    arm=Arm();world['frame'].unix_s=float('nan')
    with pytest.raises(roll.ToolRollRefused,match='frame'):roll.roll_tool(arm,30,'side')
    assert not arm.streams


def test_nan_segment_limit_refused(world):
    arm=Arm();arm.profile['limits']['max_segment_rad']=float('nan')
    with pytest.raises(roll.ToolRollRefused,match='segment limit'):roll.roll_tool(arm,30,'side')
    assert not arm.streams


def test_commissioned_endpoint_residual_within_orientation_tolerance(world):
    arm=Arm();arm.response=(.05-.005406904220581099)/.05
    result=roll.roll_tool(arm,np.degrees(.05),'side')
    assert result['ok'] and len(arm.streams)==1
    record=result['segments'][0]
    assert abs(record['joint6_residual_rad']-.005406904220581099)<1e-12
    assert record['full_orientation_error_deg']<.5
    assert record['tolerances']['joint6_endpoint_rad']==np.radians(.5)
    assert record['failed_criteria']==[]


def test_endpoint_exceeding_half_degree_is_corrected_internally(world):
    arm=Arm();arm.response=(.05-.00874)/.05
    result=roll.roll_tool(arm,np.degrees(.05),'side')
    assert result['ok'] and len(arm.streams)>1
    assert result['final_orientation_error_deg']<=.5


def test_small_roll_half_response_remains_refused(world):
    arm=Arm();arm.response=.5
    with pytest.raises(roll.ToolRollRefused) as caught:roll.roll_tool(arm,np.degrees(.02),'side')
    assert 'no_trackable_backoff_in_original_interval' in caught.value.report['failed_criteria']
    assert len(arm.streams)==1


@pytest.mark.parametrize('angle',[.05,-.05,np.radians(30),-np.radians(30)])
def test_eighty_percent_response_converges_from_measured_angle(world,angle):
    arm=Arm();start=arm.q();arm.response=.8
    result=roll.roll_tool(arm,np.degrees(angle),'side')
    assert result['ok'] and result['final_orientation_error_deg']<=.5
    assert abs(arm.q()[5]-(start[5]+angle))<=np.radians(.5)
    low,high=sorted([start[5],start[5]+angle])
    assert all(low-1e-10<=q[5]<=high+1e-10 for q in arm.streams)
    if abs(angle)<.1:
        assert len(result['corrections'])==1 and world['captures']>=2


def test_correction_budget_is_finite(world):
    arm=Arm();arm.response=.5
    with pytest.raises(roll.ToolRollRefused) as caught:roll.roll_tool(arm,np.degrees(.07),'side',max_corrections=1)
    assert caught.value.report['failed_criteria']==['correction_budget_exhausted']
    assert len(arm.streams)<=4


def test_segment_budget_is_finite(world):
    arm=Arm();arm.response=.8
    with pytest.raises(roll.ToolRollRefused) as caught:roll.roll_tool(arm,30,'side',max_segments=1)
    assert caught.value.report['failed_criteria']==['segment_budget_exhausted']
    assert len(arm.streams)==1


def test_correction_refuses_new_obstacle_before_backoff(world,monkeypatch):
    arm=Arm();arm.response=.8;original=roll._sweep;calls=[]
    def block(*args,**kwargs):
        result=original(*args,**kwargs);calls.append(1)
        if len(calls)>1:result['ok']=False
        return result
    monkeypatch.setattr(roll,'_sweep',block)
    with pytest.raises(roll.ToolRollRefused) as caught:roll.roll_tool(arm,np.degrees(.05),'side')
    assert caught.value.report['failed_criteria']==['fresh_rotational_sweep_refused']
    assert len(arm.streams)==1


def test_stale_geometry_refreshed_before_next_normal_segment(world,monkeypatch):
    arm=Arm();original=arm._stream;sweeps=roll._sweep;calls=[]
    def fresh(*args,**kwargs):
        world['frame'].unix_s=time.time();calls.append(1);return sweeps(*args,**kwargs)
    # Simulate actual passage via shared module clock after the first segment.
    initial=time.time();clock={'now':initial}
    monkeypatch.setattr(roll.time,'time',lambda:clock['now'])
    world['frame'].unix_s=initial
    def advance(*args,**kwargs):
        result=original(*args,**kwargs);clock['now']+=11;return result
    arm._stream=advance;monkeypatch.setattr(roll,'_sweep',fresh)
    result=roll.roll_tool(arm,30,'side')
    assert result['ok'] and len(calls)>=len(arm.streams)
    assert all(r['reason']=='periodic_remaining_path' for r in result['scene_refreshes'])


def test_stale_refresh_blocks_when_new_scene_still_stale(world,monkeypatch):
    arm=Arm();arm.response=.8;original=roll._sweep;calls=[]
    def stale(*args,**kwargs):
        result=original(*args,**kwargs);calls.append(1)
        if len(calls)>1:result['frame_unix_s']=time.time()-16
        return result
    monkeypatch.setattr(roll,'_sweep',stale)
    with pytest.raises(roll.ToolRollRefused) as caught:roll.roll_tool(arm,np.degrees(.05),'side')
    assert caught.value.report['failed_criteria']==['fresh_scene_expired']
    assert len(arm.streams)==1
