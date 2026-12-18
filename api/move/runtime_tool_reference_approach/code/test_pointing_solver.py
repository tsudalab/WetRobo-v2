"""Position-axis solver/dispatch contracts without hardware, 2026-10-22."""
import os
import sys
from types import SimpleNamespace
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
if os.environ.get('WETROBO_HUB_ROOT'):
    sys.path.insert(0,os.environ['WETROBO_HUB_ROOT'])
pytest.importorskip('hub.pointing',reason='Set WETROBO_HUB_ROOT for native solver tests')
from hub.pointing import solve_position_axis
from hub.motion import Arm,SITE_IN_LINK6,MotionRefused


class Model:
    profile={'driven_joints':[0,1,2,3,4],'home_q_rad':[0]*6}
    def __init__(self):
        self.last=None
        self.ik=SimpleNamespace(update_configuration=lambda q:setattr(self,'last',np.array(q)))
    def joint_ranges(self):return np.tile([-1.,1.],(6,1))
    def _fk_pose(self,q):
        self.last=np.array(q)
        r=Rotation.from_euler('xy',q[3:5]).as_matrix()@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix()
        return SimpleNamespace(translation=lambda:np.array(q[:3]),rotation=lambda:SimpleNamespace(as_matrix=lambda:r))


@pytest.mark.parametrize('layout',[[0,1,2,3,4],[0,1,2,3,4,5]])
def test_fixed_joint_restoration_and_actual_position_axis(layout):
    arm=Model();arm.profile=dict(arm.profile,driven_joints=layout)
    start=np.array([0,0,0,.1,.2,.7])
    r=solve_position_axis(arm,start,[.2,.3,.4],[0,0,1])
    assert r['valid'] and r['q'][5]==.7
    assert np.allclose(r['q'][:3],[.2,.3,.4],atol=1e-5)
    assert r['axis_error_deg']<.01
    assert np.array_equal(arm.last,start)
    assert arm.profile['driven_joints']==layout
    assert r['axial_wrist_fixed']


@pytest.mark.parametrize('layout',[[0,1,2,3], [0,1,2,3,5], [0,1,2,3,4,5,6]])
def test_unsupported_positioning_layout_cannot_be_enabled(layout):
    arm=Model();arm.profile=dict(arm.profile,driven_joints=layout)
    with pytest.raises(ValueError,match='positioning joints'):
        solve_position_axis(arm,np.zeros(6),[.02,0,0],[0,0,1])


def test_unreachable_keeps_bounds_and_cannot_claim_valid():
    r=solve_position_axis(Model(),np.zeros(6),[3,0,0],[0,0,1])
    assert not r['valid'] and max(abs(np.asarray(r['q'])))<=1


@pytest.mark.parametrize('axis', [[0,0,0],[float('nan'),0,1],[0,1]])
def test_invalid_axis(axis):
    with pytest.raises(ValueError):solve_position_axis(Model(),np.zeros(6),[0,0,0],axis)


def public_arm():
    arm=object.__new__(Arm)
    arm.wmin=np.full(3,-1.);arm.wmax=np.full(3,1.)
    arm.q=lambda:np.zeros(6);arm.ee=lambda:np.zeros(3)
    arm.tool_axis=lambda:np.array([0.,0.,1.])
    arm._gain=lambda *a:pytest.fail('Axis solver must not read legacy gain')
    arm._learn=lambda *a:pytest.fail('Axis solver must not mutate legacy gain')
    arm.move_joints_to=lambda *a:pytest.fail('Rejected solve must never dispatch')
    return arm


def test_public_unreachable_refuses_before_dispatch(monkeypatch):
    monkeypatch.setattr('hub.pointing.solve_position_axis',lambda *a:{'valid':False})
    with pytest.raises(MotionRefused,match='unreachable'):
        public_arm()._move_to([.02,0,0],tool_axis=[0,0,1],solver='position_axis')


def test_large_branch_change_warns_and_reaches_native_executor(monkeypatch,capsys):
    # Operator2026-10-24 made this advisory. Do not restore an old refusal to
    # satisfy this historical test; lease/contact handling remains native.
    monkeypatch.setattr('hub.pointing.solve_position_axis',lambda *a:{'valid':True,'q':[2,0,0,0,0,0]})
    class ReachedNative(Exception):pass
    def native(q,seconds):
        np.testing.assert_array_equal(q,[2,0,0,0,0,0])
        raise ReachedNative
    arm=public_arm();arm.move_joints_to=native
    with pytest.raises(ReachedNative):
        arm._move_to([.02,0,0],tool_axis=[0,0,1],solver='position_axis')
    assert '[warning]' in capsys.readouterr().out
