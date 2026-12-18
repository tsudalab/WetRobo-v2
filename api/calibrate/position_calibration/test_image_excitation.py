"""Regression for the stationary-background fit failure, 2026-10-17.

No camera or hardware calls. A low holdout residual must not validate a feature
set whose response is below its measured image variation.
"""
import unittest
from empirical_motion import assert_observable_tool_motion

def row(delta,noise=.5,background=.1):
    return dict(delta_image_px=delta,tracking_p95_px=noise,
                background={'maximum_camera_shift_px':background})

class Excitation(unittest.TestCase):
    def test_stationary_background_with_small_residual_is_rejected(self):
        with self.assertRaises(RuntimeError):
            assert_observable_tool_motion([row([.317,.044]),row([.088,-.096]),row([-.209,.146]),row([-.147,.009])])

    def test_measurable_tool_response_is_accepted(self):
        assert_observable_tool_motion([row([10,9]),row([-30,15]),row([-20,-15])])

    def test_large_but_noisy_response_is_not_evidence(self):
        with self.assertRaises(RuntimeError):
            assert_observable_tool_motion([row([10,9],noise=4)])

if __name__=='__main__':unittest.main()
