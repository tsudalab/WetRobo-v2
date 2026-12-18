"""Saved-settling counterexample for the proposed hub fix; no motion, 2026-10-12."""
import unittest
import numpy as np
from diagnose_segment_start import reclip_pending_target


class SegmentStartTests(unittest.TestCase):
    def test_saved_joint5_settling_consumes_guard_headroom(self):
        planning = np.array([0., 0., 0., 0., .08847074210643768, 0.])
        settled = planning.copy()
        settled[4] = .07386
        final = planning.copy()
        final[4] = 1.1818271527471857
        pending = reclip_pending_target(final, planning, .14)
        self.assertGreater(np.max(abs(pending-settled)), .15)
        actual = reclip_pending_target(pending, settled, .14)
        self.assertAlmostEqual(np.max(abs(actual-settled)), .14)
        self.assertLessEqual(actual[4], final[4])

    def test_reclip_preserves_small_components_and_direction(self):
        target = np.array([.05, -.3, 0., .3, 0., 0.])
        actual = reclip_pending_target(target, np.zeros(6), .14)
        np.testing.assert_allclose(actual, [.05, -.14, 0., .14, 0., 0.])


if __name__ == '__main__':
    unittest.main()
