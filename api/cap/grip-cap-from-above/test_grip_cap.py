"""The step on a one-dimensional bench: a cap whose top the fingertips meet, jaws that stop on it or not."""
import contextlib
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import grip_cap  # noqa: E402

grip_cap._hub()
import touch_height  # noqa: E402
from hub.motion import WatchStop  # noqa: E402


class Clock:
    now = 0.0

    def monotonic(self):
        return self.now

    def time(self):
        return 1.0e9 + self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(touch_height, "time", fake)
    monkeypatch.setattr(grip_cap, "time", fake)
    import tip_in_cameras
    monkeypatch.setattr(tip_in_cameras, "cameras_for", lambda arm_name: [])    # the simulated bench has no cameras
    monkeypatch.setattr(grip_cap, "wrist_picture", lambda arm, tag, wait_s=12.0: f"/pictures/{tag}.jpg")
    return fake


class Bench:
    """Heights along z. The cap's top is at `top` (fingertip height); around the cap the open fingers go
    60 mm further down unless the aim is off, when one of them lands on the cap."""
    name = "arm1"
    TIP = 0.10

    def __init__(self, clock, top=0.42, diameter=0.035, aim_off=False, cap_there=True):
        self.clock, self.top, self.diameter, self.aim_off, self.cap_there = clock, top, diameter, aim_off, cap_there
        self.height, self.opening, self.observer = 0.70, 0.0, None
        self.profile = {"frame": {"vertical_m": [0, 0, 1], "table_up_m": 0.30}, "tool": {"jaw_tip_link6_m": [0, 0, self.TIP]},
                        "gripper": {"max_opening_m": 0.1, "empty_closed_ratio": 0.0014}}

    def floor(self):
        if not self.cap_there:
            return 0.0
        open_around = self.opening * 0.1 > self.diameter + 0.004 and not self.aim_off
        return (self.top - 0.06 if open_around else self.top) + self.TIP

    def tool_axis(self):
        return np.array([0.0, 0.0, -1.0])

    def ee(self):
        return np.array([0.25, 0.0, self.height])

    def q(self):
        return np.array([self.height, 0, 0, 0, 0, 0.0])

    def torque(self):
        return np.zeros(6)

    def fk(self, q):
        return np.array([0.25, 0.0, q[0]])

    def gripper(self):
        return self.opening

    def grip_effort(self, effort=None):
        return 1000

    def grip(self, ratio, **_):
        tips_below_top = self.top - (self.height - self.TIP)
        if ratio < self.opening and self.cap_there and tips_below_top > 0.004 and self.opening * 0.1 > self.diameter:
            self.opening = max(ratio, (self.diameter + 0.0045) / 0.1)   # the jaws stop on the cap (they read 4.5 mm wide)
        else:
            self.opening = ratio
        width = round(self.opening * 100, 1)
        return {"jaw_width_mm": width, "grasp": "closed on nothing" if width < 1 else f"stopped at {width:.0f} mm",
                "holding_something": bool(ratio < 0.2 and self.opening > 0.0014 + 0.05)}

    def move_to(self, target, **_):
        self.height = max(float(np.asarray(target)[2]), self.floor())
        return {"residual_mm": round(abs(self.height - float(np.asarray(target)[2])) * 1000, 2)}

    @contextlib.contextmanager
    def watching(self, observer):
        self.observer = observer
        try:
            yield observer
        finally:
            self.observer = None

    def move_path(self, waypoints, *, duration_s, tool_axes):
        start, goal = self.height, waypoints[0][2]
        cycles = int(duration_s * 30)
        for i in range(1, cycles + 31):
            self.clock.now += 1 / 30
            command = start + (goal - start) * min(i / cycles, 1.0)
            wanted = command + (0.004 if goal < start and i < cycles else 0.0)
            if goal < start:
                wanted = min(self.height, wanted)
                if wanted < self.floor():
                    wanted = max(wanted, self.height - 0.00003)
            self.height = wanted
            if self.observer is not None:
                try:
                    self.observer(self.q(), np.array([command, 0, 0, 0, 0, 0.0]), self.torque(), "step")
                except WatchStop as stop:
                    return {"stream": {"watch_stop": str(stop)}}
        return {"stream": {}}


