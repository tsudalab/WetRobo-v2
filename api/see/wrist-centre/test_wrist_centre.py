import sys
import types
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wrist_centre as wc  # noqa: E402


class FakeArm:
    """A hand whose wrist picture shows the thing at `thing_px` when the hand is at `start`, moving in the picture
    by `A` (pixels per metre of hand motion, 2x3) - unknown to the code under test."""

    def __init__(self, A, thing_px, tool_axis=(0.0, -0.7071, -0.7071)):
        self.name, self.profile = "arm9", {"frame": {"vertical_m": [0.0, 0.0, 1.0]}}
        self.start = self.at = np.array([0.2, 0.15, 0.6])
        self.A, self.thing0, self.axis = np.asarray(A, float), np.asarray(thing_px, float), np.asarray(tool_axis)
        self.paths = []

    def ee(self):
        return self.at.copy()

    def tool_axis(self):
        return self.axis / np.linalg.norm(self.axis)

    def move_path(self, waypoints, duration_s, preserve_rotation):
        assert preserve_rotation and len(waypoints) == 1
        self.paths.append(np.asarray(waypoints[0]))
        self.at = np.asarray(waypoints[0], float)
        return {"residual_mm": 0.5, "rotation_error_deg": 0.3}

    def thing(self):
        return self.thing0 + self.A @ (self.at - self.start)


@pytest.fixture
def bench(monkeypatch, tmp_path):
    def setup(arm, found=True):
        monkeypatch.setattr(wc, "wrist_camera", lambda name: "wristcam")
        monkeypatch.setattr(wc, "fresh", lambda camera, since, wait_s=wc.WAIT_S: (np.zeros((1137, 640, 3), np.uint8), since))
        monkeypatch.setattr(wc, "pads_middle", lambda camera, name, size: {"pixel": [397.0, 640.0], "px_per_mm": 12.0,
                                                                            "jaw_width_mm": 64.7})
        monkeypatch.setattr(wc, "find", lambda rgb, words, near_px=None: (
            {"pixel": arm.thing().tolist(), "score": 0.9, "words": "blue lid", "mask": arm.thing()} if found else None))
        monkeypatch.setattr(wc, "moved", lambda before, mask, after: {"px": (arm.thing() - mask).tolist(), "score": 0.9})
        monkeypatch.setattr(wc, "_save", lambda *a: None)
        return tmp_path
    return setup


def test_the_hand_is_brought_so_the_thing_sits_at_the_pads_middle(bench):
    arm = FakeArm(A=[[-11000.0, 500.0, 300.0], [800.0, 9000.0, -9000.0]], thing_px=[520.0, 760.0])
    out = wc.centre(arm, ["blue cap", "blue lid"], out_dir=bench(arm))
    assert out["ok"] and out["off_mm"] <= wc.CLOSE_ENOUGH_MM
    assert out["off_mm_before"] == pytest.approx(np.hypot(123, 120) / 12, abs=0.1)
    assert np.allclose(arm.thing(), [397.0, 640.0], atol=1.0)
    assert [m.get("probe") or m.get("round") for m in out["moves"]] == [1, 2, 1]
    for path in arm.paths:                            # every move is square to the pointing axis
        assert abs((path - arm.start) @ arm.tool_axis()) < 1e-9


def test_the_two_move_directions_are_square_to_the_pointing_axis_even_straight_down():
    for axis in ([0, -0.7071, -0.7071], [0, 0, -1], [0.3, 0.1, -0.9]):
        one, two = wc.across(axis, [0, 0, 1])
        a = np.asarray(axis, float) / np.linalg.norm(axis)
        assert abs(one @ a) < 1e-9 and abs(two @ a) < 1e-9 and abs(one @ two) < 1e-9
        assert np.isclose(np.linalg.norm(one), 1) and np.isclose(np.linalg.norm(two), 1)


def test_a_thing_not_found_moves_nothing_and_says_so(bench):
    arm = FakeArm(A=np.eye(2, 3) * 10000, thing_px=[500.0, 700.0])
    out = wc.centre(arm, "blue cap", out_dir=bench(arm, found=False))
    assert not out["ok"] and "not found" in out["why"] and arm.paths == []


def test_probes_that_do_not_move_the_picture_are_made_again_longer_then_the_hand_stays(bench):
    arm = FakeArm(A=np.zeros((2, 3)), thing_px=[500.0, 700.0])
    out = wc.centre(arm, "blue cap", out_dir=bench(arm))
    assert not out["ok"] and "do not say where to go" in out["why"] and len(arm.paths) == 4
    assert [r["probe_mm"] for r in out["reprobed"]] == [12.0, 24.0]


def test_a_correction_far_longer_than_the_offset_is_not_made(bench):
    """2026-12-08: probes measured a third of the real picture motion; the 'correction' was 13 cm for 28 mm."""
    arm = FakeArm(A=[[-400.0, 0.0, 0.0], [0.0, 300.0, -300.0]], thing_px=[520.0, 760.0])
    out = wc.centre(arm, "blue cap", out_dir=bench(arm))
    assert not out["ok"] and len(arm.paths) == 4 and not any("round" in m for m in out["moves"])


def test_a_round_thing_cut_by_the_edge_has_its_middle_where_the_circle_is():
    import cv2
    mask = np.zeros((400, 300), np.uint8)
    cv2.circle(mask, (120, 380), 90, 1, -1)                         # the lower part is outside the picture
    at, cut = wc.middle_of(mask.astype(bool))
    assert cut and np.allclose(at, [120, 380], atol=3)
    ys, xs = np.nonzero(mask)
    assert ys.mean() < 360                                          # the plain centroid falls well short


def test_the_things_patch_is_found_again_where_it_moved():
    rng = np.random.default_rng(1)
    before = (rng.random((500, 400, 3)) * 255).astype(np.uint8)
    after = np.roll(before, (-23, 31), axis=(0, 1))
    mask = np.zeros((500, 400), bool)
    mask[200:300, 150:260] = True
    got = wc.moved(before, mask, after)
    assert got["px"] == [31.0, -23.0] and got["score"] > 0.99


def test_the_pads_middle_is_halfway_between_the_fingertips_for_the_present_opening(monkeypatch):
    fake = types.SimpleNamespace(
        calibration=lambda camera: {"fitted": True},
        jaw_width_mm=lambda arm: 64.7,
        marks=lambda cal, width: {"left": [0.0, 0.56], "right": [1.2, 0.57], "ten_mm": 0.19})
    monkeypatch.setitem(sys.modules, "wristview", fake)
    got = wc.pads_middle("wristcam", "arm9", (640, 1137))
    assert got["pixel"] == pytest.approx([384.0, 0.565 * 1137]) and got["px_per_mm"] == pytest.approx(12.16)


def test_a_move_shorter_than_the_deadband_goes_past_the_goal_and_back():
    arm = FakeArm(A=np.zeros((2, 3)), thing_px=[0.0, 0.0])
    got = wc._shift(arm, [0.004, 0.0, -0.002], 2.0)
    assert got["legs"] == 2 and len(arm.paths) == 2
    assert np.linalg.norm(arm.paths[0] - arm.start) > wc.DEADBAND_M
    assert np.linalg.norm(arm.paths[1] - arm.paths[0]) >= wc.DEADBAND_M - 1e-9
    assert np.allclose(got["moved_m"], [0.004, 0.0, -0.002])
