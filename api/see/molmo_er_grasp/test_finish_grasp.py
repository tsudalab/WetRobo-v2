"""Offline finish-grasp review and known-black-frame regressions, 2026-10-12."""
import unittest
import numpy as np
from finish_grasp import image_quality, validate_review


class FinishContractTests(unittest.TestCase):
    def assessment(self, timestamp=1000.):
        return {'after': {'arm': 'test', 'q_rad': [0]*6},
                'frames': [{'frame_unix_s': timestamp, 'raw_image': {'path': 'saved.png'}}],
                'close_ready': None}

    def test_prior_metrology_unknown_does_not_block_explicit_review(self):
        self.assertTrue(validate_review(self.assessment(), np.zeros(6), 'test', 1010.)['state_matches'])

    def test_stale_image_cannot_be_refreshed_by_report_rewrite(self):
        with self.assertRaises(RuntimeError):
            validate_review(self.assessment(100.), np.zeros(6), 'test', 1010.)

    def test_wrong_arm_and_changed_state_rejected(self):
        with self.assertRaises(RuntimeError):
            validate_review(self.assessment(), np.zeros(6), 'other', 1010.)
        with self.assertRaises(RuntimeError):
            validate_review(self.assessment(), np.ones(6)*.01, 'test', 1010.)

    def test_execution_image_report_supported(self):
        report = {'after': {'arm': 'test', 'q_rad': [0]*6},
                  'target_after': {'frame_unix_s': 1000., 'images': ['saved.png']}}
        self.assertTrue(validate_review(report, np.zeros(6), 'test', 1010.)['state_matches'])

    def test_stationary_capture_views_supported_but_other_camera_cannot_refresh_it(self):
        report = {'kind':'stationary_multicamera_RGB_review','stationary':True,
                  'after':{'arm':'test','q_rad':[0]*6},
                  'frames':[{'camera':'side','frame_unix_s':1000.,'raw':'raw.png','image':'upright.png'}]}
        self.assertTrue(validate_review(report,np.zeros(6),'test',1010.,'side')['state_matches'])
        report['frames'].append({'camera':'overhead','frame_unix_s':1200.,'raw':'other.png','image':'other-view.png'})
        with self.assertRaises(RuntimeError):
            validate_review(report,np.zeros(6),'test',1210.,'side')
        report['stationary']=False
        with self.assertRaises(RuntimeError):
            validate_review(report,np.zeros(6),'test',1010.,'side')

    def test_missing_or_future_image_evidence_rejected(self):
        prior = self.assessment()
        prior['frames'] = []
        with self.assertRaises(RuntimeError):
            validate_review(prior, np.zeros(6), 'test', 1010.)
        with self.assertRaises(RuntimeError):
            validate_review(self.assessment(1100.), np.zeros(6), 'test', 1010.)

    def test_black_failure_detected_without_claiming_bright_success(self):
        self.assertTrue(image_quality(np.zeros((10, 10, 3), np.uint8))['near_black'])
        self.assertFalse(image_quality(np.full((10, 10, 3), 100, np.uint8))['near_black'])


if __name__ == '__main__':
    unittest.main()
