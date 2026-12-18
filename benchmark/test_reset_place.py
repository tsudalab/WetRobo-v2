"""The bench's own upkeep: where it takes a lying thing to put it back, without an arm."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reset_place                                                  # noqa: E402


class Flat:
    """A table frame whose plane is z = height: table(p) = p, robot(f, l, h) = (f, l, h)."""

    def table(self, point):
        return np.asarray(point, float)

    def robot(self, forward, left, height):
        return np.array([forward, left, height], float)


def ends(cap, far):
    return (np.array(cap, float), np.array(far, float))


@pytest.fixture(autouse=True)
def no_arm_to_fold(monkeypatch):
    """These tests have no arm; that the upkeep folds it away first is checked in its own test below.

    Both ways of looking are stubbed out to fail loudly, because a test that leaves one of them real asks the
    cameras and the model for a measurement and then drives the arm at whatever it answers: on 2026-12-14 00:20
    a wrong-size test stopped patching the way the upkeep reached and the suite took the arm."""

    def not_patched(*a, **k):
        raise AssertionError("this test reached a real measurement: patch by_both_cameras and by_one_camera")

    monkeypatch.setattr(reset_place, "fold_away", lambda arm_name: None)
    monkeypatch.setattr(reset_place, "by_both_cameras", not_patched)
    monkeypatch.setattr(reset_place, "by_one_camera", not_patched)


def test_the_point_is_counted_from_the_cap_so_a_far_end_read_long_does_not_move_it():
    rows = [ends([0.0, 0.0, 0.014], [0.130, 0.0, 0.014])] * 3       # the far end read 130 mm out, the tube is 110
    got = reset_place.grasp_point(Flat(), rows, length_m=0.110, height_m=0.014)
    assert got["seen_length_m"] == 0.13
    assert got["middle_m"][0] == pytest.approx(0.055)               # half a tube from the cap, not half of 130
    assert got["table_m"][:2] == [0.055, 0.0]


def test_the_point_and_the_axis_are_flattened_onto_the_table():
    rows = [ends([0.0, 0.0, 0.040], [0.110, 0.0, 0.000])] * 3       # one end triangulated high, the other low
    got = reset_place.grasp_point(Flat(), rows, length_m=0.110, height_m=0.014)
    assert got["middle_m"][2] == pytest.approx(0.014)               # on the plane: the carry places by this point
    assert got["axis_m"][2] == pytest.approx(0.0)                   # and along it


def test_one_wild_look_among_three_does_not_move_the_point():
    rows = [ends([0.0, 0.0, 0.014], [0.110, 0.0, 0.014]),
            ends([0.002, 0.001, 0.014], [0.112, 0.001, 0.014]),
            ends([0.400, 0.400, 0.014], [0.500, 0.400, 0.014])]     # a look at something else entirely
    got = reset_place.grasp_point(Flat(), rows, length_m=0.110, height_m=0.014)
    assert got["middle_m"][0] == pytest.approx(0.057, abs=0.003)
    assert got["middle_m"][1] == pytest.approx(0.001, abs=0.002)


def test_a_task_without_a_start_spot_is_said_so_and_nothing_moves(monkeypatch, capsys):
    monkeypatch.setattr(reset_place, "place_of", lambda name, place=None: {"arm": "arm3"})
    assert reset_place.main(["--task", "move_lying_tube_to_target_eye"]) == 1
    assert "start_table_xy" in capsys.readouterr().out


def test_the_other_table_is_carried_by_the_other_table_s_arm(monkeypatch):
    """The same task on the right table: --place names that table's place file, as it does for a run."""
    other = "move_lying_tube_to_target_eye.right.Q.json"
    here = reset_place.place_of("move_lying_tube_to_target_eye")
    there = reset_place.place_of("move_lying_tube_to_target_eye", other)
    assert here["arm"] != there["arm"] and here["table"] != there["table"]

    asked = []
    monkeypatch.setattr(reset_place, "place_of",
                        lambda name, place=None: asked.append((name, place)) or {"arm": "arm1"})
    assert reset_place.main(["--task", "move_lying_tube_to_target_eye", "--place", other]) == 1
    assert asked == [("move_lying_tube_to_target_eye", other)]


def test_the_carry_task_place_file_says_where_a_run_finds_the_tube():
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    start, target = place["start_table_xy"], place["placed_at"]["target_table"]
    assert float(np.hypot(start[0] - target[0], start[1] - target[1])) > reset_place.NEAR_M
    assert 0.085 <= float(place["start_length_m"]) <= 0.140
    assert json.loads(place["cameras"])


