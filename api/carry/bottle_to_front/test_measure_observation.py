"""Retained-exposure measurement never substitutes a newer camera publication."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from PIL import Image
import pytest
from measure_scene import measurement_frame


def test_load_exact_rgbd_exposure_without_live_capture(tmp_path):
    rgb = np.full((8, 10, 3), 90, np.uint8)
    np.savez(tmp_path/'frame.npz', rgb=rgb, depth=np.ones((4, 5)),
             intrinsics=[20, 21, 5, 4])
    Image.fromarray(rgb).save(tmp_path/'raw.png')
    (tmp_path/'report.json').write_text(json.dumps(dict(camera='test', frame_s=123)))
    def frame(camera, rgb, depth, fx, fy, cx, cy, sx, sy, unix_s):
        return SimpleNamespace(camera=camera, rgb=rgb, depth=depth, unix_s=unix_s)
    vision = SimpleNamespace(Frame=frame, snapshot=Mock(side_effect=AssertionError('No recapture')))
    result = measurement_frame(vision, 'test', tmp_path)
    assert result.unix_s == 123 and np.array_equal(result.rgb, rgb)
    assert not vision.snapshot.called
    with pytest.raises(ValueError, match='camera differs'):
        measurement_frame(vision, 'wrong_camera', tmp_path)
    Image.new('RGB', (10, 8), 'red').save(tmp_path/'raw.png')
    with pytest.raises(ValueError, match='differs from'):
        measurement_frame(vision, 'test', tmp_path)
