"""A firm contact stops the move early; free motion, light touches and presses made on purpose do not.

Operator, 2026-12-06, after arm1 pressed on arm2's gripper for over a minute without reaching the torque limit:
"next time I want it not to hit hard in the first place (lightly is fine), but that must not narrow the arm's
range of motion too much." The numbers in these tests are the ones measured that day (hub/rt/firm_contact.py).
"""
import types

import numpy as np
import pytest

from hub import motion
from hub.rt import right_joint_motion as rjm
from hub.rt.firm_contact import RISE_NM, FirmContact


def feed(detector, torques, dt=1 / 30, q=None):
    """Feed rows of torque at 30 Hz; the time of the first answer and that answer."""
    for i, tau in enumerate(torques):
        got = detector.observe(i * dt, np.zeros(6) if q is None else q[i], tau)
        if got is not None:
            return i * dt, got
    return None, None


def rows(seconds, value, dt=1 / 30):
    return [np.asarray(value, float)] * int(round(seconds / dt))


# ---- the detector by itself ---------------------------------------------------------------------------------------
def test_free_motion_as_measured_does_not_stop():
    # the largest rises of 531 free segments on 2026-12-06: 0.42, 0.66, 0.61, 0.37, 0.72 N m (joints 1-5)
    swing = np.array([0.42, 0.66, 0.61, 0.37, 0.72, 1.5]) / 2                 # a rise is peak to peak
    wobble = [swing * np.sin(i / 7.0) for i in range(300)]
    assert feed(FirmContact(), wobble) == (None, None)


def test_the_day_s_contacts_stop_within_a_tenth_of_a_second():
    for rise in ([0, 0, 0.3, 0.3, 1.37, 0],         # arm1 pushing the rack and the other gripper, second segment
                 [0.1, 0.4, 1.2, 0.4, 2.3, 0],      # arm1 on arm2's gripper
                 [0.1, 1.0, 0.4, 0.2, 1.7, 0],      # arm2's fingers on a cap, tilting the tube
                 [0, 1.21, 0.86, 0, 0.68, 0]):      # closed fingertips on the table, 0.66 s into the press
        at, got = feed(FirmContact(), rows(1.0, np.zeros(6)) + rows(1.0, rise))
        assert at is not None and 1.0 + 0.05 <= at < 1.0 + 0.12
        assert np.any(got > RISE_NM)


def test_one_joint_sticking_by_itself_is_not_a_contact():
    # arm3's wrist on the way home, in free air: joint 5 rose 1.0 N m alone (joint 2 at 0.8, under its 0.9)
    stuck = rows(1.0, np.zeros(6)) + rows(2.0, [0.3, 0.8, 0.15, 0.4, 1.0, 0])
    assert feed(FirmContact(), stuck) == (None, None)
    alone_and_far = rows(1.0, np.zeros(6)) + rows(1.0, [0, 0, 0, 0, 1.4, 0])       # 1.5 times its 0.9: that is one
    assert feed(FirmContact(), alone_and_far)[0] is not None


def test_a_light_touch_and_a_short_spike_pass():
    light = rows(1.0, np.zeros(6)) + rows(2.0, [0, 0.3, 0.3, 0.2, 0.5, 0])        # a rack sliding: 0.5 N m
    assert feed(FirmContact(), light) == (None, None)
    spike = rows(1.0, np.zeros(6)) + rows(1 / 30, [0, 0, 0, 0, 2.0, 0]) + rows(1.0, np.zeros(6))       # one read
    assert feed(FirmContact(), spike) == (None, None)


def test_the_outstretched_arm_is_not_ruled_out():
    # a large steady load is no rise: 3.5 N m on joint 2 all along, under the arm's own limit of 4
    assert feed(FirmContact(), rows(3.0, [0, 3.5, 2.0, 0.5, 1.0, 0])) == (None, None)


def test_joint_6_turning_a_cap_is_left_alone():
    assert feed(FirmContact(), rows(1.0, np.zeros(6)) + rows(2.0, [0, 0, 0, 0, 0, 3.0])) == (None, None)


