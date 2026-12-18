"""Synthetic exact-pixel removal boundaries, 2026-10-13; no robot commands."""
import copy
import unittest
import numpy as np

from reviewed_lift import corrected_cloud, review_source


class ReviewedLiftTests(unittest.TestCase):
    def setUp(self):
        self.bundle = {'cloud': np.array([[1., 1., 1.], [2., 2., 1.], [3., 3., 1.]]),
                       'transform': np.eye(4), 'intrinsics': np.array([1., 1., 0., 0.])}
        self.review = {'classification': 'reviewed_background_depth_and_permitted_target_contact',
                       'reason': 'Synthetic classified pixels only', 'raw_pixels': [[1., 1.]]}

    def test_unreviewed_cloud_points_are_unchanged(self):
        before = self.bundle['cloud'].copy()
        cloud, evidence = corrected_cloud(self.bundle, self.review)
        np.testing.assert_array_equal(cloud, before[1:])
        np.testing.assert_array_equal(self.bundle['cloud'], before)
        self.assertEqual(evidence['removed_indices'], [0])
        self.assertEqual(evidence['classification'], self.review['classification'])

    def test_duplicates_are_not_extra_authority(self):
        self.review['raw_pixels'] *= 2
        with self.assertRaisesRegex(ValueError, 'unique'):
            corrected_cloud(self.bundle, self.review)

    def test_nearby_unreviewed_pixel_is_not_removed(self):
        self.review['raw_pixels'] = [[1.02, 1.]]
        with self.assertRaisesRegex(ValueError, 'unique'):
            corrected_cloud(self.bundle, self.review)

    def test_blanket_empty_cloud_is_rejected(self):
        self.review['raw_pixels'] = [[1., 1.], [2., 2.], [3., 3.]]
        with self.assertRaisesRegex(ValueError, 'leave an obstacle'):
            corrected_cloud(self.bundle, self.review)

    def test_unclassified_removal_is_rejected(self):
        for changed in ({'classification': 'ignore_everything'}, {'reason': ''}):
            review = dict(self.review, **changed)
            with self.assertRaisesRegex(ValueError, 'classification'):
                corrected_cloud(self.bundle, review)

    def test_native_path_refusal_selects_original_frozen_archive(self):
        source = {'dispatch_attempted': False, 'pose': {'valid': True},
            'path': {'ok': False, 'segments': [{'inside_workspace': True}],
                     'gripper_opening_ratio': .38,
                     'refusal_evidence': {'arrays_path': '/synthetic/source.npz'}}}
        selected = review_source(source)
        self.assertEqual(selected['kind'], 'native_path')
        self.assertEqual(selected['metadata_path'], '/synthetic/source.json')

    def test_native_workspace_violation_cannot_be_reviewed_away(self):
        source = {'dispatch_attempted': False, 'pose': {'valid': True},
            'path': {'ok': False, 'segments': [{'inside_workspace': False}]}}
        with self.assertRaisesRegex(ValueError, 'Workspace'):
            review_source(source)

    def test_dispatched_or_invalid_ik_source_is_rejected(self):
        for source in ({'dispatch_attempted': True, 'pose': {'valid': True}},
                       {'dispatch_attempted': False, 'pose': {'valid': False}}):
            with self.assertRaisesRegex(ValueError, 'undispatched'):
                review_source(source)


if __name__ == '__main__':
    unittest.main()
