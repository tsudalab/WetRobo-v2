"""The SO-101 driver's Piper-era calls, against a fake API (no bench, no network)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import so101  # noqa: E402


class FakeAPI:
    """Answers /v1/state, /v1/actions and /v1/jobs like labb's server, recording the steps."""

    def __init__(self, z=0.20, short_at_step=None, load_rise_at_step=None):
        self.z = z
        self.jobs = []
        self.short_at = short_at_step
        self.load_rise_at = load_rise_at_step
        self.pos = {"shoulder_pan": 0.0, "shoulder_lift": 10.0, "elbow_flex": 20.0, "wrist_flex": 5.0,
                    "wrist_roll": -30.0, "gripper": 20.0}

    def __call__(self, path, body=None, timeout=15.0):
        if path == "state":
            return {"position": dict(self.pos), "tip_model_m": [0.1, 0.0, self.z], "tool_axis_model": [0, 0, -1],
                    "stopped": False, "age_s": 0.01}
        if path == "actions":
            if getattr(self, "stopped", False):
                raise so101.MotionRefused("SO-101 API actions: HTTP 409: {\"error\": \"STOP requested\"}")
            n = len(self.jobs)
            steps = body["steps"]
            report = {"within_tolerance": True, "peak_load_raw": 100.0, "residual_m": 0.001}
            for st in steps:
                if st["op"] == "move_by":
                    self.z += st.get("dz", 0.0)
                elif st["op"] == "move_joints":
                    for j, d in st.get("delta_deg", {}).items():
                        self.pos[j] += d
                    for j, v in st.get("target_deg", {}).items():
                        self.pos[j] = v
            if self.short_at is not None and n == self.short_at:
                report["within_tolerance"] = False
            if self.load_rise_at is not None and n == self.load_rise_at:
                report["peak_load_raw"] = 400.0
            job = {"id": f"j{n}", "status": "completed", "steps": steps, "results": [{"report": report}]}
            self.jobs.append(job)
            return job
        if path.startswith("jobs/"):
            return self.jobs[int(path[6:])]
        if path == "resume":
            self.resumed = getattr(self, "resumed", 0) + 1
            self.stopped = False
            return {"resumed": True}
        raise AssertionError(path)


@pytest.fixture
def arm(monkeypatch):
    api = FakeAPI()
    a = so101.SO101Arm("arm1", {"api_url": "http://fake", "gripper_open_percent": 40.0})
    monkeypatch.setattr(a, "_call", api)
    monkeypatch.setattr(a, "_check_lease", lambda: None)
    a.fake = api
    return a


def test_hop_is_up_over_down_with_a_floor(arm):
    arm.hop(dx=0.05, dy=0.0, dz=0.0, up_m=0.03, floor_z_m=0.19)
    steps = arm.fake.jobs[-1]["steps"]
    assert [s["op"] for s in steps] == ["move_by", "move_by", "move_by"]
    assert steps[0]["dz"] == pytest.approx(0.03) and steps[1]["dx"] == pytest.approx(0.05)
    assert steps[2]["dz"] == pytest.approx(-0.03) and steps[2]["tip_floor_z_m"] == pytest.approx(0.19)


def test_hop_without_a_floor_does_not_descend_below_the_start(arm):
    arm.hop(dx=0.02, dz=-0.01, up_m=0.03)                 # asked to end 1 cm lower: the floor is the start height
    assert arm.fake.jobs[-1]["steps"][-1]["tip_floor_z_m"] == pytest.approx(0.20)


def test_roll_tool_moves_the_wrist_roll_joint(arm):
    arm.roll_tool_by(12.0)
    assert arm.fake.jobs[-1]["steps"] == [{"op": "move_joints", "delta_deg": {"wrist_roll": 12.0}}]
    arm.roll_tool(0.0)                                    # absolute: from -30+12 = -18 to 0
    assert arm.fake.jobs[-1]["steps"][0]["delta_deg"]["wrist_roll"] == pytest.approx(18.0)


def test_descent_stops_when_a_step_ends_short(monkeypatch):
    api = FakeAPI(short_at_step=2)
    a = so101.SO101Arm("arm1", {"api_url": "http://fake"})
    monkeypatch.setattr(a, "_call", api)
    monkeypatch.setattr(a, "_check_lease", lambda: None)
    r = a.descend_until_contact(max_m=0.02, floor_z_m=0.17)
    assert r["contact"] and r["reason"] == "short of target" and len(r["steps"]) == 3
    assert all(s["tip_floor_z_m"] == pytest.approx(0.17) for j in api.jobs for s in j["steps"])


def test_descent_stops_on_a_load_rise_and_reports_the_distance(monkeypatch):
    api = FakeAPI(load_rise_at_step=1)
    a = so101.SO101Arm("arm1", {"api_url": "http://fake"})
    monkeypatch.setattr(a, "_call", api)
    monkeypatch.setattr(a, "_check_lease", lambda: None)
    r = a.descend_until_contact(max_m=0.02)
    assert r["contact"] and r["reason"] == "load rise" and len(r["steps"]) == 2
    assert r["descended_m"] == pytest.approx(2 * r["plan"]["step_m"])


def test_descent_reaching_the_floor_is_not_a_contact(arm):
    r = arm.descend_until_contact(max_m=0.012, step_m=0.004)
    assert not r["contact"] and len(r["steps"]) == 3


