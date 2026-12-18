"""Retreat orientation changes must preserve the jaw lift, 2026-10-12."""
import unittest
import numpy as np
from finish_grasp import retreat_goal


class RetreatGoalTests(unittest.TestCase):
    def test_direction_change_keeps_jaw_target_in_tilted_frame(self):
        jaw = np.array([.3, .1, .6])
        up = np.array([0., 1., 1.])/np.sqrt(2)
        goal, axis = retreat_goal(jaw, [.3,.2,.7], [0,0,.121], up, [.1,-.7,-.7])
        np.testing.assert_allclose(goal+axis*.121, jaw+.05*up)

    def test_default_fixed_orientation_and_nonaxial_rejection(self):
        goal, axis = retreat_goal([.3,.1,.6], [.3,.2,.7], [0,0,.121], [0,0,1])
        np.testing.assert_allclose(goal, [.3,.2,.75])
        self.assertIsNone(axis)
        with self.assertRaises(ValueError):
            retreat_goal([.3,.1,.6], [.3,.2,.7], [.01,0,.121], [0,0,1], [0,0,-1])


if __name__ == '__main__': unittest.main()
