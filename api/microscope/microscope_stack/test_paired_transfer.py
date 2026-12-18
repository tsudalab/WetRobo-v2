"""Robot-free checks for sequential hypothetical-pose planning, 2026-10-24."""
from types import SimpleNamespace
import sys
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from paired_reach import preview_transfer, preview_current_transfer, attitude_evidence


def test_changed_attitude_reaches_target_without_claiming_path_clearance():
    rotations = Rotation.from_euler('x', [0, 30, 60, 90], degrees=True).as_matrix()
    evidence = attitude_evidence(rotations, np.eye(3), [0, 1, 0],
        target_normal=[0, 0, 1], max_plane_tilt_deg=2.)
    assert evidence['plane_tilt_candidate']
    assert evidence['sampled_max_plane_tilt_deg'] == pytest.approx(90.)
    assert evidence['terminal_target_error_deg'] == pytest.approx(0.)
    assert evidence['sampled_target_error_deg'] == pytest.approx([90, 60, 30, 0])
    assert not evidence['intermediate_clearance_verified']


def test_no_rotation_fails_changed_target_but_passes_preservation():
    rotations = np.array([np.eye(3), np.eye(3)])
    assert attitude_evidence(rotations, np.eye(3), [0, 1, 0])['plane_tilt_candidate']
    changed = attitude_evidence(rotations, np.eye(3), [0, 1, 0], target_normal=[0, 0, 1])
    assert not changed['plane_tilt_candidate']
    assert changed['terminal_target_error_deg'] == pytest.approx(90.)


def setup(monkeypatch, *, reject=False, crash=False, tilt=0.):
    measured=np.zeros(6)
    ik=SimpleNamespace(q=measured.copy())
    ik.update_configuration=lambda q: setattr(ik,'q',np.array(q).copy())
    arm=SimpleNamespace(name='test',side='right',ik=ik,wmin=np.ones(3)*-5,wmax=np.ones(3)*5,
        profile={'frame':{'vertical_m':[0,0,1]},'tool':{'jaw_point_link6_m':[0,0,.1]}},
        q=lambda:measured.copy(),gripper=lambda:.9,_gain=lambda i,s:1.,
        joint_ranges=lambda:np.array([[-3.,3.]]*6),_fk_pose=lambda q:None)
    calls=[]
    def pose(frozen,q):
        frozen.ik.update_configuration(q)
        return np.array(q[:3]),Rotation.from_euler('x',float(q[0])*tilt,degrees=True).as_matrix()
    def plan(frozen,goal,axis,**kwargs):
        calls.append(frozen.q())
        assert not hasattr(frozen,'move_to')
        assert frozen.joint_ranges().shape == (6,2)
        assert callable(frozen._fk_pose)
        with pytest.raises(RuntimeError,match='Read-only'):
            frozen.rpc.command_joints()
        if crash: raise RuntimeError('planner failed')
        target=frozen.q();target[0]+=1
        return dict(valid=not reject,reasons=['unreachable'] if reject else [],
                    start_q=frozen.q().tolist(),predicted_q=target.tolist(),
                    nominal_terminal_q=target.tolist(),duration_s_per_segment=1.)
    monkeypatch.setitem(sys.modules,'validate_pose',SimpleNamespace(plan_pose=plan,_pose=pose,
        nominal_commands=lambda start,target,*a:(np.array([start,target]),None,None)))
    monkeypatch.setitem(sys.modules,'hub',SimpleNamespace(motion=SimpleNamespace(MAX_SEGMENT_RAD=.15,DEADBAND_RAD=.01)))
    source=dict(valid=True,nominal_terminal_q=[2.,0,0,0,0,0])
    return arm,source,calls


def test_advances_only_hypothetical_state_and_restores_model(monkeypatch):
    arm,source,calls=setup(monkeypatch)
    result=preview_transfer(arm,source,[[0,0,1],[1,0,1]],tool_axis=[0,0,-1])
    assert [q[0] for q in calls]==[2.,3.]
    assert result['reachable'] and result['plane_tilt_candidate']
    assert not result['motion_commanded']
    assert np.array_equal(arm.ik.q,np.zeros(6))
    assert np.array_equal(arm.q(),np.zeros(6))


def test_rejected_segment_stops_chain(monkeypatch):
    arm,source,calls=setup(monkeypatch,reject=True)
    result=preview_transfer(arm,source,[[0,0,1],[1,0,1]],tool_axis=[0,0,-1])
    assert len(calls)==1
    assert not result['reachable'] and not result['plane_tilt_candidate']


def test_tilt_is_relative_to_source_and_threshold_is_named(monkeypatch):
    arm,source,_=setup(monkeypatch,tilt=12.)
    result=preview_transfer(arm,source,[[0,0,1],[1,0,1]],tool_axis=[0,0,-1],max_plane_tilt_deg=15.)
    assert result['reachable'] and not result['plane_tilt_candidate']
    assert result['stages'][0]['sampled_max_plane_tilt_deg']==pytest.approx(12.)
    assert result['stages'][1]['sampled_max_plane_tilt_deg']==pytest.approx(24.)


