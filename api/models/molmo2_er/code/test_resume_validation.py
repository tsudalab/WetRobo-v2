"""Pure regression for cross-observation/axis and nonfinite resume rejection."""
import copy
import unittest
from resume_validation import validate_resume


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.w={'model_waypoint':{'step':1,'phase':'approach','x':20,'y':30},'robot_jaw_xyz_m':[.1,.2,.3]}
        self.p={'dispatch_attempted':True,'error':'partial motion','step':1,'observation_sha256':'obs',
                'metric_waypoint':copy.deepcopy(self.w),'tool_axis':[0,0,-1],
                'after':{'arm':'test','q_rad':[0.,.1]}}
        self.k={'step':1,'arm':'test','current_q':[0.,.1],'waypoint':self.w,'axis':[0,0,-2],'observation_sha256':'obs'}
    def test_same_identity_normalized_axis(self):
        self.assertTrue(validate_resume(self.p,**self.k)['same_requested_axis'])
    def test_legacy_is_explicit(self):
        self.p.pop('observation_sha256')
        result=validate_resume(self.p,legacy_candidate={'observation_sha256':'obs'},**self.k)
        self.assertTrue(result['legacy_candidate_binding'])
        self.assertIn('unverified',result['legacy_limitation'])
    def test_observation_axis_and_nonfinite_rejected(self):
        for change in ({'observation_sha256':'other'},{'axis':[0,1,0]},{'axis':None},
                       {'axis':[0,0,0]},{'current_q':[float('nan'),.1]}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                validate_resume(self.p,**{**self.k,**change})
    def test_target_phase_and_missing_prior_axis_rejected(self):
        for field,value in [('robot_jaw_xyz_m',[.1,.2,.4]),('model_waypoint',{'step':1,'phase':'grasp'})]:
            changed=copy.deepcopy(self.w);changed[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                validate_resume(self.p,**{**self.k,'waypoint':changed})
        self.p.pop('tool_axis')
        with self.assertRaises(ValueError):validate_resume(self.p,**self.k)


if __name__=='__main__':unittest.main()
