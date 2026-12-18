"""Which firmware a Piper runs, and the torque factor piperlib needs for it.

From arm firmware S-V1.8-3 the Piper's main controller multiplies the feed-forward torque of an MIT
frame by a per-joint factor b itself (Piper b = 4, 4, 4, 1, 1, 1); up to S-V1.8-2 it passed the value
through (AgileX pyAgxArm, docs/piper/firmware_reference.md: drivers DEFAULT <= S-V1.8-2, V183 =
S-V1.8-3 .. S-V1.8-7, V188 = S-V1.8-8, V189 >= S-V1.8-9). piperlib's gravity compensation was tuned
on the older behaviour, so on S-V1.8-3 .. S-V1.8-7 the same frame gives a quarter of the torque on
joints 1-3. piperlib's RobotConfig.joint_torque_scale puts the factor back.

S-V1.8-8 and later also change the MIT frame itself (12-bit torque, no CRC, MIT mode code 0x06),
which piperlib does not speak; that is reported, not refused.

Firstbench, 2026-11-26: arm3 and arm4 report S-V1.8-2, arm1 and arm2 report S-V1.8-7.
"""
from __future__ import annotations

import re
import time

PIPER_B = (4.0, 4.0, 4.0, 1.0, 1.0, 1.0)
ONES = (1.0,) * 6


def read_firmware(can_port: str, timeout_s: float = 1.0) -> str | None:
    """The arm's firmware string (e.g. "S-V1.8-7"), asked with the SDK's query (0x4AF, byte 0 = 1).
    None when nothing answers. Sends one frame; moves nothing."""
    try:
        import can
    except ImportError:
        return None
    try:
        bus = can.Bus(interface="socketcan", channel=can_port,
                      can_filters=[{"can_id": 0x4AF, "can_mask": 0x7FF}])
    except Exception:                                      # noqa: BLE001  (no bus: say so, do not fail)
        return None
    try:
        bus.send(can.Message(arbitration_id=0x4AF, is_extended_id=False, data=[1, 0, 0, 0, 0, 0, 0, 0]))
        text, end = bytearray(), time.monotonic() + timeout_s
        while time.monotonic() < end:
            msg = bus.recv(0.1)
            if msg is not None and msg.is_rx:
                text += bytes(msg.data)
                start = bytes(text).find(b"S-V")
                if start >= 0 and len(text) >= start + 8:      # fixed length 8, as piper_sdk reads it
                    return bytes(text[start:start + 8]).decode("ascii", "replace")
        return None
    except Exception:                                      # noqa: BLE001
        return None
    finally:
        bus.shutdown()


def torque_scale_for(firmware: str | None) -> tuple[tuple[float, ...], str]:
    """The per-joint factor for piperlib on this firmware, and a line saying why."""
    if not firmware:
        return ONES, "firmware unknown (no answer to 0x4AF): torque factor 1"
    m = re.fullmatch(r"S-V(\d+)\.(\d+)-(\d+)", firmware.strip())
    if not m:
        return ONES, f"firmware {firmware!r} not understood: torque factor 1"
    version = tuple(int(v) for v in m.groups())
    if version <= (1, 8, 2):
        return ONES, f"{firmware}: the controller passes torque through; factor 1"
    if version <= (1, 8, 7):
        return PIPER_B, f"{firmware}: the controller applies b itself; factor {PIPER_B}"
    return PIPER_B, (f"{firmware}: S-V1.8-8 or later changes the MIT frame (12-bit torque, no CRC, mode 0x06), "
                     f"which piperlib does not send; factor {PIPER_B} applied but MIT may not work")


def parse_scale(text: str) -> tuple[float, ...]:
    values = tuple(float(v) for v in text.split(","))
    if len(values) != 6:
        raise ValueError(f"--torque-scale needs 6 numbers, got {len(values)}")
    return values
