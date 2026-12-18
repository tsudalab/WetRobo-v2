"""Pure ray/triangle occlusion tests; no hub or hardware, 2026-10-12."""
import unittest
import numpy as np
from audit_endpoint_visibility import triangle_depth_at_pixels


class ProjectionTests(unittest.TestCase):
    def test_front_triangle_and_outside(self):
        tri=np.array([[[-1,-1,2],[1,-1,2],[0,1,2]]])
        result=triangle_depth_at_pixels(tri,[[0,0],[2,0]],[1,1,0,0])
        self.assertAlmostEqual(result[0],2)
        self.assertTrue(np.isinf(result[1]))

    def test_nearest_surface_and_degenerate_triangle(self):
        triangles=np.array([[[-1,-1,2],[1,-1,2],[0,1,2]],[[-2,-2,4],[2,-2,4],[0,2,4]],[[0,0,1],[0,0,1],[0,0,1]]])
        self.assertAlmostEqual(triangle_depth_at_pixels(triangles,[[0,0]],[1,1,0,0])[0],2)

    def test_perspective_correct_slanted_triangle(self):
        tri=np.array([[[-1,-1,2],[2,-2,4],[0,4,8]]])
        self.assertAlmostEqual(triangle_depth_at_pixels(tri,[[0,0]],[1,1,0,0])[0],4)


if __name__=='__main__':unittest.main()
