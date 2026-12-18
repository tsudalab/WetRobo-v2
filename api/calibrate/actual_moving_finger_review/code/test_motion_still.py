"""Regression for real-duration stillness before motion baselines, 2026-10-10."""
import sys
import unittest
from unittest.mock import patch
import numpy as np
sys.path.insert(0,'/home/user/src/google/wetrobo-hub')
from hub.motion import Arm


class Clock:
    def __init__(self): self.now=0.
    def sleep(self,duration): self.now+=duration


class StillTest(unittest.TestCase):
    def run_case(self, position, timeout=6.):
        clock=Clock(); arm=object.__new__(Arm)
        arm.q=lambda: np.full(6,position(clock.now))
        with patch('hub.motion.time.monotonic',side_effect=lambda:clock.now),patch('hub.motion.time.sleep',side_effect=clock.sleep):
            result=arm._wait_still(timeout_s=timeout)
        return result,clock.now

    def test_identical_cached_reads_do_not_immediately_pass(self):
        result,elapsed=self.run_case(lambda t:0.)
        self.assertTrue(result); self.assertGreaterEqual(elapsed,1.)

    def test_slow_drift_does_not_pass_from_small_adjacent_differences(self):
        result,elapsed=self.run_case(lambda t:.0015*t,timeout=3.)
        self.assertFalse(result); self.assertGreaterEqual(elapsed,3.)

    def test_waits_for_movement_to_end(self):
        result,elapsed=self.run_case(lambda t:.004*min(t,2.))
        self.assertTrue(result); self.assertGreaterEqual(elapsed,3.)


if __name__=='__main__': unittest.main()
