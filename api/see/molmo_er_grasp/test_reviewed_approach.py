"""Check that composed approach acceptance preserves all hard plan refusals."""
import copy
from types import SimpleNamespace
from unittest.mock import patch
from validate_pose import plan_reviewed_approach


def candidate(reasons=None, residual=.004, angle=.4):
    return dict(valid=False, reasons=reasons or ['nominal_terminal_position_residual'],
                residuals={'nominal_terminal': {'position_to_goal_m': residual, 'tool_axis_deg': angle}})


def apply(plan):
    arm = SimpleNamespace(profile={'tool': {'jaw_point_link6_m': [0, 0, .121]}})
    with patch('validate_pose.plan_pose', return_value=copy.deepcopy(plan)):
        return plan_reviewed_approach(arm, [0, 0, 1], [0, 0, -1])


def test_deadband_residual_retains_strict_evidence():
    result = apply(candidate())
    assert result['valid'] and not result['strict_pose_valid']
    assert result['strict_pose_reasons'] == ['nominal_terminal_position_residual']
    assert result['residuals']['nominal_terminal']['position_to_goal_m'] == .004


def test_joint_solver_axis_and_large_jaw_residual_still_refuse():
    for reason in ['joint_limit', 'solver_position_residual', 'public_API_branch_jump',
                   'nominal_terminal_axis_residual']:
        assert not apply(candidate(['nominal_terminal_position_residual', reason]))['valid']
    assert not apply(candidate(residual=.007, angle=1.9))['valid']
