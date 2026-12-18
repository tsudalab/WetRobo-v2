"""api/see/sam-lid-geometry: a lid mask's centre and roundness, and the lid chosen among SAM candidates (no robot,
no SAM server)."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sam_lid_geometry as g  # noqa: E402


def _disc(h, w, centre, radius):
    mask = np.zeros((h, w), np.uint8)
    cv2.circle(mask, centre, radius, 1, -1)
    return mask.astype(bool)


def test_a_round_mask_gives_its_centre_radius_and_a_roundness_near_one():
    geo = g.mask_geometry(_disc(200, 300, (120, 90), 40))
    assert abs(geo.center_px[0] - 120) < 1 and abs(geo.center_px[1] - 90) < 1
    assert abs(geo.radius_px - 40) < 2 and geo.circularity > 0.85
    assert g.mask_geometry(np.zeros((50, 50), bool)) is None             # nothing there: no lid


def _candidate(mask, score):
    ys, xs = np.nonzero(mask)
    return g.MaskCandidate(mask, np.array([xs.min(), ys.min(), xs.max(), ys.max()], float), score)


def test_the_lid_nearest_where_it_was_wins_over_a_higher_score_and_a_thin_mask_is_no_lid():
    # the rule: a candidate holding a blue cross first, then nearness to the last centre, then SAM's score, then
    # roundness; masks rounder than 0.20 and covering 0.2-35 % of the picture only
    image = np.zeros((200, 300, 3), np.uint8)
    far, near = _candidate(_disc(200, 300, (60, 100), 30), 0.9), _candidate(_disc(200, 300, (230, 100), 30), 0.6)
    chosen, geo = g.choose_lid_candidate([far, near], image_bgr=image, previous_center_px=np.array([225.0, 98.0]))
    assert chosen is near and abs(geo.center_px[0] - 230) < 1
    chosen, _ = g.choose_lid_candidate([far, near], image_bgr=image)            # no last centre: the score decides
    assert chosen is far
    thin = np.zeros((200, 300), bool)
    thin[100:102, 10:290] = True                                                # a line, not a lid
    assert g.choose_lid_candidate([_candidate(thin, 0.99)], image_bgr=image) is None
