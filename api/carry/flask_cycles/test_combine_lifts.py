"""Pure chained lift evidence tests, 2026-10-13; no hardware calls."""
import copy,unittest
from combine_lifts import combine

def stage(start,end,t,q0,q1):
    state=lambda q:{'arm':'a','q_rad':[q]*6,'gripper_ratio':.4}
    return {'dispatch_attempted':True,'before':state(q0),'after':state(q1),
        'pose':{'valid':True,'tool_profile':{'model':'measured'}},'path':{'ok':True,'native':'retained'},'sweep':{'ok':True},
        'motion':{'passes':[{'achieved':True}]},'jaw_before':{'jaw_point_m':[0,0,start]},'jaw_after':{'jaw_point_m':[0,0,end]},
        'measured_jaw_retreat':{'vertical_m':end-start,'requested_vertical_m':end-start},
        'image_before':{'frame_unix_s':t},'image_after':{'frame_unix_s':t+1}}

class CombineTests(unittest.TestCase):
    def setUp(self):self.stages=[stage(0,.049,10,0,.1),stage(.049,.078,20,.1,.2)]
    def run_combine(self):return combine(self.stages,[0,0,1],{'model':'measured'})
    def test_preserves_first_grasp_and_exact_stages(self):
        result=self.run_combine()
        self.assertEqual(result['before'],self.stages[0]['before'])
        self.assertEqual(result['after'],self.stages[1]['after'])
        self.assertAlmostEqual(result['measured_jaw_retreat']['vertical_m'],.078)
        self.assertEqual(result['path']['stages'][0],self.stages[0]['path'])
        self.assertFalse(result['hardware_actions_by_combiner'])
    def test_refused_stage_never_becomes_completed(self):
        for key,value in [('dispatch_attempted',False),('error','torque'),('stop_requested',True)]:
            self.setUp();self.stages[1][key]=value
            with self.assertRaises(ValueError):self.run_combine()
        self.setUp();self.stages[1]['path']['ok']=False
        with self.assertRaises(ValueError):self.run_combine()
    def test_discontinuous_or_reordered_stages_refused(self):
        for field,value in [('q_rad',[.11]*6),('gripper_ratio',.43),('arm','other')]:
            self.setUp();self.stages[1]['before'][field]=value
            with self.assertRaises(ValueError):self.run_combine()
        self.setUp();self.stages.reverse()
        with self.assertRaises(ValueError):self.run_combine()

if __name__=='__main__':unittest.main()
