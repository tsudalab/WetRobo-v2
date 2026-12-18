"""Verify source/destination handoff and failure receipts without hardware."""
import json
from pathlib import Path
import tempfile
from types import ModuleType
import unittest
from unittest.mock import Mock, patch
from measure_and_plan_grasp import measure_and_plan_grasp


class HandoffTests(unittest.TestCase):
    def run_case(self, target=None, valid=True, error=False):
        with tempfile.TemporaryDirectory() as tmp:
            measured={'selections': {k: {'point_robot_m': [1,2,3] if valid else None}
                                    for k in ('cap','support_surface')}}
            m=ModuleType('measure_scene');m.measure_scene=Mock(return_value=measured)
            p=ModuleType('plan_grasp');p.plan_grasp=Mock(return_value={'candidates':[{}], 'rejected':[]})
            if error:p.plan_grasp.side_effect=RuntimeError('planner failed')
            out=Path(tmp)/'run'
            with patch.dict('sys.modules',measure_scene=m,plan_grasp=p):
                try:
                    result=measure_and_plan_grasp(session={'hub_root':tmp,'camera':'cameraX','arm':'armX',
                        'jaw_shift':[.1,.2,.3]},points='points.json',output=out,target=target)
                except RuntimeError:
                    if not error:raise
                    result=json.loads((out/'result.json').read_text())
            self.assertEqual(result,json.loads((out/'result.json').read_text()))
            return result,m.measure_scene,p.plan_grasp

    def test_source_handoff_and_setup(self):
        result,m,p=self.run_case()
        self.assertEqual(result['status'],'candidates_ready')
        self.assertTrue(p.call_args.kwargs['target'].endswith('/measurement/report.json'))
        self.assertIsNone(p.call_args.kwargs['destination_support'])
        self.assertEqual(p.call_args.kwargs['jaw_shift'],[.1,.2,.3])
        self.assertEqual(m.call_args.kwargs['camera'],'cameraX')

    def test_destination_handoff(self):
        result,_,p=self.run_case(target='source.json')
        self.assertEqual(p.call_args.kwargs['target'],'source.json')
        self.assertTrue(p.call_args.kwargs['destination_support'].endswith('/measurement/report.json'))

    def test_missing_depth_does_not_plan(self):
        result,_,p=self.run_case(valid=False)
        self.assertEqual(result['status'],'measurement_failed');p.assert_not_called()

    def test_planner_error_preserves_measurement(self):
        result,_,_=self.run_case(error=True)
        self.assertEqual(result['stages']['measurement']['verdict'],'measured')
        self.assertEqual(result['stages']['planning']['verdict'],'error')


if __name__=='__main__':unittest.main()
