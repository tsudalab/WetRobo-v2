"""Saved RGB detail regressions from the 2026-12-04 lid review; no hardware."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image
from show_object_depth import render_rgb_detail


class SavedRGBTests(unittest.TestCase):
    def test_rgb_only_frame_preserves_rotated_pixels_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rgb = np.arange(8*10*3, dtype=np.uint8).reshape(8,10,3)
            # No depth array: transparent-object inspection must still work.
            np.savez(root/'frame.npz', rgb=rgb)
            (root/'report.json').write_text(json.dumps({'camera': 'phone5', 'frame_s': 1234}))
            for rotation in (0,90,180,270):
                with self.subTest(rotation=rotation):
                    out = root/str(rotation)
                    result = render_rgb_detail(observation=root, output=out, rotation=rotation,
                        crop=[1,2,6,7], boxes={'hinge hypothesis': [2,3,4,5]})
                    expected = np.rot90(rgb, -rotation//90)[2:7,1:6].repeat(6,0).repeat(6,1)
                    np.testing.assert_array_equal(np.asarray(Image.open(out/'rgb-crop.png')), expected)
                    report = json.loads((out/'report.json').read_text())
                    self.assertEqual(report['camera'], 'phone5')
                    self.assertEqual(report['frame_s'], 1234)
                    self.assertFalse(report['landmark_identity_verified'])
                    self.assertEqual(report['boxes_display_px'], {'hinge hypothesis': [2,3,4,5]})
                    self.assertTrue(Path(result['image']).is_file())

    def test_old_cap_body_arguments_still_render_without_depth(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            np.savez(root/'frame.npz', rgb=np.zeros((10,10,3), dtype=np.uint8))
            (root/'report.json').write_text(json.dumps({'camera': 'head', 'frame_s': 1234}))
            result = render_rgb_detail(observation=root, output=root/'out', rotation=0,
                crop=[0,0,10,10], cap=[1,1,2,2], body=[3,3,4,4])
            self.assertEqual(set(result['report']['boxes_display_px']), {'cap', 'body'})


if __name__ == '__main__':
    unittest.main()
