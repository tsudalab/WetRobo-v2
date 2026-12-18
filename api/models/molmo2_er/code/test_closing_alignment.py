"""Unoriented closing-line geometry tests, no hub/capture, 2026-10-12."""
import unittest
import numpy as np
from rank_closing_alignment import alignment


class ClosingAlignmentTests(unittest.TestCase):
    def test_reversed_closing_axis_is_same_finger_line(self):
        result=alignment([-1,0,0],[1,0,0],[0,0,1])
        self.assertEqual(result['support_plane_alignment_deg'],0)
        self.assertEqual(result['full_3d_alignment_deg'],0)

    def test_planar_match_does_not_hide_tilt(self):
        angle=np.radians(35)
        result=alignment([np.cos(angle),0,np.sin(angle)],[1,0,0],[0,0,1])
        self.assertAlmostEqual(result['support_plane_alignment_deg'],0)
        self.assertAlmostEqual(result['full_3d_alignment_deg'],35)
        self.assertAlmostEqual(result['closing_axis_tilt_from_support_deg'],35)

    def test_vertical_closing_has_undefined_planar_direction(self):
        result=alignment([0,0,1],[1,0,0],[0,0,1])
        self.assertIsNone(result['support_plane_alignment_deg'])
        self.assertEqual(result['full_3d_alignment_deg'],90)

    def test_actual_up_and_input_arrays_are_not_modified(self):
        up=np.array([0.,1.,1.]);closing=np.array([2.,0.,0.]);desired=np.array([1.,0.,0.])
        result=alignment(closing,desired,up)
        self.assertEqual(result['support_plane_alignment_deg'],0)
        np.testing.assert_array_equal(up,[0,1,1])
        np.testing.assert_array_equal(closing,[2,0,0])


if __name__=='__main__':unittest.main()
