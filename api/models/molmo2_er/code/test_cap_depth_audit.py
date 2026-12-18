"""Synthetic depth audit checks, 2026-10-12; no Hub or hardware imports."""
import unittest
import numpy as np
from audit_cap_depth import backproject, statistics


class DepthAuditTests(unittest.TestCase):
    def test_high_returns_are_not_hidden_by_median(self):
        heights=np.zeros((10,10));heights[2:4,2:4]=.02
        result=statistics(np.ones((10,10),bool),np.ones((10,10),bool),heights)
        self.assertEqual(result['height_percentiles_m']['median'],0)
        self.assertEqual(result['band_counts']['0.01_to_0.04_m'],4)
        self.assertEqual(result['connected_10_to_40mm_component_sizes_8_connected'],[4])

    def test_native_pixel_centers_and_invalid_exclusion(self):
        xyz=backproject(np.ones((2,2)),[100,100,0,0],[2,2])
        np.testing.assert_allclose(xyz[0,0],[.005,.005,1])
        np.testing.assert_allclose(xyz[1,1],[.025,.025,1])
        result=statistics(np.ones((2,2),bool),np.array([[True,False],[True,True]]),np.array([[0,.02],[0,0]]))
        self.assertEqual(result['valid_depth_pixels'],3)
        self.assertEqual(result['band_counts']['0.01_to_0.04_m'],0)


if __name__=='__main__':unittest.main()
