"""Offline checks for height-preserving local image positioning (2026-10-24)."""
import unittest
import numpy as np
from probe_image_goal import solve_image_delta, hover_image_delta

class ImageGoalSolverTests(unittest.TestCase):
    def test_prescribed_vertical_travel_and_pixels(self):
        j=np.array([[700.,90.,-20.],[-60.,-780.,240.]])
        up=np.array([0.,1.,1.])/np.sqrt(2)
        goal=np.array([-30.,-15.])
        for vertical in (0.,.02):
            delta=solve_image_delta(j,goal,up,vertical)
            np.testing.assert_allclose(j@delta,goal,atol=1e-10)
            self.assertAlmostEqual(float(up@delta),vertical)

    def test_height_projection_prevents_aligning_hover_to_surface_pixel(self):
        j=np.array([[100.,0.,0.],[0.,100.,-100.]])
        report={'selections':{'tip':{'height_above_table_m':.08},
                              'cap':{'height_above_table_m':.02}}}
        delta,height=hover_image_delta(j,[0,0,1],[50,50],[40,40],report,['tip'],'cap')
        self.assertAlmostEqual(height,.06)
        np.testing.assert_allclose(delta,[-10.,-16.])

    def test_camera_plane_projection_keeps_target_depth(self):
        report={'selections':{'tip':{'height_above_table_m':.08},
                  'cap':{'height_above_table_m':.02,'point_m':[0.,.1,1.]}},
                'table_plane_camera':{'normal':[0.,-1.,0.]},
                'intrinsics':{'fx':600.,'fy':600.,'cx':320.,'cy':240.}}
        delta,height=hover_image_delta(np.zeros((2,3)),[0,0,1],
            [330,280],[320,300],report,['tip'],'cap',True)
        np.testing.assert_allclose(delta,[-10,-16])

if __name__=='__main__': unittest.main()
