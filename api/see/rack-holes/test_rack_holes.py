"""Racks: holes measured from a slanted picture land where they are drawn, and the insertion check reads
the right verdict from two points on a held object."""
from __future__ import annotations

import json

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rack_holes as racks                                       # noqa: E402 - puts the hub on the path
from hub import vision                                           # noqa: E402

FX = FY = 700.0
W, H = 720, 960
UP = np.array([0.0, -0.8, -0.6])          # the deck faces the camera, which looks down at it at a slant
MIDDLE = np.array([0.0, 0, 0.45])           # the rack's middle, 45 cm in front of the camera
DECK_UP_M = float(MIDDLE @ UP)             # the deck: points p with p . UP = DECK_UP_M
DECK_MM = 50.0
FACTS = {"colour": "blue", "deck_height_mm": DECK_MM, "up": UP.tolist(), "table_up_m": DECK_UP_M - DECK_MM / 1000}
BLUE, WHITE = (30, 60, 200), (235, 235, 235)


def _basis():
    a = np.cross(UP, [1.0, 0, 0])
    a /= np.linalg.norm(a)
    return np.cross(UP, a), a              # two directions along the deck


HOLES = [(-0.04, -0.03, 0.0300), (0.00, -0.03, 0.0175), (0.04, -0.03, 0.0300),
         (-0.04, 0.02, 0.0175), (0.00, 0.02, 0.0300), (0.04, 0.02, 0.0175)]   # (along a, along b, diameter)


def _centre(k):
    a, b = _basis()
    x, y, _ = HOLES[k]
    return MIDDLE + x * a + y * b


def _frame(standing_in: int | None = None):
    """A picture of a blue rack, 140 x 100 mm, with six holes of two sizes, on a white table."""
    a, b = _basis()
    v, u = np.mgrid[0:2 * H, 0:2 * W].astype(float) / 2 - 0.25     # twice as fine, then averaged: soft edges
    d = np.stack([(u - W / 2) / FX, (v - H / 2) / FY, np.ones_like(u)], -1)
    s = DECK_UP_M / (d @ UP)
    p = d * s[..., None] - MIDDLE
    x, y = p @ a, p @ b
    rack = (np.abs(x) < 0.07) & (np.abs(y) < 0.05)
    for hx, hy, dia in HOLES:
        rack &= np.hypot(x - hx, y - hy) > dia / 2
    fine = np.where(rack[..., None], np.array(BLUE, float), np.array(WHITE, float))
    rgb = fine.reshape(H, 2, W, 2, 3).mean(axis=(1, 3)).round().astype(np.uint8)
    depth = np.zeros((256, 192), float)
    if standing_in is not None:            # something stands 60 mm proud over one hole: depth sees it there
        rows, cols = np.mgrid[0:256, 0:192]
        uu = (cols + 0.5) * (W / 192) - 0.5
        vv = (rows + 0.5) * (H / 256) - 0.5
        dd = np.stack([(uu - W / 2) / FX, (vv - H / 2) / FY, np.ones_like(uu)], -1)
        pp = dd * (DECK_UP_M / (dd @ UP))[..., None] - MIDDLE
        hx, hy, dia = HOLES[standing_in]
        over = np.hypot(pp @ a - hx, pp @ b - hy) < dia / 2
        raised = (DECK_UP_M + 0.06) / (dd @ UP)        # depth (z) of the point 60 mm above the deck
        depth[over] = raised[over]
    return vision.Frame(camera="test", rgb=rgb, depth=depth, fx=FX, fy=FY, cx=W / 2, cy=H / 2,
                        scale_x=W / 192, scale_y=H / 256, unix_s=0.0)


def _measure(frame):
    return racks.holes("test", "arm", "test_rack", frame=frame, T=np.eye(4), rack_facts=dict(FACTS), save=False)


def test_holes_are_found_where_drawn_and_sized():
    found = _measure(_frame())["holes"]
    assert len(found) == len(HOLES)
    for k, (_, _, dia) in enumerate(HOLES):
        truth = _centre(k)
        best = min(found, key=lambda h: np.linalg.norm(np.asarray(h["centre_m"]) - truth))
        assert np.linalg.norm(np.asarray(best["centre_m"]) - truth) < 0.0015
        assert abs(best["dia_mm"] - dia * 1000) < 1.5
        assert best["round"]
        assert best["occupied"] is None    # no depth in this picture


def test_unrelated_blue_objects_do_not_expand_deck_projection():
    frame=_frame()
    # A blue object near the image's horizon used to make the top view too large.
    frame.rgb[20:75,20:100]=BLUE
    frame.rgb[850:900,600:690]=BLUE
    result=_measure(frame)
    assert result['image_selection']['components'] >= 3
    assert result['image_selection']['enclosed_gaps'] == len(HOLES)
    assert len(result['holes']) == len(HOLES)
    for k in range(len(HOLES)):
        assert min(np.linalg.norm(np.asarray(h['centre_m'])-_centre(k))
                   for h in result['holes']) < .0015


