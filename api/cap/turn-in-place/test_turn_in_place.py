"""cap/turn-in-place on a fake arm: the order of one stroke as the operator gave it (turn, lift while gripping, back
down if it stayed on, open, turn back in place, grip again), no rising between strokes, and the close's one lift."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import turn_in_place as tip  # noqa: E402


class FakeArm:
    """A turner whose cap comes off after `free_after` strokes, or a cap that stops turning after `tight_after`."""

    def __init__(self, name="armx", free_after=99, tight_after=99):
        self.name = name
        self.profile = {"frame": {"vertical_m": [0.0, 0.0, 1.0]}, "gripper": {"max_opening_m": 0.07}}
        self.pos = np.array([0.3, 0.0, 0.5])
        self.ratio = 0.5
        self.calls = []
        self.turned = 0.0
        self.free_after, self.tight_after = free_after, tight_after

    def ee(self):
        return self.pos.copy()

    def gripper(self):
        return self.ratio

    def grip_effort(self, effort_mNm=None):
        if effort_mNm is not None:
            self.effort = effort_mNm
        return getattr(self, "effort", 1000)

    def tool_axis(self):
        return np.array([0.0, 0.0, -1.0])

    def roll_tool_continuous(self, angle_deg, camera=None, duration_s=None):
        return self.roll_tool_by(angle_deg, camera)

    def roll_tool_by(self, angle_deg, camera=None, timeout_s=None):
        self.calls.append(("turn", round(angle_deg, 1)))
        holding = self.ratio < 0.6
        achieved = angle_deg
        if holding and angle_deg > 0 and self.turned >= 60 * self.tight_after:
            achieved = 20.0                                      # a tight cap stops the stroke short
        if holding:
            self.turned += achieved
        return {"reached": achieved == angle_deg, "achieved_angle_deg": achieved}

    def test_lift(self, lift_m, camera=None):
        strokes = round(abs(self.turned) / 60)
        free = strokes >= self.free_after
        rose = lift_m * 1000 if free else 0.6
        self.pos = self.pos + np.array([0, 0, rose / 1000])
        self.calls.append(("lift", round(rose, 1)))
        return {"rose_mm": rose, "torque_change_Nm": [0.01, 0.02], "gripper_before": self.ratio, "gripper_after": self.ratio}

    def move_to(self, xyz, tolerance_m=0.0015, **kw):
        dz = float(np.asarray(xyz)[2] - self.pos[2])
        self.calls.append(("move", round(dz * 1000, 1)))
        self.pos = np.asarray(xyz, float)
        return {"residual_mm": 0.0}

    def grip(self, ratio, **kw):
        self.ratio = ratio
        self.calls.append(("grip", round(ratio, 2)))
        return {"jaw_width_mm": round(ratio * 70, 1), "holding_something": ratio < 0.6}


def test_one_stroke_turns_lifts_comes_back_down_opens_turns_back_and_grips_again(tmp_path):
    turner, holder = FakeArm("armt", free_after=3), FakeArm("armh")
    got = tip.open_in_place(turner, holder, 34, camera="side", out=None)
    assert got["opened"] and len(got["strokes"]) == 3 and got["turned_deg"] == 180.0
    assert turner.calls[:3] == [("grip", 0.0), ("lift", 0.6), ("move", -0.6)]       # squeeze, then the hold check
    assert got["hold_check"]["held"] and turner.effort == 1000 and holder.effort == 1000      # efforts restored
    first = turner.calls[3:9]
    assert first == [("turn", -60.0), ("lift", 0.6), ("move", -0.6), ("grip", 0.6), ("turn", 60.0), ("grip", 0.0)]
    assert turner.calls[-3:] == [("turn", -60.0), ("lift", 12.0), ("move", -12.0)]   # it came up: down again anyway
    assert all(c[1] <= 0 for c in turner.calls if c[0] == "move")                    # never rises between strokes
    assert all(s["regrip"]["hand_rose_mm"] == 0.0 for s in got["strokes"][:-1])


def test_a_lift_that_came_up_is_set_back_down_so_nothing_is_left_hanging_from_a_cap(tmp_path):
    """2026-12-11, chapter 8 of the flask test: the lift had raised the whole flask by its cap, and the run had to
    set the flask down itself before the holder could be aimed at the body again. Every lift now ends on the table,
    and the pictures taken while it was up - not the hand's height - say whether a cap or a body came up."""
    turner, holder = FakeArm("armt", free_after=1), FakeArm("armh")
    start = turner.ee()
    looks, real_look = [], tip.look
    tip.look = lambda arms, cameras, out, tag: (looks.append((tag, round((arms[0].ee()[2] - start[2]) * 1000, 1))),
                                                {"armt_wrist": f"{tag}.jpg"})[1]
    try:
        got = tip.open_in_place(turner, holder, 34, camera="side", cameras=[], out=tmp_path)
    finally:
        tip.look = real_look
    assert got["opened"] and got["strokes"][-1]["lift"]["came_up"]
    assert np.allclose(turner.ee(), start)                       # standing again, not hanging from its cap
    assert turner.calls[-1] == ("move", -12.0)
    assert got["strokes"][-1]["lift"]["back_down_residual_mm"] == 0.0
    assert "s01-lifted" in got["note"] and got["strokes"][-1]["pictures"]["armt_wrist"] == "s01-lifted.jpg"
    assert looks == [("s00-start", 0.0), ("s00-lifted", 0.6), ("s01-lifted", 12.0)]   # looked while it was up


def test_a_cap_that_never_comes_up_stops_after_the_last_stroke():
    turner = FakeArm("armt")
    got = tip.open_in_place(turner, None, 34, camera="side", max_strokes=4)
    assert not got["opened"] and len(got["strokes"]) == 4 and got["turned_deg"] == 240.0


