"""Offline coordinate/provenance regression tests; last checked 2026-10-10."""

import copy
import unittest

from point_candidates import FRAME_DESCRIPTION, adapt


def fixture(angle=90, resize=None, uv=(0.2, 0.3)):
    raw = [100, 200]
    oriented = raw[::-1] if angle in (90, 270) else raw
    point = {"image_index": 1, "point_index": 1, "normalized_xy": list(uv),
             "pixel_xy": [a*b for a, b in zip(uv, oriented)], "coordinates": [a*1000 for a in uv],
             "normalization_denominator": 1000, "format": "molmo2_coords_1000"}
    result = {"point_coordinate_frame": FRAME_DESCRIPTION, "task_id": "fingertips", "input_condition": "image_only_fixed_question",
              "input_images": [{"sha256": "a"*64, "source_size": raw, "oriented_size": oriented,
                                "inference_size": resize or oriented, "rotation_clockwise_deg": angle}],
              "pointing": {"status": "parsed_unvalidated_points", "parse_errors": [], "points": [point]}}
    bindings = {"a"*64: {"camera": "side", "raw_size": raw, "exif_orientation": 1}}
    return result, bindings


class CandidateTests(unittest.TestCase):
    def test_known_asymmetric_rotation_landmarks(self):
        expected = {0: [20, 60], 90: [30, 160], 180: [80, 140], 270: [70, 40]}
        for angle, target in expected.items():
            with self.subTest(angle=angle):
                candidate = adapt(*fixture(angle))["candidates"][0]
                for actual, want in zip(candidate["raw_pixel_xy"], target):
                    self.assertAlmostEqual(actual, want)
                self.assertFalse(candidate["sam_verified"])

    def test_thumbnail_does_not_double_scale(self):
        full = adapt(*fixture())["candidates"][0]["raw_pixel_xy"]
        small = adapt(*fixture(resize=[50, 25]))["candidates"][0]["raw_pixel_xy"]
        self.assertEqual(full, small)

    def test_two_images_use_correct_camera_and_shape(self):
        result, bindings = fixture()
        second, binding2 = fixture(0)
        second["input_images"][0]["sha256"] = "b"*64
        result["input_images"].append(second["input_images"][0])
        point = second["pointing"]["points"][0]
        point["image_index"] = 2
        result["pointing"]["points"].append(point)
        bindings["b"*64] = {**binding2["a"*64], "camera": "overhead"}
        output = adapt(result, bindings)
        self.assertEqual(output["candidates"][1]["frame"]["camera"], "overhead")
        self.assertEqual(output["candidates"][1]["raw_pixel_xy"], [20, 60])

    def test_boundary_is_not_clipped_to_valid_pixel(self):
        result = adapt(*fixture(0, uv=(1, 1)))
        candidate = result["candidates"][0]
        self.assertEqual(candidate["raw_pixel_xy"], [100, 200])
        self.assertFalse(candidate["pixel_sampling_in_bounds"])

    def test_reject_invalid_schema_or_binding(self):
        def malformed_point(r, field, value):
            r["pointing"]["points"][0][field] = value
        mutations = [
            lambda r,b: r["input_images"][0].update(oriented_size=[100,200]),
            lambda r,b: r["input_images"][0].update(source_size=[101,200]),
            lambda r,b: r["input_images"][0].update(inference_size=[50,50]),
            lambda r,b: malformed_point(r,"image_index",2),
            lambda r,b: malformed_point(r,"normalized_xy",[1.1,0.3]),
            lambda r,b: malformed_point(r,"normalized_xy",[float("nan"),0.3]),
            lambda r,b: malformed_point(r,"pixel_xy",[10,7.5]),
            lambda r,b: malformed_point(r,"format","guessed_format"),
            lambda r,b: r["pointing"].update(parse_errors=["partial parse"]),
            lambda r,b: b["a"*64].update(exif_orientation=6),
            lambda r,b: b["a"*64].update(camera=""),
            lambda r,b: b.clear(),
            lambda r,b: r.update(task_id="next_step"),
        ]
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                result, bindings = fixture()
                mutate(result, bindings)
                with self.assertRaises(ValueError):
                    adapt(result, bindings)

    def test_adapter_does_not_mutate_input_or_create_execution_fields(self):
        result, bindings = fixture()
        before = copy.deepcopy((result, bindings))
        output = adapt(result, bindings)
        self.assertEqual((result, bindings), before)
        self.assertFalse(output["hardware_actions"])
        self.assertFalse(output["execution_authorized"])
        self.assertIsNone(output["candidates"][0]["metric_position"])


if __name__ == "__main__":
    unittest.main()
