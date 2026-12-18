"""Offline checks for the additional conservative geometry guard."""
import unittest
import numpy as np
from pose_approach import CartesianJawArm


class GeometryChecks(unittest.TestCase):
    def arm(self):
        arm = object.__new__(CartesianJawArm)   # a bare instance: Arm.__new__ now picks the arm's driver by name
        arm.wmin = np.full(3, -2.)
        arm.wmax = np.full(3, 2.)
        arm.tool_pose = lambda q: (np.zeros(3), np.eye(3), np.array([q[0], 0., 0.]))
        return arm

    def audit(self, cloud, plane_z=-1., arm=None):
        return (arm or self.arm()).audit(np.zeros(6), np.array([.14, 0, 0, 0, 0, 0]),
                                        np.asarray(cloud), np.array([0., 0., 1.]),
                                        np.array([0., 0., plane_z]), (.1, -.05, .05))

    def test_free_path_passes(self):
        self.assertTrue(self.audit([[1., 1., 1.]])['ok'])

    def test_obstacle_inside_solid_is_collision(self):
        # Surface-only nearest-point checks can miss this interior obstacle.
        self.assertFalse(self.audit([[.07, 0., 0.]])['ok'])

    def test_table_is_checked_even_when_cloud_is_clear(self):
        self.assertFalse(self.audit([[1., 1., 1.]], plane_z=0.)['ok'])

    def test_intermediate_workspace_excursion_is_rejected(self):
        arm = self.arm()
        arm.tool_pose = lambda q: (np.zeros(3), np.eye(3),
                                  np.array([3.*np.sin(np.pi*q[0]/.14), 0., 0.]))
        self.assertFalse(self.audit([[1., 1., 1.]], arm=arm)['ok'])


if __name__ == '__main__':
    unittest.main()
