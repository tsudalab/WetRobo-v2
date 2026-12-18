"""Synthetic regression for explicit endpoint constraints; checked 2026-10-11."""
import copy
import unittest
import numpy as np
from anchored_adapter import anchored


class AnchoredTests(unittest.TestCase):
    def test_preserves_intermediates_and_archives_changed_endpoints(self):
        obs={'camera_to_robot_rotation':np.eye(3).tolist(),'camera_origin_robot_m':[0,0,0],
             'profile':{'frame':{'vertical_m':[0,0,1]}},'table_camera':{'normal':[0,0,1],'offset_m':0},
             'target_observations':[{'target_uv_raw':[50,50]}],'jaw_robot_m':[.02,0,.1],
             'display_rotation_cw':0}
        rows=[]
        for step,(phase,xyz) in enumerate([('start',[.02,0,.1]),('approach',[.04,0,.065]),
                                          ('grasp',[.06,0,.015]),('lift',[.07,0,.065])]):
            rows.append({'model_waypoint':{'step':step,'phase':phase,'x':500,'y':500},
                'robot_jaw_xyz_m':xyz,'upright_pixel_xy':[50,50],'model_pixel_xy':[50,50],
                'reprojection_error_px':0.,'height_above_table_m':xyz[2]})
        original={'waypoints':rows,'model_route':{'waypoints':[r['model_waypoint'] for r in rows]},
            'height_assumptions':{'grasp_m':.015,'hover_above_grasp_m':.05},
            'image_transform':{'original_upright_size_wh':[100,100]},'additional_vertical_retreat_required':False}
        preserved=copy.deepcopy(original)
        result=anchored(original,obs,[100,100,50,50])
        self.assertEqual(original,preserved)
        self.assertEqual(result['original_model_waypoints'],original['model_route']['waypoints'])
        self.assertEqual(result['waypoints'][1]['robot_jaw_xyz_m'],original['waypoints'][1]['robot_jaw_xyz_m'])
        np.testing.assert_allclose(result['waypoints'][2]['robot_jaw_xyz_m'],[0,0,.015])
        np.testing.assert_allclose(np.asarray(result['waypoints'][3]['robot_jaw_xyz_m'])-result['waypoints'][2]['robot_jaw_xyz_m'],[0,0,.05])
        self.assertEqual(len(result['provided_anchor_overrides']),3)
        self.assertFalse(result['motion_candidate'])
        self.assertFalse(result['adapter_checks']['last_approach_allows_vertical_descent'])
        self.assertAlmostEqual(result['adapter_checks']['last_approach_to_grasp_lateral_distance_m'],.04)
        opted=anchored(original,obs,[100,100,50,50],append_measured_hover_anchor=True)
        self.assertEqual(len(opted['waypoints']),5)
        self.assertEqual(opted['waypoints'][2]['metric_point_source'],'adapter_measured_hover_anchor')
        self.assertTrue(opted['waypoints'][2]['model_waypoint']['not_model_prediction'])
        self.assertIsNone(opted['waypoints'][2]['original_model_waypoint'])
        self.assertTrue(opted['motion_candidate'])
        self.assertTrue(opted['adapter_checks']['all_intermediates_at_or_above_hover'])
        self.assertEqual(opted['original_model_waypoints'],original['model_route']['waypoints'])
        self.assertAlmostEqual(opted['adapter_checks']['last_approach_to_grasp_lateral_distance_m'],0.)


if __name__=='__main__':unittest.main()
