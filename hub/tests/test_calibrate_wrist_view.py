"""The fingertip finder of the wrist view's calibration (admin/site/calibrate_wrist_view.py); the drawing it
feeds is the unit api/see/wrist-views."""
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "admin" / "site"))
import calibrate_wrist_view as cwv  # noqa: E402


def _picture(left_tip, right_tip, h=400, w=200):
    gray = np.full((h, w), 230, np.uint8)
    if left_tip is not None:
        gray[left_tip[1]:, :left_tip[0] + 1] = 20
    if right_tip is not None:
        gray[right_tip[1]:, right_tip[0]:] = 20
    return gray


def test_fingertips_are_found_with_both_one_or_no_finger_in_the_picture():
    background = np.full((400, 200), 230, np.uint8)
    assert cwv.fingertips(_picture((70, 200), (130, 210)), background, 20.0, closed_x=100) == ((70, 200), (130, 210))
    assert cwv.fingertips(_picture((40, 200), None), background, 45.0, closed_x=100) == ((40, 200), None)   # the right one has left
    assert cwv.fingertips(_picture(None, (160, 200)), background, 45.0, closed_x=100) == (None, (160, 200))
    assert cwv.fingertips(background.copy(), background, 99.0, closed_x=100) is None


def test_a_dark_thing_taken_for_a_finger_is_left_out_and_a_wrong_result_is_not_a_fit(tmp_path):
    # arm4, 2026-12-07: at two openings a point a fifth of the picture higher was "found"; the fit was written wrong
    h, w = 400, 200

    def shot(width, left_x, right_x, stray=False):
        gray = np.full((h, w), 230, np.uint8)
        gray[200:, :left_x + 1] = 20
        gray[200:, right_x:] = 20
        if stray:
            gray[100:, 90:110] = 20                      # something dark behind the hand, reaching the bottom edge
        return width, cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    shots = [(99.0, cv2.cvtColor(np.full((h, w), 230, np.uint8), cv2.COLOR_GRAY2BGR)),
             shot(0.0, 100, 101), shot(8.0, 92, 108), shot(16.0, 84, 116), shot(24.0, 76, 124), shot(32.0, 68, 132),
             shot(40.0, 60, 140, stray=True)]
    out = cwv.analyse("armx", "modx", shots, tmp_path)
    assert out["fitted"] and abs(out["picture_widths_per_mm"] - 0.01) < 0.001      # 2 px of 200 per mm, from the true tips
    assert abs(out["fit"]["left_x"][0] + 0.005) < 0.0006 and out["points_used"]["left"] >= 5
    bad = cwv.analyse("armx", "modx", shots[:3], tmp_path)                          # too few pictures of the fingers
    assert not bad["fitted"] and "why_not" in bad
