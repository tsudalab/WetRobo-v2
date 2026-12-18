"""Measured-opening collision regressions; no robot I/O, 2026-10-10."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, objects, vision


class GeometryTests(unittest.TestCase):
    def test_fingers_move_but_housing_does_not(self):
        housing, fingers = clearance.tool_parts(0)
        opened_housing, opened = clearance.tool_parts(1)
        np.testing.assert_array_equal(housing, opened_housing)
        np.testing.assert_allclose(opened[:, [0, 2]], fingers[:, [0, 2]])
        np.testing.assert_allclose(np.abs(opened[:, 1] - fingers[:, 1]), clearance.FINGER_TRAVEL_M)

    def test_bad_opening_is_refused(self):
        for ratio in [-.01, 1.01, float('nan')]:
            with self.assertRaises(ValueError):
                clearance.tool_model(ratio)

    def test_open_finger_obstacle_is_not_missed(self):
        closed = clearance.tool_model(0)
        opened = clearance.tool_model(1)
        distances = cKDTree(closed).query(opened)[0]
        point = opened[np.argmax(distances)]
        self.assertGreater(float(np.max(distances)), clearance.DEFAULT_MARGIN_M)
        arm = SimpleNamespace(gripper=lambda: 1., name='mock',
                              wmin=np.full(3, -1.), wmax=np.ones(3),
                              profile={'frame': {'vertical_m': [0, 0, 1]}})
        frame = SimpleNamespace(camera='test', unix_s=1., rgb=np.zeros((1, 1, 3)), fx=1, fy=1, cx=0, cy=0)
        cloud = {'points': point[None], 'evidence_frame': frame, 'evidence_transform': np.eye(4)}
        with patch.object(clearance, 'link6_pose', return_value=(np.eye(3), np.zeros(3))), \
             patch.object(vision, 'snapshot', return_value=frame) as snapshot, \
             patch.object(clearance, 'obstacles', return_value=cloud) as obstacles, \
             patch('hub.lessons.record'), patch('hub.refusal_video.save', return_value={'video_url': 'mock'}):
            result = clearance.check_path(arm, [[0, 0, .05]], camera='test', final_ignore=['target'])
        self.assertFalse(result['ok'])
        self.assertEqual(result['segments'][0]['min_clearance_m'], 0.)
        self.assertEqual(result['gripper_opening_ratio'], 1.)
        snapshot.assert_called_once()
        self.assertTrue(all(call.kwargs['frame'] is frame for call in obstacles.call_args_list))
        self.assertTrue(all(call.kwargs['opening_ratio'] == 1. for call in obstacles.call_args_list))

    def test_self_exclusion_uses_actual_open_finger_and_keeps_external_point(self):
        opened = clearance.tool_model(1)
        distances = cKDTree(clearance.tool_model(0)).query(opened)[0]
        own_point = opened[np.argmax(distances)]
        external = np.array([0., 0., opened[:, 2].max() + .025])
        points = np.vstack([own_point, external])
        frame = SimpleNamespace(camera='test', depth=np.ones((1, 2)), age_s=0.)
        arm = SimpleNamespace(gripper=lambda: 1.)
        with patch.object(objects, 'find', return_value={'found': []}), \
             patch.object(vision, 'backproject', return_value=points), \
             patch.object(vision, 'to_robot', side_effect=lambda camera, values: values), \
             patch.object(clearance, 'link6_pose', return_value=(np.eye(3), np.zeros(3))), \
             patch.object(clearance, '_arm_segments', return_value=[]):
            cloud = clearance.obstacles(arm, 'test', frame=frame)
        self.assertEqual(cloud['removed_as_arm'], 1)
        np.testing.assert_allclose(cloud['points'], external[None])


if __name__ == '__main__':
    unittest.main()
