"""Feedback-goal behavior with simulated encoders only; no hardware, 2026-10-20."""
import numpy as np
import pytest

from test_angle_target_legacy import Arm, roll, world


class GoalArm(Arm):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.holds = 0
        self.hold_shift = 0.

    def hold(self):
        self.holds += 1
        self.actual[5] += self.hold_shift

    def _wait_still(self, **kwargs):
        return True


@pytest.mark.parametrize('angle', [-30., 30.])
def test_underreach_converges_and_receipt_uses_held_measurement(world, angle):
    arm = GoalArm()
    arm.response = .8
    start = arm.q()[5]
    result = roll.roll_tool_by(arm, angle, 'side')
    assert result['reached'] and result['hold_completed'] and arm.holds == 1
    assert result['achieved_angle_deg'] == pytest.approx(np.degrees(arm.q()[5]-start))
    assert result['remaining_angle_deg'] == pytest.approx(angle-result['achieved_angle_deg'])
    assert abs(result['remaining_angle_deg']) <= .5
    assert len(arm.streams) > 4


@pytest.mark.parametrize('angle', [-360., 360.])
def test_full_turn_requires_actual_unwrapped_travel(world, angle):
    arm = GoalArm()
    arm.actual[5] = 0.
    arm.profile['limits']['tool_roll_joint_rad'] = [-7., 7.]
    arm.ik.model.jnt_range[5] = [-7., 7.]
    result = roll.roll_tool_by(arm, angle, 'side')
    assert result['reached']
    assert result['achieved_angle_deg'] == pytest.approx(angle)
    assert len(arm.streams) >= 45  # Same final orientation is not a completed turn.
    assert abs(arm.q()[5]) == pytest.approx(2*np.pi)
    assert result['plan']['sample_count'] > 300
    previous = np.zeros(6)
    for command in arm.streams:
        assert np.max(abs(command-previous)) <= .14 + 1e-9
        previous = command


def test_unregistered_full_turn_refuses_before_motion(world):
    arm = GoalArm()
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm, 360, 'side')
    assert not caught.value.report['reached']
    assert not arm.streams and arm.holds == 0 and world['captures'] == 0


def test_disabled_joint_never_enabled_or_held(world):
    arm = GoalArm(driven=False)
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm, 30, 'side')
    assert caught.value.report['achieved_angle_deg'] is None
    assert not arm.streams and arm.holds == 0 and arm.last_fk is None
    assert arm.profile['driven_joints'] == [0, 1, 2, 3, 4]


@pytest.mark.parametrize('error', [RuntimeError('torque stop'), ValueError('driver fault')])
def test_guard_exception_never_retried_and_retains_partial_progress(world, error):
    class FailingArm(GoalArm):
        def _stream(self, target, duration):
            if self.streams:
                self.guard_failure = error
            return super()._stream(target, duration)
    arm = FailingArm()
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm, 30, 'side')
    result = caught.value.report
    assert caught.value.__cause__ is error
    assert result['failed_criteria'] == ['guarded_stream_failed']
    assert 0 < result['achieved_angle_deg'] < 30
    assert result['remaining_angle_deg'] > 0 and not result['reached']
    assert len(arm.streams) == 2 and arm.holds == 1


@pytest.mark.parametrize('response', [0., -.5, .1])
def test_stall_wrong_direction_and_insufficient_progress_stop(world, response):
    arm = GoalArm()
    arm.response = response
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm, 30, 'side')
    assert not caught.value.report['reached']
    assert len(arm.streams) == 1 and arm.holds == 1


def test_timeout_prevents_a_further_segment(world, monkeypatch):
    now = [0.]
    monkeypatch.setattr(roll.time, 'monotonic', lambda: now[0])
    class SlowArm(GoalArm):
        def _stream(self, target, duration):
            result = super()._stream(target, duration)
            now[0] += 10
            return result
    arm = SlowArm()
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm, 30, 'side', timeout_s=5)
    assert 'time_budget_exhausted' in caught.value.report['failed_criteria']
    assert len(arm.streams) == 1 and arm.holds == 1
    assert caught.value.report['elapsed_s'] == 10


def test_timeout_during_planning_dispatches_nothing(world, monkeypatch):
    now = [0.]
    monkeypatch.setattr(roll.time, 'monotonic', lambda: now[0])
    original = roll.plan_tool_roll
    def slow_plan(*args, **kwargs):
        result = original(*args, **kwargs)
        now[0] += 10
        return result
    monkeypatch.setattr(roll, 'plan_tool_roll', slow_plan)
    arm = GoalArm()
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm, 30, 'side', timeout_s=5)
    assert 'time_budget_exhausted' in caught.value.report['failed_criteria']
    assert not arm.streams and arm.holds == 0


def test_hold_drift_invalidates_previous_success(world):
    arm = GoalArm()
    arm.hold_shift = -.02
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm, 30, 'side')
    result = caught.value.report
    assert not result['reached'] and result['remaining_angle_deg'] > .5
    assert 'endpoint_outside_tolerance' in result['failed_criteria']
    assert arm.holds == 1


def test_unexpected_refresh_failure_still_holds_after_partial_motion(world, monkeypatch):
    now = [roll.time.time()]
    monkeypatch.setattr(roll.time, 'time', lambda: now[0])
    original = roll._sweep
    def sweep(*args, **kwargs):
        if world['captures']:
            raise RuntimeError('camera disconnected')
        return original(*args, **kwargs)
    monkeypatch.setattr(roll, '_sweep', sweep)
    class DelayedArm(GoalArm):
        def _stream(self, target, duration):
            result = super()._stream(target, duration)
            now[0] += 20
            return result
    arm = DelayedArm()
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm, 30, 'side')
    assert caught.value.report['error'] == 'camera disconnected'
    assert caught.value.report['achieved_angle_deg'] > 0
    assert arm.holds == 1 and len(arm.streams) == 1


def test_hold_failure_never_reports_success(world):
    class HoldFailure(GoalArm):
        def hold(self):
            raise RuntimeError('hold failed')
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(HoldFailure(), 30, 'side')
    assert not caught.value.report['reached']
    assert 'hold_failed' in caught.value.report['failed_criteria']


def test_unsettled_held_pose_is_not_success(world):
    class UnsettledArm(GoalArm):
        def _wait_still(self, **kwargs):
            return self.holds == 0
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(UnsettledArm(), 30, 'side')
    assert not caught.value.report['reached']
    assert 'held_pose_not_settled' in caught.value.report['failed_criteria']


@pytest.mark.parametrize('kwargs', [{'timeout_s':0}, {'timeout_s':None},
    {'tolerance_deg':1}, {'segment_duration_s':.01}])
def test_invalid_inputs_do_not_actuate(world, kwargs):
    arm = GoalArm()
    with pytest.raises(ValueError):
        roll.roll_tool_by(arm, 30, 'side', **kwargs)
    assert not arm.streams and arm.holds == 0
