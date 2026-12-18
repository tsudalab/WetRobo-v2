"""Offline regression tests for target contact decisions; verified 2026-10-10."""
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
import numpy as np
from unittest.mock import patch

import target_motion as tracking


def observation(x=0., stamp=1., spread=.001):
    return dict(ok=True, camera='side', unix_s=stamp,
                support_m=[x, 0., 0.], spread_m=spread)


class TargetMotionTest(unittest.TestCase):
    def test_pointed_pair_keeps_pixel_prompt_and_one_support_plane(self):
        from hub import vision,segment,registry
        mask=np.zeros((100,100),bool); mask[46:54,46:54]=True
        frames=[SimpleNamespace(rgb=np.zeros((100,100,3),np.uint8),age_s=0.,unix_s=t) for t in (1.,2.)]
        plane={'normal':[0,0,1],'offset_m':-1.}
        with tempfile.TemporaryDirectory() as folder, patch.object(tracking,'STATE',Path(folder)/'state.json'),patch.object(registry,'ROOT',Path(folder)),patch.object(vision,'snapshot',side_effect=frames),patch.object(vision,'table_plane',return_value=plane) as table,patch.object(vision,'measure_mask',return_value={'table_under_mask_centre_m':[0,0,1]}),patch.object(vision,'to_robot',side_effect=lambda camera,points:points),patch.object(segment,'segment',return_value={'masks':[mask],'scores':[.95]}) as sam:
            result=tracking.observe('side',[0,0,1],'flask_cap',point=[.5,.5])
        self.assertTrue(result['ok']); self.assertEqual(table.call_count,1)
        self.assertEqual([call.kwargs['points'] for call in sam.call_args_list],[[[50.,50.]],[[50.,50.]]])

    def test_unstable_measurement_reports_distance_without_authorizing_motion(self):
        after = dict(observation(.034, 2, .003), ok=False)
        result = tracking.compare(observation(), after, [0, 0, 1])
        self.assertEqual(result['decision'], 'hold')
        self.assertAlmostEqual(result['estimated_distance_m'], .034)

    def test_body_and_cap_are_not_interchangeable(self):
        cap = dict(observation(0., 2), object_name='flask_cap')
        self.assertEqual(tracking.compare(observation(), cap, [0, 0, 1])['decision'], 'hold')

    def test_same_cap_can_verify_descent_checkpoint(self):
        before = dict(observation(), object_name='flask_cap')
        after = dict(observation(.002, 2), object_name='flask_cap')
        with tempfile.TemporaryDirectory() as folder, patch.object(tracking, 'STATE', Path(folder)/'state.json'):
            tracking.save_state(before, {'decision':'continue'}, 'descent')
            tracking.require_close_ready(after, [0, 0, 1])

    def test_small_noise_continues(self):
        result = tracking.compare(observation(), observation(.002, 2), [0, 0, 1])
        self.assertEqual(result['decision'], 'continue')

    def test_large_move_sets_fresh_target(self):
        result = tracking.compare(observation(), observation(.1, 2), [0, 0, 1])
        self.assertEqual(result['decision'], 'retarget')
        self.assertAlmostEqual(result['estimated_distance_m'], .1)
        self.assertEqual(result['candidate_support_m'], [.1, 0., 0.])

    def test_borderline_uncertainty_invalidates(self):
        result = tracking.compare(observation(), observation(.009, 2), [0, 0, 1])
        self.assertEqual(result['decision'], 'retarget')

    def test_missing_reused_and_unstable_hold(self):
        for after in [dict(ok=False), observation(), observation(.1, 2, .009)]:
            self.assertEqual(tracking.compare(observation(), after, [0, 0, 1])['decision'], 'hold')

    def test_measured_vertical_not_robot_z(self):
        after = observation(0., 2)
        after['support_m'] = [0., .02, .02]
        result = tracking.compare(observation(), after, [0, 1, 1])
        self.assertAlmostEqual(result['estimated_distance_m'], 0.)

    def test_invalidated_descent_cannot_close(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(tracking, 'STATE', Path(folder) / 'state.json'):
            tracking.save_state(observation(), {'decision': 'retarget'}, 'descent')
            with self.assertRaises(RuntimeError):
                tracking.require_close_ready(observation(0, 2), [0, 0, 1])
            with self.assertRaises(RuntimeError):
                tracking.require_alignment_if_invalidated()

    def test_move_between_descent_and_close_is_caught(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(tracking, 'STATE', Path(folder) / 'state.json'):
            tracking.save_state(observation(), {'decision': 'continue'}, 'descent')
            with self.assertRaises(RuntimeError):
                tracking.require_close_ready(observation(.1, 2), [0, 0, 1])
            self.assertEqual(json.loads(tracking.STATE.read_text())['decision']['decision'], 'retarget')

    def test_successful_descent_allows_close(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(tracking, 'STATE', Path(folder) / 'state.json'):
            tracking.save_state(observation(), {'decision': 'continue'}, 'descent')
            tracking.require_close_ready(observation(.001, 2), [0, 0, 1])


if __name__ == '__main__':
    unittest.main()