def test_a_long_move_is_compared_with_two_seconds_ago_and_with_the_arm_s_own_weight():
    n = 360                                                        # twelve seconds in one move
    q = [np.array([0, i / n, 0, 0, 0, 0.0]) for i in range(n)]
    weight = lambda joints: np.array([0, 3.0 * joints[1], 0, 0, 0, 0.0])      # noqa: E731 - the arm's own weight
    carried = [weight(row) + np.array([0, 0.1 * np.sin(i / 20.0), 0, 0, 0, 0]) for i, row in enumerate(q)]
    assert feed(FirmContact(expected=weight), carried, q=q) == (None, None)
    # without the weight the same move drifts 0.5 N m in two seconds: still under the 0.9 of joint 2
    assert feed(FirmContact(), carried, q=q) == (None, None)
    pressed = [tau + (np.array([0, 0, 0, 0, 1.5, 0]) if i > 200 else 0) for i, tau in enumerate(carried)]
    at, _ = feed(FirmContact(expected=weight), pressed, q=q)
    assert at is not None and 200 / 30 < at < 200 / 30 + 0.3


def test_what_it_says_names_the_joint_and_the_way_to_press_on_purpose():
    d = FirmContact()
    said = d.describe(np.array([0.1, 0.4, 1.2, 0.4, 2.3, 0.0]))
    assert said["kind"] == "firm_rise" and said["joint"] == 5 and said["rise_limit_Nm"][5] is None
    assert "arm.pressing()" in said["note"] and "pictures" in said["note"]


# ---- inside the executor -----------------------------------------------------------------------------------------
class Clock:
    """The executor's clock, run by its own sleeps: a move of seconds takes no time in the test."""
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        self.now += 0.0005
        return self.now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += max(0.0, seconds)


class Bench:
    """An arm that follows its commands and whose joint 5 meets something `after` commands into the move."""
    right_only = True

    def __init__(self, after=None, push=1.6):
        self.q, self.after, self.push = np.zeros(6), after, push
        self.sent = 0

    def get_right_joint_positions(self):
        return self.q.copy()

    def get_right_joint_torque(self):
        pressing = self.after is not None and self.sent > self.after and self.q[1] > 0.02
        return np.array([0, -1.0, -0.8, 0, -0.5 - (self.push if pressing else 0), 0.0])

    def set_right_joint_target(self, q, gripper_target=None, preview_time=0.1):
        self.sent += 1
        self.q = np.asarray(q, float).copy()

    def set_right_gain(self, kp, kd):
        pass


def run(tmp_path, monkeypatch, bench, firm):
    monkeypatch.setattr(rjm, "time", Clock())
    fk = lambda q: types.SimpleNamespace(translation=lambda: np.array([q[1], 0.0, 0.0]))      # noqa: E731
    executor = rjm.RightJointMotion(bench, fk, tmp_path / "log", refresh=lambda: None)
    executor.firm = firm
    result = executor.execute(np.zeros(6), np.array([0, 0.14, 0, 0, 0, 0.0]), duration_s=1.4)
    return executor, result


def test_a_free_segment_ends_as_before(tmp_path, monkeypatch):
    executor, result = run(tmp_path, monkeypatch, Bench(), FirmContact())
    assert result is None and executor.contact is None
    assert abs(executor.rpc.q[1] - 0.14) < 1e-9


def test_a_firm_contact_stops_the_segment_backs_off_and_says_what_it_was(tmp_path, monkeypatch):
    bench = Bench(after=12)
    executor, result = run(tmp_path, monkeypatch, bench, FirmContact())
    assert result is executor.contact and result["kind"] == "firm_rise" and result["joint"] == 5
    assert result["rise_Nm"][4] > 1.5 and "arm.pressing()" in result["note"]
    assert bench.q[1] < result["q_at_contact"][1] < 0.14               # stopped short of the goal, then backed off
    assert abs(result["torque_at_contact_Nm"][4]) < rjm.ABS_TORQUE_NM[4]   # well under the arm's own limit


def test_without_it_the_same_press_runs_to_the_end(tmp_path, monkeypatch):
    executor, result = run(tmp_path, monkeypatch, Bench(after=12), None)
    assert result is None and abs(executor.rpc.q[1] - 0.14) < 1e-9


