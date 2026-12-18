"""Exercise stale-frame rejection and renewed settling after drift, 2026-10-16."""
import unittest
from settling import SettledFrameGate


def observation(t,q=0.,frame=None,digest=None):
    f=t-.02 if frame is None else frame
    return dict(read_start_s=t,read_end_s=t+.01,q_before=[q]*6,q_after=[q]*6,
                frame_s=f,age_s=t+.01-f,rgb_sha256=str(f) if digest is None else digest)


class SettlingTests(unittest.TestCase):
    def test_requires_stable_window_then_new_frame(self):
        gate=SettledFrameGate(0.,stable_s=1.)
        for t in (0.,.25,.5,.75,1.):self.assertFalse(gate.observe(observation(t)))
        self.assertTrue(gate.observe(observation(1.25)))

    def test_drift_restarts_window(self):
        gate=SettledFrameGate(0.,stable_s=1.)
        for t in (0.,.25,.5):self.assertFalse(gate.observe(observation(t)))
        for t in (.75,1.,1.25,1.5,1.75):
            self.assertFalse(gate.observe(observation(t,q=.002)))
        self.assertTrue(gate.observe(observation(2.,q=.002)))

    def test_cached_or_identical_images_never_pass(self):
        for frozen_pixels in (False,True):
            gate=SettledFrameGate(0.)
            for t in (0.,.25,.5,.75,1.,1.25,1.5,2.):
                row=observation(t,frame=None if frozen_pixels else .1,digest='unchanged')
                self.assertFalse(gate.observe(row))

    def test_invalid_feedback_rejected(self):
        with self.assertRaises(RuntimeError):SettledFrameGate(0.).observe(observation(1.,q=float('nan')))

    def test_half_second_default_still_requires_newer_publication(self):
        gate=SettledFrameGate(0.)
        for t in (0.,.25,.5):self.assertFalse(gate.observe(observation(t)))
        self.assertTrue(gate.observe(observation(.75)))


if __name__=='__main__':unittest.main()
