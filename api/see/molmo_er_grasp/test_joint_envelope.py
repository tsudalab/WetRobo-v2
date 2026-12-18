"""Boundary regression checks for measured-start recovery, 2026-10-22."""
import unittest
import numpy as np
from validate_pose import joint_envelope_valid

class JointEnvelopeTests(unittest.TestCase):
    def verdict(self,values):
        return joint_envelope_valid(np.asarray(values)[:,None],np.array([[-1.,1.]]),[True])
    def test_inside(self):self.assertTrue(self.verdict([.5,.9,.8]))
    def test_small_measured_overshoot_recovers(self):self.assertTrue(self.verdict([1.0045,1.002,.99]))
    def test_lower_overshoot_recovers(self):self.assertTrue(self.verdict([-1.0045,-1.002,-.99]))
    def test_no_new_outside_motion(self):self.assertFalse(self.verdict([1.,1.002,.99]))
    def test_cannot_move_farther_out(self):self.assertFalse(self.verdict([1.0045,1.005,.99]))
    def test_must_finish_inside(self):self.assertFalse(self.verdict([1.0045,1.002]))
    def test_large_initial_error_refused(self):self.assertFalse(self.verdict([1.02,.99]))
    def test_cannot_cross_other_limit(self):self.assertFalse(self.verdict([1.0045,.0,-1.001,.0]))
    def test_nonfinite_refused(self):self.assertFalse(self.verdict([1.,float('nan'),.9]))
    def test_explicit_measured_recovery_keeps_target_bound(self):
        bounds=np.array([[-1.,1.]])
        self.assertTrue(joint_envelope_valid(np.array([[1.032],[1.01],[.99]]),bounds,[True],np.radians(2)))
        self.assertFalse(joint_envelope_valid(np.array([[1.032],[1.033],[.99]]),bounds,[True],np.radians(2)))
        self.assertFalse(joint_envelope_valid(np.array([[1.032],[1.02]]),bounds,[True],np.radians(2)))

if __name__=='__main__':unittest.main()