def test_restores_model_when_planner_raises(monkeypatch):
    arm,source,_=setup(monkeypatch,crash=True)
    with pytest.raises(RuntimeError,match='planner failed'):
        preview_transfer(arm,source,[[0,0,1]],tool_axis=[0,0,-1])
    assert np.array_equal(arm.ik.q,np.zeros(6))


def test_existing_fitter_receives_distinct_source_and_target_directions(monkeypatch):
    arm,source,_=setup(monkeypatch)
    planner=sys.modules['validate_pose'].plan_pose
    seen=[]
    def fit(frozen,**kwargs):
        seen.append(kwargs)
        return dict(plan=planner(frozen,kwargs['body_goal'],kwargs['initial_axis']),
            axis=[0,0,-1],body_error_m=0.,tilt_deg=17.)
    monkeypatch.setitem(sys.modules,'level_destination',SimpleNamespace(plan_level_destination=fit))
    result=preview_transfer(arm,source,[[0,0,1]],tool_axis=[0,0,-1],
        optimize_pointing=True,source_normal=[0,2,0],target_normal=[0,0,3])
    np.testing.assert_allclose(seen[0]['source_normal'],[0,1,0])
    np.testing.assert_allclose(seen[0]['target_normal'],[0,0,1])
    assert result['stages'][0]['pointing_fit']['tilt_deg']==17.
    assert not result['plane_tilt_candidate']  # FK still at source, despite fit claim.
    assert result['source_normal_is_hypothesis']
    assert result['source_normal_input'] == 'caller_supplied'
    assert not result['motion_commanded']


@pytest.mark.parametrize('jaw_error, expected_stages', [(.02, 1), (0., 2)])
def test_pointing_fit_does_not_hide_jaw_error_or_path_tilt(monkeypatch, jaw_error, expected_stages):
    arm, source, calls = setup(monkeypatch, tilt=12.)
    planner = sys.modules['validate_pose'].plan_pose
    def fit(frozen, **kwargs):
        assert np.allclose(kwargs['source_rotation'], Rotation.from_euler('x', 24., degrees=True).as_matrix())
        return dict(plan=planner(frozen, kwargs['body_goal'], kwargs['initial_axis']),
            axis=[0, 0, -1], body_error_m=jaw_error, tilt_deg=0.)
    monkeypatch.setitem(sys.modules, 'level_destination', SimpleNamespace(plan_level_destination=fit))
    result = preview_transfer(arm, source, [[0, 0, 1], [1, 0, 1]],
        tool_axis=[0, 0, -1], optimize_pointing=True, max_plane_tilt_deg=15.)
    assert len(result['stages']) == expected_stages
    assert not result['plane_tilt_candidate']
    assert result['reachable'] == (jaw_error == 0.)
    if jaw_error == 0.:
        assert result['stages'][-1]['sampled_max_plane_tilt_deg'] == pytest.approx(24.)
    assert np.array_equal(arm.ik.q, np.zeros(6))


@pytest.mark.parametrize('axis,waypoints,limit',[([0,0,0],[[0,0,1]],10.),([0,0,-1],[],10.),([0,0,-1],[[0,0,1]],float('nan'))])
def test_invalid_inputs_never_plan(monkeypatch,axis,waypoints,limit):
    arm,source,calls=setup(monkeypatch)
    with pytest.raises(ValueError):
        preview_transfer(arm,source,waypoints,tool_axis=axis,max_plane_tilt_deg=limit)
    assert not calls


@pytest.mark.parametrize('moved', [False, True])
def test_current_preview_uses_runtime_pose_and_rejects_moving_source(monkeypatch, moved):
    arm, _, calls = setup(monkeypatch)
    states = iter([dict(q_rad=[0.]*6, ee_xyz_m=[.2,.3,.4]),
                   dict(q_rad=[.01 if moved else 0.]*6)])
    arm.state = lambda: next(states)
    # Match the public runtime API: tool_axis reads live feedback, no state arg.
    arm.tool_axis = lambda: np.array([0.,0.,-1.])
    result = preview_current_transfer(arm, [[.01,.02,.03]])
    assert result['current_jaw_model_m'] == pytest.approx([.2,.3,.3])
    assert result['stages'][0]['jaw_goal_hypothesis_m'] == pytest.approx([.21,.32,.33])
    assert calls[0] == pytest.approx(np.zeros(6))
    assert result['pose_unchanged'] == (not moved)
    assert result['reachable'] == (not moved)
    assert result['plane_tilt_candidate'] == (not moved)
    assert not result['motion_commanded']


@pytest.mark.parametrize('deltas', [[], [[0,0]], [[0,0,float('nan')]]])
def test_current_preview_rejects_invalid_offsets_before_reading_arm(deltas):
    with pytest.raises(ValueError):
        preview_current_transfer(None, deltas)
