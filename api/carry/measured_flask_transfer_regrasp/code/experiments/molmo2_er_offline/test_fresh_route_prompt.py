"""Check that fresh S/T drafting preserves the archived successful condition.

Last checked 2026-10-10. No GPU imports or actual image/robot measurements.
"""
import json
from pathlib import Path
import unittest
from infer_fresh_route import supplied_endpoint_question


class PromptReproduction(unittest.TestCase):
    def test_matches_previous_prompt_except_endpoint_names(self):
        folder = Path(__file__).resolve().parent
        previous = json.loads((folder / "assumed_route_cases.json").read_text())
        for case in previous["cases"]:
            old = case["input"]["question"]
            renamed = old.replace(" A=", " S=").replace(" B=", " T=")
            renamed = renamed.replace(" A and B", " S and T").replace(" at A,", " at S,").replace(" at B,", " at T,")
            anchors = [case["anchors"][name]["normalized_xy"] for name in ["start", "target"]]
            self.assertEqual(supplied_endpoint_question(*anchors), renamed)


if __name__ == "__main__":
    unittest.main()
