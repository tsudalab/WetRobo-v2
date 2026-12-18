"""Regression checks for rejecting malformed generated routes; reviewed 2026-10-10."""
import json
import unittest

from render_routes import parse_answer


class RouteParserTests(unittest.TestCase):
    def valid(self):
        return {"status": "proposed", "waypoints": [
            {"step": 0, "x": 0, "y": 0, "phase": "start"},
            {"step": 1, "x": 1000, "y": 1000, "phase": "end"}], "reason": "Parser fixture only"}

    def test_full_json_and_single_fence(self):
        source = json.dumps(self.valid())
        self.assertEqual(parse_answer(source), self.valid())
        self.assertEqual(parse_answer("```json\n" + source + "\n```"), self.valid())
        abstention = {"status": "insufficient_visibility", "waypoints": [], "reason": "Cannot see target"}
        self.assertEqual(parse_answer(json.dumps(abstention)), abstention)

    def test_partial_or_truncated(self):
        source = json.dumps(self.valid())
        for broken in (source[:-2], "Here is the route: " + source, source + " extra", "```json\n" + source):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                parse_answer(broken)
        with self.assertRaises(ValueError):
            parse_answer(source, generation_limit_reached=True)

    def test_bounds_types_order_and_abstention(self):
        for field, value in (("x", -1), ("y", 1001), ("x", float("nan")), ("x", True), ("step", 3), ("phase", "")):
            data = self.valid()
            data["waypoints"][1][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                parse_answer(json.dumps(data))
        data = self.valid()
        data["status"] = "insufficient_visibility"
        with self.assertRaises(ValueError):
            parse_answer(json.dumps(data))
        with self.assertRaises(ValueError):
            parse_answer('{"status":"proposed","status":"insufficient_visibility","waypoints":[],"reason":"x"}')


if __name__ == "__main__":
    unittest.main()
