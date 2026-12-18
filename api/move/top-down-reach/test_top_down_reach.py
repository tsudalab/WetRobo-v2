"""The ring from the committed table: its numbers, its answer for a point, and that it refuses nothing."""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import top_down_reach as reach  # noqa: E402


def test_the_table_covers_firstbenchs_four_arms_with_one_geometry():
    table = reach.load_table()
    assert {"arm1", "arm2", "arm3", "arm4"} <= set(table["arms"])
    assert len({entry["geometry"] for entry in table["arms"].values()}) == 1


def test_the_ring_narrows_with_height_and_ends():
    low, cap, high = reach.ring("arm1", 0.0), reach.ring("arm1", 0.10), reach.ring("arm1", 0.12)
    assert (low["r_min_m"], low["r_max_m"]) == (0.06, 0.48)
    assert (cap["r_min_m"], cap["r_max_m"]) == (0.14, 0.35)
    assert (high["r_min_m"], high["r_max_m"]) == (0.22, 0.28)
    gone = reach.ring("arm1", 0.14)
    assert gone["reachable"] is False and "lean" in gone["note"]
    assert all(r["motion_commanded"] is False for r in (low, cap, high, gone))


def test_between_tabulated_heights_the_narrower_ring_counts():
    between = reach.ring("arm1", 0.105)
    assert (between["r_min_m"], between["r_max_m"]) == (0.17, 0.32)


def test_leaning_outward_widens_it():
    assert reach.ring("arm1", 0.12, lean_deg=10)["r_max_m"] == 0.45
    assert reach.ring("arm1", 0.20, lean_deg=20)["reachable"]


def point(arm, radius, height, angle=0.0):
    f = reach.frame(arm)
    side = np.cross(f["up"], f["forward"])
    return f["axis_on_table_m"] + radius * (np.cos(angle) * f["forward"] + np.sin(angle) * side) + f["up"] * height


def test_a_cap_outside_the_ring_is_told_how_far_to_move():
    answer = reach.where("arm1", point("arm1", 0.50, 0.10))
    assert answer["inside"] is False and abs(answer["radius_m"] - 0.50) < 1e-3
    assert abs(answer["move_m"] - 0.15) < 1e-3 and "nearer" in answer["move"]
    assert answer["smallest_lean_that_reaches_deg"] == 15
    near = reach.where("arm1", point("arm1", 0.08, 0.10))
    assert near["inside"] is False and "farther" in near["move"]


def test_a_cap_inside_the_ring_is_inside_and_behind_the_base_is_said_so():
    assert reach.where("arm1", point("arm1", 0.25, 0.10))["inside"] is True
    behind = reach.where("arm1", point("arm1", 0.25, 0.10, angle=3.0))
    assert behind["within_joint1"] is False and behind["inside"] is False


def test_out_of_reach_the_holder_takes_the_tube_out_and_holds_it_inside_the_ring():
    """Operator, 2026-12-05: out of reach, the holding arm takes the tube out of its rack."""
    in_rack = point("arm1", 0.50, 0.119)                        # cap top of a 50 mL tube standing in the blue rack
    assert "holding arm lifts" in reach.where("arm1", in_rack - reach.frame("arm1")["up"] * 0.02)["when_outside"]
    answer = reach.hold_point("arm1", in_rack)
    assert answer["reachable"] and answer["motion_commanded"] is False and answer["already_inside"] is False
    assert answer["lift_m"] == 0.066                            # bottom from 0.4 cm up to 1 cm above the rack's 6 cm
    lo, hi = answer["ring_m"]
    assert lo + 0.03 - 1e-9 <= answer["radius_held_m"] <= hi - 0.03 + 1e-9
    assert answer["radius_held_m"] == round(hi - 0.03, 3)       # the nearest place inside: the shortest carry
    assert abs(answer["carry_m"] - (0.50 - answer["radius_held_m"])) < 2e-3
    assert reach.where("arm1", answer["turner_grip_point_m"])["inside"] is True


def test_a_tube_already_inside_is_held_where_it_is():
    answer = reach.hold_point("arm1", point("arm1", 0.24, 0.119))
    assert answer["radius_held_m"] == 0.24 and answer["carry_m"] < 1e-3


def test_the_holder_gets_the_points_in_its_own_frame_or_is_told_it_has_none(monkeypatch):
    shift = np.eye(4)
    shift[:3, 3] = [0.1, 0.0, 0.0]
    monkeypatch.setattr(reach, "arm_to_arm", lambda a, b: {"transform": shift, "through_camera": "front"})
    answer = reach.hold_point("arm3", point("arm3", 0.45, 0.119), holder="arm4")
    assert np.allclose(np.asarray(answer["holder_frame"]["held_cap_top_m"]) - answer["held_cap_top_m"], [0.1, 0, 0], atol=1e-3)
    monkeypatch.setattr(reach, "arm_to_arm", lambda a, b: {"transform": None, "through_camera": None})
    alone = reach.hold_point("arm1", point("arm1", 0.45, 0.119), holder="arm2")
    assert alone["holder_frame"] is None and "pictures" in alone["holder_note"]