def test_enclosed_holes_rank_above_a_larger_solid_blue_object():
    mask=np.zeros((150,200),bool)
    mask[10:50,10:60]=True;mask[20:30,20:30]=False
    mask[60:140,80:190]=True
    selected,info=racks.rack_colour_component(mask)
    assert info['enclosed_gaps']==1
    assert selected[15,15] and not selected[70,100]


def test_something_standing_in_a_hole_is_occupied(monkeypatch):
    monkeypatch.setattr(racks, "STANDING_M", 0.015)
    found = _measure(_frame(standing_in=0))["holes"]
    truth = _centre(0)
    held = min(found, key=lambda h: np.linalg.norm(np.asarray(h["centre_m"]) - truth))
    assert held["occupied"] is True
    others = [h for h in found if h is not held]
    assert all(h["occupied"] is not True for h in others)


def test_free_holes_choose_the_kind_that_fits(monkeypatch):
    frame = _frame(standing_in=0)
    measure = racks.holes
    monkeypatch.setattr(racks, "holes", lambda camera, arm, rack, rack_facts=None, **_: measure(
        camera, arm, rack, frame=frame, T=np.eye(4), rack_facts=dict(FACTS), save=False))
    out = racks.free_holes(29.0, "arm", "test_rack", cameras=["test"], rack_facts=dict(FACTS))
    assert [k["count"] for k in out["kinds"]] == [3, 3]
    assert out["kind_chosen"]["measured_mm"] > 25
    assert len(out["free"]) == 2 and all(h["dia_mm"] > 25 for h in out["free"])
    assert len(out["occupied"]) == 1 and len(out["too_small"]) == 3
    small = racks.free_holes(16.0, "arm", "test_rack", cameras=["test"], rack_facts=dict(FACTS))
    assert small["free"][0]["dia_mm"] < 20     # the smallest kind that fits comes first


def test_size_kinds_take_nominal_sizes():
    holes_ = [{"dia_mm": d, "round": True} for d in (14.5, 15.2, 15.9, 26.8, 27.5, 28.0)]
    kinds = racks.size_kinds(holes_, [17.5, 30.0])
    assert [k["nominal_mm"] for k in kinds] == [17.5, 30.0]
    assert kinds[0]["count"] == 3


def test_fit_circle_ignores_a_few_strays():
    angles = np.linspace(0, 2 * np.pi, 80, endpoint=False)
    pts = np.c_[0.01 + 0.015 * np.cos(angles), -0.02 + 0.015 * np.sin(angles)]
    pts = np.r_[pts, [[0.0, 0.0], [0.03, 0.03], [0.012, -0.018]]]
    fit = racks.fit_circle(pts)
    assert abs(fit["radius"] - 0.015) < 2e-4 and np.allclose(fit["centre"], [0.01, -0.02], atol=2e-4)


UPV = np.array([0.0, 0.707, 0.707]) / np.linalg.norm([0.0, 0.707, 0.707])
HOLE = {"centre_m": [0.4, -0.2, 0.83], "up": UPV.tolist(), "dia_mm": 30.0, "deck_height_mm": 55.0}


def _object(bottom_below_deck_mm, offset_mm=0.0, tilt_deg=0.0, length_mm=115.0):
    centre = np.asarray(HOLE["centre_m"])
    side = np.array([1.0, 0, 0])
    axis = np.cos(np.radians(tilt_deg)) * UPV + np.sin(np.radians(tilt_deg)) * side
    crossing = centre + side * offset_mm / 1000
    bottom = crossing - axis * (bottom_below_deck_mm / 1000) / (axis @ UPV)
    top = bottom + axis * length_mm / 1000
    return top, top - axis * 0.04


def test_insertion_verdicts():
    top, body = _object(50)
    out = racks.insertion(HOLE, top, body, 115, object_dia_mm=29)
    assert out["verdict"] == "in" and abs(out["depth_below_deck_mm"] - 50) < 0.5
    assert racks.insertion(HOLE, *_object(8), 115)["verdict"] == "shallow"          # resting a few mm in
    assert racks.insertion(HOLE, *_object(-5), 115)["verdict"] == "above"
    rim = racks.insertion(HOLE, *_object(6, offset_mm=17, tilt_deg=15), 115, object_dia_mm=29)
    assert rim["verdict"] == "outside" and "rim" in rim["advice"]


def test_insertion_flags_a_tilt_the_hole_cannot_allow():
    out = racks.insertion(HOLE, *_object(50, tilt_deg=20), 115, object_dia_mm=29)
    assert out["verdict"] == "in" and "tilted" in out.get("note", "")


def test_record_keeps_rack_facts_with_the_object(tmp_path, monkeypatch):
    from hub import objects
    monkeypatch.setattr(objects, "OBJECTS", tmp_path)
    racks.record("blue_rack", "tester", colour="blue", deck_height_mm=54.8, how_measured="test")
    racks.record("blue_rack", "tester", hole_dia_mm=[17.5, 30])
    rec = json.loads((tmp_path / "blue_rack.json").read_text())
    assert rec["facts"]["rack"]["deck_height_mm"] == 54.8
    assert rec["facts"]["rack"]["hole_dia_mm"] == [17.5, 30.0]
    assert racks.facts("blue_rack")["colour"] == "blue"
    objects.describe("plain_box", "tester", notes="no rack")
    with pytest.raises(KeyError):
        racks.facts("plain_box")


