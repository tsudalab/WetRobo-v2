"""Test task-specific approach acceptance without weakening IK/limit guards.

Last checked 2026-10-12 against the measured run04 step2 deadband case.
"""
import unittest
from execute_route import task_pose_acceptance


class TaskPoseAcceptanceTests(unittest.TestCase):
    def pose(self, position=.00402808886, angle=.41007623, reasons=None):
        return {'valid': False, 'reasons': reasons or ['nominal_terminal_position_residual'],
                'residuals': {'nominal_terminal': {'position_to_goal_m': position, 'tool_axis_deg': angle}}}

    def test_measured_approach_case(self):
        result = task_pose_acceptance(self.pose(), 'approach', .121, .008)
        self.assertTrue(result['ok'])
        self.assertLess(result['predicted_jaw_error_upper_bound_m'], .005)

    def test_grasp_not_relaxed(self):
        self.assertFalse(task_pose_acceptance(self.pose(), 'grasp', .121, .008)['ok'])

    def test_solver_or_joint_limit_stays_rejected(self):
        for reason in ('joint_limit', 'solver_position_residual', 'nominal_terminal_axis_residual'):
            self.assertFalse(task_pose_acceptance(self.pose(reasons=['nominal_terminal_position_residual', reason]), 'approach', .121, .008)['ok'])

    def test_jaw_bound_not_just_flange_error(self):
        self.assertFalse(task_pose_acceptance(self.pose(position=.007, angle=1.9), 'approach', .121, .008)['ok'])

    def test_nonfinite_rejected(self):
        self.assertFalse(task_pose_acceptance(self.pose(position=float('nan')), 'approach', .121, .008)['ok'])


if __name__ == '__main__':
    unittest.main()
