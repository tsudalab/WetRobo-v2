"""Regression for physical-vs-visible-centre registration, 2026-10-10."""
import sys
import unittest
sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub.calibrate import centroid_check_error


class ReferenceTest(unittest.TestCase):
    def test_legacy(self):
        self.assertAlmostEqual(centroid_check_error([.01, 0, 0], [0, 0, 0], {}), .01)

    def test_metric_refinement_preserves_real_drift(self):
        record = {'centre_check_offset_robot_m':[.01, .02, -.02]}
        self.assertAlmostEqual(centroid_check_error([.01, .02, -.02], [0, 0, 0], record), 0.)
        self.assertAlmostEqual(centroid_check_error([.04, .02, -.02], [0, 0, 0], record), .03)

    def test_invalid_offset_is_not_accepted(self):
        with self.assertRaises(ValueError):
            centroid_check_error([0, 0, 0], [0, 0, 0], {'centre_check_offset_robot_m':[float('nan')]*3})


if __name__ == '__main__':
    unittest.main()
