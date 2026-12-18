"""Offline nominal executor and articulated geometry regressions, 2026-10-11.

Run: python -m unittest discover -s experiments/molmo_er_grasp -p test_validate_pose.py
No hub connection, hardware, images, camera or motion calls.
"""
import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from validate_pose import nominal_commands, sweep_distances


class PredictionTests(unittest.TestCase):
    def test_component_clip_not_whole_vector_interpolation(self):
        q, segments, count = nominal_commands(np.zeros(6), [.33, .1, 0, 0, 0, 0], 1, .14, .02)
        self.assertEqual(count, 3)
        np.testing.assert_allclose(q[30, :2], [.14, .1])
        np.testing.assert_allclose(q[60, :2], [.28, .1])
        np.testing.assert_allclose(q[-1, :2], [.33, .1])
        np.testing.assert_array_equal(q[:, 5], 0)
        self.assertEqual(segments[-1], 2)

    def test_segment_deadband_preserves_unreached_tail(self):
        q, _, count = nominal_commands(np.zeros(6), [.291, 0, 0, 0, 0, 0], .5, .14, .02)
        self.assertEqual(count, 2)
        self.assertAlmostEqual(q[-1, 0], .28)

    def test_minimum_jerk_and_segment_cap(self):
        q, _, count = nominal_commands(np.zeros(6), [4, 0, 0, 0, 0, 0], 1, .14, .02)
        self.assertEqual(count, 24)
        self.assertAlmostEqual(q[15, 0], .07)
        self.assertAlmostEqual(q[1, 0], .14*(10*(1/30)**3-15*(1/30)**4+6*(1/30)**5))
        self.assertAlmostEqual(q[-1, 0], 24*.14)

    def test_rotating_finger_hits_midpath_obstacle(self):
        local = np.array([[.1, 0, 0], [0, 0, 0]])
        rotations = Rotation.from_euler('z', [0, 45, 90], degrees=True).as_matrix()
        cloud = np.array([[np.sqrt(.005), np.sqrt(.005), 0]])
        distances, tool, closest = sweep_distances(local, np.zeros((3, 3)), rotations, cloud)
        self.assertGreater(distances[0], .02)
        self.assertGreater(distances[-1], .02)
        self.assertLess(distances[1], 1e-12)
        np.testing.assert_allclose(tool[1], closest[1])

    def test_empty_depth_not_pass(self):
        with self.assertRaises(ValueError):
            sweep_distances([[0, 0, 0]], np.zeros((1, 3)), np.eye(3)[None], np.empty((0, 3)))


if __name__ == '__main__':
    unittest.main()
