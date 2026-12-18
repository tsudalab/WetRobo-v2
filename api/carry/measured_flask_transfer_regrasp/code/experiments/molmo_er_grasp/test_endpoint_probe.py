"""Offline true-vertical height projection tests, 2026-10-12; no hub calls."""
import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from endpoint_probe import relative_heights, cap_height_envelope, envelope_fit, gap_visibility


class HeightTests(unittest.TestCase):
    def test_height_in_tilted_robot_frame(self):
        rotation = Rotation.from_euler('xyz', [21, -13, 42], degrees=True).as_matrix()
        origin = np.array([.1, -.3, .2])
        up = np.array([0, 1, 1])/np.sqrt(2)
        normal = rotation.T @ up
        offset = normal @ (rotation.T @ origin)
        points = np.asarray([up*.015, up*.065, up*(-.008)])
        np.testing.assert_allclose(relative_heights(points, rotation, origin, normal, offset, up), [.015, .065, -.008], atol=1e-12)

    def test_parallel_plane_invalid(self):
        with self.assertRaises(ValueError):
            relative_heights([[0, 0, 0]], np.eye(3), np.zeros(3), np.array([1, 0, 0]), 0., np.array([0, 0, 1]))

    def test_height_interval_moves_along_ray_without_mutating_nominal(self):
        obs={'camera_to_robot_rotation':np.eye(3).tolist(),'camera_origin_robot_m':[0,0,0],
             'profile':{'frame':{'vertical_m':[0,0,-1]}},
             'table_camera':{'normal':[0,0,-1],'offset_m':1.},'height_hypothesis_m':.015,
             'target_observations':[{'target_uv_raw':[60,50]},{'target_uv_raw':[61,50]}]}
        points,labels=cap_height_envelope(obs,[[100,100,50,50]]*2,[.01,.02])
        np.testing.assert_allclose(points[:2],[[.099,0,.99],[.098,0,.98]])
        self.assertEqual(obs['height_hypothesis_m'],.015)
        self.assertEqual(len(labels),4)

    def test_nominal_fit_does_not_hide_bad_envelope_corner(self):
        points=np.array([[0,0,0],[0,.025,0]])
        fit=envelope_fit(points,np.zeros(3),np.eye(3),.0694,.0231,.0148)
        self.assertFalse(fit['fits_with_declared_margin'])
        self.assertLess(fit['minimum_lateral_surface_margin_m'],0)
        fit=envelope_fit([[0,0,.014]],np.zeros(3),np.eye(3),.0694,.0231,.0148,.001)
        self.assertFalse(fit['fits_with_declared_margin'])

    def test_gap_view_visibility_foreshortening(self):
        side=gap_visibility(np.array([0.,0.,1.]),np.eye(3),.07,np.eye(3),np.zeros(3),[100,100,50,50])
        along=gap_visibility(np.array([0.,0.,1.]),Rotation.from_euler('x',90,degrees=True).as_matrix(),.07,np.eye(3),np.zeros(3),[100,100,50,50])
        self.assertAlmostEqual(side['closing_axis_angle_to_view_ray_deg'],90)
        self.assertAlmostEqual(side['projected_gap_length_px'],7)
        self.assertAlmostEqual(along['closing_axis_angle_to_view_ray_deg'],0)
        self.assertAlmostEqual(along['projected_gap_length_px'],0)


if __name__ == '__main__':
    unittest.main()
