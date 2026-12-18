"""Behavioral evidence gates: telemetry alone, occlusion and camera drift cannot pass."""
import unittest
from unittest.mock import patch
import cv2
import numpy as np
from verify_lift import classify, flow, background_check


class LiftDecisionTests(unittest.TestCase):
    def decision(self, observed, expected=(0, -30), **kw):
        options = dict(retained_fraction=.9, background_ok=True, appearance_ok=True,
                       point_count=12, spread_px=.5)
        options.update(kw)
        return classify(observed, expected, **options)[0]

    def test_visible_object_comotion(self):
        self.assertEqual(self.decision((1, -28)), 'lift_confirmed')

    def test_empty_grasp_despite_jaw_lift(self):
        self.assertEqual(self.decision((.2, -.5)), 'lift_failed')

    def test_occluded_target_does_not_pass(self):
        self.assertEqual(self.decision((0, -30), retained_fraction=.2), 'unknown')

    def test_camera_movement_does_not_pass(self):
        self.assertEqual(self.decision((0, -30), background_ok=False), 'unknown')

    def test_identity_change_does_not_pass(self):
        self.assertEqual(self.decision((0, -30), appearance_ok=False), 'unknown')

    def test_insufficient_projection_cannot_resolve_lift(self):
        self.assertEqual(self.decision((0, -3), expected=(0, -3)), 'unknown')

    def test_divergent_object_motion_is_unknown(self):
        self.assertEqual(self.decision((20, -15)), 'unknown')

    def test_flow_measures_synthetic_translation(self):
        rng = np.random.default_rng(42)
        before = rng.integers(20, 230, (240, 320), dtype=np.uint8)
        before = cv2.GaussianBlur(before, (5, 5), 1)
        after = cv2.warpAffine(before, np.float32([[1, 0, 4], [0, 1, -6]]), (320, 240))
        mask = np.zeros_like(before)
        mask[40:-40, 40:-40] = 255
        points = cv2.goodFeaturesToTrack(before, 60, .01, 8, mask=mask)
        tracked, good, _ = flow(before, after, points)
        self.assertGreater(int(good.sum()), 40)
        np.testing.assert_allclose(np.median(tracked[good]-points[:, 0][good], axis=0),
                                   [4, -6], atol=.2)
        self.assertFalse(background_check(before, after, np.zeros_like(before))['ok'])

    def test_background_registration_accepts_stationary_exposure_noise(self):
        rng = np.random.default_rng(7)
        before = rng.integers(20, 220, (240, 320), dtype=np.uint8)
        before = cv2.GaussianBlur(before, (5, 5), 1)
        after = np.clip(before.astype(int)+2, 0, 255).astype(np.uint8)
        self.assertTrue(background_check(before, after, np.zeros_like(before))['ok'])

    def test_nan_cannot_be_success(self):
        self.assertEqual(self.decision((0, -30), retained_fraction=float('nan')), 'unknown')

    def test_missing_reverse_flow_rejects_all_tracks(self):
        frame = np.zeros((20, 20), np.uint8)
        points = np.array([[[8., 8.]]], np.float32)
        with patch('verify_lift.cv2.calcOpticalFlowPyrLK', side_effect=[
                (points.copy(), np.ones((1, 1), np.uint8), np.zeros((1, 1))),
                (None, None, None)]):
            _, good, _ = flow(frame, frame, points)
        self.assertFalse(good.any())

    def test_empty_points_are_valid_abstention(self):
        frame = np.zeros((20, 20), np.uint8)
        _, good, _ = flow(frame, frame, np.empty((0, 2)))
        self.assertEqual(len(good), 0)


if __name__ == '__main__':
    unittest.main()