def test_a_light_touch_runs_to_the_end(tmp_path, monkeypatch):
    executor, result = run(tmp_path, monkeypatch, Bench(after=12, push=0.5), FirmContact())
    assert result is None and abs(executor.rpc.q[1] - 0.14) < 1e-9


# ---- which moves have it ------------------------------------------------------------------------------------------
def bare_arm(**profile):
    arm = object.__new__(motion.Arm)
    arm.profile, arm.side, arm.name = profile, "right", "arm0"
    return arm


def test_ordinary_moves_have_it_and_the_ones_that_press_on_purpose_do_not():
    arm = bare_arm()
    assert isinstance(arm._firm_contact(), FirmContact)
    with arm.pressing():
        assert arm._firm_contact() is None
        with arm.pressing(1.5):                                     # nested: the inner one counts, then the outer
            assert arm._firm_contact().limit.tolist()[:5] == [1.5] * 5
        assert arm._firm_contact() is None
    assert isinstance(arm._firm_contact(), FirmContact)
    with arm.watching(lambda *a: None):                             # the caller watches every cycle itself
        assert arm._firm_contact() is None
    arm._expect_stall = True                                        # coming to rest on the stops at zero
    assert arm._firm_contact() is None


def test_the_way_to_home_or_zero_is_not_stopped_by_the_arm_s_own_cables():
    # arm3's wrist rises 1.8 N m by itself coming back from pointing down: travel to a recorded pose is left alone
    arm = bare_arm(home_q_rad=[0, 1.58, -0.58, 0, -0.9, 0.0], driven_joints=list(range(6)))
    seen = []
    arm.q = lambda: np.zeros(6)
    arm.move_joints_to = lambda target, duration_s: seen.append(arm._firm_contact()) or {}
    arm.go_home(1.0)
    assert seen == [None]
    assert isinstance(arm._firm_contact(), FirmContact)              # and back on afterwards


def test_an_arm_s_own_numbers_come_from_its_profile():
    arm = bare_arm(torque_model={"firm_rise_Nm": [1, 1, 1, 1, 1, 9]})
    assert arm._firm_contact().limit.tolist() == [1, 1, 1, 1, 1, 9]
    assert arm._firm_contact().expected is None                     # no gravity scale measured: raw torque
    assert bare_arm()._firm_contact().limit.tolist()[:5] == RISE_NM.tolist()[:5]


def test_going_up_and_trying_again_only_when_the_goal_is_to_the_side():
    up = np.array([0.0, 0.707, 0.707])
    reached = np.array([0.3, 0.1, 0.9])
    assert not motion.detour_helps(reached - 0.04 * up, reached, up)                 # straight below: stop, say so
    slid = reached + np.array([0.04, 0, 0])                                          # pressed fingertips slide
    assert not motion.detour_helps(reached - 0.04 * up, slid, up, start=reached + 0.05 * up)
    assert motion.detour_helps(reached - 0.04 * up + np.array([0.05, 0, 0]), reached, up)   # to the side: go over
    assert motion.detour_helps(reached + 0.04 * up, reached, up)                     # above: nothing to come down on


def test_the_bench_s_measured_weight_scales_are_sound():
    # whatever bench this runs at: each arm's scale, once measured (admin/site/fit_torque_model.py), has six
    # entries, none for joints 1 and 6, and a share between 0.1 and 1.2 for joints 2-5. A new bench's arm has
    # none yet (hub/newsite.py leaves the other lab's out) and moves are then watched without it.
    from hub import registry
    measured = {a["name"]: (a.get("torque_model") or {}).get("gravity_scale") for a in registry.arms()}
    measured = {name: scale for name, scale in measured.items() if scale}
    if not measured:
        pytest.skip("no arm of this bench has a measured weight scale yet: admin/site/fit_torque_model.py")
    for name, scale in measured.items():
        assert len(scale) == 6 and scale[0] == 0 and scale[5] == 0 and all(0.1 < v < 1.2 for v in scale[1:5]), name
