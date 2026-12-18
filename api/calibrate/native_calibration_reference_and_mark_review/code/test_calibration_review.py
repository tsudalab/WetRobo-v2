"""Offline regression for archived depth evidence and the combined API report."""
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from review_calibration_marks import review_and_find_api


class ArchivedEvidenceTest(unittest.TestCase):
    def test_distinct_depth_and_robot_motion_preserved_without_source_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            samples = []
            for pose in range(2):
                Image.new('RGB', (24, 24), 'grey').save(root/f'test_{pose:02d}.jpg')
                depth = np.ones((8, 8), dtype=np.float32)
                depth[0, 0] = np.nan
                np.savez(root/f'test_{pose:02d}.npz', depth=depth)
                samples.append(dict(pose=pose, robot=[.04*pose, 0, 0],
                                    point=[.06*pose, 0, 1], marked_px=[10+3*pose, 10]))
            record = root/'record.json'
            record.write_text(json.dumps(dict(camera='test', run_dir=str(root), samples=samples)))
            originals = {p: p.read_bytes() for p in root.iterdir()}
            api = types.ModuleType('hub.apis')
            api.search = lambda query, limit: dict(query=query, results=[dict(name='calibrate')])
            with patch.dict(sys.modules, {'hub.apis': api}):
                result = review_and_find_api(hub_root=root, record=record, output=root/'output',
                    audit_depth_only=True, find_api_query='native calibration')
            second = result['review']['samples'][1]
            self.assertAlmostEqual(second['robot_distance_m'], .04)
            self.assertAlmostEqual(second['marked_depth_distance_m'], .06)
            self.assertEqual(second['image_delta_px'], [3, 0])
            self.assertEqual(second['depth_summary']['quantiles_m'], [1.]*5)
            self.assertFalse(result['review']['calibration_changed'])
            saved = json.loads((root/'output/combined_report.json').read_text())
            self.assertEqual(saved['available_apis']['query'], 'native calibration')
            self.assertFalse(saved['suggested_apis_executed'])
            self.assertTrue((root/'output/pose0_depth.png').exists())
            for path, data in originals.items():
                self.assertEqual(path.read_bytes(), data)


if __name__ == '__main__':
    unittest.main()
