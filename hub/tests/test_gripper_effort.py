"""The gripper's squeeze is a setting: a start-up option of the arm's server and something a lease holder changes
while running. At the fixed 1000 a 50 mL tube turned in the fingers when the other arm unscrewed its cap
(firstbench, 2026-12-02)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


class FakePiper:
    def __init__(self):
        self.sent = []

    def GripperCtrl(self, **kw):
        self.sent.append(kw)


def _gripper(**kw):
    pytest.importorskip("piper_sdk")
    from hub.rt import native_gripper as ng
    g = ng.PiperNativeGripper.__new__(ng.PiperNativeGripper)        # no CAN bus in a test
    g.command, g.max_travel_um, g.target_ratio = FakePiper(), kw.get("max_travel_um", 70000), 0.0
    g.effort_mNm = kw.get("effort_mNm", ng.PIPER_GRIPPER_COMMAND_EFFORT)
    return g, ng


def test_the_default_squeeze_is_what_it_always_was():
    g, ng = _gripper()
    g.set_open_ratio(0.0)
    assert g.command.sent[-1]["gripper_effort"] == ng.PIPER_GRIPPER_COMMAND_EFFORT == 1000


def test_a_new_squeeze_is_sent_at_once_at_the_current_target_and_stays():
    g, ng = _gripper()
    g.set_open_ratio(0.5)
    assert g.set_effort(4000) == 4000
    assert g.command.sent[-1]["gripper_effort"] == 4000 and g.command.sent[-1]["gripper_angle"] == 35000
    g.set_open_ratio(0.0)
    assert g.command.sent[-1]["gripper_effort"] == 4000


def test_the_firmware_range_is_kept():
    g, ng = _gripper()
    assert g.set_effort(9000) == ng.PIPER_GRIPPER_MAX_EFFORT and g.set_effort(-5) == 0


def test_the_server_takes_it_as_an_option_and_the_motion_layer_can_ask_for_it():
    cone = (ROOT / "hub/rt/cone_e.py").read_text()
    assert "--gripper-effort-mnm" in cone and "def set_right_gripper_effort" in cone and "def get_right_gripper_effort" in cone
    motion = (ROOT / "hub/motion.py").read_text()
    assert "def grip_effort" in motion and "effort_mNm: float | None = None) -> dict:" in motion


def test_an_arm_whose_server_predates_the_setting_answers_none():
    from hub import motion

    class OldServer:
        def _is_callable(self, name):
            return False
    arm = object.__new__(motion.Arm)
    arm.rpc, arm.side = OldServer(), "right"
    assert arm.grip_effort() is None and arm.grip_effort(4000) is None
