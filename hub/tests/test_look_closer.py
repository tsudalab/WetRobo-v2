"""look(around=...) cuts a square out of the picture and blows it up, for a second, closer pick. The tool is a window
onto see/tip-in-cameras look() (since 2026-12-11); these tests go through the tool, as an agent does.

2026-12-09, the 14 calibration pictures, Qwen3.8 with no thinking on upright pictures: the fingers' end was a
median 4.2 px out at one look and 2.2 px after a second look at a 320 px square blown up to 768 (12 of 14 within
5 px), at 0.6 s a look. A 160 px square was worse again (8.2 px): the thing loses what is around it.
"""
import base64
import io
import types

import numpy as np
import pytest
from PIL import Image

from hub import mcp_server, vision

TIC = mcp_server._tic()
CUT = TIC.EYE_SIDE_PX


def _bench(tmp_path, monkeypatch, rotation=0):
    """A camera whose picture is 720 wide and 960 high, with one white dot in a known place."""
    rgb = np.zeros((960, 720, 3), np.uint8)
    rgb[600:620, 300:320] = 255                                    # the thing: pixel (310, 610) of the raw picture
    monkeypatch.setattr(vision, "snapshot", lambda name: types.SimpleNamespace(rgb=rgb, age_s=0.1))

    def overlay(frame, max_width=None):
        buf = io.BytesIO()
        Image.fromarray(frame.rgb).save(buf, "JPEG", quality=95)
        return buf.getvalue()

    monkeypatch.setattr(vision, "overlay", overlay)
    monkeypatch.setattr(TIC, "_rotation", lambda camera: rotation)
    monkeypatch.setattr(mcp_server, "ROOT", tmp_path)
    monkeypatch.setattr(mcp_server, "ANALYSIS", tmp_path / "analysis")
    return rgb


def _picture(out):
    return Image.open(io.BytesIO(base64.b64decode(out["image_base64"])))


def test_without_around_the_whole_picture_comes_back(tmp_path, monkeypatch):
    _bench(tmp_path, monkeypatch)
    out = mcp_server.tool_look({"camera": "head"})
    assert out["size"] == [720, 960] and "cut" not in out
    assert _picture(out).size == (720, 960)


def test_around_returns_a_blown_up_square_holding_the_thing_picked(tmp_path, monkeypatch):
    _bench(tmp_path, monkeypatch)
    out = mcp_server.tool_look({"camera": "head", "around": [310 / 720 * 1000, 610 / 960 * 1000]})
    x0, y0, side = out["cut"]
    assert side == 320 and out["cut_size"] == [CUT, CUT] and _picture(out).size == (CUT, CUT)
    assert x0 <= 310 <= x0 + side and y0 <= 610 <= y0 + side
    white = np.asarray(_picture(out).convert("L")) > 200
    assert white.any(), "the thing picked is in the cut-out"
    ys, xs = np.nonzero(white)
    assert abs(xs.mean() - CUT / 2) < 40 and abs(ys.mean() - CUT / 2) < 40, "and near its middle"


def test_the_square_is_kept_inside_the_picture(tmp_path, monkeypatch):
    _bench(tmp_path, monkeypatch)
    for around in ([0, 0], [1000, 1000]):
        x0, y0, side = mcp_server.tool_look({"camera": "head", "around": around})["cut"]
        assert 0 <= x0 <= 720 - side and 0 <= y0 <= 960 - side


def test_a_square_wider_than_the_picture_is_cut_to_it(tmp_path, monkeypatch):
    _bench(tmp_path, monkeypatch)
    out = mcp_server.tool_look({"camera": "head", "around": [500, 500], "half_px": 900})
    assert out["cut"][2] == 720 and _picture(out).size == (CUT, CUT)


def test_the_answer_tells_the_model_to_hand_the_cut_back_rather_than_do_the_arithmetic(tmp_path, monkeypatch):
    _bench(tmp_path, monkeypatch)
    out = mcp_server.tool_look({"camera": "head", "upright": True, "around": [500, 500]})
    assert "cuts=" in out["note"] and "point_from_picks" in out["note"]
    assert str(out["cut"]) in out["note"]


def test_the_answer_asks_for_the_pick_on_the_0_1000_scale_of_the_cut_out(tmp_path, monkeypatch):
    """2026-12-09: a run gave its pick in the cut-out's 768 pixels, point_from_picks read it as 0-1000, and the
    two rays passed 50 mm apart. The answer has to name the scale and how to get there from pixels."""
    _bench(tmp_path, monkeypatch)
    said = mcp_server.tool_look({"camera": "head", "upright": True, "around": [500, 500]})["coordinates"]
    assert "0-1000" in said and f"*1000/{CUT}" in said.replace(" ", "")


def test_on_an_upright_picture_the_square_is_cut_after_the_turn(tmp_path, monkeypatch):
    _bench(tmp_path, monkeypatch, rotation=90)
    out = mcp_server.tool_look({"camera": "head", "upright": True, "around": [500, 500]})
    assert out["size"] == [960, 720] and out["whole_picture"] == [960, 720]
    x0, y0, side = out["cut"]
    assert 0 <= x0 <= 960 - side and 0 <= y0 <= 720 - side


def test_the_cut_a_pick_came_from_lands_on_the_thing_again(tmp_path, monkeypatch):
    """The whole way round: pick on the cut-out, hand the cut to tip_in_cameras, land on the same pixel."""
    tic = pytest.importorskip("tip_in_cameras")
    _bench(tmp_path, monkeypatch)
    out = mcp_server.tool_look({"camera": "head", "around": [310 / 720 * 1000, 610 / 960 * 1000]})
    x0, y0, side = out["cut"]
    pick = ((310 - x0) / side * 1000, (610 - y0) / side * 1000)    # the thing, picked on the cut-out
    frame = types.SimpleNamespace(rgb=np.zeros((960, 720, 3), np.uint8))
    monkeypatch.setattr(tic, "_rotation", lambda camera: 0)
    x, y = tic.from_cut("head", frame, pick, out["cut"], on="look")
    assert abs(x / 1000 * 720 - 310) < 1.5 and abs(y / 1000 * 960 - 610) < 1.5


def test_a_wrist_camera_with_no_calibration_is_still_shown(tmp_path, monkeypatch):
    """2026-12-10: a local model told to look with the wrist camera before closing got only 'module publishes no
    intrinsics yet', and never closed. A look needs no calibration; the answer says what the picture is not for."""
    _bench(tmp_path, monkeypatch)
    rgb = np.full((720, 1280, 3), 90, np.uint8)

    def no_intrinsics(name):
        raise RuntimeError(f"{name} publishes no intrinsics yet; nothing can be placed in 3D without them")

    monkeypatch.setattr(vision, "snapshot", no_intrinsics)
    monkeypatch.setattr(vision, "rgb_snapshot", lambda name: types.SimpleNamespace(rgb=rgb, age_s=2.0))
    out = mcp_server.tool_look({"camera": "module"})
    assert out["size"] == [1280, 720] and _picture(out).size == (1280, 720)
    assert "no calibration" in out["note"]
