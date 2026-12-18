"""Robot-free signed geometry, evidence refusal and public dispatch tests."""
from contextlib import nullcontext
import sys
import time
import types
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
import reviewed_payload_roll as api


def test_signed_alignment_is_frame_independent():
    transform = Rotation.from_rotvec([.2,-.5,.7])
    body, axis, up = transform.apply([[0,1,0],[1,0,0],[0,0,1]])
    r = api.alignment_angle(body, axis, up, max_angle_deg=30)
    assert r['angle_deg'] == pytest.approx(30)
    assert r['predicted_tilt_deg'] == pytest.approx(60)
    assert api.alignment_angle(body, -axis, up, max_angle_deg=30)['angle_deg'] == pytest.approx(-30)


def test_degenerate_and_invalid_alignment_refuse():
    with pytest.raises(ValueError):
        api.alignment_angle([1,0,0],[1,0,0],[0,0,1],max_angle_deg=30)
    with pytest.raises(ValueError):
        api.alignment_angle([0,1,0],[1,0,0],[0,0,1],max_angle_deg=float('nan'))


def test_sweep_bounds_interior_minimum_and_highest_support():
    vertices = np.array([[0,-1,0],[.1,-1,0],[0,-.9,0],[0,-1,.1]])
    r = api.sweep_gap(vertices, [0,0,0], [1,0,0], [0,0,1], [-2,-1.2], 180)
    assert r['minimum_gap_m'] <= .2
    assert r['minimum_gap_m'] > .19
    assert r['sampling_allowance_m'] > 0


def setup(tmp_path, monkeypatch, *, stale=False, collision=False, fail=False):
    calls = []
    state = dict(arm='test',q_rad=[0.]*6,gripper_ratio=.5)
    view = dict(after=state,stationary=True,frames=[dict(frame_unix_s=time.time()-(130 if stale else 0))])
    api.save(tmp_path/'report.json',view)
    api.save(tmp_path/'body.json',dict(source=str(tmp_path),axis_robot_hypothesis=[0,1,0]))
    api.save(tmp_path/'hull.json',dict(capture=str(tmp_path/'report.json'),
        vertices_robot_m=[[0,0,1.9],[.1,0,2],[0,.1,2],[0,0,2.1]],
        support_projection=dict(alternatives=[dict(support_height_m=2 if collision else 0)])))
    class Robot:
        profile = dict(frame=dict(vertical_m=[0,0,1]),gripper=dict(empty_closed_ratio=.0014))
        def __init__(self, name): pass
        def state(self): return state
        def tool_axis(self): return [1,0,0]
        def plan_tool_roll(self, angle, **kw):
            calls.append('plan')
            return dict(ok=True,jaw_target_m=[0,0,2])
        def attached_payload(self): return nullcontext()
        def roll_tool_by(self, angle, **kw):
            calls.append(('roll',angle))
            if fail: raise RuntimeError('tracking guard')
            return dict(reached=True,achieved_angle_deg=angle)
        def hold(self): calls.append('hold')
    monkeypatch.setitem(sys.modules,'hub.motion',types.SimpleNamespace(Arm=Robot))
    def capture(**kw):
        calls.append('capture')
        return dict(snapshot=dict(url='actual-after'))
    monkeypatch.setitem(sys.modules,'hub.multiview',types.SimpleNamespace(snapshot_all=capture))
    options = dict(hub_root='/hub',arm='test',camera='test',hull=tmp_path/'hull.json',
        body_review=tmp_path/'body.json',output=tmp_path/'run',scene_review='reviewed whole object',execute=True)
    return options,calls,state


@pytest.mark.parametrize('reason',['stale','collision','empty'])
def test_evidence_and_sweep_fail_before_dispatch(tmp_path,monkeypatch,reason):
    options,calls,state = setup(tmp_path,monkeypatch,stale=reason=='stale',collision=reason=='collision')
    if reason=='empty': state['gripper_ratio']=1.
    result = api.run(**options)
    assert not result['motion_commanded'] and not result['motion_outcome_unknown']
    assert not any(isinstance(call,tuple) for call in calls)


@pytest.mark.parametrize('fail',[False,True])
def test_native_result_or_fault_is_captured_without_replay(tmp_path,monkeypatch,fail):
    options,calls,_ = setup(tmp_path,monkeypatch,fail=fail)
    result = api.run(**options)
    assert calls == ['plan',('roll',30.),'hold','capture']
    assert result['status'] == ('interrupted' if fail else 'needs_image_review')
    assert result['motion_commanded'] and not result['release_authorized']
    assert result['views']['snapshot']['url'] == 'actual-after'
    with pytest.raises(FileExistsError):
        api.run(**options)
    assert len(calls)==4