def lying_at(forward, left, height_m=0.014, length_m=0.110):
    """Three looks at a tube whose middle is at (forward, left), lying along +forward."""
    cap = [forward - length_m / 2, left, height_m]
    return [ends(cap, [cap[0] + length_m, left, height_m])] * 3


def test_a_thing_already_at_the_start_spot_is_left_alone(monkeypatch, capsys):
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    f, l = place["start_table_xy"]
    monkeypatch.setattr(reset_place, "by_both_cameras", lambda *a, **k: lying_at(f, l))
    assert reset_place.put_back(place, frame=Flat()) == 0
    assert "ALREADY THERE" in capsys.readouterr().out


def test_a_thing_away_from_the_start_spot_is_carried_back_and_a_dry_run_moves_nothing(monkeypatch, capsys):
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    f, l = place["start_table_xy"]
    monkeypatch.setattr(reset_place, "by_both_cameras", lambda *a, **k: lying_at(f + 0.12, l - 0.08))
    assert reset_place.put_back(place, dry_run=True, frame=Flat()) == 0
    said = capsys.readouterr().out
    assert "ALREADY THERE" not in said and "dry run: nothing moved" in said


def test_looks_at_something_the_wrong_size_are_not_acted_on(monkeypatch, capsys):
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    f, l = place["start_table_xy"]
    monkeypatch.setattr(reset_place, "by_both_cameras", lambda *a, **k: lying_at(f + 0.1, l, length_m=0.30))
    monkeypatch.setattr(reset_place, "by_one_camera", lambda *a, **k: lying_at(f + 0.1, l, length_m=0.30))
    assert reset_place.put_back(place, frame=Flat()) == 1
    assert "NOT THIS THING" in capsys.readouterr().out


def test_a_measurement_that_placed_the_ends_once_is_not_acted_on(monkeypatch, capsys):
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    monkeypatch.setattr(reset_place, "by_both_cameras", lambda *a, **k: [])
    monkeypatch.setattr(reset_place, "by_one_camera", lambda *a, **k: lying_at(0.2, 0.2)[:1])
    assert reset_place.put_back(place, frame=Flat()) == 1
    assert "NOT MEASURED" in capsys.readouterr().out


def test_the_upkeep_asks_the_same_eye_the_bench_judges_with(monkeypatch):
    """The yardstick is one model while the model under test changes, so the reset asks for it by name."""
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    assert place["placed_at"]["model"]
    asked = []
    monkeypatch.setattr(reset_place, "by_both_cameras",
                        lambda *a, **k: asked.append(k.get("model")) or lying_at(*place["start_table_xy"]))
    assert reset_place.put_back(place, frame=Flat()) == 0
    assert asked == [place["placed_at"]["model"]]


def test_the_arm_is_folded_away_before_the_upkeep_measures(monkeypatch):
    """2026-12-13 04:35: measured with the hand left standing over the table, the cap's rays from the two cameras
    passed 54 mm apart and the point worked out lay off the table; with the arm folded, 2.6 mm three times."""
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    f, l = place["start_table_xy"]
    done = []
    monkeypatch.setattr(reset_place, "fold_away", lambda arm_name: done.append(("folded", arm_name)))
    monkeypatch.setattr(reset_place, "by_both_cameras",
                        lambda *a, **k: (done.append(("measured",)), lying_at(f, l))[1])
    assert reset_place.put_back(place, frame=Flat()) == 0
    assert done == [("folded", place["arm"]), ("measured",)]


def test_a_blind_yardstick_does_not_leave_the_thing_where_the_last_run_left_it(monkeypatch, capsys):
    """2026-12-13 23:24: the yardstick placed the clear tube's ends in 1 look of 3 and the second eye in 3 of 3.
    The upkeep judges nothing - it only carries the thing back - so when the yardstick cannot see it, it asks
    the place file's second eye before giving up."""
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    place = {**place, "placed_at": {**place["placed_at"], "model_second": "qwen38-27b-rtx6000"}}
    asked = []

    def blind_then_seeing(*a, **k):
        asked.append(k.get("model"))
        return lying_at(*place["start_table_xy"]) if k.get("model") == "qwen38-27b-rtx6000" else []

    monkeypatch.setattr(reset_place, "by_both_cameras", blind_then_seeing)
    monkeypatch.setattr(reset_place, "by_one_camera", lambda *a, **k: [])
    assert reset_place.put_back(place, frame=Flat()) == 0
    assert asked == [place["placed_at"]["model"], "qwen38-27b-rtx6000"]
    assert "ALREADY THERE" in capsys.readouterr().out


