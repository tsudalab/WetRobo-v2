"""Offline regression tests for optional measured support selection, 2026-10-12.

Loads only the proposed file and synthetic frames; never accesses robot/camera.
"""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch
import numpy as np
import cv2  # Load once before patch.dict restores sys.modules between tests.
from table_point_options import table_point_options

spec = importlib.util.spec_from_file_location('proposed_clearance', Path(__file__).with_name('table_point_support')/'clearance_proposed.py')
clearance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clearance)


class SupportTest(unittest.TestCase):
    def setUp(self):
        self.frame = SimpleNamespace(camera='side', age_s=.1, unix_s=123., rgb=np.zeros((100,200,3)), depth=np.ones((1,5)))
        self.points = np.array([[0,0,z] for z in [0,.006,.006001,.02,.3]])
        self.vision = SimpleNamespace(snapshot=Mock(return_value=self.frame),
            valid_depth=lambda d: np.ones(d.shape, bool),
            table_plane=Mock(return_value={'normal':[0,0,1], 'offset_m':0}),
            backproject=lambda f, r, c:self.points[c], height_above=lambda p,x:x[:,2],
            to_robot=lambda c,x:x)
        self.hub = SimpleNamespace(vision=self.vision, objects=SimpleNamespace(find=lambda *a: {'found':[]}))
        self.arm = SimpleNamespace(gripper=lambda:.5, wmin=np.full(3,-1), wmax=np.ones(3))
        self.patches = [patch.dict(sys.modules, {'hub':self.hub}),
            patch.object(clearance, 'link6_pose', return_value=(np.eye(3),np.zeros(3))),
            patch.object(clearance, 'tool_model', return_value=np.array([[100.,100.,100.]])),
            patch.object(clearance, '_arm_segments', return_value=[])]
        for p in self.patches:p.start();self.addCleanup(p.stop)

    def test_exact_six_mm_exclusion_and_normalized_pixel(self):
        result=clearance.obstacles(self.arm, frame=self.frame, allow_table_contact=True, table_point=(.25,.75))
        self.vision.table_plane.assert_called_once_with(self.frame, table_pixel=(49.75,74.25))
        self.assertEqual(result['table_contact']['excluded_depth_pixels'],2)
        np.testing.assert_array_equal(result['points'],self.points[2:])
        self.assertEqual(clearance.DEFAULT_MARGIN_M,.02)

    def test_default_unchanged_and_no_contact_preserves_cloud(self):
        clearance.obstacles(self.arm, frame=self.frame, allow_table_contact=True)
        self.vision.table_plane.assert_called_once_with(self.frame)
        result=clearance.obstacles(self.arm, frame=self.frame)
        np.testing.assert_array_equal(result['points'],self.points)

    def test_invalid_stale_and_unpermitted_points_fail(self):
        for point in ([float('nan'),.5],[-.1,.5],[.1,1.1],[.1]):
            with self.subTest(point=point),self.assertRaises(ValueError):
                clearance.obstacles(self.arm, frame=self.frame, allow_table_contact=True, table_point=point)
        with self.assertRaises(ValueError):clearance.obstacles(self.arm,frame=self.frame,table_point=(.5,.5))
        self.frame.age_s=2
        with self.assertRaises(RuntimeError):clearance.obstacles(self.arm,frame=self.frame,allow_table_contact=True,table_point=(.5,.5))

    def test_plane_failure_is_not_fallback(self):
        self.vision.table_plane.side_effect=ValueError('no support depth')
        with self.assertRaisesRegex(ValueError,'no support depth'):
            clearance.obstacles(self.arm,frame=self.frame,allow_table_contact=True,table_point=(.5,.5))

    def test_path_validates_capture_once_and_shares_frame(self):
        calls=[]
        def cloud(*args,**kwargs):
            calls.append(kwargs)
            self.frame.age_s=10 # Simulate first cloud's slow SAM; capture was fresh.
            return {'points':np.array([[10.,10.,10.]]),'table_contact':{}}
        with patch.object(clearance,'_obstacles',side_effect=cloud),patch.object(clearance,'tool_model',return_value=np.zeros((1,3))):
            result=clearance.check_path(self.arm,[[.03,0,0]],final_ignore=['target'],allow_table_contact=True,table_point=(.25,.75))
        self.assertTrue(result['ok']);self.assertEqual(result['margin_m'],.02)
        self.assertEqual(len(calls),2)
        for call in calls:
            self.assertIs(call['frame'],self.frame)
            self.assertEqual(call['table_point'],(.25,.75))
            self.assertTrue(call['_frame_validated'])
        with self.assertRaises(RuntimeError):
            clearance.check_path(self.arm,[[.03,0,0]],allow_table_contact=True,table_point=(.25,.75))

    def test_workspace_requires_real_capability_and_none_is_legacy(self):
        old=SimpleNamespace(obstacles=lambda:None,check_path=lambda:None)
        self.assertEqual(table_point_options(old,None),{})
        with self.assertRaisesRegex(RuntimeError,'not installed'):table_point_options(old,(.2,.3))
        self.assertEqual(table_point_options(clearance,(.2,.3)),{'table_point':[.2,.3]})


if __name__=='__main__':unittest.main()