def test_a_cap_under_the_fingertips_is_gripped_at_the_depth_counted_from_the_touch(clock):
    arm = Bench(clock)
    camera_says = [0.25, 0.0, 0.42 + 0.009]                   # the cameras put the top 9 mm too high
    result = grip_cap.grip(arm, camera_says, 35.0)
    assert result["ok"], result
    assert abs(result["cap_top_off_camera_mm"] + 9.0) < 1.5   # the touch found it lower than the camera said
    assert abs(result["fingertips_below_top_mm"] - 12.0) < 2.5
    assert result["closed_mm"] == 39.5
    assert "inside" in result["reach"] or "unknown" in result["reach"]
    released = grip_cap.release(arm)
    assert arm.opening > 0.4 and arm.height > 0.42 + 0.10 + 0.01 and "opened_mm" in released


def test_nothing_where_the_cap_should_be(clock):
    result = grip_cap.grip(Bench(clock, cap_there=False), [0.25, 0.0, 0.42], 35.0)
    assert not result["ok"] and "met nothing" in result["why"]


def test_a_fingertip_landing_on_the_cap_is_reported_as_blocked_and_the_arm_backs_up(clock):
    arm = Bench(clock, aim_off=True)
    result = grip_cap.grip(arm, [0.25, 0.0, 0.42], 35.0)
    assert not result["ok"] and "blocked" in result["why"]
    assert result["fingertips_below_top_mm"] < 8
    assert arm.height - arm.TIP > 0.42 + 0.02                 # backed up above the cap


def test_jaws_that_stop_at_another_size_hold_but_say_so(clock):
    """The hub's holding verdict decides; a width that is not a cap's is a note (12-07: the step's own size check
    let go of a cap held at 39.8 mm)."""
    result = grip_cap.grip(Bench(clock, diameter=0.043), [0.25, 0.0, 0.42], 35.0)     # wider than a 35 mm cap, inside the opening
    assert result["ok"] and result["holding_something"] and "look before lifting" in result["width_note"]
    plain = grip_cap.grip(Bench(clock), [0.25, 0.0, 0.42], 35.0)
    assert plain["ok"] and "width_note" not in plain


def test_the_drill_counts_grips_and_leaves_the_scene_as_it_was(clock, tmp_path, monkeypatch):
    import drill
    monkeypatch.setattr(drill, "records_dir", lambda: tmp_path)
    arm = Bench(clock)
    out = grip_cap.practise(arm, [0.25, 0.0, 0.42], 35.0, n=3)
    assert (out["trials"], out["ok"]) == (3, 3)
    assert out["unit"] == "cap/grip-cap-from-above" and out["unit_version"]
    assert arm.opening > 0.4                                  # released after the last trial


def test_a_hover_with_no_straight_down_pose_is_leaned_by_the_smallest_lean_that_reaches(clock, monkeypatch):
    """2026-12-07, arm2 over a standing 50 mL tube: straight down has no pose 2.5 cm above an 11 cm cap."""
    import top_down_reach
    asked = []

    def where(arm_name, point, lean_deg=0.0):
        asked.append((round(float(np.asarray(point)[2]), 3), lean_deg))
        return {"inside": lean_deg >= 5 or float(np.asarray(point)[2]) < 0.42}     # straight reaches only below the top

    monkeypatch.setattr(top_down_reach, "where", where)
    monkeypatch.setattr(top_down_reach, "frame", lambda name: {"axis_on_table_m": np.array([0.0, 0.0, 0.30])})
    arm = Bench(clock)
    pointed = []
    moved = arm.move_to
    arm.move_to = lambda target, **kw: (pointed.append(np.asarray(kw["tool_axis"], float)), moved(target, **kw))[1]
    result = grip_cap.grip(arm, [0.25, 0.0, 0.42], 35.0)
    assert result["lean_deg"] == 5.0 and "does not unscrew" in result["lean_note"]
    lean = np.degrees(np.arccos(-pointed[0][2]))
    assert abs(lean - 5.0) < 1e-6 and pointed[0][0] > 0            # outward: away from the base axis at x = 0
    assert all(np.allclose(p, pointed[0]) for p in pointed)        # the same lean from the hover to the close
    assert result["ok"], result


