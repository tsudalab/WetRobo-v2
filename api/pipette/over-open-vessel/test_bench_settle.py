"""Offline tests for bench.Hand's read-back and sag carry-over (no arm, no hub calls).

Written after the 2026-12-16 comment "why is the right hand swaying so much?": the loaded hand (arm1 with the
pipette) ended each first move 8-15 mm low and made 2-3 more moves per pose. These tests check that go() aims the
first move past the goal by the sag it measured before, at the same grip width, and reads back only once still.

    python3 -m pytest test_bench_settle.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench  # noqa: E402


class FakeArm:
    """A hand that sags by a fixed vector (robot = table frame here) and swings for a few reads after each move."""

    name = "fake"

    def __init__(self, sag_m=(0.0, 0.0, -0.012), swing_reads=3, swing_m=0.004):
        self.sag = np.asarray(sag_m, float)
        self.at = np.zeros(3)
        self.swing_left, self.swing_reads, self.swing_m = 0, swing_reads, swing_m
        self.moves = []

    def ee(self):
        if self.swing_left > 0:
            self.swing_left -= 1
            return self.at + np.array([0.0, 0.0, self.swing_m * (1 if self.swing_left % 2 else -1)])
        return self.at.copy()

    def move_to(self, goal, **kw):
        self.moves.append(np.asarray(goal, float))
        self.at = np.asarray(goal, float) + self.sag
        self.swing_left = self.swing_reads
        return {"residual_mm": 0.0}


def make_hand(arm, width_mm=36.5):
    hand = object.__new__(bench.Hand)
    hand.arm, hand.name = arm, arm.name
    hand.jaw_m, hand.tip_m = 0.121, 0.1358
    hand.robot = lambda p: np.asarray(p, float)
    hand.table = lambda p: np.asarray(p, float)
    hand.vec_robot = lambda v: np.asarray(v, float)
    hand.width_mm = lambda: width_mm
    hand.pose = lambda: {"flange": arm.ee(), "axis": np.array([0.0, 0.0, -1.0]), "closing_tilt_deg": 0.0}
    return hand


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(bench.time, "sleep", lambda s: None)


def test_settled_flange_waits_out_the_swing():
    arm = FakeArm()
    arm.move_to([0.1, 0.0, 0.2])
    hand = make_hand(arm)
    got, info = hand.settled_flange()
    assert info["still"]
    assert np.allclose(got, arm.at)


def test_settled_flange_never_refuses(monkeypatch):
    arm = FakeArm(swing_reads=10 ** 6)
    arm.move_to([0.0, 0.0, 0.0])
    hand = make_hand(arm)
    clock = iter(np.arange(0.0, 100.0, 0.5))
    monkeypatch.setattr(bench.time, "time", lambda: float(next(clock)))
    _, info = hand.settled_flange(max_s=2.0)
    assert info["still"] is False                      # said, and it returned a reading anyway


def test_second_go_lands_in_one_move_with_the_learned_sag():
    arm = FakeArm(sag_m=(0.0, 0.0, -0.012))
    hand = make_hand(arm)
    first = hand.go([0.3, 0.0, 0.2], [0, 0, -1], close_enough_mm=2.0, tries=3)
    assert len(first["moves"]) >= 2                    # no sag known yet: a correction was needed
    second = hand.go([0.32, 0.05, 0.18], [0, 0, -1], close_enough_mm=2.0, tries=3)
    assert len(second["moves"]) == 1                   # one start, one stop
    assert second["preloaded_mm"][2] == pytest.approx(-12.0, abs=0.5)
    assert np.linalg.norm(second["miss_mm"]) <= 2.0


def test_sag_is_forgotten_when_the_grip_changes():
    arm = FakeArm()
    hand = make_hand(arm, width_mm=36.5)
    hand.remember_sag([0.0, 0.0, -0.012])
    assert np.allclose(hand.learned_sag(), [0.0, 0.0, -0.012])
    hand.width_mm = lambda: 61.0                       # let go of the pipette: another load
    assert np.allclose(hand.learned_sag(), 0.0)
