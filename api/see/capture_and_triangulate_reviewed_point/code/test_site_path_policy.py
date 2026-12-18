"""Site collision opt-out must retain intermediate workspace and pose checks."""
import sys
from types import ModuleType,SimpleNamespace
import unittest
from unittest.mock import Mock,patch
import numpy as np
import validate_pose


class SitePolicyTests(unittest.TestCase):
    def audit(self, *, outside=False, changed=False, valid=True):
        arm=SimpleNamespace(q=lambda:np.ones(6) if changed else np.zeros(6),
            ik=SimpleNamespace(update_configuration=Mock()),wmin=np.full(3,-1),wmax=np.ones(3))
        c=SimpleNamespace(path_check_enabled=lambda:False)
        def skipped(camera,arm,origins):
            return {'ok':all(np.all(np.abs(row)<=1) for row in origins),'skipped':'site policy'}
        c.skipped_check=skipped
        hub=ModuleType('hub');hub.clearance=c
        hub.motion=SimpleNamespace(MAX_SEGMENT_RAD=.14,DEADBAND_RAD=.02)
        hub.vision=SimpleNamespace(snapshot=Mock(side_effect=AssertionError('No cloud capture allowed')))
        plan=dict(valid=valid,start_q=[0]*6,predicted_q=[.1]*6,duration_s_per_segment=1)
        with patch.dict(sys.modules,hub=hub),patch.object(validate_pose,'_pose',
            side_effect=lambda _,q:(np.array([2 if outside and q[0]>.01 else 0,0,0]),np.eye(3))):
            result=validate_pose.audit_sweep(arm,plan,'camera',False,[],None)
        hub.vision.snapshot.assert_not_called()
        return result

    def test_skips_cloud(self):self.assertTrue(self.audit()['ok'])
    def test_workspace_still_refuses(self):self.assertFalse(self.audit(outside=True)['ok'])
    def test_changed_pose_still_refuses(self):self.assertFalse(self.audit(changed=True)['ok'])
    def test_invalid_plan_still_refuses(self):self.assertFalse(self.audit(valid=False)['ok'])


if __name__=='__main__':unittest.main()
