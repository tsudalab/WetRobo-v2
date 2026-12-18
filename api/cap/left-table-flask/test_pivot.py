"""Offline geometry check for the eccentric crown pivot used on the left table."""
import unittest
import numpy as np
from cycle import crown_path


class PivotTest(unittest.TestCase):
    def test_eccentric_canted_pivot(self):
        up = np.array([.6, 0., .8])
        top = np.array([120., -330., 95.])
        jaw = np.array([.8, 0., -.6])
        offset = 5 * jaw - 9 * up
        p = dict(tip=top + offset, axis=-up, jaw=jaw)
        bias = np.array([2., -1., 0.])
        steps = crown_path(p, top, up, 90., -3., bias)
        self.assertEqual(len(steps), 4)
        for i, (tip, axis, line) in enumerate(steps, 1):
            center = top + i / 4 * (bias - 3 * up)
            np.testing.assert_allclose(tip, center + 5 * line - 9 * up, atol=1e-8)
            np.testing.assert_allclose(axis, -up, atol=1e-8)
        np.testing.assert_allclose(steps[-1][2], [0, -1, 0], atol=1e-8)
