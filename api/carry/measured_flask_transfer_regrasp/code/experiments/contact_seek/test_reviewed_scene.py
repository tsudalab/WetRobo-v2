"""Offline exact-pixel frozen-scene contract tests, reviewed 2026-10-12.

Synthetic arrays and fake read-only arm; no RPC, cameras, or hardware commands.
"""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from reviewed_scene import load_review, audit


class ReviewedSceneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.clock = patch('reviewed_scene.time.time',return_value=1000.)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.q = np.zeros(6)
        self.arm = SimpleNamespace(name='arm1',profile={'tool': {'model':'fixture'}},
                                   q=lambda:self.q.copy(),gripper=lambda:.8)
        arrays = self.folder/'scene.npz'
        np.savez(arrays,cloud=np.array([[.1,0,1],[.2,0,1],[.3,0,1]]),
                 rgb=np.zeros((50,50,3),dtype=np.uint8),transform=np.eye(4))
        self.meta = {'arm':'arm1','camera':'side','frame_unix_s':800.,'intrinsics':[100,100,0,0]}
        self.meta_path = arrays.with_suffix('.json')
        self.meta_path.write_text(json.dumps(self.meta))
        path = {'ok':False,'camera':'side','frame_unix_s':800.,
                'refusal_evidence':{'arrays_path':str(arrays)},
                'table_contact':{'plane':{'normal':[0,0,1],'offset_m':-1}}}
        self.original = {'error_report':{'arm':'arm1','camera':'side','path':path,
                         'start_q':[0]*6,'opening_ratio':.8,'tool_profile':self.arm.profile['tool'],
                         'dispatch_attempted':False}}
        self.source = self.folder/'report.json'
        self.source.write_text(json.dumps(self.original))
        state = {'arm':'arm1','q_rad':[0]*6,'gripper_ratio':.8}
        self.views = {'kind':'stationary_multicamera_RGB_review','stationary':True,
                      'before':state,'after':state,
                      'frames':[{'camera':'side','frame_unix_s':990.,'raw':'image.png','image':'view.png'}]}
        self.view_path = self.folder/'views.json'
        self.view_path.write_text(json.dumps(self.views))
        self.review = {'source_report':str(self.source),'reviewed_views':str(self.view_path),
                       'arrays_sha256':hashlib.sha256(arrays.read_bytes()).hexdigest(),
                       'raw_pixels':[[10,0]]}

    def test_exact_point_only_removed_and_original_untouched(self):
        original_bytes = self.source.read_bytes()
        result = load_review(self.arm,'side',self.review)
        np.testing.assert_array_equal(result['cloud'],[[.2,0,1],[.3,0,1]])
        self.assertEqual(result['evidence']['removed_indices'],[0])
        self.assertEqual(result['evidence']['source_age_s'],200.)
        self.assertEqual(self.source.read_bytes(),original_bytes)

    def test_articulated_refusal_uses_its_own_archive_after_coarse_pass(self):
        original=self.original['error_report']
        original['sweep']=dict(original['path'])
        original['path']={'ok':True,'camera':'side'}
        self.source.write_text(json.dumps(self.original))
        result=load_review(self.arm,'side',self.review)
        self.assertTrue(result['original_path']['ok'])
        self.assertFalse(result['original_refusal']['ok'])
        np.testing.assert_array_equal(result['cloud'],[[.2,0,1],[.3,0,1]])
        original['sweep']['ok']=True
        self.source.write_text(json.dumps(self.original))
        with self.assertRaisesRegex(ValueError,'undispatched'):
            load_review(self.arm,'side',self.review)

    def test_hash_unmatched_and_duplicate_pixels_refused(self):
        for changes,pattern in [({'arrays_sha256':'bad'},'hash'),
                                ({'raw_pixels':[[10.1,0]]},'unique'),
                                ({'raw_pixels':[[10,0],[10,0]]},'duplicates')]:
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError,pattern):
                    load_review(self.arm,'side',dict(self.review,**changes))

    def test_changed_pose_opening_tool_and_camera_refused(self):
        self.q[0] = .0011
        with self.assertRaisesRegex(ValueError,'State'):
            load_review(self.arm,'side',self.review)
        self.q[0] = 0
        self.arm.gripper = lambda:.803
        with self.assertRaisesRegex(ValueError,'State'):
            load_review(self.arm,'side',self.review)
        self.arm.gripper = lambda:.8
        self.arm.profile['tool'] = {'model':'different'}
        with self.assertRaisesRegex(ValueError,'Tool'):
            load_review(self.arm,'side',self.review)
        self.arm.profile['tool'] = {'model':'fixture'}
        with self.assertRaisesRegex(ValueError,'camera'):
            load_review(self.arm,'other',self.review)

    def test_stale_source_or_review_and_nonstationary_refused(self):
        self.meta['frame_unix_s'] = 699.
        self.meta_path.write_text(json.dumps(self.meta))
        with self.assertRaisesRegex(ValueError,'300 seconds'):
            load_review(self.arm,'side',self.review)
        self.meta['frame_unix_s'] = 800.
        self.meta_path.write_text(json.dumps(self.meta))
        self.views['frames'][0]['frame_unix_s'] = 879.
        self.view_path.write_text(json.dumps(self.views))
        with self.assertRaisesRegex(ValueError,'120 seconds'):
            load_review(self.arm,'side',self.review)
        self.views['stationary'] = False
        self.view_path.write_text(json.dumps(self.views))
        with self.assertRaisesRegex(ValueError,'stationary'):
            load_review(self.arm,'side',self.review)

    def test_audit_counts_full_sample_travel_in_required_clearance(self):
        args = (np.array([[.1,0,0],[1,1,1]]),np.array([[0,0,0],[.01,0,0]]),
                np.repeat(np.eye(3)[None],2,axis=0),np.array([[0,0,0]]))
        result = audit(*args,margin_m=.085)
        self.assertFalse(result['ok'])
        self.assertAlmostEqual(result['minimum_clearance_m'],.09)
        self.assertAlmostEqual(result['sampled_vertex_travel_allowance_m'],.01)
        self.assertEqual(result['minimum_index'],1)
        self.assertTrue(audit(*args,margin_m=.07)['ok'])


if __name__ == '__main__':
    unittest.main()
