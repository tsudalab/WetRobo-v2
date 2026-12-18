"""Offline geometry regression for the 2026-12-15 inclined pull."""
import unittest
import numpy as np
from inclined_stroke import pull_point


class PullTest(unittest.TestCase):
    def test_irregular_vector_is_normalized(self):
        pose = dict(ee_m=[.3, .1, .4], tool_axis=[0, 0, -1])
        np.testing.assert_allclose(pull_point(pose, 25, [3, 4, 0]), [.315, .12, .4])
        np.testing.assert_allclose(pull_point(pose, 25), [.3, .1, .425])


if __name__ == '__main__':
    unittest.main()
