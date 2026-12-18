"""Regression checks for narrow retreat review; first checked 2026-10-16.

No hardware. Reject collision, closing clearance, later margin violation,
workspace violation, stale/failed articulated evidence and malformed distances.
"""
import unittest
from move_capture import monotonic_retreat_ok

class ReviewTests(unittest.TestCase):
    def check_case(self,distances,*,inside=True,audit=True):
        check={'margin_m':.02,'segments':[{'inside_workspace':inside}]}
        return monotonic_retreat_ok(check,{'ok':audit},[{'clearance_m':d} for d in distances])
    def test_occupied_start_then_continuously_increasing_clearance(self):
        self.assertTrue(self.check_case([.0197,.0219,.0249,.058]))
    def test_disallowed_cases(self):
        for distances in [[0,.03,.04],[-.01,.03,.04],[.019,.0195,.03],[.019,.04,.03],[.019,float('nan'),.04]]:
            with self.subTest(distances=distances):self.assertFalse(self.check_case(distances))
        self.assertFalse(self.check_case([.019,.03,.04],inside=False))
        self.assertFalse(self.check_case([.019,.03,.04],audit=False))

if __name__=='__main__':unittest.main()
