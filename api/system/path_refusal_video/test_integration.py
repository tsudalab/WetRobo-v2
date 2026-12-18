"""Offline failure-path regression checks; no robot use. Verified 2026-10-10."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import tempfile
import threading
import urllib.request
import http.server
from pathlib import Path
import numpy as np

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, monitor


class EvidenceTests(unittest.TestCase):
    def test_renderer_failure_does_not_turn_rejection_into_pass(self):
        arm = SimpleNamespace(wmin=np.full(3, -1), wmax=np.ones(3), name='arm1', profile={'frame': {'vertical_m': [0, 0, 1]}}, gripper=lambda: 0.)
        frame = SimpleNamespace(rgb=np.zeros((8,8,3), np.uint8), fx=1, fy=1, cx=0, cy=0, unix_s=1)
        cloud = {'points': np.array([[.01,0,0]]), 'evidence_frame': frame, 'evidence_transform': np.eye(4)}
        with patch.object(clearance, 'link6_pose', return_value=(np.eye(3), np.zeros(3))), \
             patch('hub.vision.snapshot', return_value=frame), \
             patch.object(clearance, 'tool_model', return_value=np.zeros((1,3))), \
             patch.object(clearance, 'obstacles', return_value=cloud), \
             patch('hub.lessons.record'), patch('hub.refusal_video.save', side_effect=OSError('disk full')):
            result = clearance.check_path(arm, [[0,0,.05]])
        self.assertFalse(result['ok'])
        self.assertEqual(result['segments'][0]['min_clearance_m'], .01)
        self.assertIn('disk full', result['refusal_evidence_error'])

    def test_exact_rejected_arrays_reach_renderer(self):
        arm = SimpleNamespace(wmin=np.full(3,-1), wmax=np.ones(3), name='arm1', profile={'frame': {'vertical_m': [0,0,1]}}, gripper=lambda: 0.)
        frame = SimpleNamespace(rgb=np.zeros((8,8,3), np.uint8), fx=1, fy=1, cx=0, cy=0, unix_s=1)
        points = np.array([[.01,0,0]])
        with patch.object(clearance, 'link6_pose', return_value=(np.eye(3), np.zeros(3))), \
             patch('hub.vision.snapshot', return_value=frame), \
             patch.object(clearance, 'tool_model', return_value=np.zeros((1,3))), \
             patch.object(clearance, 'obstacles', return_value={'points': points, 'evidence_frame': frame, 'evidence_transform': np.eye(4)}), \
             patch('hub.lessons.record'), patch('hub.refusal_video.save', return_value={'video_url':'test'}) as save:
            result = clearance.check_path(arm, [[0,0,.05]])
        b = save.call_args.args[0]
        np.testing.assert_array_equal(b['cloud'], points)
        self.assertEqual(b['samples'][0]['clearance_m'], .01)
        self.assertEqual(result['refusal_evidence']['video_url'], 'test')
        self.assertFalse(result['ok'])

    def test_monitor_embeds_video_and_suppresses_duplicate_still(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)/'labowner'
            folder.mkdir()
            for suffix in ('.jpg','.gif','.mp4'):
                (folder/('sample'+suffix)).touch()
            with patch.object(monitor, 'ANALYSIS', Path(temp)):
                page = monitor.analysis_page('labowner')
            self.assertIn('<video ', page)
            self.assertIn('playsinline', page)
            self.assertNotIn('<img ', page)

    def test_phone_video_byte_range(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)/'labowner'
            folder.mkdir()
            (folder/'sample.mp4').write_bytes(b'0123456789')
            with patch.object(monitor, 'ANALYSIS', Path(temp)):
                server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), monitor.Handler)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    request = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/analysis/labowner/sample.mp4', headers={'Range':'bytes=2-5'})
                    with urllib.request.urlopen(request) as response:
                        self.assertEqual(response.status, 206)
                        self.assertEqual(response.headers['Content-Range'], 'bytes 2-5/10')
                        self.assertEqual(response.headers['Content-Type'], 'video/mp4')
                        self.assertEqual(response.read(), b'2345')
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()


if __name__ == '__main__':
    unittest.main()
