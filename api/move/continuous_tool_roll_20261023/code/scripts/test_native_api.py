"""Offline public continuous-roll and pose-policy contracts, 2026-10-23."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import numpy as np
import pytest

if os.environ.get('WETROBO_HUB_ROOT'):sys.path.insert(0,os.environ['WETROBO_HUB_ROOT'])
api=pytest.importorskip('hub.continuous_roll')
motion=pytest.importorskip('hub.motion')


def test_homing_preserves_enabled_but_unqualified_wrist():
    arm=object.__new__(motion.Arm)
    arm.profile={'driven_joints':list(range(6)),'pose_preserve_joints':[5]}
    q=np.array([.1,.2,.3,.4,.5,-1.2]);commands=[]
    arm.q=lambda:q.copy()
    def move(target,duration):
        commands.append(target.copy());q[:]=target
        return {}
    arm.move_joints_to=move
    result=arm._drive_to([0]*6,4.,'zero')
    assert result['reached'] and result['driven_joints']==list(range(5))
    assert commands[0][5]==-1.2
    assert arm.profile['driven_joints']==list(range(6))


@pytest.mark.parametrize('preserve',[[6],['5'],[True]])
def test_invalid_pose_policy_refused(preserve):
    arm=object.__new__(motion.Arm)
    arm.profile={'driven_joints':list(range(6)),'pose_preserve_joints':preserve}
    with pytest.raises(motion.MotionRefused):arm._pose_driven_joints()


@pytest.fixture
def arm(tmp_path,monkeypatch):
    now=[100.];q=np.zeros(6);calls=[]
    monkeypatch.setattr(api.time,'time',lambda:now[0])
    plan=dict(ok=True,start_q_rad=q.tolist(),target_q_rad=[0,0,0,0,0,np.radians(30)],
              start_rotation=np.eye(3).tolist(),jaw_target_m=[0,0,0],joint6_roll_sign=1,
              gripper_ratio=.98,sweep=dict(frame_unix_s=100.))
    fake=SimpleNamespace(q=lambda:q.copy(),gripper=lambda:.98,_fk_pose=lambda q:None,
                         plan_tool_roll=lambda *a,**kw:plan)
    monkeypatch.setattr(api.roll,'_capability',lambda arm:(None,np.tile([-3.,3.],(6,1))))
    monkeypatch.setattr(api.roll,'_pose',lambda arm,q:(api.Rotation.from_euler('z',q[5]).as_matrix(),np.zeros(3),np.zeros(3)))
    monkeypatch.setattr(api.roll,'_fresh_start',lambda *a:None)
    logfile=tmp_path/'motion.jsonl';logfile.write_text('')
    def stream(target,duration,**kwargs):
        calls.append((target.copy(),duration));kwargs['path_validator'](q)
        q[:]=target;now[0]=114.;kwargs['path_validator'](q)
        return {'log':str(logfile)}
    def settled(**kw):now[0]=116.;return True
    fake._stream=stream;fake._wait_still=settled
    return fake,q,calls,plan


def test_completed_motion_not_rejected_by_post_hold_scene_age(arm):
    robot,q,calls,plan=arm
    result=api.roll_tool_continuous(robot,30,'test')
    assert result['reached'] and len(calls)==1
    assert result['achieved_angle_deg']==pytest.approx(30)


def test_guard_fault_retains_measured_progress_and_never_retries(arm):
    robot,q,calls,plan=arm
    def fail(target,duration,**kw):
        calls.append(True);q[5]=.1
        error=RuntimeError('Joint tracking stop');error.motion_log='retained-log';raise error
    robot._stream=fail
    with pytest.raises(api.roll.ToolRollRefused) as caught:
        api.roll_tool_continuous(robot,30,'test')
    receipt=caught.value.report
    assert len(calls)==1 and not receipt['reached']
    assert receipt['achieved_angle_deg']==pytest.approx(np.degrees(.1))
    assert receipt['stream']['log']=='retained-log'


def test_refused_geometry_dispatches_nothing(arm):
    robot,q,calls,plan=arm;plan['ok']=False
    with pytest.raises(api.roll.ToolRollRefused):api.roll_tool_continuous(robot,30,'test')
    assert not calls


def test_wider_endpoint_acceptance_requires_review(arm):
    robot,*_=arm
    with pytest.raises(ValueError):api.roll_tool_continuous(robot,30,'test',tolerance_deg=1)