def test_straight_down_is_kept_when_it_reaches_and_when_asked(clock, monkeypatch):
    import top_down_reach
    monkeypatch.setattr(top_down_reach, "where", lambda arm_name, point, lean_deg=0.0: {"inside": True})
    assert grip_cap.grip(Bench(clock), [0.25, 0.0, 0.42], 35.0)["lean_deg"] == 0.0
    monkeypatch.setattr(top_down_reach, "where", lambda arm_name, point, lean_deg=0.0: {"inside": lean_deg >= 10})
    assert grip_cap.grip(Bench(clock), [0.25, 0.0, 0.42], 35.0, lean_deg=0)["lean_deg"] == 0.0
    monkeypatch.setattr(top_down_reach, "where", lambda arm_name, point, lean_deg=0.0: {"inside": False})
    assert grip_cap.grip(Bench(clock), [0.25, 0.0, 0.42], 35.0)["lean_deg"] == 0.0     # no lean reaches: the planner says


def test_the_hover_is_moved_until_the_cameras_see_the_fingertips_over_the_cap(clock, monkeypatch):
    """2026-12-07: the cap's point from two cameras was a cap radius beside the cap; the fingertips pressed on
    the rim and the tube fell. The same cameras see the fingertips: the difference is what to move by."""
    import tip_in_cameras
    arm = Bench(clock)
    arm.side = 0.016                                         # the cameras call the place 16 mm to the side of kinematics
    steps = []

    def toward(arm_, before, point_m, up=None, now=None):
        error = arm_.side
        return {"ok": True, "cameras": {"head": {"pixel": [1, 1]}, "phone5": {"pixel": [2, 2]}}, "ray_gap_mm": 1.5,
                "off_mm": 16.0, "sideways_mm": round(abs(error) * 1000, 1), "step_m": [0.0, -error, 0.0]}

    moved = arm.move_to

    def move_to(target, **kw):
        delta_y = float(np.asarray(target)[1])
        if abs(delta_y) > 1e-9:
            steps.append(round(delta_y, 6))
            arm.side += delta_y                              # the sideways step is taken out of the cameras' error
        return moved(target, **kw)

    arm.move_to = move_to
    monkeypatch.setattr(tip_in_cameras, "scene", lambda names, **kw: {name: object() for name in names})
    monkeypatch.setattr(tip_in_cameras, "in_the_way", lambda before, arm_name, tip_m, axis: {"head": False, "phone5": False})
    monkeypatch.setattr(tip_in_cameras, "toward", toward)
    result = grip_cap.grip(arm, [0.25, 0.0, 0.42], 35.0, cameras=["head", "phone5"])
    assert result["aim"]["corrected"] and result["aim"]["moved_mm"] == 16.0 and result["aim"]["left_mm"] == 0.0
    assert len(result["aim"]["rounds"]) == 2 and steps == [-0.016]
    assert result["ok"], result


