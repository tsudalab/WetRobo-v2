"""Robot-free native waypoint, contact and public API contracts, 2026-10-24."""
import sys
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import numpy as np
import pytest

HUB = os.environ.get('WETROBO_HUB_ROOT') or next(
    (str(parent) for parent in Path(__file__).resolve().parents
     if (parent/'hub/motion.py').is_file()), None)
if HUB:
    sys.path.insert(0, str(HUB))
from hub.rt import right_joint_motion as rt
from hub.motion import Arm


def test_legacy_sampler_is_identical_and_waypoints_are_visited():
    start = np.arange(6)*.01
    target = start+.3
    old = [start+(target-start)*rt.minimum_jerk(i/30) for i in range(31)]
    np.testing.assert_allclose(rt.waypoint_commands(start, target, 1, 30), old)
    middle = [start+.1, start+.2]
    actual = rt.waypoint_commands(start, target, 1, 30, middle)
    assert len(actual) == 31
    for point in [start, *middle, target]:
        assert any(np.allclose(q, point) for q in actual)
    # Gain-ramp drift changes only the actual start; later destinations persist.
    rebased = rt.waypoint_commands(start+.03, target, 1, 30, middle)
    np.testing.assert_allclose(rebased[0], start+.03)
    np.testing.assert_allclose(rebased[-1], target)


class Clock:
    def __init__(self): self.now = 100.
    def time(self): return self.now
    def monotonic(self): return self.now
    def sleep(self, seconds): self.now += seconds


class RPC:
    right_only = True
    def __init__(self, contact=False, reject=False):
        self.q = np.zeros(6); self.contact = contact; self.reject = reject
    def get_right_joint_positions(self): return self.q.copy()
    def get_right_joint_torque(self):
        return np.full(6, 9. if self.contact and self.q[0] > .15 else 0.)
    def set_right_joint_target(self, q, **kwargs):
        if self.reject and q[0] > .15: return False
        self.q = np.asarray(q).copy(); return True
    def set_right_gain(self, *args): pass


@pytest.mark.parametrize('contact,reject', [(False,False),(True,False),(False,True)])
def test_native_path_uses_one_bringup_and_existing_contact_stop(monkeypatch, tmp_path, contact, reject):
    clock = Clock(); monkeypatch.setattr(rt, 'time', clock)
    rpc = RPC(contact, reject)
    fk = lambda q: SimpleNamespace(translation=lambda:np.asarray(q)[:3])
    executor = rt.RightJointMotion(rpc, fk, tmp_path/'motion.jsonl', refresh=lambda:None)
    kwargs = dict(duration_s=1., waypoints=[np.full(6,.1),np.full(6,.2)])
    if reject:
        with pytest.raises(RuntimeError, match='rejected'):
            executor.execute(np.zeros(6), np.full(6,.3), **kwargs)
    else:
        executor.execute(np.zeros(6), np.full(6,.3), **kwargs)
    phases = [row['phase'] for row in executor.records]
    assert phases.count('plan') == 1
    assert phases.count('baseline') == 30
    assert phases[-1] == 'holding_gains'
    if contact:
        assert executor.contact and 'contact_stop' in phases
        assert rpc.q[0] < .3
    elif reject:
        assert executor.faulted and 'fault' in phases and rpc.q[0] < .3
    else:
        assert 'complete' in phases
        np.testing.assert_allclose(rpc.q, .3)


def test_public_cartesian_path_forwards_once_and_reports_contact():
    arm = object.__new__(Arm)
    arm.plan_path = Mock(return_value={'valid':True,'stages':[{'q':[.1]*6},{'q':[.2]*6}]})
    arm._stream = Mock(return_value={'contact':{'during':'step'}})
    arm.state = Mock(return_value={'ee_xyz_m':[.1,.2,.3]})
    result = arm.move_path([[.1,.2,.2],[.1,.2,.3]],duration_s=2.)
    assert arm._stream.call_count == 1
    assert arm._stream.call_args.kwargs['waypoints'] == [[.1]*6]
    assert result['status'] == 'contact' and result['residual_mm'] == 0


def test_unreachable_path_never_dispatches():
    arm = object.__new__(Arm)
    arm.plan_path = Mock(return_value={'valid':False,'stages':[]})
    arm._stream = Mock()
    # Avoid writing a lab refusal record in this robot-free unit test.
    from hub import motion
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(motion, 'MotionRefused', RuntimeError)
        with pytest.raises(RuntimeError, match='unreachable'):
            arm.move_path([[0,0,0]],duration_s=2.)
    arm._stream.assert_not_called()


def test_registered_full_rotations_reuse_native_ik_and_single_stream(monkeypatch):
    from hub import pointing
    arm=object.__new__(Arm)
    arm.q=Mock(return_value=np.arange(6)*.01)
    arm.tool_axis=Mock(return_value=np.array([0,0,1]))
    arm.ik=Mock()
    solver=Mock(side_effect=lambda arm,q,point,axis,**kw:dict(q=(q+.1).tolist(),valid=True))
    monkeypatch.setattr(pointing,'solve_position_axis',solver)
    rotations=np.array([np.eye(3),np.diag([-1,-1,1])])
    goals=[[.1,.2,.3],[.3,.2,.1]]
    plan=arm.plan_path(goals,tool_rotations=rotations)
    assert plan['valid'] and solver.call_count==2
    np.testing.assert_allclose(solver.call_args_list[0].kwargs['rotation'],rotations[0])
    np.testing.assert_allclose(solver.call_args_list[1].kwargs['rotation'],rotations[1])
    arm._stream=Mock(return_value={})
    arm.state=Mock(return_value={'q_rad':[0]*6,'ee_xyz_m':goals[-1]})
    arm._fk_pose=Mock(return_value=SimpleNamespace(rotation=lambda:SimpleNamespace(as_matrix=lambda:rotations[-1])))
    result=arm.move_path(goals,duration_s=2.,tool_rotations=rotations)
    assert arm._stream.call_count==1
    assert result['rotation_error_deg']==0
    assert result['residual_mm']==0
