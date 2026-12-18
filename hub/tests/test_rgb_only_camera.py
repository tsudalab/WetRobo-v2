"""An uncalibrated RGB-only camera can be looked at, but not used in 3D (2026-11-07)."""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import vision  # noqa: E402


def test_rgb_snapshot_reads_a_camera_without_intrinsics(monkeypatch, tmp_path):
    monkeypatch.setattr(vision, "FRAMES", tmp_path)
    Image.fromarray(np.full((4, 6, 3), 200, np.uint8)).save(tmp_path / "front.analysis.jpg")
    (tmp_path / "front.json").write_text(json.dumps({"unix_s": time.time(), "intrinsics": None}))
    try:
        vision.snapshot("front", attempts=1)
        raise AssertionError("3D snapshot must refuse a camera without intrinsics")
    except RuntimeError as exc:
        assert "no intrinsics" in str(exc)
    f = vision.rgb_snapshot("front")
    assert f.rgb.shape == (4, 6, 3) and f.depth.size == 0 and math.isnan(f.fx)
    assert 0 <= f.age_s < 2