def test_fingertips_the_cameras_do_not_find_leave_the_hover_as_it_is_and_say_so(clock, monkeypatch):
    import tip_in_cameras
    monkeypatch.setattr(tip_in_cameras, "scene", lambda names, **kw: {name: object() for name in names})
    monkeypatch.setattr(tip_in_cameras, "in_the_way", lambda before, arm_name, tip_m, axis: {"head": False, "phone5": False})
    monkeypatch.setattr(tip_in_cameras, "toward", lambda *a, **kw: {"ok": False, "why": "found in 1 camera(s)", "cameras": {"head": {"pixel": [1, 1]}, "phone5": {"not_seen": "hidden"}}})
    result = grip_cap.grip(Bench(clock), [0.25, 0.0, 0.42], 35.0, cameras=["head", "phone5"])
    assert result["aim"]["corrected"] is False and "1 camera" in result["aim"]["why"] and result["ok"]
    alone = grip_cap.grip(Bench(clock), [0.25, 0.0, 0.42], 35.0, cameras=True)      # no camera can place: said, not hidden
    assert alone["aim"]["corrected"] is False and "two are needed" in alone["aim"]["why"]
    assert "aim" not in grip_cap.grip(Bench(clock), [0.25, 0.0, 0.42], 35.0)           # off by default (12-07: not to be trusted yet)


def test_pictures_with_the_hand_in_the_way_are_taken_again_with_the_arm_folded(clock, monkeypatch):
    import tip_in_cameras
    arm = Bench(clock)
    moves = []
    arm.park = lambda: moves.append("park") or {}
    arm.go_zero = lambda: moves.append("go_zero") or {}
    taken = []
    monkeypatch.setattr(tip_in_cameras, "scene", lambda names, **kw: taken.append(tuple(moves)) or {name: object() for name in names})
    monkeypatch.setattr(tip_in_cameras, "background", lambda *scenes: {"merged": len(scenes)})
    monkeypatch.setattr(tip_in_cameras, "in_the_way", lambda before, arm_name, tip_m, axis: {"head": False, "phone5": not moves})
    monkeypatch.setattr(tip_in_cameras, "toward", lambda arm_, before, point_m, up=None, now=None: {
        "ok": True, "cameras": {"head": {"pixel": [1, 1]}, "phone5": {"pixel": [2, 2]}}, "sideways_mm": 1.0, "step_m": [0, 0, 0]})
    result = grip_cap.grip(arm, [0.25, 0.0, 0.42], 35.0, cameras=["head", "phone5"])
    assert moves == ["park", "go_zero"] and taken == [(), ("park",)]           # the second pictures with the arm folded
    assert result["aim"]["folded_for_pictures"] and result["aim"]["corrected"] and result["ok"]


def test_the_wrist_pictures_at_the_touch_and_before_the_close_are_in_the_result(clock):
    result = grip_cap.grip(Bench(clock), [0.25, 0.0, 0.42], 35.0)
    assert result["wrist_at_touch"] == "/pictures/touch.jpg" and result["wrist_before_close"] == "/pictures/before-close.jpg"


def test_a_wrist_camera_that_stopped_sending_is_told_by_the_age_of_its_last_frame(tmp_path, monkeypatch):
    """2026-12-11, the flask test: arm1's wrist camera came off during the run. Its registry entry stayed, pictures
    went on being asked for in vain, and the looks that decide were short of that view without saying so. The age
    of the camera's last frame is what tells a camera that stopped from one that is merely slow."""
    import json
    import time
    import types
    monkeypatch.setattr(grip_cap, "_hub", lambda: tmp_path)
    monkeypatch.setattr(grip_cap, "wrist_camera", lambda arm: "module3")
    frames = tmp_path / "state" / "frames"
    frames.mkdir(parents=True)
    arm = types.SimpleNamespace(name="arm1")
    (frames / "module3.json").write_text(json.dumps({"unix_s": time.time() - 41.0}))
    assert 40.0 < grip_cap.wrist_frame_age_s(arm) < 90.0            # nothing for 41 s: it is not sending
    (frames / "module3.json").write_text(json.dumps({"unix_s": time.time()}))
    assert grip_cap.wrist_frame_age_s(arm) < 2.0
    (frames / "module3.json").write_text("not json")
    assert grip_cap.wrist_frame_age_s(arm) is None                  # unreadable is not young
    monkeypatch.setattr(grip_cap, "wrist_camera", lambda arm: None)
    assert grip_cap.wrist_frame_age_s(arm) is None                  # no wrist camera at all
