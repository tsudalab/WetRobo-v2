"""Check stale, occluded and one-sided evidence rejection; 2026-10-17."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from contact_review import evaluate_contact_review


class ContactReviewTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        image = Path(self.folder.name) / 'fixture'
        image.write_bytes(b'bound observation fixture')
        self.review = dict(image_path=str(image), image_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
                           frame_s=100., fingers={side: dict(placement='beside_target', evidence='Reviewed inner pad outside target side')
                                                for side in ('left','right')}, target_in_gap=True, opposing_sides=True,
                           target_moved=False, bounded_trial_justified=True,
                           depth_limitations='One image supports a bounded trial; depth is not independently measured.')

    def test_candidate_never_proves_grasp(self):
        result = evaluate_contact_review(self.review, now_s=101.)
        self.assertTrue(result['closure_candidate'])
        self.assertFalse(result['grasp_confirmed'])

    def test_one_sided_top_contact_overrides_alignment(self):
        self.review['fingers']['right']['placement'] = 'on_top_or_rim'
        result = evaluate_contact_review(self.review, now_s=101.)
        self.assertEqual(result['status'], 'lift_and_realign')
        self.assertFalse(result['closure_candidate'])

    def test_hidden_finger_is_not_assumed_clear(self):
        self.review['fingers']['left']['placement'] = 'occluded'
        self.assertFalse(evaluate_contact_review(self.review, now_s=101.)['closure_candidate'])

    def test_stale_and_replaced_image_require_new_review(self):
        self.assertEqual(evaluate_contact_review(self.review, now_s=250.)['status'], 'review_required')
        Path(self.review['image_path']).write_bytes(b'changed')
        self.assertEqual(evaluate_contact_review(self.review, now_s=101.)['status'], 'review_required')


if __name__ == '__main__':
    unittest.main()
