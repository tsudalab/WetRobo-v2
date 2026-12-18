"""api/move/routes: marks, the way back along the measured path, named routes kept with history, replay as taught
or carried by the fixture's displacement."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import routes  # noqa: E402


class Pose:
    def __init__(self, T):
        self.T = T

    def translation(self):
        return self.T[:3, 3]

    def rotation(self):
        class R:
            def __init__(s, M):
                s.M = M

            def as_matrix(s):
                return s.M
        return R(self.T[:3, :3])


class FakeArm:
    """A planar toy: the flange is at (q0, q1, q2) metres; joints move exactly where told."""
    name = "armx"

    def __init__(self, q):
        self._q = np.asarray(q, float)
        self.moves, self.paths = [], []

    def q(self):
        return self._q.copy()

    def fk(self, q):
        return np.asarray(q[:3], float)

    def _fk_pose(self, q):
        T = np.eye(4)
        T[:3, 3] = q[:3]
        return Pose(T)

    def move_joints_to(self, q, duration_s=4.0):
        self.moves.append(np.round(np.asarray(q, float), 4).tolist())
        self._q = np.asarray(q, float)
        return {}

    def plan_path(self, points, tool_rotations=None):
        return {"valid": True}

    def move_path(self, points, tool_rotations=None, duration_s=1.0):
        self.paths.append(points)
        return {"ok": True}


@pytest.fixture
def bench(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "ROUTES", tmp_path / "routes")
    monkeypatch.setattr(routes, "MARKS", tmp_path / "marks")
    monkeypatch.setattr(routes, "MOTION", tmp_path / "motion")
    monkeypatch.setattr(routes, "ROOT", tmp_path)
    (tmp_path / "motion").mkdir()
    return tmp_path


def _record_move(bench, arm, qs, t0):
    lines = [{"phase": "step", "q": list(q), "unix_s": t0 + 0.001 * k} for k, q in enumerate(qs)]
    (bench / "motion" / f"{arm}-{t0:.3f}").write_text("".join(json.dumps(l) + "\n" for l in lines))


def test_thin_keeps_ends_and_a_point_per_step():
    qs = [[x / 100, 0, 0, 0, 0, 0] for x in range(0, 11)]                      # 10 cm in 1 cm steps
    kept = routes.thin(qs, fk=lambda q: np.asarray(q[:3]), step_m=0.025, step_rad=9)
    assert kept[0] == qs[0] and kept[-1] == qs[-1] and len(kept) == 5


def test_back_returns_to_the_arrival_then_retraces_to_the_mark(bench):
    robot = FakeArm([0, 0, 0, 0, 0, 0])
    routes.mark("armx", "gate", robot)
    t0 = time.time() + 0.01
    out_path = [[0, 0, -z / 100, 0, 0, 0] for z in range(0, 11)] + [[x / 100, 0, -0.10, 0, 0, 0] for x in range(1, 6)]
    _record_move(bench, "armx", out_path, t0)
    time.sleep(0.05)
    robot._q = np.asarray([0.09, 0.0, -0.10, 0, 0, 0])                        # pushed 40 mm while waiting
    out = routes.back(robot, "gate")
    assert out["back_at_mark"] and robot.moves[0] == [0.05, 0.0, -0.1, 0.0, 0.0, 0.0]   # to the arrival first
    assert robot.moves[-1] == [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]                     # ends at the mark
    xs = [m[0] for m in robot.moves]
    zs = [m[2] for m in robot.moves]
    assert xs == sorted(xs, reverse=True) and zs == sorted(zs)                  # out sideways, then up: reversed


def test_routes_are_kept_by_name_with_history(bench):
    routes.save("arm1", "inverted_microscope", "stage-centre", [[0] * 6, [0.1] * 6], by="labowner", how="by hand")
    routes.save("arm1", "inverted_microscope", "stage-left", [[0] * 6], by="codex", how="recorded")
    routes.save("arm1", "inverted_microscope", "stage-centre", [[0] * 6, [0.2] * 6], by="labowner", how="by hand")
    names = [r["name"] for r in routes.listing("arm1", "inverted_microscope")]
    assert names == ["stage-centre", "stage-left"]
    assert len(list((bench / "routes" / "arm1" / "inverted_microscope" / "history").glob("stage-centre-*.json"))) == 1
    assert routes.load("arm1", "inverted_microscope", "stage-centre")["waypoints_q"][1] == [0.2] * 6


def test_play_as_taught_and_in_reverse(bench):
    route = [[0, 0, 0, 0, 0, 0], [0, 0, -0.05, 0, 0, 0], [0.05, 0, -0.05, 0, 0, 0]]
    routes.save("armx", "scope", "in", route, by="t", how="test")
    robot = FakeArm([0.3, 0, 0, 0, 0, 0])
    out = routes.play(robot, "armx", "scope", "in")
    assert out["completed"] and robot.moves == [r for r in route]               # to the start first, then along
    robot.moves.clear()
    routes.play(robot, "armx", "scope", "in", reverse=True)
    assert robot.moves == route[::-1][1:]


def test_a_moved_fixture_carries_the_route(bench):
    T0 = np.eye(4)
    T1 = np.eye(4)
    T1[:3, 3] = [0.01, 0.0, 0.0]                                                  # the fixture moved 10 mm
    routes.save("armx", "scope", "in", [[0, 0, 0, 0, 0, 0], [0, 0, -0.05, 0, 0, 0]], by="t", how="test",
                anchor={"T_arm_fixture": T0.tolist()})
    robot = FakeArm([0, 0, 0, 0, 0, 0])
    out = routes.play(robot, "armx", "scope", "in", anchor_now={"T_arm_fixture": T1.tolist()})
    assert out["shifted"]["moved_mm"] == 10.0 and robot.moves == []
    assert np.allclose(robot.paths[0], [[0.01, 0, 0], [0.01, 0, -0.05]])
    same = routes.play(robot, "armx", "scope", "in", anchor_now={"T_arm_fixture": T0.tolist()})
    assert same["as_taught"] and same["fixture"]["moved_mm"] == 0.0


# ---- taught by hand (operator, 2026-12-15: arm2 and the microscope's focus knob) ---------------------------------

class HandArm(FakeArm):
    """A toy with a hand: streams go where told, except above a roll it cannot be commanded to."""
    def __init__(self, q, roll_max_deg=169.0):
        super().__init__(q)
        self.grips, self.streams, self.roll_max = [], [], np.radians(roll_max_deg)

    def pressing(self):
        import contextlib
        return contextlib.nullcontext()

    def grip(self, ratio):
        self.grips.append(round(float(ratio), 2))
        return {}

    def _stream(self, target, seconds, waypoints=None):
        if float(np.asarray(target)[5]) > self.roll_max:
            raise RuntimeError("No tracking response: commanded, not measured")
        self.streams.append(len(waypoints or []) + 1)
        self._q = np.asarray(target, float)
        return {}

    def park(self, duration_s=4.0):
        return {"reached": True}


def _taught(roll_top_deg):
    """Out to a knob, close on it, turn the wrist, open, back: joints in rad, gripper 0..1."""
    qs, gs = [], []
    for i in range(11):                                  # the way out, gripper open
        qs.append([0, 0.2 * i, 0, 0, 0, np.radians(90)]); gs.append(1.0)
    qs.append(list(qs[-1])); gs.append(0.5)              # close on the knob
    for i in range(1, 9):                                # turn it
        qs.append([0, 2.0, 0, 0, 0, np.radians(90 + (roll_top_deg - 90) * i / 8)]); gs.append(0.5)
    qs.append(list(qs[-1])); gs.append(1.0)              # let go
    for i in range(10, -1, -1):                          # and back
        qs.append([0, 0.2 * i, 0, 0, 0, qs[-1][5]]); gs.append(1.0)
    return qs, gs


def test_a_route_keeps_the_grippers_openings_and_only_one_per_point(bench):
    qs, gs = _taught(150)
    routes.save("armx", "microscope", "knob", qs, by="labowner", how="by hand", grippers=gs)
    assert routes.load("armx", "microscope", "knob")["grippers"][11] == 0.5
    with pytest.raises(ValueError):
        routes.save("armx", "microscope", "knob2", qs, by="labowner", how="by hand", grippers=gs[:-1])


def test_a_roll_taught_beyond_what_is_commanded_is_shifted_into_range_and_the_route_plays_without_a_stall(bench):
    """2026-12-15: taught to 206 deg, commanded only to ~169 - every stretch above stalled until the roll was shifted."""
    qs, gs = _taught(206)
    assert routes.roll_shift_deg(qs) == -45.0 and routes.roll_shift_deg(_taught(150)[0]) == 0.0
    routes.save("armx", "microscope", "knob", qs, by="labowner", how="by hand", grippers=gs)
    arm = HandArm(qs[0])
    out = routes.play_taught(arm, "armx", "microscope", "knob")
    assert out["roll_shift_deg"] == -45.0 and out["stalled"] == 0 and out["folded"] is True
    assert arm.grips[0] == 1.0 and 0.5 in arm.grips and arm.grips[-1] == 1.0     # opened, closed on it, let go
    assert len(out["stretches"]) == len(arm.streams) >= 3
    kept = routes.taught_points(qs, gs, -45.0)
    assert max(np.degrees(q[5]) for q, _ in kept) <= routes.ROLL_LIMIT_DEG


def test_a_stretch_the_arm_cannot_follow_is_said_and_the_rest_goes_on(bench):
    qs, gs = _taught(150)
    routes.save("armx", "microscope", "knob", qs, by="labowner", how="by hand", grippers=gs)
    out = routes.play_taught(HandArm(qs[0], roll_max_deg=120.0), "armx", "microscope", "knob")
    assert out["stalled"] >= 1 and out["stretches"][0]["stalled"] is None       # the way out played
    assert len(out["stretches"]) >= 3 and out["folded"] is True                 # it went on to the end and folded
