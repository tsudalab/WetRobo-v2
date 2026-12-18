import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import held_in_wrist as hiw  # noqa: E402


@pytest.fixture
def bench(tmp_path, monkeypatch):
    monkeypatch.setattr(hiw, "store", lambda arm_name, when="close": tmp_path / arm_name / when)
    return tmp_path


def picture(rng, thing: str | None):
    """A wrist picture: the bare table, with a thing between the pads (low, in the middle) or beside them."""
    img = np.full((120, 160, 3), 215, np.uint8) + rng.integers(-8, 8, (120, 160, 3), dtype=np.int16).astype(np.uint8)
    light = int(rng.integers(-25, 25))
    img = np.clip(img.astype(np.int16) + light, 0, 255).astype(np.uint8)
    if thing:
        x = int(rng.integers(60, 100)) if thing == "between" else int(rng.choice([rng.integers(0, 18), rng.integers(142, 160)]))
        y = int(rng.integers(80, 105))
        yy, xx = np.ogrid[:120, :160]
        img[(xx - x) ** 2 + (yy - y) ** 2 < 28 ** 2] = (40, 70, 200)
    return img


def test_a_thing_between_the_pads_is_told_from_one_beside_them_and_from_the_bare_table(bench):
    rng = np.random.default_rng(1)
    for run in range(6):
        for _ in range(4):
            hiw.add("arm9", picture(rng, "between"), True, f"run{run}")
            hiw.add("arm9", picture(rng, rng.choice(["beside", None])), False, f"run{run}")
    got = hiw.train("arm9")
    assert got["ok"] and got["examples"] == 48 and got["held"] == 24 and got["runs"] == 6
    assert got["of"] == 48 and got["right"] >= 45                       # on runs it had not seen
    yes, no = hiw.will_hold("arm9", picture(rng, "between")), hiw.will_hold("arm9", picture(rng, None))
    assert yes["ok"] and yes["holds"] and yes["p"] > 0.8 and not no["holds"] and no["p"] < 0.2
    assert yes["examples"] == 48 and yes["right_of"] == f"{got['right']}/48"


def test_too_few_examples_give_no_number(bench):
    rng = np.random.default_rng(2)
    assert not hiw.will_hold("arm9", picture(rng, None))["ok"]         # no classifier yet
    for _ in range(10):
        hiw.add("arm9", picture(rng, "between"), True, "a")
    for _ in range(3):
        hiw.add("arm9", picture(rng, None), False, "b")
    got = hiw.train("arm9")
    assert not got["ok"] and got["examples"] == 13 and "collect.py" in got["why"]
    assert not (bench / "arm9" / "close" / "model.json").exists()


def test_an_example_whose_picture_is_gone_is_left_out(bench):
    rng = np.random.default_rng(3)
    row = hiw.add("arm9", picture(rng, None), False, "a", offset_mm=60.0)
    hiw.add("arm9", picture(rng, "between"), True, "a")
    assert [r["held"] for r in hiw.examples("arm9")] == [False, True] and hiw.examples("arm9")[0]["offset_mm"] == 60.0
    (bench / "arm9" / "close" / row["picture"]).unlink()
    assert [r["held"] for r in hiw.examples("arm9")] == [True]


def test_the_picture_over_the_place_and_the_one_before_the_close_teach_two_classifiers(bench):
    """Operator, 2026-12-08: the picture just before the grasping motion too, to raise the chance beforehand."""
    rng = np.random.default_rng(4)
    for run in range(6):
        for _ in range(4):
            hiw.add("arm9", picture(rng, "between"), True, f"run{run}", when="hover")
            hiw.add("arm9", picture(rng, None), False, f"run{run}", when="hover")
    assert hiw.examples("arm9") == [] and len(hiw.examples("arm9", "hover")) == 48
    assert not hiw.train("arm9")["ok"] and hiw.train("arm9", "hover")["ok"]
    assert hiw.will_hold("arm9", picture(rng, "between"), when="hover")["holds"]
    assert not hiw.will_hold("arm9", picture(rng, "between"))["ok"]            # no classifier for the close yet


def test_cap_rounds_put_the_hand_where_their_kind_says():
    import collect_cap
    rng = np.random.default_rng(0)
    assert [collect_cap.kind_of(i, rng) for i in range(5)] == list(collect_cap.KINDS)      # one of each first
    for _ in range(50):
        side, depth = collect_cap.place(rng, "on", None, 0.012)
        assert abs(side) <= 0.004 and depth == 0.012
        side, depth = collect_cap.place(rng, "edge", -1, 0.012)
        assert -0.024 <= side <= -0.012 and depth == 0.012                                  # the side asked for
        side, depth = collect_cap.place(rng, "shallow", None, 0.012)
        assert abs(side) <= 0.004 and 0.0 <= depth <= 0.006
        side, depth = collect_cap.place(rng, "high", None, 0.012)
        assert abs(side) <= 0.004 and -0.030 <= depth <= -0.015                             # above the cap's top
        side, depth = collect_cap.place(rng, "off", 1, 0.012)
        assert 0.038 <= side <= 0.055                                                       # the fingers pass the cap
