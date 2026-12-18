"""Offline regression tests for signed parallel-jaw roll; checked 2026-10-12."""
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from derive_tool_roll import closing_roll_candidates


class ToolRollDirectionsTest(unittest.TestCase):
    def test_parallel_jaw_sign_equivalence(self):
        first = closing_roll_candidates([1, 0, 0], [0, 0, 1], [0, 1, 0])
        second = closing_roll_candidates([1, 0, 0], [0, 0, 1], [0, -1, 0])
        self.assertEqual(first['angle_candidates_deg'], [-90, 90])
        self.assertEqual(first['angle_candidates_deg'], second['angle_candidates_deg'])

    def test_frame_invariance_and_signed_rotation(self):
        rotation = Rotation.from_euler('xyz', [32, -78, 51], degrees=True)
        current, axis = rotation.apply([[1, 0, 0], [0, 0, 1]])
        desired = rotation.apply(Rotation.from_euler('z', 41, degrees=True).apply([1, 0, 0]))
        result = closing_roll_candidates(current, axis, desired)
        self.assertAlmostEqual(result['angle_candidates_deg'][0], 41)
        self.assertAlmostEqual(result['angle_candidates_deg'][1], -139)

    def test_unachievable_direction_reports_residual(self):
        result = closing_roll_candidates([1, 0, 0], [0, 0, 1], [0, 1, 1])
        self.assertAlmostEqual(result['minimum_direction_residual_deg'], 45)

    def test_degenerate_or_invalid_axes_refused(self):
        for desired in ([0, 0, 1], [0, 0, 0], [np.nan, 1, 0]):
            with self.assertRaises(ValueError):
                closing_roll_candidates([1, 0, 0], [0, 0, 1], desired)
        with self.assertRaises(ValueError):
            closing_roll_candidates([1, 0, 1], [0, 0, 1], [0, 1, 0])


if __name__ == '__main__':
    unittest.main()
