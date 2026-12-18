"""Offline geometry regressions, first checked 2026-10-10; synthetic points only."""
import unittest
import numpy as np

from lift_route import (height_above_table, intersect_height, phase_heights,
                        model_to_original_upright, project, raw_to_upright, upright_to_raw)


class GeometryTests(unittest.TestCase):
    def test_crop_and_resize_pixel_centers(self):
        transform = {'crop_box_xyxy':[100,200,400,600], 'resize_scale':1}
        np.testing.assert_allclose(model_to_original_upright([500,250], [300,400], transform), [250,300])
        transform['resize_scale'] = [2,3]
        np.testing.assert_allclose(model_to_original_upright([0,0], [600,1200], transform), [99.75, 199+2/3])
        desired = np.array([253.1, 456.7])
        scaled = (desired-[100,200]+.5)*[2,3]-.5
        np.testing.assert_allclose(model_to_original_upright(scaled/[600,1200]*1000, [600,1200], transform), desired)

    def test_clockwise_pixel_centers_and_non_square_roundtrip(self):
        np.testing.assert_array_equal(raw_to_upright([0, 0], 720, 960, 90), [959, 0])
        np.testing.assert_array_equal(raw_to_upright([719, 959], 720, 960, 90), [0, 719])
        for raw in ([0., 959.], [331.5416, 474.4608], [719., 0.]):
            upright = raw_to_upright(raw, 720, 960, 90)
            np.testing.assert_allclose(upright_to_raw(upright, 720, 960, 90), raw)

    def test_tilted_plane_vertical_height_and_reprojection(self):
        k = np.array([600., 610., 360., 480.])
        n = np.array([.2, -.4, -.8])
        up = np.array([0., 0., -1.])
        uv = np.array([410.25, 513.8])
        for h in [0., .015, .065, .21]:
            xyz = intersect_height(uv, k, n, .8, up, h)
            self.assertAlmostEqual(height_above_table(xyz, n, .8, up), h)
            np.testing.assert_allclose(project(xyz, k), uv, atol=1e-10)
        # A normal/offset scale or sign change must leave the same plane.
        np.testing.assert_allclose(intersect_height(uv,k,n,.8,up,.015),
                                   intersect_height(uv,k,-3*n,-2.4,up,.015))

    def test_impossible_intersections_are_not_clamped(self):
        k = np.array([100., 100., 50., 50.])
        with self.assertRaises(ValueError):
            intersect_height([50,50], k, np.array([1.,0.,0.]), .5, np.array([1.,0.,0.]), .01)
        with self.assertRaises(ValueError):
            intersect_height([50,50], k, np.array([0.,0.,1.]), .5, np.array([0.,0.,1.]), .01)

    def test_height_interpolation_preserves_phase_count(self):
        points = [{'phase':p} for p in ['start','approach','approach','grasp','lift']]
        np.testing.assert_allclose(phase_heights(points,.215,.015,.05), [.215,.14,.065,.015,.065])
        for phases in (['approach','grasp','lift'], ['start','grasp','lift'],
                       ['start','approach','lift','grasp']):
            with self.assertRaises(ValueError):
                phase_heights([{'phase':p} for p in phases], .2, .015, .05)


if __name__ == '__main__':
    unittest.main()
