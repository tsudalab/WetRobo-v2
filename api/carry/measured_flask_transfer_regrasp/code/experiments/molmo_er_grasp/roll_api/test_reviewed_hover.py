"""Offline reviewed-hover provenance tests, checked 2026-10-12; no RPC."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from execute_hover_alignment import corrected_current_sweep, validate_stationary_views


class ReviewedHoverTests(unittest.TestCase):
    def test_both_states_and_real_image_evidence_required(self):
        state={'arm':'a','q_rad':[0]*6,'gripper_ratio':.7}
        views={'kind':'stationary_multicamera_RGB_review','stationary':True,
               'before':dict(state),'after':dict(state),
               'frames':[{'camera':'c','raw':'raw.png','image':'view.png','frame_unix_s':90}]}
        validate_stationary_views(views,'a','c',np.zeros(6),.7,100)
        for key,value in [('arm','different'),('gripper_ratio',.8),('q_rad',[.01]*6)]:
            with self.subTest(key=key):
                views['before']=dict(state,**{key:value})
                with self.assertRaises(ValueError):validate_stationary_views(views,'a','c',np.zeros(6),.7,100)
        views['before']=dict(state);views['frames'][0].pop('raw')
        with self.assertRaises(ValueError):validate_stationary_views(views,'a','c',np.zeros(6),.7,100)

    def test_current_geometry_and_recomputed_allowance_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            arrays=Path(tmp)/'scene.npz';meta=arrays.with_suffix('.json')
            np.savez(arrays,cloud=np.array([[0,0,1.],[1,0,1.]]),transform=np.eye(4),
                     intrinsics=[100,100,0,0],tool_local=np.array([[99,99,99]]))
            sweep={'evidence':{'arrays_path':str(arrays),'metadata_path':str(meta)}}
            source={'pose':{'arm':'a'},'sweep':sweep}
            meta.write_text(json.dumps({'plan':source['pose'],'result':sweep}))
            review={'arrays_sha256':hashlib.sha256(arrays.read_bytes()).hexdigest(),
                    'classification':'visually_reviewed_phantom_or_robot_self_depth','raw_pixels':[[0,0]]}
            tool=np.array([[0,0,.1]]);origins=np.array([[0,0,0],[.01,0,0]])
            rotations=np.repeat(np.eye(3)[None],2,axis=0)
            def distances(got_tool,got_origins,got_rotations,cloud):
                np.testing.assert_array_equal(got_tool,tool)
                np.testing.assert_array_equal(got_origins,origins)
                np.testing.assert_array_equal(cloud,[[1,0,1]])
                return np.array([.03,.03]),None,None
            result=corrected_current_sweep(source,review,tool,origins,rotations,.02,distances)
            self.assertTrue(result['ok'])
            self.assertAlmostEqual(result['required_clearance_m'],.03)
            self.assertEqual(result['removed_indices'],[0])
            source['pose']['arm']='changed'
            with self.assertRaisesRegex(ValueError,'metadata'):
                corrected_current_sweep(source,review,tool,origins,rotations,.02,distances)


if __name__=='__main__':unittest.main()
