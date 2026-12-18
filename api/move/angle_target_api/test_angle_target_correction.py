"""Independent bounded correction tests, mocked hardware only, 2026-10-12.

Exercise signed underreach, deadband reapproach, measured overshoot and finite
budgets. These tests validate control logic, not physical actuator capability.
"""
import numpy as np
import pytest
import sys

from test_angle_target_legacy import Arm, roll, world


class VariableResponseArm(Arm):
    def __init__(self, responses):
        super().__init__()
        self.responses=list(responses)
        self.measured_states=[self.q()]

    def _stream(self,target,duration):
        if self.responses:
            self.response=self.responses.pop(0)
        result=super()._stream(target,duration)
        self.measured_states.append(self.q())
        return result


@pytest.mark.parametrize('sign',[-1,1])
def test_short_underreach_corrects_without_leaving_prechecked_interval(world,sign):
    arm=VariableResponseArm([.75,1.,1.]);start=arm.q()
    target=start[5]+sign*.05
    result=roll.roll_tool(arm,np.degrees(sign*.05),'side')
    assert result['ok']
    assert 2 < len(arm.streams) <= 4
    lo,hi=sorted([start[5],target]);previous=start
    for command,measured in zip(arm.streams,arm.measured_states[1:]):
        assert lo-1e-9 <= command[5] <= hi+1e-9
        assert lo-1e-9 <= measured[5] <= hi+1e-9
        assert .02-1e-9 <= abs(command[5]-previous[5]) <= .14+1e-9
        np.testing.assert_array_equal(command[:5],start[:5])
        previous=measured
    assert abs(arm.q()[5]-target) <= roll.JOINT6_ENDPOINT_TOLERANCE_RAD
    # Reapproach changes direction; it must have its own fresh geometric review.
    assert world['captures'] >= 2


@pytest.mark.parametrize('sign',[-1,1])
def test_measured_overshoot_never_triggers_an_unchecked_reverse(world,sign):
    arm=VariableResponseArm([1.3])
    with pytest.raises(roll.ToolRollRefused):
        roll.roll_tool(arm,np.degrees(sign*.05),'side')
    assert len(arm.streams)==1


@pytest.mark.parametrize('sign',[-1,1])
def test_small_overshoot_at_verified_limit_is_not_endpoint_success(world,sign):
    arm=VariableResponseArm([1.1]);start=arm.q()[5]
    target=start+sign*.05
    arm.profile['limits']['tool_roll_joint_rad']=(
        [target,start+.5] if sign<0 else [start-.5,target])
    # This 5 mrad overshoot is below endpoint tolerance, but lies outside both
    # the reviewed sweep and the explicitly verified joint command interval.
    with pytest.raises(roll.ToolRollRefused):
        roll.roll_tool(arm,np.degrees(sign*.05),'side')
    assert len(arm.streams)==1
    assert abs(arm.q()[5]-target)<roll.JOINT6_ENDPOINT_TOLERANCE_RAD


def test_backoff_counts_toward_total_segment_budget(world):
    arm=VariableResponseArm([.75,1.,1.])
    with pytest.raises(roll.ToolRollRefused):
        roll.roll_tool(arm,np.degrees(.05),'side',max_segments=2)
    assert len(arm.streams)==2


def test_repeated_underreach_cannot_loop_forever(world):
    arm=VariableResponseArm([.5]*100)
    with pytest.raises(roll.ToolRollRefused):
        roll.roll_tool(arm,np.degrees(.05),'side',max_segments=12,max_corrections=2)
    assert len(arm.streams)<=12
    assert world['captures']<=4


def test_old_scene_refreshes_before_second_segment(world,monkeypatch):
    now=[roll.time.time()]
    monkeypatch.setattr(roll.time,'time',lambda:now[0])
    vision=sys.modules['hub.vision'];original=vision.snapshot
    def fresh_snapshot(camera):
        frame=original(camera);frame.unix_s=now[0]
        return frame
    monkeypatch.setattr(vision,'snapshot',fresh_snapshot)
    class DelayedArm(VariableResponseArm):
        def _stream(self,target,duration):
            if len(self.streams)==1:
                assert world['captures']>=2, 'Second segment reused a >15-second-old scene'
            result=super()._stream(target,duration)
            if len(self.streams)==1:now[0]+=20
            return result
    arm=DelayedArm([1.]*10)
    result=roll.roll_tool(arm,np.degrees(.20),'side')
    assert result['ok'] and len(arm.streams)>=2 and world['captures']>=2
