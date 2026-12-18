"""Piper CAN gripper adapter; no camera or laboratory calibration."""
import numpy as np
import can
from piper_sdk import C_PiperInterface_V2
PIPER_GRIPPER_MAX_TRAVEL_UM = 70000   # the stock 70 mm gripper; the 2026 grippers open to 100 mm (--gripper-max-mm)
PIPER_GRIPPER_COMMAND_EFFORT = 1000    # 1 N m at the gripper's motor: the default squeeze. The firmware takes 0-5000.
PIPER_GRIPPER_MAX_EFFORT = 5000
PIPER_GRIPPER_FEEDBACK_CAN_ID = 0x2A8

class PiperNativeGripper:
    """Piper's CAN gripper, commanded by PiperJointController.

    The controller remains the sole command source.  A second, receive-only
    piper_sdk interface listens to the CAN feedback frame so callers can log
    the measured gripper effort.
    """

    def __init__(self, piper, can_port: str, command_interface=None, feedback_bus=None,
                 max_travel_um: int = PIPER_GRIPPER_MAX_TRAVEL_UM, effort_mNm: int = PIPER_GRIPPER_COMMAND_EFFORT):
        self.piper = piper
        self.max_travel_um = int(max_travel_um)   # fully open; ratio 1.0 is this travel
        # How hard the fingers squeeze. At the default a smooth 50 mL tube turned in the fingers when its cap
        # was unscrewed by the other arm (firstbench, 2026-12-02); at 4000 the same grip held it.
        self.effort_mNm = int(np.clip(effort_mNm, 0, PIPER_GRIPPER_MAX_EFFORT))
        self.target_ratio = 1.0
        self.command = command_interface or C_PiperInterface_V2(
            can_name=can_port, can_auto_init=True
        )
        self.feedback_bus = feedback_bus or can.interface.Bus(
            channel=can_port,
            interface="socketcan",
            can_filters=[{
                "can_id": PIPER_GRIPPER_FEEDBACK_CAN_ID,
                "can_mask": 0x7FF,
            }],
        )
        self._last_feedback = None

    def apply_to_joint_command(self, cmd):
        """Native gripper is commanded separately; do not alter arm commands."""

    def set_open_ratio(self, ratio: float):
        ratio = float(np.clip(ratio, 0.0, 1.0))
        self.target_ratio = ratio
        self.command.GripperCtrl(
            gripper_angle=int(round(ratio * self.max_travel_um)),
            gripper_effort=self.effort_mNm,
            gripper_code=1,
            set_zero=0,
        )

    def set_effort(self, effort_mNm: float) -> int:
        """Change the squeeze (0-5000, 0.001 N m at the motor) and apply it at the current target at once."""
        self.effort_mNm = int(np.clip(effort_mNm, 0, PIPER_GRIPPER_MAX_EFFORT))
        self.set_open_ratio(self.target_ratio)
        return self.effort_mNm

    def _read_feedback(self):
        message = self.feedback_bus.recv(timeout=0.1)
        if message is not None:
            self._last_feedback = message
            while True:
                newer = self.feedback_bus.recv(timeout=0.0)
                if newer is None:
                    break
                self._last_feedback = newer
        if self._last_feedback is None:
            raise RuntimeError("no Piper gripper feedback received on CAN")
        data = bytes(self._last_feedback.data)
        if len(data) < 7:
            raise RuntimeError(f"short Piper gripper feedback frame: {len(data)} bytes")
        return {
            "travel_um": int.from_bytes(data[0:4], "big", signed=True),
            "effort_mNm": int.from_bytes(data[4:6], "big", signed=True),
            "status": data[6],
        }

    def get_open_ratio(self) -> float:
        travel_um = self._read_feedback()["travel_um"]
        return float(np.clip(travel_um / self.max_travel_um, 0.0, 1.0))

    def get_effort(self) -> float:
        """Return measured gripper effort in N m (feedback unit is 0.001 N m)."""
        return float(self._read_feedback()["effort_mNm"]) * 0.001

    def close(self):
        self.set_open_ratio(0.0)

    def open(self):
        self.set_open_ratio(1.0)

    def stop(self):
        self.feedback_bus.shutdown()
        self.command.DisconnectPort()