def test_closing_turns_in_place_until_a_stroke_stops_short_then_lifts_once_with_the_holder_open(tmp_path):
    turner, holder = FakeArm("armt", tight_after=2), FakeArm("armh")
    got = tip.close_in_place(turner, holder, 34, camera="side", out=tmp_path)
    turns = [c for c in turner.calls if c[0] == "turn"]
    assert turns == [("turn", 60.0), ("turn", -60.0), ("turn", 60.0), ("turn", -60.0), ("turn", 60.0)]
    assert got["strokes"][-1]["tight"] and [c for c in turner.calls if c[0] == "lift"] == [("lift", 0.6)]
    assert holder.calls[0][0] == "grip" and holder.calls[0][1] > 0.5 and holder.calls[-1] == ("grip", 0.0)
    assert (tmp_path / "result.json").is_file()


def _wrist(sending: dict):
    """A _wrist_status for arms whose wrist cameras are sending or not: {arm name: True/False}."""
    def status(arm):
        on = sending.get(arm.name, True)
        return {"camera": f"cam-{arm.name}", "age_s": 0.4 if on else 41.0, "sending": on}
    return status


def test_a_wrist_camera_that_came_off_is_named_in_the_look_instead_of_leaving_it_a_view_short(tmp_path, monkeypatch):
    """2026-12-11, 24:58 of the flask test: the holder's wrist camera had come off, so the look that decides was
    quietly short of the one view that shows the pads on the body."""
    turner, holder = FakeArm("armt"), FakeArm("armh")
    monkeypatch.setattr(tip, "_wrist_status", _wrist({"armh": False}))
    monkeypatch.setattr(tip, "_wrist_picture",
                        lambda arm, tag: (None, tip._why_no_wrist_picture(arm)) if arm.name == "armh"
                        else (str(tmp_path / f"{tag}.jpg"), None))
    (tmp_path / "s00-start.jpg").write_bytes(b"jpeg")
    got = tip.look([turner, holder], [], tmp_path, "s00-start")
    assert got["armh_wrist"].startswith("none: cam-armh has sent nothing for 41.0 s")
    assert tip.missing_views(got) == ["armh_wrist"] and got["armt_wrist"].endswith("s00-start-armt-wrist.jpg")


def test_a_silent_wrist_camera_is_written_before_the_first_move(tmp_path, monkeypatch):
    turner, holder = FakeArm("armt", free_after=3), FakeArm("armh")
    monkeypatch.setattr(tip, "_wrist_status", _wrist({"armh": False}))
    monkeypatch.setattr(tip, "look", lambda arms, cameras, out, tag: {})
    got = tip.open_in_place(turner, holder, 34, camera="side", out=tmp_path)
    assert got["wrist_cameras_silent"] == ["armh"] and "side" in got["views_note"]
    assert got["wrist_views"]["armt"]["sending"] and got["wrist_views"]["armh"]["age_s"] == 41.0
    first = json.loads((tmp_path / "result.json").read_text())      # on disk before the hold check lifted anything
    assert first["wrist_cameras_silent"] == ["armh"]


def test_a_lift_that_came_up_with_the_holders_view_gone_is_not_read_as_no_hold(tmp_path, monkeypatch):
    """The point of the comment: the hand rose and the one picture that tells a lost body from a sliding one was
    missing, so the run must say it cannot tell - not that the holder has no hold."""
    turner, holder = FakeArm("armt", free_after=0), FakeArm("armh")
    monkeypatch.setattr(tip, "_wrist_status", _wrist({"armh": False}))
    monkeypatch.setattr(tip, "look", lambda arms, cameras, out, tag: {
        "armt_wrist": f"{tag}.jpg", "armh_wrist": "none: cam-armh has sent nothing for 41.0 s", "side": f"{tag}.jpg"})
    got = tip.open_in_place(turner, holder, 34, camera="side", out=tmp_path)
    assert got["hold_check"]["came_up"] and got["hold_check"]["held"] is None
    assert got["hold_check"]["views_missing"] == ["armh_wrist"]
    assert "cannot say what" in got["note"] and "not a verdict" in got["note"]
    assert "holder does not hold" not in got["note"]
    assert got["strokes"] == [] and turner.calls[-1] == ("move", -12.0)      # as before: nothing turned, back down


def test_a_hold_check_with_every_view_there_still_says_the_holder_lost_the_body(tmp_path, monkeypatch):
    turner, holder = FakeArm("armt", free_after=0), FakeArm("armh")
    monkeypatch.setattr(tip, "_wrist_status", _wrist({}))
    monkeypatch.setattr(tip, "look", lambda arms, cameras, out, tag: {"armt_wrist": "a.jpg", "armh_wrist": "b.jpg"})
    got = tip.open_in_place(turner, holder, 34, camera="side", out=tmp_path)
    assert got["hold_check"]["held"] is False and got["hold_check"]["views_missing"] == []
    assert "holder does not hold" in got["note"]


def test_a_cap_that_comes_up_before_any_turn_stops_the_loop_and_goes_back_down():
    """2026-12-11: the holder had lost its pads; each lift raised the whole flask and was read as an opened cap."""
    turner, holder = FakeArm("armt", free_after=0), FakeArm("armh")
    got = tip.open_in_place(turner, holder, 34, camera="side")
    assert not got["opened"] and not got["hold_check"]["held"] and got["strokes"] == []
    assert not any(c[0] == "turn" for c in turner.calls) and turner.calls[-1] == ("move", -12.0)   # back down, no turn
    assert "holder does not hold" in got["note"]
