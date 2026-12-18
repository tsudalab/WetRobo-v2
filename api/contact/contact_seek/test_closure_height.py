"""Offline static-aperture geometry tests, checked 2026-10-12; no hardware."""
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from contact_seek import predict_closure_height


def fingers(ratio):
    """Two ideal fingertips translate along local y as the aperture changes."""
    return np.array([[0., -.035*ratio, .1], [0., .035*ratio, .1]])


class ClosureHeightTests(unittest.TestCase):
    def test_tilted_closing_rises_while_horizontal_does_not(self):
        tilted = Rotation.from_euler('x', 30, degrees=True).as_matrix()
        result = predict_closure_height(
            {'horizontal': (np.zeros(3), np.eye(3)), 'tilted': (np.zeros(3), tilted)},
            [0, 0, 1], 0, 1, .1, fingers)
        flat = result['poses']['horizontal']
        tilt = result['poses']['tilted']
        self.assertEqual(result['sample_count'], 9)
        self.assertAlmostEqual(flat['closing_endpoint_lowest_finger_rise_m'], 0)
        self.assertAlmostEqual(tilt['closing_endpoint_lowest_finger_rise_m'], .035*.9*.5)
        self.assertAlmostEqual(tilt['minimum_sampled_lowest_finger_height_m'], .1*np.cos(np.pi/6)-.035*.5)
        self.assertAlmostEqual(tilt['maximum_sampled_lowest_finger_height_m'], tilt['empty_closed_lowest_finger_height_m'])

    def test_plane_distance_and_start_end_translation(self):
        result = predict_closure_height(
            {'start': (np.array([0, 0, .2]), np.eye(3)),
             'end': (np.array([0, 0, .17]), np.eye(3))},
            [0, 0, 2], -.4, .8, .2, fingers)
        self.assertAlmostEqual(result['poses']['start']['current_opening_lowest_finger_height_m'], .1)
        self.assertAlmostEqual(result['poses']['end']['current_opening_lowest_finger_height_m'], .07)
        self.assertEqual(result['aperture_ratios'][0], .8)
        self.assertEqual(result['aperture_ratios'][-1], .2)

    def test_missing_or_inapplicable_baseline_is_reported_without_mesh_call(self):
        def forbidden(_):
            raise AssertionError('Unavailable prediction must not request geometry')
        for baseline in (None, float('nan'), -.1, .9):
            with self.subTest(baseline=baseline):
                result = predict_closure_height({}, [0, 0, 1], 0, .8, baseline, forbidden)
                self.assertFalse(result['available'])


if __name__ == '__main__':
    unittest.main()
