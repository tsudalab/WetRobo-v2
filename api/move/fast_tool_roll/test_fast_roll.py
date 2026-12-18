"""Maximum-goal and explicit endpoint acceptance tests; no hardware, 2026-10-22."""
import importlib.util
from pathlib import Path
import sys
import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'angle_target_api'))
from test_angle_target_legacy import world  # Existing fake cloud and robot geometry.
from test_angle_goal import GoalArm

spec = importlib.util.spec_from_file_location('fast_roll', HERE/'proposed/hub/tool_roll.py')
roll = importlib.util.module_from_spec(spec)
spec.loader.exec_module(roll)


def test_exact_aperture_boundary_is_not_binary_float_fault(world):
    arm=GoalArm();arm.gripper=lambda:.6142857142857143
    roll._fresh_start(arm,arm.q(),.6242857142857143)
    arm.gripper=lambda:.6142847142857143
    with pytest.raises(roll.ToolRollRefused,match='opening changed'):
        roll._fresh_start(arm,arm.q(),.6242857142857143)


@pytest.mark.parametrize('direction', [-1, 1])
def test_maximum_intersects_current_runtime_and_reviewed_limits(world, direction):
    arm = GoalArm()
    selection = roll.maximum_tool_roll(arm, direction, angle_limit_deg=60)
    bound = arm.profile['limits']['tool_roll_joint_rad'][direction == 1]
    assert abs(selection['angle_deg']) == pytest.approx(min(60, abs(np.degrees(bound-arm.q()[5]))))
    result = roll.roll_tool_max(arm, direction, 'side', angle_limit_deg=60)
    assert result['reached']
    assert result['maximum_selection']['angle_deg'] == selection['angle_deg']
    assert all(abs(b[5]-a[5]) <= .14+1e-9 for a,b in zip(
        [np.array([0,0,0,0,0,-1]), *arm.streams[:-1]], arm.streams))


def test_maximum_remeasures_every_call(world):
    arm = GoalArm()
    first = roll.maximum_tool_roll(arm, -1)
    arm.actual[5] -= .5
    second = roll.maximum_tool_roll(arm, -1)
    assert abs(first['angle_deg'])-abs(second['angle_deg']) == pytest.approx(np.degrees(.5))
    assert not arm.streams


@pytest.mark.parametrize('direction', [0, 2, True, 'largest'])
def test_invalid_direction_does_not_move(world, direction):
    arm = GoalArm()
    with pytest.raises(ValueError): roll.maximum_tool_roll(arm, direction)
    assert not arm.streams


def test_maximum_cannot_enable_excluded_joint(world):
    arm = GoalArm(driven=False)
    with pytest.raises(roll.ToolRollRefused, match='driven_joints'):
        roll.roll_tool_max(arm, -1, 'side')
    assert not arm.streams and world['captures'] == 0
    assert arm.last_fk is None


def test_one_degree_acceptance_avoids_deadband_backoff(world):
    arm = GoalArm(); arm.response = .9
    result = roll.roll_tool_by(arm, 16.39499165, 'side', segment_duration_s=1,
        tolerance_deg=1, endpoint_review='Reviewed locked-cap speed trial', max_corrections=0)
    assert result['reached'] and .5 < result['remaining_angle_deg'] < 1
    assert len(arm.streams) == 3 and result['corrections'] == []
    assert set(result['timings_s']) == {'planning_s','refresh_s','stream_s','settling_s'}


@pytest.mark.parametrize('tolerance,review', [(1,''), (1.01,'reviewed'), (float('nan'),'reviewed')])
def test_endpoint_acceptance_is_explicit_and_bounded(world, tolerance, review):
    arm = GoalArm()
    with pytest.raises(ValueError):
        roll.roll_tool_by(arm, 10, 'side', tolerance_deg=tolerance, endpoint_review=review)
    assert not arm.streams


def test_native_fault_is_not_retried_in_maximum_mode(world):
    arm = GoalArm(); arm.guard_failure = RuntimeError('native tracking stop')
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_max(arm, -1, 'side', angle_limit_deg=60)
    assert len(arm.streams) == 1 and arm.holds == 1
    assert caught.value.report['maximum_selection']['direction'] == -1
    assert 'guarded_stream_failed' in caught.value.report['failed_criteria']


def test_maximum_still_checks_entire_geometric_sweep(world):
    arm = GoalArm()
    world['cloud'] = np.array([[0.,0.,.5]])
    with pytest.raises(roll.ToolRollRefused):
        roll.roll_tool_max(arm, -1, 'side', angle_limit_deg=60, margin_m=.1)
    assert not arm.streams
