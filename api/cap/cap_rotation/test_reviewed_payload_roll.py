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


def setup(tmp_path, monkeypatch, *, stale=False, collision=False, fail=False, contact=False):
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
        def roll_tool_continuous(self, angle, **kw):
            calls.append(('continuous',angle,kw))
            if fail: raise RuntimeError('continuous fault')
            result=dict(reached=False,achieved_angle_deg=angle-2,remaining_angle_deg=2)
            if contact: result['stream']={'contact':{'torque_at_contact_Nm':[0,0,0,0,0,5.43]}}
            return result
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


def test_visual_recovery_preserves_unknown_attachment_and_uses_public_roll(tmp_path, monkeypatch):
    options, calls, _ = setup(tmp_path, monkeypatch)
    options.update(hull=None, body_review=None, angle_deg=-25,
                   reviewed_views=tmp_path/'report.json')
    result = api.run(**options)
    assert calls == ['plan', ('roll', -25.), 'hold', 'capture']
    assert result['alignment']['attachment_verified'] is False
    assert result['payload_sweep'] is None
    assert result['geometry_evidence'] == 'explicit_scene_review_only'
    assert result['release_authorized'] is False


def test_visual_recovery_keeps_existing_observation_validation(tmp_path, monkeypatch):
    options, calls, _ = setup(tmp_path, monkeypatch, stale=True)
    options.update(hull=None, body_review=None, angle_deg=25,
                   reviewed_views=tmp_path/'report.json')
    result = api.run(**options)
    assert not result['motion_commanded']
    assert calls == []


@pytest.mark.parametrize('fail',[False,True])
def test_continuous_payload_delegates_once_and_retains_partial_result(tmp_path, monkeypatch, fail):
    options,calls,_ = setup(tmp_path,monkeypatch,fail=fail)
    options.update(hull=None,body_review=None,angle_deg=150,
                   reviewed_views=tmp_path/'report.json',duration_s=3.)
    result=api.run(**options)
    assert calls == ['plan',('continuous',150.,{'camera':'test','duration_s':3.}),'hold','capture']
    assert result['dispatch_mode']=='continuous'
    assert result['status']==('interrupted' if fail else 'angle_unconfirmed')
    assert result['views']['snapshot']['url']=='actual-after'
    assert result['motion_outcome_unknown'] is False
    if not fail:
        assert result['roll']['achieved_angle_deg']==148
        assert result['roll']['remaining_angle_deg']==2


def test_native_contact_report_is_distinct_from_ordinary_underreach(tmp_path,monkeypatch):
    options,calls,_=setup(tmp_path,monkeypatch,contact=True)
    options.update(duration_s=4.)
    result=api.run(**options)
    assert result['status']=='stopped_by_contact'
    assert result['roll']['stream']['contact']['torque_at_contact_Nm'][-1]==5.43
    assert len([call for call in calls if isinstance(call,tuple)])==1
    assert calls[-2:]==['hold','capture']
