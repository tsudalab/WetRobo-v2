"""Stationary reviewed-mask bounds, hardware/GPU independent, 2026-10-12."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from assess_pregrasp import fresh_point_hit
from reviewed_mask import sha, validate_review, reviewed_agreement


class ReviewedMaskTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        self.rgb = np.zeros((100, 200, 3), np.uint8)
        self.mask = np.zeros((100, 200), bool)
        self.mask[48:52, 78:82] = True
        self.npz, self.png, self.path = folder/'mask.npz', folder/'source.png', folder/'review.json'
        np.savez_compressed(self.npz, mask=self.mask)
        Image.fromarray(self.rgb).save(self.png)
        self.data = {'schema': 'stationary_cap_mask_review_v1', 'arm': 'arm1', 'camera': 'side',
                     'q_rad': [0]*6, 'positive_point_raw_fractions': [.4, .5],
                     'negative_point_raw_fractions': [.45, .5], 'reference_npz': str(self.npz),
                     'reference_npz_sha256': sha(self.npz), 'source_rgb_path': str(self.png),
                     'source_rgb_sha256': sha(self.png), 'mask_key': 'mask', 'frame_unix_s': 1000,
                     'rationale': 'Pink cap covered; neck excluded.'}
        self.path.write_text(json.dumps(self.data))

    def review(self, **kw):
        args = dict(arm='arm1', camera='side', q_rad=[0]*6, positive_point=[.4,.5],
                    negative_point=[.45,.5], now=1100)
        args.update(kw)
        return validate_review(self.path, **args)

    def hit(self, score, mask=None, review=None):
        return fresh_point_hit(self.rgb, [.4,.5], lambda *a, **kw:
            {'masks':[self.mask if mask is None else mask], 'scores':[score]}, [.45,.5], review)

    def test_default_strict_and_reviewed_exception_honest(self):
        with self.assertRaises(RuntimeError): self.hit(.8356)
        acceptance = self.hit(.8356, review=self.review())['segmentation_acceptance']
        self.assertFalse(acceptance['original_threshold_pass'])
        self.assertTrue(acceptance['review_exception_used'])
        self.assertEqual(acceptance['review_iou'], 1)
        self.assertFalse(self.hit(.9, review=self.review())['segmentation_acceptance']['review_exception_used'])

    def test_reviewed_contour_is_independent_of_uncalibrated_score(self):
        self.assertTrue(self.hit(.784, review=self.review())['segmentation_acceptance']['review_exception_used'])
        with self.assertRaises(RuntimeError): self.hit(float('nan'), review=self.review())
        shifted = np.roll(self.mask, 2, axis=1)
        for score in (.835, .99):
            with self.subTest(score=score), self.assertRaises(RuntimeError):
                self.hit(score, shifted, self.review())
        for mask in (np.zeros((200,100),bool), np.ones_like(self.mask), np.zeros_like(self.mask)):
            with self.assertRaises(RuntimeError): self.hit(.835, mask, self.review())

    def test_pose_prompt_identity_and_age_mismatch_fail(self):
        for kw in ({'arm':'other'}, {'camera':'overhead'}, {'q_rad':[.0016,0,0,0,0,0]},
                   {'q_rad':[float('nan')]*6}, {'positive_point':[.41,.5]},
                   {'negative_point':None}, {'negative_point':[.45,.51]},
                   {'now':1900.001}, {'now':999}):
            with self.subTest(kw=kw), self.assertRaises(ValueError): self.review(**kw)
        self.review(q_rad=[.0015,0,0,0,0,0], now=1900)

    def test_centroid_rejects_translation_even_when_iou_still_high(self):
        # Long, cap-sized contour: a 3 px translation retains 92.8% IoU.
        # This isolates the center guard from the independent overlap guard.
        self.mask[:] = False
        self.mask[49:51, 40:120] = True
        np.savez_compressed(self.npz, mask=self.mask)
        self.data['reference_npz_sha256'] = sha(self.npz)
        self.path.write_text(json.dumps(self.data))
        review = self.review()
        at_boundary = self.hit(.784, np.roll(self.mask, 2, axis=1), review)
        self.assertEqual(at_boundary['segmentation_acceptance']['review_centroid_shift_px'], 2)
        shifted = np.roll(self.mask, 3, axis=1)
        self.assertGreater(reviewed_agreement(shifted, review), .85)
        with self.assertRaisesRegex(RuntimeError, 'differs from reviewed'):
            self.hit(.784, shifted, review)

    def test_reference_and_source_hash_tamper_fail(self):
        np.savez_compressed(self.npz, mask=np.roll(self.mask, 1, axis=1))
        with self.assertRaises(ValueError): self.review()
        self.data['reference_npz_sha256'] = sha(self.npz)
        self.path.write_text(json.dumps(self.data))
        Image.fromarray(self.rgb+1).save(self.png)
        with self.assertRaises(ValueError): self.review()


if __name__ == '__main__': unittest.main()
