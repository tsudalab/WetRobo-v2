"""Audit model-input boundaries for the archived conditions, 2026-10-10.

Checks that image-only defaults do not gain history, explicit history is used
only in its own condition, and ordered comparisons retain both frame rotations
without leaking the evaluator's measured displacement into the question.
"""

from pathlib import Path
import unittest
from infer_saved import load_cases, requests_for_case, QUESTIONS


class ConditionInputsTest(unittest.TestCase):
    manifest = Path(__file__).with_name("cases.json")

    def test_image_only_remains_fixed_question(self):
        cases = load_cases(self.manifest, False)
        case = next(case for case in cases if case["id"] == "empty_close")
        self.assertEqual(set(case), {"id", "images"})
        requests = requests_for_case(case, "image_only", ["flask"])
        self.assertEqual(requests, [{"task_id": "flask", "question": QUESTIONS["flask"]}])

    def test_history_uses_selected_past_observations(self):
        cases = load_cases(self.manifest, False, "history_assisted")
        case = next(case for case in cases if case["id"] == "empty_close_with_opening")
        request = requests_for_case(case, "history_assisted", ["flask"])[0]
        self.assertEqual(len(case["images"]), 1)
        self.assertIn("0.0014", request["question"])
        self.assertNotIn("criteria", request["question"])
        self.assertNotIn("Lift clear before reopening", request["question"])

    def test_ordered_images_and_rotations_without_metric_answer(self):
        cases = load_cases(self.manifest, False, "ordered_image_comparison")
        case = next(case for case in cases if case["id"] == "before_after_empty_attempt")
        request = requests_for_case(case, "ordered_image_comparison", ["flask"])[0]
        self.assertEqual(len(case["images"]), 2)
        self.assertEqual(case["manifest_rotations"], [90, 90])
        self.assertIn("Image 1 is the earlier", request["question"])
        self.assertNotIn("33.7978", request["question"])
        self.assertNotIn("0.7444", request["question"])


if __name__ == "__main__":
    unittest.main()
