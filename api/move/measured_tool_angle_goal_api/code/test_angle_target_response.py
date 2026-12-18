"""Independent measured-response edge cases, no hardware, 2026-10-12."""
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from test_angle_target_legacy import Arm, roll, world


def test_other_joint_motion_cannot_mask_stuck_sixth_joint(world):
    # Whole-arm 'anything moved' could pass, while roll itself did not respond.
    arm=Arm();arm.response=0.;arm.other_drift=.0002
    with pytest.raises(roll.ToolRollRefused,match='Measured tool roll') as exc:
        roll.roll_tool(arm,30,'side')
    assert len(arm.streams)==1
    segment=exc.value.report['segments'][0]
    assert segment['held_joint_max_error_rad'] < .003
    assert segment['joint6_response_rad']==0
    assert abs(segment['joint6_residual_rad']) > .005


def test_measured_orientation_failure_rejects_despite_good_encoder_response(world,monkeypatch):
    arm=Arm();original=roll._pose
    def measured_pose(arm,q):
        rotation,origin,jaw=original(arm,q)
        if arm.streams:
            rotation=rotation@Rotation.from_euler('x',2,degrees=True).as_matrix()
        return rotation,origin,jaw
    monkeypatch.setattr(roll,'_pose',measured_pose)
    with pytest.raises(roll.ToolRollRefused,match='Measured tool roll') as exc:
        roll.roll_tool(arm,30,'side')
    assert len(arm.streams)==1
    segment=exc.value.report['segments'][0]
    assert abs(segment['joint6_residual_rad']) < 1e-12
    assert segment['joint6_response_rad'] > 0
    assert segment['jaw_error_m'] < 1e-12
    assert segment['full_orientation_error_deg'] > .5
