"""Offline six-axis descent planning: preserve wrist, skip clouds, keep workspace."""
import importlib.util
from pathlib import Path
import sys
from types import ModuleType,SimpleNamespace
import unittest
from unittest.mock import Mock,patch
import numpy as np

HUB=Path(__import__('os').environ.get('WETROBO_HUB_ROOT') or next(p for p in Path(__file__).resolve().parents if (p/'hub'/'__init__.py').is_file()))
spec=importlib.util.spec_from_file_location('contact_under_test',HUB/'api/contact/contact_seek/contact_seek.py')
contact=importlib.util.module_from_spec(spec);spec.loader.exec_module(contact)


class PlanningTests(unittest.TestCase):
    def run_plan(self, outside=False):
        start=np.array([0.,0.,.2,0.,0.,-.7]);target=start.copy();target[2]-=.01
        pose=SimpleNamespace(translation=lambda:start[:3],rotation=lambda:SimpleNamespace(as_matrix=lambda:np.eye(3)))
        arm=SimpleNamespace(side='right',name='test',q=lambda:start.copy(),gripper=lambda:.6,
            tool_axis=lambda:np.array([0.,0.,1.]),_fk_pose=lambda _:pose,
            profile={'driven_joints':list(range(6)),'frame':{'vertical_m':[0,0,1]},
                     'tool':{'gripper':'stock Piper parallel gripper test'},'gripper':{}},
            wmin=np.full(3,-1.),wmax=np.ones(3),
            ik=SimpleNamespace(update_configuration=Mock(),dof_ids=np.arange(6),
                model=SimpleNamespace(jnt_range=np.tile([-2.,2.],(6,1)))))
        if outside:arm.wmin[2]=.195
        clear=SimpleNamespace(DEFAULT_MARGIN_M=.02,path_check_enabled=lambda:False,
            skipped_check=lambda *a,**k:{'ok':True,'skipped':'site'},
            tool_parts=lambda ratio:[np.array([[0,0,0]]),np.array([[0,0,.1]])],
            obstacles=Mock(side_effect=AssertionError('No collision cloud')))
        vision=SimpleNamespace(snapshot=lambda _:SimpleNamespace(age_s=.1,unix_s=100,rgb=np.zeros((2,2,3))),
            table_plane=lambda *a,**k:{'normal':[0,0,1],'offset_m':0},
            to_robot=lambda camera,pts:pts)
        hub=ModuleType('hub');hub.clearance=clear;hub.vision=vision
        roll=ModuleType('hub.tool_roll');roll._sweep=Mock(side_effect=AssertionError('No sweep'))
        pointing=ModuleType('hub.pointing');pointing.solve_position_axis=Mock(return_value={'q':target.tolist()})
        with patch.dict(sys.modules,{'hub':hub,'hub.tool_roll':roll,'hub.pointing':pointing}),\
             patch.object(contact,'_pose',side_effect=lambda arm,q:(q[:3],np.eye(3))):
            result=contact.plan_contact_descent(arm,.01,'test')
        roll._sweep.assert_not_called();clear.obstacles.assert_not_called()
        self.assertEqual(result['target_q'][5],start[5])
        return result

    def test_six_axis_preserves_roll_and_support_measurement(self):
        r=self.run_plan();self.assertTrue(r['ok']);self.assertAlmostEqual(r['predicted_descent_m'],.01)
        self.assertEqual(r['support_robot']['normal'],[0.,0.,1.])

    def test_workspace_refusal_precedes_dispatch(self):
        with self.assertRaisesRegex(contact.ContactSeekRefused,'workspace'):self.run_plan(outside=True)


if __name__=='__main__':unittest.main()