def test_without_a_second_eye_a_blind_yardstick_still_stops_the_upkeep(monkeypatch, capsys):
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    place = {**place, "placed_at": {k: v for k, v in place["placed_at"].items() if k != "model_second"}}
    monkeypatch.setattr(reset_place, "by_both_cameras", lambda *a, **k: [])
    monkeypatch.setattr(reset_place, "by_one_camera", lambda *a, **k: [])
    assert reset_place.put_back(place, frame=Flat()) == 1
    assert "NOT MEASURED" in capsys.readouterr().out


def test_looks_at_the_wrong_thing_hand_over_to_the_second_eye(monkeypatch, capsys):
    """2026-12-13 23:35: the yardstick's three single-camera looks read the tube 195, 183 and 543 mm long, so the
    upkeep stopped at NOT THIS THING with the tube still against the rack. Wrong-size looks are the same blindness
    as no looks: the second eye is asked before the upkeep gives up."""
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    place = {**place, "placed_at": {**place["placed_at"], "model_second": "qwen38-27b-rtx6000"}}
    f, l = place["start_table_xy"]
    asked = []

    def by_eye(*a, **k):
        asked.append(k.get("model"))
        if k.get("model") == "qwen38-27b-rtx6000":
            return lying_at(f + 0.12, l - 0.08)
        return lying_at(f + 0.1, l, length_m=0.30)                  # the yardstick looked at something else

    monkeypatch.setattr(reset_place, "by_both_cameras", by_eye)
    assert reset_place.put_back(place, dry_run=True, frame=Flat()) == 0
    said = capsys.readouterr().out
    assert "NOT THIS THING by gemma4-31b" in said and "dry run: nothing moved" in said
    assert asked == [place["placed_at"]["model"], "qwen38-27b-rtx6000"]


def test_a_look_at_something_five_times_too_long_is_not_part_of_the_measurement():
    """2026-12-13 23:48: three single-camera looks read the 110 mm tube 540, 118 and 128 mm long. Their median
    passed the size check at 125 mm, the upkeep acted on all three, and the point lay 2.7 cm out, over the rack."""
    good = ends([0.18, 0.11, 0.014], [0.29, 0.11, 0.014])
    wild = ends([0.18, 0.11, 0.014], [0.72, 0.11, 0.014])
    assert reset_place.of_this_thing([wild, good, good], 0.110) == [good, good]
    assert reset_place.of_this_thing([wild, wild, good], 0.110) == [good]


def test_looks_that_put_the_cap_far_apart_are_not_one_measurement(monkeypatch, capsys):
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    f, l = place["start_table_xy"]
    scattered = lying_at(f + 0.12, l)[:1] + lying_at(f + 0.12, l + 0.09)[:1] + lying_at(f + 0.12, l + 0.18)[:1]
    monkeypatch.setattr(reset_place, "by_both_cameras", lambda *a, **k: scattered)
    monkeypatch.setattr(reset_place, "by_one_camera", lambda *a, **k: scattered)
    assert reset_place.put_back(place, frame=Flat()) == 1
    assert "NOT ONE MEASUREMENT" in capsys.readouterr().out


def test_every_eye_tries_two_cameras_before_any_eye_falls_back_to_one(monkeypatch, capsys):
    """2026-12-14 00:13: the yardstick's two single-camera looks agreed with each other to 3.5 mm and lay 2.7 cm
    from the tube, so the hand pressed on the green rack - while the second eye could see it in both cameras.
    One camera is the weaker measure, for a thing only one camera can see, and comes after every eye's two."""
    place = reset_place.place_of("move_lying_tube_to_target_eye")
    place = {**place, "placed_at": {**place["placed_at"], "model_second": "qwen38-27b-rtx6000"}}
    f, l = place["start_table_xy"]
    asked = []

    def both(*a, **k):
        asked.append(("two cameras", k.get("model")))
        return [] if k.get("model") == place["placed_at"]["model"] else lying_at(f + 0.12, l - 0.08)

    monkeypatch.setattr(reset_place, "by_both_cameras", both)
    monkeypatch.setattr(reset_place, "by_one_camera",
                        lambda *a, **k: asked.append(("one camera", k.get("model"))) or lying_at(f, l))
    assert reset_place.put_back(place, dry_run=True, frame=Flat()) == 0
    assert asked == [("two cameras", "gemma4-31b"), ("two cameras", "qwen38-27b-rtx6000")]
    assert "dry run: nothing moved" in capsys.readouterr().out