def test_what_the_arm_cannot_do_is_refused_by_name(arm):
    with pytest.raises(so101.MotionRefused, match="five joints"):
        arm.point_tool
    with pytest.raises(so101.MotionRefused):
        arm.move_by(dx=0.01, tool_axis=np.array([0, 0, -1]))
    assert "plan_path" in so101.UNSUPPORTED and "hop" not in so101.UNSUPPORTED


def test_long_joint_moves_are_split_and_carry_the_profile_floor(arm):
    arm.profile["tip_floor_z_m"] = -0.13
    arm.move_joints_to(np.radians([50.0, 10.0, 20.0, 5.0, -30.0]))     # pan: 0 -> 50 deg
    steps = arm.fake.jobs[-1]["steps"]
    assert len(steps) == 3 and all(s["tip_floor_z_m"] == pytest.approx(-0.13) for s in steps)
    pans = [s["target_deg"]["shoulder_pan"] for s in steps]
    assert pans == pytest.approx([50 / 3, 100 / 3, 50.0])
    assert "wrist_roll" not in steps[0]["target_deg"]            # -30 -> -30: left alone
    arm.profile["rest_deg"] = [0.0, 10.0, 20.0, 5.0, -30.0]
    arm.park()
    assert arm.fake.jobs[-1]["steps"][-1]["target_deg"]["shoulder_pan"] == pytest.approx(0.0)


def test_a_stopped_api_is_resumed_once_and_the_job_retried(arm):
    arm.fake.stopped = True
    arm.roll_tool_by(5.0)
    assert arm.fake.resumed == 1 and len(arm.fake.jobs) == 1


class EnvelopeAPI(FakeAPI):
    """Like labb's server: a step that would carry the tool point too far is refused before it
    moves, the job fails there (earlier steps done) and the API stays stopped."""

    def __init__(self, max_step_deg):
        super().__init__()
        self.max_step = max_step_deg

    def __call__(self, path, body=None, timeout=15.0):
        if path == "actions" and not getattr(self, "stopped", False):
            done = []
            for st in body["steps"]:
                if max(abs(v - self.pos[j]) for j, v in st["target_deg"].items()) > self.max_step:
                    self.stopped = True
                    job = {"id": f"j{len(self.jobs)}", "status": "failed", "steps": done,
                           "error": "GuardStop: Tip left the reviewed spatial envelope"}
                    self.jobs.append(job)
                    return job
                self.pos.update(st["target_deg"])
                done.append(st)
            job = {"id": f"j{len(self.jobs)}", "status": "completed", "steps": done, "results": []}
            self.jobs.append(job)
            return job
        return super().__call__(path, body, timeout)


def test_a_move_refused_for_tool_travel_is_resent_in_finer_segments(monkeypatch):
    api = EnvelopeAPI(max_step_deg=8.0)
    a = so101.SO101Arm("arm1", {"api_url": "http://fake", "gripper_open_percent": 40.0})
    monkeypatch.setattr(a, "_call", api)
    monkeypatch.setattr(a, "_check_lease", lambda: None)
    a.move_joints_to(np.radians([0.0, 70.0, 20.0, 5.0, -30.0]))         # shoulder 10 -> 70
    assert api.pos["shoulder_lift"] == pytest.approx(70.0)
    assert [j["status"] for j in api.jobs] == ["failed", "failed", "completed"]   # 20, 10, then 5-degree steps
    assert api.resumed == 2


def test_other_refusals_are_not_retried(monkeypatch):
    api = EnvelopeAPI(max_step_deg=8.0)
    a = so101.SO101Arm("arm1", {"api_url": "http://fake", "gripper_open_percent": 40.0})
    monkeypatch.setattr(a, "_call", api)
    monkeypatch.setattr(a, "_check_lease", lambda: None)
    real = api.__call__

    def refuse(path, body=None, timeout=15.0):
        if path == "actions":
            raise so101.MotionRefused("SO-101 API actions: HTTP 409: {\"error\": \"Moving joints must finish inside nominal limits\"}")
        return real(path, body, timeout)

    monkeypatch.setattr(a, "_call", refuse)
    with pytest.raises(so101.MotionRefused, match="nominal limits"):
        a.move_joints_to(np.radians([0.0, 70.0, 20.0, 5.0, -30.0]))


def test_straight_line_moves_carry_the_profile_floor(arm):
    arm.profile["tip_floor_z_m"] = -0.054
    arm.move_by(dz=-0.03)
    assert all(s["tip_floor_z_m"] == pytest.approx(-0.054) for s in arm.fake.jobs[-1]["steps"])
    arm.move_to([0.1, 0.0, 0.25], tip_floor_z_m=-0.02)
    assert all(s["tip_floor_z_m"] == pytest.approx(-0.02) for s in arm.fake.jobs[-1]["steps"])


def test_tool_pitch_is_set_or_tilted(arm):
    arm.move_by(dz=0.01, pitch_deg=40)
    step = arm.fake.jobs[-1]["steps"][0]
    assert step["pitch_deg"] == 40 and step["max_passes"] == 6 and "keep_pitch" not in step
    arm.tilt_tool(-15)
    step = arm.fake.jobs[-1]["steps"][0]
    assert step["dpitch_deg"] == -15 and step["dx"] == step["dy"] == step["dz"] == 0
