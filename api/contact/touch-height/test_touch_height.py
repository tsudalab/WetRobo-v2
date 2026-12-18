"""The recorded descents of 2026-12-05 decide the rule: free air is not a touch, the table is."""
import contextlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file())))
import touch_height as th  # noqa: E402
from hub.motion import WatchStop  # noqa: E402


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def time(self):
        return 1.0e9 + self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(th, "time", fake)
    return fake


def replay(trace, clock):
    """Feed [s, measured mm, commanded mm] rows through the rule; the touch it declares, or None."""
    watch = th.Follow(lambda height: height)
    for seconds, measured, commanded in trace:
        clock.now = seconds
        try:
            watch(-measured / 1000, -commanded / 1000, None, "step")
        except WatchStop:
            return watch.touch
    return None


def record(name):
    return json.loads((HERE / "records" / name).read_text())["trace"]


def test_free_air_is_not_a_touch(clock):
    assert replay(record("free_air_arm1_20261205.json"), clock) is None


def test_the_table_is_a_touch_soon_after_it_is_met(clock):
    touch = replay(record("table_pressed_on_arm1_20261205.json"), clock)
    assert touch is not None
    assert 0.016 < -touch["height"] < 0.0195          # the fingertips met the table 17-19 mm down
    assert touch["noticed_after_s"] < 1.0
    assert touch["pressed_on_m"] < 0.004              # not the 7 mm the first rule let it creep


def test_friction_at_the_start_is_not_a_touch(clock):
    # the command runs 4 mm ahead before the arm breaks away: standing still, but not yet armed
    trace = [[0.1 * i, 0.0, 0.5 * i] for i in range(9)] + [[0.9 + 0.1 * i, 4.0 * i, 4.5 + 4.0 * i] for i in range(1, 8)]
    assert replay(trace, clock) is None


def test_breaking_away_in_two_jumps_is_not_a_touch(clock):
    # 2026-12-05, twice in four descents: standstill, a jump, a standstill, a jump past 2 mm - and the window
    # looking back into the second standstill read it as a touch. Then the arm follows; then it meets a surface.
    trace, t = [], 0.0
    while t < 1.3:                                   # held by friction while the command creeps to 2 mm
        trace.append([round(t, 2), 0.0, round(2.0 * (t / 1.3) ** 2, 2)]); t += 1 / 30
    while t < 1.85:                                  # first jump to 1.4 mm, then standing again
        trace.append([round(t, 2), 1.4, round(2.0 + 7.0 * (t - 1.3), 2)]); t += 1 / 30
    armed_at = t
    while t < 3.0:                                   # second jump, then following 4 mm behind
        command = 5.85 + 10.0 * (t - armed_at)
        trace.append([round(t, 2), round(max(2.4, command - 4.0), 2), round(command, 2)]); t += 1 / 30
    assert replay(trace, clock) is None
    surface = trace[-1][1]
    while t < 4.2:                                   # a surface: the fingertips creep, the command goes on
        command = 5.85 + 10.0 * (t - armed_at)
        trace.append([round(t, 2), round(surface + 1.5 * (t - 3.0), 2), round(command, 2)]); t += 1 / 30
    touch = replay(trace, clock)
    # found, and early by what the look-back costs at this pace (10 mm/s): under a millimetre and a half
    assert touch is not None and 0 <= surface - (-touch["height"] * 1000) < 1.5


def test_the_recorded_false_touch_is_no_longer_one(clock):
    assert replay(record("false_touch_at_breakaway_arm1_20261205.json"), clock) is None


class FakeArm:
    """A descent at 30 Hz: the flange follows 4 mm behind and stops creeping fast at `surface` (flange height)."""
    name = "fake"

    def __init__(self, clock, surface=None):
        self.clock, self.surface, self.height, self.observer = clock, surface, 0.50, None
        self.profile = {"frame": {"vertical_m": [0, 0, 1], "table_up_m": 0.30}, "tool": {"jaw_tip_link6_m": [0, 0, 0.10]}}
        self.paths = []

    def tool_axis(self):
        return np.array([0.0, 0.0, -1.0])

    def ee(self):
        return np.array([0.3, 0.0, self.height])

    def q(self):
        return np.array([self.height, 0, 0, 0, 0, 0.0])

    def torque(self):
        return np.zeros(6)

    def fk(self, q):
        return np.array([0.3, 0.0, q[0]])

    @contextlib.contextmanager
    def watching(self, observer):
        self.observer = observer
        try:
            yield observer
        finally:
            self.observer = None

    def move_path(self, waypoints, *, duration_s, tool_axes):
        self.paths.append(waypoints[0])
        start, goal = self.height, waypoints[0][2]
        cycles = int(duration_s * 30)
        for i in range(1, cycles + 31):
            self.clock.now += 1 / 30
            command = start + (goal - start) * min(i / cycles, 1.0)
            wanted = command + (0.004 if goal < start and i < cycles else 0.0)
            if goal < start:
                wanted = min(self.height, wanted)
                if self.surface is not None and wanted < self.surface:
                    wanted = max(wanted, self.height - 0.00003)       # creeping, a tenth of the pace
            self.height = wanted
            if self.observer is not None:
                try:
                    self.observer(self.q(), np.array([command, 0, 0, 0, 0, 0.0]), self.torque(), "step")
                except WatchStop as stop:
                    return {"stream": {"watch_stop": str(stop), "log": "nowhere"}}
        return {"stream": {"log": "nowhere"}}


def test_measure_reports_where_the_fingertips_met_the_surface_and_backs_up(clock):
    arm = FakeArm(clock, surface=0.48)
    result = th.measure(arm, 0.04)
    assert result["touched"]
    # the look-back puts the touch up to a millimetre early (higher), the same for every touch
    assert 0 <= result["touch"]["flange_up_m"] - 0.48 < 0.0012
    assert abs(result["touch"]["above_table_model_m"] - (0.48 - 0.10 - 0.30)) < 0.0012
    assert len(arm.paths) == 2 and arm.paths[1][2] > arm.paths[0][2]          # the second path goes back up
    assert result["cleared_mm"] > 8


def test_measure_in_free_air_says_nothing_was_met(clock):
    arm = FakeArm(clock)
    result = th.measure(arm, 0.03)
    assert not result["touched"] and "touch" not in result
    assert "nothing met" in result["note"]
    assert len(arm.paths) == 1


def test_two_touches_give_a_height_that_needs_no_table_model(clock):
    low, high = th.measure(FakeArm(clock, surface=0.45), 0.08, speed_m_s=0.01), th.measure(FakeArm(clock, surface=0.48), 0.04)
    assert abs(th.height_between(low, high) - 0.03) < 0.0012
