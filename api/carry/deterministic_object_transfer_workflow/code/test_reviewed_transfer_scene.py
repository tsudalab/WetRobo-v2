"""Pure scene-binding regression checks, 2026-10-13; no robot connection."""
import unittest
from types import SimpleNamespace
import numpy as np
from reviewed_transfer_scene import check_binding
from reviewed_lift import corrected_cloud


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.arm=SimpleNamespace(name='test',profile={'tool':{'measured':True}},
            q=lambda:np.zeros(6),gripper=lambda:.4)
        self.source={'before':{'arm':'test','q_rad':[0]*6},'pose':{'tool_profile':{'measured':True}}}
        self.selected={'geometry':{'camera':'test_camera','frame_unix_s':1000},'opening_ratio':.4}
        self.review={'reviewed_by':'human','reviewed_at_s':1200}

    def test_boundaries_and_age_do_not_refresh_on_review(self):
        check_binding(self.source,self.selected,self.review,self.arm,'test_camera',1300)
        with self.assertRaises(ValueError):
            check_binding(self.source,self.selected,self.review,self.arm,'test_camera',1300.01)
        self.review['reviewed_at_s']=1000
        with self.assertRaises(ValueError):
            check_binding(self.source,self.selected,self.review,self.arm,'test_camera',1200)

    def test_current_state_cannot_reuse_previous_review(self):
        for change in ('q','gripper','tool','camera'):
            self.setUp()
            if change=='q':self.arm.q=lambda:np.ones(6)*.0011
            if change=='gripper':self.arm.gripper=lambda:.403
            if change=='tool':self.arm.profile={'tool':{'changed':True}}
            with self.assertRaises(ValueError):
                check_binding(self.source,self.selected,self.review,self.arm,
                              'wrong' if change=='camera' else 'test_camera',1250)

    def test_attached_target_removes_only_exact_reviewed_point(self):
        cloud=np.array([[0.,0.,1.],[1.,0.,1.],[2.,0.,1.]])
        bundle={'cloud':cloud,'transform':np.eye(4),'intrinsics':np.array([1,1,0,0])}
        result,evidence=corrected_cloud(bundle,{'classification':'attached_target_permitted_contact',
            'reason':'Observed rigidly held body, no external obstacle','raw_pixels':[[1,0]]})
        np.testing.assert_array_equal(result,cloud[[0,2]])
        self.assertEqual(evidence['removed_indices'],[1])
        np.testing.assert_array_equal(bundle['cloud'],cloud)

if __name__=='__main__':unittest.main()
