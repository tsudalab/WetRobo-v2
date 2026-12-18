"""The pair recorder reads only the broker's files: a folder of them stands in for the bench."""
import importlib.util
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

spec = importlib.util.spec_from_file_location("wrist_pair_record", Path(__file__).with_name("record.py"))
record = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record)


def _frames(tmp_path: Path, t: float) -> Path:
    f = tmp_path / "frames"
    f.mkdir(exist_ok=True)
    Image.new("RGB", (32, 18), (10, 200, 10)).save(f / "module2.analysis.jpg")
    Image.new("RGB", (16, 12), (200, 10, 10)).save(f / "d405.analysis.jpg")
    depth = np.zeros((12, 16), np.float32)
    depth[2:6, 3:9] = 0.1234
    np.save(f / "d405.depth.npy", depth)
    (f / "module2.json").write_text(json.dumps({"unix_s": t, "analysis_frame": "module2.analysis.jpg", "error": None}))
    (f / "d405.json").write_text(json.dumps({"unix_s": t + 0.05, "analysis_frame": "d405.analysis.jpg",
                                             "intrinsics": {"fx": 391.9}}))
    return f


def test_a_pair_keeps_both_pictures_the_depth_and_the_arm(tmp_path, monkeypatch):
    t = time.time()
    frames = _frames(tmp_path, t)
    monkeypatch.setattr(record, "arm_reading", lambda arm: {"q_rad": [0.0, 1.0, -1.0, 0, 0.5, 0], "moving": False})
    row = record.take_pair("arm4", "module2", "d405", tmp_path / "out", json.loads((frames / "module2.json").read_text()), frames)
    day = next((tmp_path / "out").iterdir())
    assert row["still"] and row["teacher_intrinsics"] == {"fx": 391.9}
    assert Image.open(day / f"{row['stem']}.student.jpg").size == (32, 18)
    depth = record.read_depth_png(day / f"{row['stem']}.depth.png")
    assert abs(float(depth[3, 4]) - 0.1234) < 1e-4 and float(depth[0, 0]) == 0.0
    assert abs(row["depth_valid_fraction"] - 24 / 192) < 1e-3
    assert json.loads((day / "pairs.jsonl").read_text())["stem"] == row["stem"]


def test_moving_is_told_from_still_and_an_unchanged_view_is_not_kept_twice():
    a = {"q_rad": [0, 1.0, -1.0, 0, 0.5, 0], "moving": False}
    assert record.is_still(a, dict(a))
    assert not record.is_still(a, {"q_rad": [0, 1.02, -1.0, 0, 0.5, 0], "moving": False})
    assert not record.is_still(a, {**a, "moving": True})
    assert record.same_view(a["q_rad"], a["q_rad"]) and not record.same_view(a["q_rad"], None)
    assert not record.same_view([0, 1.05, -1.0, 0, 0.5, 0], a["q_rad"])
