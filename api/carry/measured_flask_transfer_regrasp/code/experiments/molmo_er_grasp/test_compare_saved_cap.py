"""Pure saved-ray regression cases; no camera, hub or robot imports, 2026-10-12."""
import unittest
import numpy as np
from compare_saved_cap import fixed_plane_point


class FixedPlaneTests(unittest.TestCase):
    def setUp(self):
        self.old = {'camera_to_robot_rotation': np.eye(3).tolist(), 'camera_origin_robot_m': [0., 0., 0.],
                    'profile': {'frame': {'vertical_m': [0., 0., -1.]}},
                    'table_camera': {'normal': [0., 0., -1.], 'offset_m': 1.}, 'height_hypothesis_m': .02}

    def test_pixel_shift_at_fixed_height(self):
        center = fixed_plane_point([50, 50], [100, 100, 50, 50], self.old)
        shifted = fixed_plane_point([51, 50], [100, 100, 50, 50], self.old)
        np.testing.assert_allclose(center, [0, 0, .98])
        np.testing.assert_allclose(shifted-center, [.0098, 0, 0])

    def test_intrinsics_preserve_same_ray_after_scaling(self):
        a = fixed_plane_point([60, 40], [100, 100, 50, 50], self.old)
        b = fixed_plane_point([120, 80], [200, 200, 100, 100], self.old)
        np.testing.assert_allclose(a, b)


if __name__ == '__main__':
    unittest.main()
