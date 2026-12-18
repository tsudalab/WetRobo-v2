"""Actual public continuous API contract with simulated aperture seating; no hardware."""
from pathlib import Path
import sys
import math
from unittest.mock import patch
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[5]))
from hub import continuous_roll as api


class FakeArm:
    def __init__(self,log):
        self.gap=.65;self.position=np.zeros(6);self.log=log
        self.log.write_text('')
    def gripper(self):return self.gap
    def q(self):return self.position
    def _fk_pose(self,q):pass
    def _wait_still(self,**kw):return True
    def plan_tool_roll(self,angle,camera,**kw):
        goal=np.zeros(6);goal[5]=math.radians(angle)
        return dict(ok=True,start_q_rad=[0]*6,target_q_rad=goal.tolist(),start_rotation=np.eye(3).tolist(),
            jaw_target_m=[0,0,0],gripper_ratio=.65,joint6_roll_sign=1,sweep={})
    def _stream(self,target,duration,**kw):
        self.gap=.627  # measured seating-like narrowing, not empty closure
        self.position=np.asarray(target)
        kw['path_validator'](self.position)
        return {'log':str(self.log)}


@pytest.mark.parametrize('tolerance,review,allowed',[(.02,'',False),(.03,'Actual retained cap review',True)])
def test_reviewed_seating_band_and_unchanged_default(tmp_path,tolerance,review,allowed):
    arm=FakeArm(tmp_path/'trace')
    with patch.object(api.roll,'_capability',return_value=(None,np.array([[-2,2]]*6))), \
         patch.object(api.roll,'_fresh_start'),patch.object(api.roll,'scene_age_s',return_value=0), \
         patch.object(api.roll,'_pose',return_value=(np.eye(3),None,np.zeros(3))), \
         patch.object(api.roll,'_angle',return_value=0):
        if allowed:
            result=api.roll_tool_continuous(arm,10,'camera',aperture_tolerance=tolerance,endpoint_review=review)
            assert result['reached'] and result['aperture_tolerance']==.03
        else:
            with pytest.raises(api.roll.ToolRollRefused,match='opening changed'):
                api.roll_tool_continuous(arm,10,'camera',aperture_tolerance=tolerance,endpoint_review=review)


@pytest.mark.parametrize('tolerance,review',[(.03,''),(.031,'review'),(float('nan'),'review')])
def test_outside_reviewed_bounds_refuses_before_arm_access(tolerance,review):
    with pytest.raises(ValueError,match='Aperture'):
        api.roll_tool_continuous(None,10,'camera',aperture_tolerance=tolerance,endpoint_review=review)
