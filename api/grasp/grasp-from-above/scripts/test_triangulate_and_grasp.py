"""Composition contracts: fresh handoff, rejected measurement and uncertain dispatch."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import triangulate_and_grasp as api


class CompositionTests(unittest.TestCase):
    def test_handoff_and_review_boundary(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)/'trial'
            measurement = dict(usable_candidate=True, point_robot_m=[1,2,3],
                               ray_distance_m=[.001,.001], condition_number=2, images=['measured.png'])
            grasp = dict(status='needs_target_refresh', approach={'motion_commanded': True},
                         pointing={'error_deg': 9}, snapshot={'url':'http://local/view'})
            with patch.object(api, 'triangulate_reviewed_point', return_value=measurement) as measure, \
                 patch.object(api, 'grasp_from_above', return_value=grasp) as approach:
                result = api.triangulate_and_grasp(session={'hub_root':root,'arm':'test','camera':'view'},
                    selections='points.json', output=out, pad_below_top_m=0, hover_m=.04,
                    target_review='reviewed matching cap')
            self.assertEqual(approach.call_args.kwargs['target_measurement'], out/'measurement/report.json')
            self.assertEqual(measure.call_args.kwargs['output'], out/'measurement')
            self.assertTrue(result['motion_commanded'])
            self.assertFalse(result['grasp_confirmed'])
            self.assertEqual(result['status'], 'needs_target_refresh')
            self.assertEqual(len(result['stages']), 2)

    def test_inconsistent_target_never_moves(self):
        with tempfile.TemporaryDirectory() as root:
            measured = dict(usable_candidate=False, point_robot_m=[1,2,3],
                            ray_distance_m=[.02,.02], condition_number=2)
            with patch.object(api, 'triangulate_reviewed_point', return_value=measured), \
                 patch.object(api, 'grasp_from_above') as approach:
                result = api.triangulate_and_grasp(session={'hub_root':root,'arm':'test','camera':'view'},
                    selections='points', output=Path(root)/'trial', pad_below_top_m=.015, target_review='review')
            approach.assert_not_called()
            self.assertEqual(result['status'], 'target_inconsistent')
            self.assertFalse(result['motion_commanded'])

    def test_uncertain_dispatch_saved_without_retry(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)/'trial'
            measured = dict(usable_candidate=True, point_robot_m=[1,2,3],
                            ray_distance_m=[.001,.001], condition_number=2)
            with patch.object(api, 'triangulate_reviewed_point', return_value=measured), \
                 patch.object(api, 'grasp_from_above', side_effect=RuntimeError('after dispatch')) as approach:
                with self.assertRaisesRegex(RuntimeError, 'after dispatch'):
                    api.triangulate_and_grasp(session={'hub_root':root,'arm':'test','camera':'view'},
                        selections='points', output=out, pad_below_top_m=.015, target_review='review')
            self.assertEqual(approach.call_count, 1)
            result = json.loads((out/'result.json').read_text())
            self.assertIsNone(result['motion_commanded'])
            self.assertEqual(result['status'], 'interrupted')


if __name__ == '__main__':
    unittest.main()
