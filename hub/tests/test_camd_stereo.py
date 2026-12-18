"""The D405's two imagers are published beside its colour and depth when its registry entry asks (operator,
2026-12-16: try NVIDIA's FoundationStereo on the D405; api/see/stereo_depth reads these files)."""
import json
from io import BytesIO

import numpy as np
from PIL import Image

from hub import camd


class _Frame:
    def __init__(self, a):
        self.a = a

    def get_data(self):
        return self.a

    def __bool__(self):
        return True


class _Set:
    def __init__(self):
        self.colour = _Frame(np.full((480, 640, 3), 90, np.uint8))
        self.depth = _Frame(np.full((480, 640), 2500, np.uint16))
        self.ir = {1: _Frame(np.full((480, 640), 11, np.uint8)), 2: _Frame(np.full((480, 640), 22, np.uint8))}

    def get_color_frame(self):
        return self.colour

    def get_depth_frame(self):
        return self.depth

    def get_infrared_frame(self, index):
        return self.ir[index]


class _K:
    fx, fy, ppx, ppy, width, height, model, coeffs = 390.0, 390.0, 320.0, 240.0, 640, 480, "brown", [0.0] * 5


class _Ext:
    translation = [-0.018, 0.0, 0.0]


class _Stream:
    def as_video_stream_profile(self):
        return self

    def get_intrinsics(self):
        return _K()

    def get_extrinsics_to(self, other):
        return _Ext()


class _Profile:
    def get_stream(self, *a):
        return _Stream()

    def get_device(self):
        return self

    def first_depth_sensor(self):
        return self

    def get_depth_scale(self):
        return 0.0001


class _Pipeline:
    def __init__(self):
        self.n = 0

    def wait_for_frames(self, ms):
        self.n += 1
        if self.n > 1:
            raise RuntimeError("unplugged")
        return _Set()

    def stop(self):
        pass


class _Rs:
    class stream:
        color, depth, infrared = "color", "depth", "infrared"

    class align:
        def __init__(self, to):
            pass

        def process(self, frames):
            return frames


def _run(tmp_path, monkeypatch, stereo_pair):
    monkeypatch.setattr(camd, "FRAMES", tmp_path)
    monkeypatch.setattr(camd, "tune_realsense_depth", lambda rs, profile: {})
    monkeypatch.setattr(camd, "live_rotation", lambda name, deg: deg)
    monkeypatch.setattr(camd.time, "sleep", lambda s: None)
    camd._stream_realsense(_Rs, _Pipeline(), _Profile(), "S1", "d405", 0.0, 0, "3.2", 80, 640, 0, stereo_pair)
    return sorted(p.name for p in tmp_path.iterdir())


def test_the_two_imagers_are_kept_lossless_with_what_turns_disparity_into_metres(tmp_path, monkeypatch, capsys):
    names = _run(tmp_path, monkeypatch, True)
    assert "d405.left.png" in names and "d405.right.png" in names
    assert np.asarray(Image.open(BytesIO((tmp_path / "d405.left.png").read_bytes())))[0, 0] == 11
    assert np.asarray(Image.open(tmp_path / "d405.right.png"))[0, 0] == 22
    # the last json is the "no fresh frame" one; the geometry is what stereo_geometry gives
    geo = camd.stereo_geometry(_Rs, _Profile())
    assert geo["baseline_m"] == 0.018 and geo["fx"] == 390.0


def test_a_camera_not_asked_for_the_pair_publishes_what_it_always_did(tmp_path, monkeypatch, capsys):
    names = _run(tmp_path, monkeypatch, False)
    assert not [n for n in names if n.endswith(".png")]
    assert "d405.depth.npy" in names and "d405.analysis.jpg" in names
