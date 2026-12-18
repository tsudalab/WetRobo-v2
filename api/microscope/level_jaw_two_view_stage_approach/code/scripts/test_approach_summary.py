"""Regression: native completion status must not hide an approach load warning."""
import unittest
from prepare_approach import summarize_approach


class SummaryTest(unittest.TestCase):
    def test_completed_move_retains_load_fault_and_does_not_claim_grasp(self):
        # Native pregrasp07 completed with needs_image_review and a load fault;
        # its former CLI showed only valid=True and predicted model tilt.
        fault = 'Contact-load warning during approach; not evidence of a grasp'
        summary = summarize_approach(dict(plan=dict(valid=True),
            maximum_model_jaw_tilt_deg=0., final_model_jaw_tilt_deg=0.,
            grasp_target={}, measurement={},
            measured_level_trace=dict(final_closing_tilt_deg=.34),
            execution=dict(status='needs_image_review', contact_load=dict(fault=fault))))
        self.assertTrue(summary['valid'])
        self.assertEqual(summary['contact_load']['fault'], fault)
        self.assertEqual(summary['execution_status'], 'needs_image_review')
        self.assertFalse(summary['grasp_confirmed'])
        self.assertEqual(summary['measured_level_trace']['final_closing_tilt_deg'], .34)


if __name__ == '__main__':
    unittest.main()
