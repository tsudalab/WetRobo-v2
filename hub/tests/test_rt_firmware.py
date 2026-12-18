"""hub/rt/firmware.py: the piperlib torque factor follows the Piper firmware (AgileX pyAgxArm drivers)."""
import pytest

from hub.rt import firmware


@pytest.mark.parametrize("fw,scale", [
    ("S-V1.8-2", firmware.ONES),         # arm3, arm4 on Firstbench: controller passes torque through
    ("S-V1.6-3", firmware.ONES),
    ("S-V1.8-3", firmware.PIPER_B),
    ("S-V1.8-7", firmware.PIPER_B),      # arm1, arm2 on Firstbench: controller applies b itself
    ("S-V1.8-9", firmware.PIPER_B),      # frame format changes too; reported in the reason
    (None, firmware.ONES),
    ("garbled", firmware.ONES),
])
def test_scale_follows_firmware(fw, scale):
    got, why = firmware.torque_scale_for(fw)
    assert got == scale and why


def test_newer_frame_format_is_reported():
    assert "does not send" in firmware.torque_scale_for("S-V1.8-8")[1]


def test_parse_scale():
    assert firmware.parse_scale("4,4,4,1,1,1") == (4.0, 4.0, 4.0, 1.0, 1.0, 1.0)
    with pytest.raises(ValueError):
        firmware.parse_scale("4,4,4")