def test_follow_finds_a_held_point_after_it_moved():
    rng = np.random.default_rng(1)
    before = np.zeros((240, 320, 3), np.uint8)
    before[100:130, 150:180] = rng.integers(0, 255, (30, 30, 3), dtype=np.uint8)   # textured cap
    after = np.zeros_like(before)
    after[80:110, 175:205] = before[100:130, 150:180]                                # moved +25, -20
    found = racks.follow(before, [165, 115], after, near_uv=[170, 100])
    assert found["score"] > 0.9
    assert abs(found["uv"][0] - 190) <= 1 and abs(found["uv"][1] - 95) <= 1


def test_insertion_reports_which_way_to_re_aim():
    up = np.array([0.0, 0.0, 1.0])
    hole = {"centre_m": [0.4, 0.0, 0.1], "up": up.tolist(), "dia_mm": 30.0, "deck_height_mm": 55.0}
    top = np.array([0.42, 0.0, 0.1 + 0.115 - 0.003])           # 20 mm to +x, resting 3 mm in: on the rim
    r = racks.insertion(hole, top, top - up * 0.04, 115)
    assert r["verdict"] == "outside"
    assert r["offset_at_deck_m"][0] > 0.019 and abs(r["offset_at_deck_m"][1]) < 1e-6


def _grid_holes(open_sites, rows=5, cols=16, pitch=0.013, noise_m=0.0004, extra=(), seed=3):
    """Holes as holes() reports them, for a microtube rack lying turned 30 degrees on a level table (up = +z),
    its column 0 end nearest the arm's base axis at the origin; only the open sites are found."""
    rng = np.random.default_rng(seed)
    a = np.array([np.cos(np.radians(30)), np.sin(np.radians(30)), 0.0])
    b = np.array([a[1], -a[0], 0.0])                     # row 4 farther from the base than row 0
    corner = np.array([0.30, 0.05, 0.028])
    truth = {(r, c): corner + c * pitch * a + r * pitch * b for r in range(rows) for c in range(cols)}
    found = [{"id": f"cam-{k}", "centre_m": (truth[s] + np.r_[rng.normal(0, noise_m, 2), 0]).tolist(),
              "dia_mm": 11.0, "round": True} for k, s in enumerate(open_sites)]
    found += [{"id": f"cam-x{k}", "centre_m": list(p), "dia_mm": 16.0, "round": True} for k, p in enumerate(extra)]
    return truth, [{"camera": "cam", "holes": found}]


GRID_FACTS = {"colour": "green", "deck_height_mm": 28.0, "up": [0.0, 0.0, 1.0], "table_up_m": 0.0}


def test_a_rack_of_alike_holes_comes_back_by_row_and_column_with_the_occupied_ones_marked():
    """Holes all look alike, so eyes count them wrong; the grid gives each a row and column."""
    standing = {(0, 0), (0, 1), (1, 1), (2, 3), (4, 0)}
    sites = [(r, c) for r in range(5) for c in range(16) if (r, c) not in standing]
    truth, per_camera = _grid_holes(sites, extra=[(0.33, 0.07, 0.028)])        # a lying tube's wide circle
    got = racks.grid(5, 16, "arm9", "green_rack", rack_facts=GRID_FACTS, base_axis_m=[0.0, 0.0, 0.0],
                     per_camera=per_camera)
    assert got["ok"] and got["complete"], got.get("why")
    assert abs(got["pitch_mm"]["along"] - 13) < 0.3 and abs(got["pitch_mm"]["across"] - 13) < 0.3
    by = {(s["row"], s["col"]): s for s in got["sites"]}
    assert len(by) == 80 and {k for k, s in by.items() if not s["open"]} == standing
    worst = max(np.linalg.norm(np.asarray(by[k]["centre_m"]) - truth[k]) for k in truth)
    assert worst < 0.0015, worst                                  # column 0 is the end nearer the arm's base
    assert got["map"][0] == "..oooooooooooooo" and got["map"][4][0] == "."
    assert got["not_on_grid"] == []                               # the lying tube's circle is not a hole


def test_a_grid_whose_end_column_was_not_seen_open_says_its_numbers_may_be_off():
    sites = [(r, c) for r in range(5) for c in range(1, 16)]            # tubes stand in all of column 0
    _, per_camera = _grid_holes(sites)
    got = racks.grid(5, 16, "arm9", "green_rack", rack_facts=GRID_FACTS, base_axis_m=[0.0, 0.0, 0.0],
                     per_camera=per_camera)
    assert got["ok"] and not got["complete"] and got["extent"] == {"rows": 5, "cols": 15}
    assert "5 rows x 15 columns" in got["why"]


def test_the_holes_a_microtube_rack_is_searched_for_follow_its_recorded_size():
    assert racks.hole_radii({"hole_dia_mm": [11.0]}) == (3.3, 8.25)
    assert racks.hole_radii({}) == (6.0, 20.0)
