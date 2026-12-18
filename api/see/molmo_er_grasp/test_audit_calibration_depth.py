"""Offline projection regressions for same-frame depth audit, 2026-10-12."""
from types import SimpleNamespace
import unittest
import numpy as np
from audit_calibration_depth import residual_samples, stats


class DepthProjectionTests(unittest.TestCase):
    def frame(self):
        return SimpleNamespace(rgb=np.zeros((100, 100, 3)), depth=np.ones((50, 50)),
                               fx=50., fy=50., cx=49.5, cy=49.5, scale_x=2., scale_y=2.)

    def test_nearest_vertex_per_depth_pixel_and_sign(self):
        frame = self.frame()
        samples, _ = residual_samples(frame, [[0, 0, .9], [0, 0, 1.1]], np.eye(4))
        self.assertEqual(len(samples), 1)
        np.testing.assert_allclose(samples[0], [24, 24, .9, 1., .1])
        self.assertAlmostEqual(stats(samples)['signed_median_m'], .1)

    def test_outside_and_invalid_depth_excluded(self):
        frame = self.frame()
        frame.depth[24, 24] = np.nan
        samples, _ = residual_samples(frame, [[0, 0, 1.], [5, 0, 1.], [0, 0, -.5]], np.eye(4))
        self.assertEqual(samples.shape, (0, 5))
        self.assertFalse(stats(samples)['checked'])


if __name__ == '__main__':
    unittest.main()
