"""Review actual endpoint stalls without accepting faults or unheld outcomes."""
import copy
import unittest
from turn_supported_cap import aperture_matches, review_interruption


class InterruptionReviewTests(unittest.TestCase):
    def test_measured_aperture_boundary_retains_existing_limit(self):
        self.assertTrue(aperture_matches(.63, .64))
        self.assertFalse(aperture_matches(.6299, .64))
        self.assertFalse(aperture_matches(float('nan'), .64))

    def setUp(self):
        self.previous = {'refusal_report': {
            'failed_criteria': ['no_trackable_backoff_in_original_interval'],
            'hold_completed': True, 'error_type': 'ToolRollRefused'},
            'attachment_guard': {'fault': None}}
        self.review = {'previous_interruption_review': 'Held endpoint inspected; reverse goal has fresh reviewed sweep.'}

    def test_reviewed_held_endpoint_can_start_new_goal(self):
        review_interruption(self.previous, self.review)
        self.previous['refusal_report']['failed_criteria'] = ['correction_no_bounded_progress']
        review_interruption(self.previous, self.review)

    def test_endpoint_does_not_hide_fault_or_unheld_state(self):
        variants = []
        for key, value in [('hold_completed', False), ('error_type', 'TrackingError'),
                           ('failed_criteria', ['no_trackable_backoff_in_original_interval', 'torque_limit'])]:
            bad = copy.deepcopy(self.previous)
            bad['refusal_report'][key] = value
            variants.append(bad)
        bad = copy.deepcopy(self.previous)
        bad['attachment_guard']['fault'] = 'aperture_changed'
        variants.append(bad)
        for previous in variants:
            with self.subTest(previous=previous), self.assertRaises(RuntimeError):
                review_interruption(previous, self.review)
        with self.assertRaises(RuntimeError):
            review_interruption(self.previous, {})


if __name__ == '__main__':
    unittest.main()
