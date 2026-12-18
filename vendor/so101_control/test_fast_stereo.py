"""Calibration arithmetic and lossless API export; no camera, model or robot."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock

import cv2
import numpy as np

from api_cameras import Cameras
from fast_stereo import metric_depth


class StereoTests(unittest.TestCase):
    def test_metric_scale_survives_image_resize(self):
        original = metric_depth(np.array([[12.]], np.float32), 100., .02, 2.)
        resized = metric_depth(np.array([[6.]], np.float32), 50., .02, 1.)
        np.testing.assert_allclose(original, [[.2]])
        np.testing.assert_allclose(resized, original)

    def test_invalid_disparity_is_missing(self):
        result = metric_depth(np.array([[0., -1., np.nan, np.inf]]), 100., .02)
        self.assertTrue(np.isnan(result).all())

    def test_saved_pair_is_lossless_and_metadata_is_serializable(self):
        with tempfile.TemporaryDirectory() as directory:
            cameras = Cameras.__new__(Cameras)
            cameras.root = Path(directory)
            left = np.arange(16, dtype=np.uint8).reshape(4, 4)
            right = left + 8
            depth = np.full((4, 4), .25, np.float32)
            stereo = {"left": left, "right": right, "native_depth_m": depth,
                      "baseline_m": .018, "frame_numbers": [9, 9, 9]}
            def fresh(*_):
                return np.zeros((4, 4, 3), np.uint8), {
                    "received_monotonic_s": time.monotonic(),
                    "_stereo": stereo, "_depth_m": depth, "depth_source": "fixture"}
            camera = Mock(optional=False, fresh=fresh)
            cameras.cameras = {"realsense": camera}
            with ThreadPoolExecutor(max_workers=1) as cameras.pool:
                view = cameras.capture(lambda: {"age_s": 0., "stopped": True, "position": {}})
            saved = view["stereo_pairs"]["realsense"]
            np.testing.assert_array_equal(cv2.imread(saved["left_path"], 0), left)
            np.testing.assert_array_equal(cv2.imread(saved["right_path"], 0), right)
            np.testing.assert_array_equal(np.load(saved["native_depth_path"]), depth)
            self.assertEqual(saved["frame_numbers"], [9, 9, 9])
            self.assertIn("left", stereo)  # Export must not mutate the worker packet.
            json.dumps(view)


if __name__ == "__main__":
    unittest.main()
