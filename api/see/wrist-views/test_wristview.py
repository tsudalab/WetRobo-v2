"""The pads' closing line drawn into a wrist picture (api/see/wrist-views)."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wristview  # noqa: E402

CAL = {"fitted": True, "picture_widths_per_mm": 0.02, "fit": {"left_x": [-0.01, 0.6], "left_y": [0.0, 0.5],
                                                               "right_x": [0.01, 0.6], "right_y": [0.0, 0.5]}}


def test_the_line_and_the_two_fingertips_are_drawn_for_the_present_opening(tmp_path, monkeypatch):
    monkeypatch.setattr(wristview, "CAL", tmp_path)
    (tmp_path / "modx.json").write_text(json.dumps(CAL))
    path = tmp_path / "wrist.png"
    cv2.imwrite(str(path), np.full((400, 200, 3), 255, np.uint8))
    out = wristview.draw(path, "modx", "armx", width_mm=20.0)
    assert out["left"] == [0.4, 0.5] and out["right"] == [0.8, 0.5] and out["ten_mm_in_picture_widths"] == 0.2
    img = cv2.imread(str(path))
    assert (img[200, 5] == [0, 255, 255]).all() and (img[100, 100] == [255, 255, 255]).all()     # the line; elsewhere untouched
    assert wristview.draw(path, "no-such-camera", "armx", width_mm=20.0) is None
