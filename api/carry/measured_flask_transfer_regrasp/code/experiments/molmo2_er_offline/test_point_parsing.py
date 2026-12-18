"""Check native point-coordinate interpretation without GPU imports, 2026-10-10.

Examples follow the official Molmo2 UnifiedPointFormatter and legacy HTML form.
These checks catch image-index and 1000-versus-100 normalization mistakes.
"""

import unittest
from infer_saved import parse_points


class PointParsingTest(unittest.TestCase):
    def test_native_image_indices_and_normalization(self):
        parsed = parse_points('<points label="tool" coords="1 1 250 500;2 1 750 250"/>', [(800, 600), (200, 400)])
        self.assertEqual([point["pixel_xy"] for point in parsed["points"]], [[200, 300], [150, 100]])

    def test_legacy_is_percent(self):
        parsed = parse_points('<point x="25.0" y="50.0">flask</point>', [(800, 600)])
        self.assertEqual(parsed["points"][0]["pixel_xy"], [200, 300])
        self.assertEqual(parsed["points"][0]["normalization_denominator"], 100)

    def test_invalid_or_plain_prose_is_not_a_point(self):
        invalid = parse_points('<points coords="1 1 1001 500"/>', [(800, 600)])
        self.assertEqual(invalid["points"], [])
        self.assertTrue(invalid["parse_errors"])
        prose = parse_points('Move 5 cm up and then 10 cm left.', [(800, 600)])
        self.assertEqual(prose["points"], [])


if __name__ == "__main__":
    unittest.main()
