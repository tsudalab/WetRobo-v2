"""The parts of stereo_depth that need no camera and no GPU."""
import importlib.util
import json
import time
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).parent


def _load(name):
    spec = importlib.util.spec_from_file_location(f"stereo_depth_{name}", HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_depth_is_focal_times_baseline_over_disparity_and_zero_where_the_right_picture_cannot_see():
    fs = _load("fs_infer")
    disp = np.full((2, 6), 3.0, np.float32)
    disp[1, 4] = 0.0
    depth = fs.depth_from_disparity(disp, fx=390.0, baseline_m=0.018)
    assert depth[0, 5] == pytest.approx(390 * 0.018 / 3)
    assert depth[0, 2] == 0.0 and depth[0, 3] > 0          # column 2 would match at -1 in the right picture
    assert depth[1, 4] == 0.0


def test_a_sample_holds_both_pictures_the_camera_depth_and_the_baseline(tmp_path):
    cap = _load("capture")
    frames = tmp_path / "frames"
    frames.mkdir()
    for n in ("d405.left.png", "d405.right.png", "d405.analysis.jpg"):
        (frames / n).write_bytes(b"x")
    np.save(frames / "d405.depth.npy", np.zeros((2, 2), np.float32))
    (frames / "d405.json").write_text(json.dumps({"unix_s": time.time(), "analysis_frame": "d405.analysis.jpg",
                                                  "stereo": {"fx": 390.0, "fy": 390.0, "cx": 320.0, "cy": 240.0,
                                                             "baseline_m": 0.018}}))
    got = cap.capture("d405", tmp_path / "out", "a", frames=frames)
    folder = Path(got["sample"])
    assert sorted(p.name for p in folder.iterdir()) == ["colour.jpg", "depth_camera.npy", "left.png", "right.png", "stereo.json"]
    assert json.loads((folder / "stereo.json").read_text())["baseline_m"] == 0.018


def test_a_camera_without_the_pair_says_how_to_turn_it_on(tmp_path):
    cap = _load("capture")
    (tmp_path / "side.json").write_text(json.dumps({"unix_s": time.time()}))
    with pytest.raises(SystemExit, match="stereo_pair"):
        cap.capture("side", tmp_path / "out", frames=tmp_path)


def test_the_depth_picture_is_published_like_a_cameras_and_a_silent_server_is_said(tmp_path):
    """Operator, 2026-12-16: the FoundationStereo picture as a fifth panel in left-table videos. The recorder films
    <name>.jpg with the time in <name>.json; a server that does not answer leaves the last picture and says why."""
    from PIL import Image
    stream = _load("fs_stream")
    depth = np.full((48, 64), 0.30, np.float32)
    depth[:10] = 0.0
    ok = stream.publish("d405_fs", "d405", 0, frames=tmp_path,
                        ask=lambda source: {"depth": depth, "unix_s": 123.0, "seconds": 0.5})
    assert ok["error"] is None and ok["unix_s"] == 123.0 and ok["frames_published"] == 1
    img = np.asarray(Image.open(tmp_path / "d405_fs.jpg"))
    assert img.shape == (48, 64, 3) and img[40, 32].max() > 60            # coloured where there is depth

    def silent(source):
        raise RuntimeError("the stereo depth server did not answer")
    bad = stream.publish("d405_fs", "d405", 1, frames=tmp_path, ask=silent)
    assert "did not answer" in bad["error"] and bad["frames_published"] == 1
    assert (tmp_path / "d405_fs.jpg").is_file()                           # the last picture stays


def test_nothing_is_black_only_where_depth_is_missing():
    stream = _load("fs_stream")
    d = np.array([[0.0, 0.07, 0.60]] * 30, np.float32).repeat(20, axis=1)
    rgb = stream.colourise(d, 0.07, 0.60)
    near, far = stream.span(np.full((40, 40), 0.152, np.float32))           # a flat close view still gets a span
    assert near == 0.15 and abs(far - near - 0.06) < 1e-6
    assert rgb[28, 5].sum() == 0 and rgb[28, 25][0] > rgb[28, 25][2] and rgb[28, 45][2] > rgb[28, 45][0]
