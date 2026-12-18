"""Depth rendering/packet checks; no camera or robot is opened."""
import threading
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
from depth_cameras import RGBDWorker, depth_panel, worker_error


class DepthTests(unittest.TestCase):
    def test_sdk_failure_is_not_reported_as_phone_not_streaming(self):
        with tempfile.TemporaryDirectory() as directory:
            status = Path(directory) / "status.json"
            status.write_text(json.dumps({"error": "read_rgb: resize only works on single-segment arrays"}))
            self.assertIn("resize", worker_error(directory, "Waiting for stream"))
            status.write_text(json.dumps({"error": None}))
            self.assertEqual(worker_error(directory, "Waiting"), "Waiting")
            status.write_text("{")
            self.assertEqual(worker_error(directory, "Waiting"), "Waiting")

    def test_invalid_depth_is_black_not_filled(self):
        depth = np.ones((480, 640), np.float32)
        depth[100:200, 100:200] = np.nan
        panel = depth_panel(depth, "fixture")
        self.assertTrue(np.all(panel[100:200, 100:200] == 0))
        self.assertTrue(np.any(panel[250, 250] != 0))

    def test_packet_copies_rgb_and_depth_together(self):
        with patch.object(threading.Thread, "start"):
            worker = RGBDWorker("fixture")
        frame = np.ones((2, 2, 3), np.uint8)
        depth = np.ones((2, 2), np.float32)
        worker.publish(frame, depth, {"received_monotonic_s": time.monotonic()})
        frame[:] = 0
        depth[:] = 0
        self.assertTrue(worker.frame.all())
        self.assertTrue(worker.depth.all())

    def test_dead_stream_never_returns_old_depth(self):
        with patch.object(threading.Thread, "start"):
            worker = RGBDWorker("fixture")
        worker.error = "stream stale"
        with self.assertRaisesRegex(RuntimeError, "stale"):
            worker.fresh(time.monotonic(), time.monotonic() + 1)


if __name__ == "__main__":
    unittest.main()
