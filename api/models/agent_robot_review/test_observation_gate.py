"""Fault-injection checks for image screening; last exercised 2026-10-09.

These tests cover absent, stale, clipped and malformed observations. No robot
imports or commands. They do not validate target recognition or physical safety.
"""
import unittest
import numpy as np
from observation_gate import assess


class ObservationTests(unittest.TestCase):
    def good(self):
        return np.repeat(np.arange(256, dtype=np.uint8)[None, :, None], 3, axis=2)

    def test_textured_fresh_control(self):
        self.assertTrue(assess(self.good(), .1)['observation_usable'])

    def test_black_frame(self):
        self.assertIn('almost_black', assess(np.zeros((20, 20, 3)), .1)['reasons'])

    def test_white_frame(self):
        self.assertIn('almost_white', assess(np.full((20, 20, 3), 255), .1)['reasons'])

    def test_stale_fresh_looking_frame(self):
        self.assertFalse(assess(self.good(), 30.)['observation_usable'])

    def test_unknown_and_future_timestamp(self):
        for age in [float('nan'), float('inf'), -1.]:
            self.assertFalse(assess(self.good(), age)['observation_usable'])

    def test_flat_image(self):
        self.assertFalse(assess(np.full((20, 20, 3), 80), .1)['observation_usable'])

    def test_malformed_image(self):
        for array in [np.zeros((20, 20)), np.zeros((0, 0, 3)),
                      np.full((20, 20, 3), np.nan), np.full((20, 20, 3), -1)]:
            self.assertFalse(assess(array, .1)['observation_usable'])


if __name__ == '__main__':
    unittest.main()
