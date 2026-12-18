"""Check relative-frame displacement directions without robot hardware."""
import unittest
import numpy as np
from native_cap_phases import relative_tool_target, NativeCapPhases
from types import SimpleNamespace

class RelativeTargetTest(unittest.TestCase):
    def test_rotated_arm_and_offset(self):
        r = relative_tool_target([2,3,5], [1,2,3], [1,0,0], [0,0,1],
                                 [10,20,30], [0,1,0], [0,0,1])
        np.testing.assert_allclose(r['point_robot_m'], [9,21,32])

    def test_tilted_vertical_preserves_vertical_motion(self):
        up = np.array([0,1,1])/np.sqrt(2)
        r = relative_tool_target(up*.1, [0,0,0], [1,0,0], up,
                                 [1,2,3], [0,1,0], [0,0,1])
        np.testing.assert_allclose(r['point_robot_m'], [1,2,3.1])

    def test_alignment_uses_one_pass_before_returning_to_review(self):
        calls=[]
        backend=SimpleNamespace(phase=lambda action,dry:calls.append(action) or {})
        NativeCapPhases.phase(backend,dict(kind='align_reviewed_point',points={},
            output='measured',moving_point='tip',target_report='target.json'),True)
        self.assertEqual(calls[-1]['passes'],1)

if __name__ == '__main__': unittest.main()
